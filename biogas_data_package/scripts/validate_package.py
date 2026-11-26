"""Substantive validation of biogas_data_package/ (P0, P1, P2 invariants + CSV/GeoJSON cell parity).

Supports `--pkg-dir <path>` or `BIOGAS_OUT_DIR` env var so `run_all.py` validates staged artifacts
BEFORE publishing them into `biogas_data_package/`. Exits non-zero on any failure.
"""
import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

import openpyxl

from common import (
    REGISTRY_FILE,
    STATES,
    STATUS_FILE,
    get_pkg_dir,
    in_us_bbox,
    normalize_mass_to_metric_tonnes,
    read_json,
)

CONF_VALUES = {"verified", "estimated"}


def _values_equal(csv_val: str, json_val) -> bool:
    """Compare a CSV cell string against a GeoJSON property value with strict null-vs-zero semantics."""
    if json_val is None:
        return csv_val == ""
    if csv_val == "":
        return False
    if isinstance(json_val, bool):
        return csv_val.lower() == str(json_val).lower()
    if isinstance(json_val, (int, float)):
        try:
            f_csv = float(csv_val)
            return math.isclose(f_csv, float(json_val), rel_tol=1e-7, abs_tol=1e-6)
        except ValueError:
            return False
    return csv_val == str(json_val)


