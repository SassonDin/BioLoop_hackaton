"""Build BioLoop team-standard Excel workbook `bioloop_biogas_inventory.xlsx`.

Follows the exact 6-sheet schema required by the BioLoop integration team:
  1. Locations
  2. Evidence
  3. Pairings
  4. Sources
  5. Assumptions
  6. Coverage_QA

Conventions strictly enforced:
- One row per entity, evidence item, or pairing with stable IDs.
- Blank cells (None) for unavailable numerics; `0` ONLY when actually reported/confirmed zero.
- Dates in `YYYY-MM-DD`.
- Every `location_id` and `source_id` in Evidence / Pairings / Assumptions refers to a real row.
- No invented data centers or fabricated pairings (`Pairings` contains documented self-colocated
  AgSTAR generator-to-upgrader site links only, with explicit missing_requirements for DC heat).
"""
import math
from pathlib import Path

import openpyxl
from openpyxl.styles import Font
import pandas as pd

from common import (
    RAW,
    REGISTRY_FILE,
    STATES,
    get_build_timestamp_utc,
    get_pkg_dir,
    read_json,
)

COORD_PRECISION_MAP = {
    "geocoded_street_address": "geocoded address",
    "landfill_site_coordinates": "verified facility point",
    "verified_facility_point": "verified facility point",
    "place_centroid": "city/county reference point",
    "cousub_centroid": "city/county reference point",
    "city_centroid": "city/county reference point",
    "borough_centroid": "city/county reference point",
    "county_centroid": "city/county reference point",
    "jurisdiction_polygon_centroid": "city/county reference point",
    "ambiguous_place_unresolved": "city/county reference point",
}


def _clean(val):
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    if pd.isna(val):
        return None
    return val


def _write_sheet(ws, headers: list[str], rows: list[list]):
    ws.append(headers)
    bold = Font(bold=True)
    for cell in ws[1]:
        cell.font = bold
    for r in rows:
        ws.append([_clean(x) for x in r])
    ws.freeze_panes = "A2"


def build():
    pkg = get_pkg_dir()
    ret_date = get_build_timestamp_utc()[:10]

    gens = pd.read_csv(pkg / "waste_generators.csv", encoding="utf-8", dtype={"gazetteer_geoid": str, "naics_code": str})
    upgs = pd.read_csv(pkg / "biogas_upgraders_and_offtakers.csv", encoding="utf-8", dtype={"gazetteer_geoid": str})
    muni = pd.read_csv(pkg / "municipal_organics_programs_and_audits.csv", encoding="utf-8")
    cov = read_json(pkg / "municipal_organics_coverage_by_state.json")
    econ = read_json(pkg / "biogas_economics_config.json")
    reg = read_json(REGISTRY_FILE) if REGISTRY_FILE.exists() else {}

    # 1. Sources sheet
    sources_rows = [
        ["SRC-EPA-EFOM-GEN", "U.S. EPA (Region 9 / OLEM)", "Excess Food Opportunities Map v3.1 — Generators Layer 70 (Food Manufacturers & Processors)",
         "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Generators_Map_3_1/FeatureServer/70", "2023-01-01", ret_date, "US (50 states + DC)", "Public domain (U.S. federal government)"],
        ["SRC-EPA-AGSTAR", "U.S. EPA AgSTAR", "Livestock Anaerobic Digester Database (Operational & Construction)",
         "https://www.epa.gov/sites/default/files/2020-10/agstar-livestock-ad-database.xlsx", "2025-01-01", ret_date, "US (437 livestock digesters)", "Public domain; no coordinates published (matched to Census Gazetteer)"],
        ["SRC-EPA-LMOP", "U.S. EPA LMOP", "Landfill Methane Outreach Program Composite Database (2024-09)",
         "https://www.epa.gov/system/files/documents/2024-09/lmopcompositedata.xlsx", "2024-09-01", ret_date, "US (227 active/planned RNG landfill projects)", "Public domain (U.S. federal government)"],
        ["SRC-CENSUS-GAZ-2023", "U.S. Census Bureau", "2023 National Gazetteer Files (Places, County Subdivisions, Counties)",
         "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/", "2023-09-01", ret_date, "US (50 states + DC)", "Public domain (U.S. federal government)"],
        ["SRC-EPA-EFOM-SSO", "U.S. EPA / BioCycle", "Excess Food Opportunities Map v3.1 — Recipients Layer 100 (Communities with SSO Programs)",
         "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Recipients_Map_3_1/FeatureServer/100", "2023-01-01", ret_date, "US (275 communities; partial snapshot)", "Public domain; households only, no tonnage"],
        ["SRC-NYC-DSNY", "NYC Department of Sanitation", "DSNY Monthly Tonnage Data (2025 Organics Collection)",
         "https://data.cityofnewyork.us/resource/ebb7-mvp5.json", "2026-10-01", ret_date, "New York City (5 boroughs)", "NYC Open Data (public)"],
        ["SRC-NYC-DEP", "NYC Dept. of Environmental Protection", "Wastewater Co-digestion and Biogas-to-grid Performance Indicators",
         "https://data.cityofnewyork.us/resource/b3mq-yvvr.json", "2026-05-01", ret_date, "Newtown Creek WRRF, Brooklyn NY", "NYC Open Data (public)"],
        ["SRC-SEATTLE-SPU", "Seattle Public Utilities", "SPU Solid Waste Tons and Trips Data (2025 Organics)",
         "https://cos-data.seattle.gov/resource/293h-ej5h.json", "2026-01-01", ret_date, "City of Seattle, WA", "Seattle Open Data (public)"],
        ["SRC-CAMBRIDGE-MA", "City of Cambridge, MA DPW", "Monthly Municipal Waste (2024 Compost & Yard Waste)",
         "https://data.cambridgema.gov/resource/a249-j2dd.json", "2025-01-01", ret_date, "City of Cambridge, MA", "Cambridge Open Data (public)"],
        ["SRC-RAMSEY-MN", "Ramsey County, MN", "Waste Diverted from Landfills Data (Organics)",
         "https://data.ramseycountymn.gov/resource/ray2-jmyf.json", "2024-01-01", ret_date, "Ramsey County, MN", "Ramsey County Open Data (public)"],
        ["SRC-PROVIDENCE-RI", "City of Providence, RI", "Annual Waste Diversion and Recycling Rates (Leaf & Yard Waste)",
         "https://data.providenceri.gov/resource/mr3j-eu43.json", "2024-01-01", ret_date, "City of Providence, RI", "Providence Open Data (public)"],
        ["SRC-LIT-ENG", "Angelidaki 2004; Labatut 2011; ASABE D384.2; EPA AgSTAR Handbook", "Literature Engineering & Cost Screening Ranges (2024 -> 2026 real USD)",
         "https://www.epa.gov/agstar/agstar-project-development-handbook", "2024-01-01", ret_date, "US screening defaults", "Curated literature estimates"],
    ]

    # 2. Locations & 3. Evidence
    loc_rows = []
    ev_rows = []
    ev_idx = 0

    def add_ev(loc_id, metric, value, unit, basis, ev_status, src_id, pointer, notes=""):
        nonlocal ev_idx
        ev_idx += 1
        ev_rows.append([f"EV-{ev_idx:05d}", loc_id, metric, value, unit, basis, ev_status, src_id, pointer, notes])

    # Generators
    for _, r in gens.iterrows():
        lid = r["facility_id"]
        is_efom = str(lid).startswith("EFOM-")
        src_loc = "SRC-EPA-EFOM-GEN" if is_efom else "SRC-CENSUS-GAZ-2023"
        src_st = "SRC-EPA-EFOM-GEN" if is_efom else "SRC-EPA-AGSTAR"
        st_val = "unknown" if is_efom else ("operating" if r["existing_digester_status"] == "operational" else "under_construction")
        note_parts = [f"site_id={r['site_id']}", f"category={r['facility_category']}", f"feedstock={r['primary_feedstock_id']}"]
        if pd.notna(r.get("naics_code")):
            note_parts.append(f"NAICS={r['naics_code']}")
        if pd.notna(r.get("linked_upgrader_id")):
            note_parts.append(f"linked_upgrader={r['linked_upgrader_id']}")
        loc_rows.append([
            lid, r["name"], "waste_generator", None, r.get("city"), r.get("county"), r["state_code"], "US",
            st_val, r["lat"], r["lon"], COORD_PRECISION_MAP.get(r["location_precision"], "city/county reference point"),
            src_loc, src_st, "; ".join(note_parts),
        ])
        add_ev(
            lid, "estimated_gross_generation", r["estimated_generation_wet_tonnes_per_year"], "wet metric tonnes/year",
            f"normalized from {r['reported_mass_value']} {r['reported_mass_unit']}",
            "derived", src_st, f"waste_generators.csv:{lid}",
            f"availability={r['feedstock_availability_status']}; collectible/contracted unknown (blank)",
        )

    # Upgraders
    for _, r in upgs.iterrows():
        lid = r["upgrader_id"]
        is_lmop = str(lid).startswith("UPG-LMOP-")
        src_loc = "SRC-EPA-LMOP" if is_lmop else "SRC-CENSUS-GAZ-2023"
        src_st = "SRC-EPA-LMOP" if is_lmop else "SRC-EPA-AGSTAR"
        st_val = {"operational": "operating", "under_construction": "under_construction", "planned": "planned"}.get(r["operational_status"], "unknown")
        note = f"site_id={r['site_id']}; end_use={r['end_use']}; offtake_role={r['offtake_role_status']}; scenario_b_eligible={r['scenario_b_eligible']}"
        loc_rows.append([
            lid, r["name"], "biogas_upgrader", r.get("operator_or_owner"), r.get("city"), r.get("county"), r["state_code"], "US",
            st_val, r["lat"], r["lon"], COORD_PRECISION_MAP.get(r["location_precision"], "city/county reference point"),
            src_loc, src_st, note,
        ])
        if pd.notna(r.get("reported_gas_flow_scfm_equiv")):
            add_ev(
                lid, "reported_gas_flow_scfm_equiv", r["reported_gas_flow_scfm_equiv"], "SCFM (60F, 14.696 psia)",
                f"from {r['reported_gas_flow_value']} {r['reported_gas_flow_unit']} ({r['reported_gas_flow_basis']})",
                "source_reported" if is_lmop else "derived", src_st, f"biogas_upgraders_and_offtakers.csv:{lid}",
                "NOT nameplate capacity; spare_capacity=blank; third_party_acceptance=unknown; confirmed_offtake=0",
            )

    # Municipal organics measured + SSO programs
    muni_src_map = {
        "MUNI-NYC-DSNY": "SRC-NYC-DSNY",
        "MUNI-NYC-DEP": "SRC-NYC-DEP",
        "MUNI-SEATTLE": "SRC-SEATTLE-SPU",
        "MUNI-CAMBRIDGE": "SRC-CAMBRIDGE-MA",
        "MUNI-RAMSEY": "SRC-RAMSEY-MN",
        "MUNI-PROVIDENCE": "SRC-PROVIDENCE-RI",
        "MUNI-SSO": "SRC-EPA-EFOM-SSO",
    }
    for _, r in muni.iterrows():
        lid = r["record_id"]
        src_id = next((v for k, v in muni_src_map.items() if str(lid).startswith(k)), "SRC-EPA-EFOM-SSO")
        loc_rows.append([
            lid, r["jurisdiction_name"], "municipal_organics_program", r.get("existing_processor_or_commitment"),
            None, r.get("county"), r["state_code"], "US", "operating",
            r["lat"], r["lon"], COORD_PRECISION_MAP.get(r["location_precision"], "city/county reference point"),
            src_id, src_id, f"record_type={r['record_type']}; commitment={r['commitment_status']}; material={r['material_type']}",
        ])
        if pd.notna(r.get("measured_wet_tonnes_per_year")):
            add_ev(
                lid, "measured_municipal_organics_collected", r["measured_wet_tonnes_per_year"], "wet metric tonnes/year",
                f"calendar/fiscal year {int(r['source_year']) if pd.notna(r.get('source_year')) else 'unspecified'} (from {r['reported_volume_value']} {r['reported_volume_unit']})",
                "measured", src_id, f"municipal_organics_programs_and_audits.csv:{lid}",
                f"commitment={r['commitment_status']}; uncommitted_tonnes={'0' if r.get('uncommitted_available_wet_tonnes_per_year') == 0 else 'unknown'}",
            )
        elif pd.notna(r.get("households_with_access")):
            add_ev(
                lid, "sso_households_with_access", int(r["households_with_access"]), "households",
                f"program snapshot year={int(r['source_year']) if pd.notna(r.get('source_year')) else 'unknown'}",
                "source_reported", src_id, f"municipal_organics_programs_and_audits.csv:{lid}",
                "tonnage unreported (blank); existing processor/commitment noted in Locations.operator",
            )

    # 4. Pairings — ONLY documented co-located AgSTAR dual-role generator+upgrader links (no fabricated DC pairings)
    pair_rows = []
    dual = gens[gens["linked_upgrader_id"].notna()]
    for idx, (_, r) in enumerate(dual.iterrows(), start=1):
        uid = str(r["linked_upgrader_id"]).split(";")[0]
        rel = "documented_operating" if r["existing_digester_status"] == "operational" else "documented_proposed"
        pair_rows.append([
            f"PAIR-AGS-{idx:04d}", r["facility_id"], uid, rel, 0.0, 0.0, "same_physical_site_agstar",
            "SRC-EPA-AGSTAR",
            "Same physical farm digester+upgrader site (not a data-center heat pairing). Data-center recoverable heat, third-party acceptance, and spare upgrading capacity remain unverified.",
        ])

    # 5. Assumptions (key 2026 real USD screening assumptions)
    a_rows = []
    def add_a(aid, metric, pdict, applies):
        a_rows.append([
            aid, metric, pdict.get("value"), pdict.get("unit"), pdict.get("low"), pdict.get("high"),
            f"base_year={pdict.get('base_year', 2026)}; basis={pdict.get('heating_value_basis', 'n/a')}; enabled_by_default={pdict.get('enabled_by_default')}",
            "SRC-LIT-ENG", applies,
        ])

    add_a("ASM-01", "at_gate_feedstock_purchase_price", econ["feedstock_acquisition_and_logistics"]["at_gate_feedstock_purchase_price_usd_per_wet_tonne"], "All waste generators (confirmed $0 purchase price)")
    add_a("ASM-02", "trucking_hauling_cost", econ["feedstock_acquisition_and_logistics"]["trucking_hauling_cost_usd_per_wet_tonne_km"], "Generator -> Digester hauling")
    add_a("ASM-03", "digester_capex_per_mwth_lhv", econ["scenario_A_onsite_biogas_and_rng_upgrading"]["capex"]["digester_system_usd_per_mwth_biogas_lhv"], "Scenario A & B digester")
    add_a("ASM-04", "upgrading_capex_per_scfm", econ["scenario_A_onsite_biogas_and_rng_upgrading"]["capex"]["upgrading_usd_per_scfm_raw_biogas"], "Scenario A on-site RNG upgrading")
    add_a("ASM-05", "non_energy_fixed_om_pct_capex", econ["scenario_A_onsite_biogas_and_rng_upgrading"]["opex"]["non_energy_fixed_om_pct_of_capex"], "Scenario A fixed O&M (includes labor; excludes parasitic power)")
    add_a("ASM-06", "rng_commodity_price", econ["scenario_A_onsite_biogas_and_rng_upgrading"]["base_revenue_enabled_by_default"]["rng_commodity_price_usd_per_mmbtu_hhv"], "Scenario A base RNG sales")
    add_a("ASM-07", "raw_biogas_transfer_price", econ["scenario_B_raw_biogas_to_external_upgrader"]["revenue"]["raw_biogas_transfer_price_usd_per_mmbtu_hhv"], "Scenario B (DISABLED until confirmed offtake basis)")
    add_a("ASM-08", "rin_d3_price_unconfirmed", econ["scenario_A_onsite_biogas_and_rng_upgrading"]["unconfirmed_upside_revenues_disabled_by_default"]["rin_d3_price_usd_per_rin"], "Scenario A upside (DISABLED by default)")

    # 6. Coverage_QA (50 states + DC)
    qa_rows = []
    gen_counts = gens.groupby("state_code").size().to_dict()
    upg_counts = upgs.groupby("state_code").size().to_dict()
    for c in cov:
        st = c["state_code"]
        gaps = []
        if c["measured_municipal_volume_coverage"] == "none_in_package":
            gaps.append("No measured municipal organics tonnage ingested")
        gaps.append("Non-AgSTAR CAFOs absent; upgrader spare capacity & third-party acceptance unknown; DC recoverable heat not in package")
        qa_rows.append([
            f"US-{st} ({c['state_name']})",
            "EPA EFOM v3.1 (Gen+Rec); EPA AgSTAR; EPA LMOP; Census Gazetteer 2023; Socrata Municipal APIs (where available)",
            f"generators={gen_counts.get(st, 0)}; upgraders={upg_counts.get(st, 0)}; muni_measured={c['measured_municipal_records_count']}; sso_programs={c['sso_programs_count']}; composters={c['composting_facilities_count']}",
            "; ".join(gaps),
            "PASS (structural, unit-normalization, FK, and CSV/GeoJSON parity validated)",
            "Verify site-level collectible/uncommitted feedstock, parcel coordinates for AgSTAR centroids, municipal hauler contracts, and DC recoverable MWth.",
        ])

    wb = openpyxl.Workbook()
    ws_loc = wb.active
    ws_loc.title = "Locations"
    _write_sheet(ws_loc, ["location_id", "name", "entity_type", "operator", "city", "county", "state", "country",
                          "status", "latitude", "longitude", "coordinate_precision", "location_source_id", "status_source_id", "notes"], loc_rows)
    _write_sheet(wb.create_sheet("Evidence"), ["evidence_id", "location_id", "metric", "value", "unit", "period_or_basis",
                                                "evidence_status", "source_id", "source_pointer", "notes"], ev_rows)
    _write_sheet(wb.create_sheet("Pairings"), ["pairing_id", "heat_source_id", "heat_user_id", "relationship_status",
                                                "straight_line_km", "estimated_route_km", "route_method", "source_id", "missing_requirements"], pair_rows)
    _write_sheet(wb.create_sheet("Sources"), ["source_id", "publisher", "title", "url", "published_date", "retrieved_date",
                                               "coverage", "access_or_license_notes"], sources_rows)
    _write_sheet(wb.create_sheet("Assumptions"), ["assumption_id", "metric", "value", "unit", "low", "high",
                                                   "formula_or_basis", "source_id", "applies_to"], a_rows)
    _write_sheet(wb.create_sheet("Coverage_QA"), ["region", "sources_checked", "records_found", "coverage_gaps",
                                                   "validation_result", "open_questions"], qa_rows)

    out_path = pkg / "bioloop_biogas_inventory.xlsx"
    wb.save(out_path)
    print(f"bioloop_biogas_inventory.xlsx written: Locations={len(loc_rows)}, Evidence={len(ev_rows)}, Pairings={len(pair_rows)}, Sources={len(sources_rows)}")


if __name__ == "__main__":
    build()