def validate_package(pkg: Path, verbose: bool = True) -> tuple[list[str], dict]:
    errors: list[str] = []

    def err(msg: str):
        errors.append(msg)

    def load_json_file(name: str):
        p = pkg / name
        if not p.exists():
            err(f"{name}: file missing")
            return None
        try:
            return read_json(p)
        except Exception as e:  # noqa: BLE001
            err(f"{name}: failed to parse JSON ({e})")
            return None

    def check_geojson_and_csv_parity(gj_name: str, csv_name: str, id_field: str, required_fields: list[str]):
        gj = load_json_file(gj_name)
        if gj is None:
            return []
        feats = gj.get("features", [])
        seen_ids = set()
        props_by_id = {}
        ordered_ids = []

        for idx, f in enumerate(feats):
            p, g = f.get("properties", {}), f.get("geometry")
            fid = p.get(id_field)
            tag = f"{gj_name}[{idx}] {fid}"
            if not g or g.get("type") != "Point" or len(g.get("coordinates", [])) != 2:
                err(f"{tag}: invalid Point geometry")
                continue
            lon, lat = g["coordinates"]
            if lat is None or lon is None or not in_us_bbox(lat, lon):
                err(f"{tag}: coordinates outside US bbox ({lat}, {lon})")
            if p.get("lat") != lat or p.get("lon") != lon:
                err(f"{tag}: property lat/lon mismatch with geometry")
            for k in required_fields:
                if p.get(k) in (None, ""):
                    err(f"{tag}: null/empty required field {k}")
            if "confidence_level" in p and p.get("confidence_level") not in CONF_VALUES:
                err(f"{tag}: invalid confidence_level {p.get('confidence_level')!r}")
            if fid in seen_ids:
                err(f"{tag}: duplicate {id_field}")
            seen_ids.add(fid)
            props_by_id[fid] = p
            ordered_ids.append(fid)

        csv_path = pkg / csv_name
        if not csv_path.exists():
            err(f"{csv_name}: missing matching CSV")
            return [f["properties"] for f in feats]

        with open(csv_path, "r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            csv_rows = list(reader)
            csv_cols = reader.fieldnames or []

        if len(csv_rows) != len(feats):
            err(f"{csv_name}: row count {len(csv_rows)} != {gj_name} feature count {len(feats)}")
            return [f["properties"] for f in feats]

        csv_ids = [r[id_field] for r in csv_rows]
        if set(csv_ids) != seen_ids:
            err(f"{csv_name}: ID set mismatch vs {gj_name}")
            return [f["properties"] for f in feats]

        mismatch_count = 0
        for row in csv_rows:
            fid = row[id_field]
            jp = props_by_id[fid]
            if set(csv_cols) != set(jp.keys()):
                err(f"{csv_name} vs {gj_name}: column set mismatch ({set(csv_cols) ^ set(jp.keys())})")
                break
            for col in csv_cols:
                if not _values_equal(row[col], jp[col]):
                    mismatch_count += 1
                    if mismatch_count <= 10:
                        err(f"{csv_name} vs {gj_name} [{fid}.{col}]: csv={row[col]!r} != json={jp[col]!r}")
        if mismatch_count > 10:
            err(f"{csv_name} vs {gj_name}: {mismatch_count} total field mismatches")
        return [f["properties"] for f in feats]

    # 1. GeoJSON <-> CSV parity + structural checks for all spatial layers
    gens = check_geojson_and_csv_parity(
        "waste_generators.geojson", "waste_generators.csv", "facility_id",
        ["facility_id", "site_id", "name", "state_code", "lat", "lon", "facility_category",
         "primary_feedstock_id", "reported_mass_value", "reported_mass_unit",
         "estimated_generation_wet_tonnes_per_year", "feedstock_availability_status",
         "data_source", "confidence_level"],
    )
    ups = check_geojson_and_csv_parity(
        "biogas_upgraders_and_offtakers.geojson", "biogas_upgraders_and_offtakers.csv", "upgrader_id",
        ["upgrader_id", "site_id", "name", "state_code", "lat", "lon", "facility_type", "end_use",
         "operational_status", "offtake_role_status", "data_source", "confidence_level"],
    )
    sites = check_geojson_and_csv_parity(
        "physical_sites.geojson", "physical_sites.csv", "site_id",
        ["site_id", "site_name", "site_source_system", "state_code", "lat", "lon", "site_roles"],
    )
    muni = check_geojson_and_csv_parity(
        "municipal_organics_programs_and_audits.geojson", "municipal_organics_programs_and_audits.csv", "record_id",
        ["record_id", "jurisdiction_name", "state_code", "lat", "lon", "record_type",
         "material_type", "volume_measurement_type", "commitment_status", "data_source", "confidence_level"],
    )
    procs = check_geojson_and_csv_parity(
        "municipal_organics_processors.geojson", "municipal_organics_processors.csv", "processor_id",
        ["processor_id", "name", "state_code", "lat", "lon", "processor_type", "data_source", "confidence_level"],
    )

    feed = load_json_file("feedstock_biogas_specs.json") or {}
    pol = load_json_file("us_state_biogas_policy.json") or []
    econ = load_json_file("biogas_economics_config.json") or {}
    muni_cov = load_json_file("municipal_organics_coverage_by_state.json") or []
    manifest = load_json_file("build_manifest.json") or {}

    site_ids = {s["site_id"] for s in sites}
    pol_by_state = {p["state_code"]: p for p in pol}
    gen_ids = {g["facility_id"] for g in gens}
    upg_ids = {u["upgrader_id"] for u in ups}

    # 2. P0-1, P0-2, P0-4, P1-5, P1-6 invariants on waste_generators
    for g in gens:
        fid = g["facility_id"]
        # P0-1 exact unit normalization
        expected_norm = normalize_mass_to_metric_tonnes(g["reported_mass_value"], g["reported_mass_unit"])
        if not math.isclose(g["estimated_generation_wet_tonnes_per_year"], expected_norm, rel_tol=1e-6, abs_tol=1e-4):
            err(f"P0-1 {fid}: normalized mass {g['estimated_generation_wet_tonnes_per_year']} != expected {expected_norm}")
        if g["reported_low_value"] is not None:
            exp_lo = normalize_mass_to_metric_tonnes(g["reported_low_value"], g["reported_mass_unit"])
            exp_hi = normalize_mass_to_metric_tonnes(g["reported_high_value"], g["reported_mass_unit"])
            if not (math.isclose(g["estimated_generation_low_wet_tonnes_per_year"], exp_lo, abs_tol=1e-4)
                    and math.isclose(g["estimated_generation_high_wet_tonnes_per_year"], exp_hi, abs_tol=1e-4)):
                err(f"P0-1 {fid}: low/high normalized mass mismatch")
            if not (g["estimated_generation_low_wet_tonnes_per_year"] <= g["estimated_generation_wet_tonnes_per_year"] <= g["estimated_generation_high_wet_tonnes_per_year"] + 1e-4):
                err(f"P0-1 {fid}: low <= mid <= high violated")

        # P0-2 availability & AgSTAR Construction status
        if g["collectible_wet_tonnes_per_year"] is not None or g["uncommitted_available_wet_tonnes_per_year"] is not None:
            err(f"P0-2 {fid}: collectible/uncommitted tonnes must be null without audit evidence")
        if g["source_project_status"] == "Construction" and g["has_operating_digester"] is not False:
            err(f"P0-2 {fid}: AgSTAR Construction project must have has_operating_digester=False")
        if g["is_multi_species_livestock"] and g["primary_feedstock_id"] != "mixed_livestock_manure_blend":
            err(f"P0-2 {fid}: multi-species livestock must use mixed_livestock_manure_blend")

        # P0-4 NAICS 312111 (soft drinks) MUST NOT inherit stillage or thermophilic thermal model
        if g.get("naics_code") == "312111":
            if g["primary_feedstock_id"] != "unknown_waste_stream":
                err(f"P0-4 {fid}: NAICS 312111 soft drink plant assigned {g['primary_feedstock_id']} instead of unknown_waste_stream")

        # FKs
        if g["primary_feedstock_id"] not in feed:
            err(f"FK {fid}: feedstock {g['primary_feedstock_id']} missing from specs")
        if g["state_code"] not in pol_by_state:
            err(f"FK {fid}: state {g['state_code']} missing from policy")
        if g["site_id"] not in site_ids:
            err(f"FK {fid}: site_id {g['site_id']} missing from physical_sites")
        if g.get("linked_upgrader_id"):
            for uid in str(g["linked_upgrader_id"]).split(";"):
                if uid not in upg_ids:
                    err(f"FK {fid}: linked_upgrader_id {uid} missing from upgraders")
        # P1-6 Gazetteer provenance
        if g["gazetteer_match_method"] != "source_coordinates" and not g.get("gazetteer_geoid"):
            err(f"P1-6 {fid}: Gazetteer-matched record missing gazetteer_geoid")

    # Check generator_feedstock_streams.csv FK & mass sum
    streams_path = pkg / "generator_feedstock_streams.csv"
    if not streams_path.exists():
        err("generator_feedstock_streams.csv missing")
    else:
        with open(streams_path, "r", encoding="utf-8", newline="") as fh:
            s_rows = list(csv.DictReader(fh))
        sum_by_gen = Counter()
        for sr in s_rows:
            if sr["facility_id"] not in gen_ids:
                err(f"streams FK: unknown facility_id {sr['facility_id']}")
            if sr["feedstock_id"] not in feed:
                err(f"streams FK: unknown feedstock_id {sr['feedstock_id']}")
            sum_by_gen[sr["facility_id"]] += float(sr["estimated_generation_wet_tonnes_per_year"])
        for g in gens:
            if not math.isclose(sum_by_gen[g["facility_id"]], g["estimated_generation_wet_tonnes_per_year"], rel_tol=1e-4, abs_tol=0.05):
                err(f"streams mass mismatch for {g['facility_id']}: streams={sum_by_gen[g['facility_id']]} vs gen={g['estimated_generation_wet_tonnes_per_year']}")

    # 3. P0-3 & P1-5 invariants on upgraders
    for u in ups:
        uid = u["upgrader_id"]
        if "raw_biogas_capacity_scfm" in u:
            err(f"P0-3 {uid}: legacy misleading field raw_biogas_capacity_scfm still present")
        if u["accepts_third_party_biogas"] != "yes" or u["spare_upgrading_capacity_scfm"] is None or u["operational_status"] != "operational":
            if u["scenario_b_eligible"] is not False or u["confirmed_offtake_capacity_scfm"] != 0.0:
                err(f"P0-3 {uid}: unverified upgrader must have scenario_b_eligible=False and confirmed_offtake_capacity_scfm=0.0")
        if u["site_id"] not in site_ids:
            err(f"FK {uid}: site_id {u['site_id']} missing from physical_sites")
        if u.get("linked_generator_id") and u["linked_generator_id"] not in gen_ids:
            err(f"FK {uid}: linked_generator_id {u['linked_generator_id']} missing from generators")
        if u["site_project_count"] > 1 and u["can_sum_site_flows"] is not False:
            err(f"P1-5 {uid}: multi-project landfill must have can_sum_site_flows=False")

    # 4. P1-8 feedstock specs invariants
    if "unknown_waste_stream" not in feed or feed["unknown_waste_stream"]["recommended_regime"] != "unknown":
        err("P0-4: feedstock_biogas_specs missing unknown_waste_stream with recommended_regime='unknown'")
    for fid, s in feed.items():
        if "datacenter_water_compatibility" in s:
            err(f"P1-8 feedstock {fid}: blanket datacenter_water_compatibility must be removed")
        if not s.get("is_unclassified") and not s.get("is_multi_species_blend"):
            for k in ("modeled_preheat_kwh_th_per_wet_tonne_ref", "modeled_maintenance_loss_kwh_th_per_wet_tonne_ref"):
                if s.get(k) is None:
                    err(f"P1-8 feedstock {fid}: missing split thermal demand field {k}")

    # 5. P1-7 municipal coverage invariants
    if {c["state_code"] for c in muni_cov} != set(STATES):
        err("P1-7: municipal_organics_coverage_by_state does not cover all 50 states + DC")
    for c in muni_cov:
        if c.get("empty_search_interpretation") != "absence_of_evidence_not_absence_of_municipal_waste":
            err(f"P1-7 {c['state_code']}: missing explicit empty_search_interpretation guard")

    # 6. P2-9 economics invariants
    if econ.get("_meta", {}).get("package_base_year") != 2026:
        err("P2-9: biogas_economics_config package_base_year must be 2026")
    upside = econ.get("scenario_A_onsite_biogas_and_rng_upgrading", {}).get("unconfirmed_upside_revenues_disabled_by_default", {})
    for k, v in upside.items():
        if isinstance(v, dict) and v.get("enabled_by_default") is not False:
            err(f"P2-9: unconfirmed upside revenue {k} must have enabled_by_default=False")
    if econ.get("scenario_B_raw_biogas_to_external_upgrader", {}).get("enabled_by_default") is not False:
        err("P2-9: Scenario B must have enabled_by_default=False")

    # 7. P2-10 policy invariants
    if set(pol_by_state.keys()) != set(STATES):
        err("P2-10: us_state_biogas_policy does not cover all 50 states + DC")
    nm = pol_by_state.get("NM", {})
    if nm.get("has_clean_fuel_standard") is not True or nm.get("clean_fuel_standard_program", {}).get("effective_date") != "2026-04-01":
        err("P2-10: New Mexico CTFP must have has_clean_fuel_standard=True and effective_date='2026-04-01'")
    if nm.get("clean_fuel_standard_program", {}).get("illustrative_credit_price_usd_per_tco2e") is not None:
        err("P2-10: New Mexico CTFP credit price must be null (not 0) while market is unestablished")
    for st, p in pol_by_state.items():
        bp = p.get("organic_landfill_ban_program", {})
        if p.get("has_organic_landfill_ban") is True:
            for req_k in ("official_source", "effective_date", "applicability", "review_date"):
                if not bp.get(req_k):
                    err(f"P2-10 {st}: verified ban missing {req_k}")
        if p.get("tipping_fee_scope") == "regional_proxy" and p.get("tipping_fee_is_regional_proxy") is not True:
            err(f"P2-10 {st}: regional tipping fee proxy not flagged")

    # 8. BioLoop Excel workbook check
    xlsx_path = pkg / "bioloop_biogas_inventory.xlsx"
    if not xlsx_path.exists():
        err("bioloop_biogas_inventory.xlsx missing")
    else:
        wb = openpyxl.load_workbook(xlsx_path, read_only=True)
        req_sheets = {"Locations", "Evidence", "Pairings", "Sources", "Assumptions", "Coverage_QA"}
        if set(wb.sheetnames) != req_sheets:
            err(f"bioloop_biogas_inventory.xlsx: sheets {wb.sheetnames} != {sorted(req_sheets)}")
        else:
            loc_ids_xl = {r[0] for r in wb["Locations"].iter_rows(min_row=2, values_only=True) if r[0]}
            src_ids_xl = {r[0] for r in wb["Sources"].iter_rows(min_row=2, values_only=True) if r[0]}
            for r in wb["Evidence"].iter_rows(min_row=2, values_only=True):
                if r[1] not in loc_ids_xl:
                    err(f"Workbook Evidence FK: unknown location_id {r[1]}")
                    break
                if r[7] not in src_ids_xl:
                    err(f"Workbook Evidence FK: unknown source_id {r[7]}")
                    break
            for r in wb["Pairings"].iter_rows(min_row=2, values_only=True):
                if r[1] not in loc_ids_xl or r[2] not in loc_ids_xl:
                    err(f"Workbook Pairings FK: unknown location_id {r[1]}/{r[2]}")
                    break
        wb.close()

    summary = {
        "generators": len(gens),
        "upgraders": len(ups),
        "physical_sites": len(sites),
        "dual_role_agstar_sites": sum(1 for s in sites if s["is_dual_role_generator_and_upgrader"]),
        "multi_project_lmop_landfills": sum(1 for s in sites if s["site_source_system"] == "LMOP" and s["upgrader_project_count"] > 1),
        "municipal_organics_records": len(muni),
        "municipal_measured_records": sum(1 for m in muni if m["measured_wet_tonnes_per_year"] is not None),
        "municipal_organics_processors": len(procs),
        "feedstocks": len(feed),
        "policy_states": len(pol),
        "error_count": len(errors),
    }

    if verbose:
        print("=" * 74)
        print(f"BIOGAS DATA PACKAGE v2 VALIDATION REPORT ({pkg})")
        print("=" * 74)
        for k, v in summary.items():
            print(f"  {k:36s}: {v}")
        print("\nFile sizes:")
        for p in sorted(pkg.iterdir()):
            if p.is_file():
                print(f"  {p.name:46s} {p.stat().st_size / 1024:10.1f} KB")
        if STATUS_FILE.exists():
            st_data = read_json(STATUS_FILE)
            failed = [k for k, v in st_data.items() if not v.get("ok")]
            print(f"\nSource endpoints tracked: {len(st_data)}, failed: {failed or 'none'}")
        if errors:
            print(f"\nVALIDATION FAILED: {len(errors)} error(s)")
            for e in errors[:40]:
                print("  ERROR:", e)
        else:
            print("\nVALIDATION PASSED (0 errors)")

    return errors, summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pkg-dir", type=Path, default=None)
    args = parser.parse_args()
    pkg = args.pkg_dir or get_pkg_dir()
    errors, _ = validate_package(pkg, verbose=True)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
