"""Assemble biogas_upgraders_and_offtakers.geojson and .csv.

Fixes implemented:
- P0-3: Renames misleading `raw_biogas_capacity_scfm` -> `reported_gas_flow_scfm_equiv` and preserves
  original `reported_gas_flow_value`, `reported_gas_flow_unit`, and `reported_gas_flow_basis`.
  Adds separate nullable `design_upgrading_capacity_scfm` and `spare_upgrading_capacity_scfm`.
  Adds explicit `offtake_role_status`, `confirmed_offtake_capacity_scfm`, and `scenario_b_eligible`
  so operating plants with reported flow and unknown third-party acceptance appear as leads with
  0.0 confirmed offtake capacity and `scenario_b_eligible = False`.
- P1-5: Models distinct LMOP projects under stable `site_id = 'SITE-LMOP-L<landfill_id>'` with
  `can_sum_site_flows = False` on multi-project landfills (12 landfills have 2-4 projects/expansions).
  Links AgSTAR RNG upgraders to `site_id = 'SITE-AGS-<hash>'` matching `waste_generators`.
- P1-6: Preserves full Census Gazetteer match ID, method, and ambiguity flag for AgSTAR sites.
"""
import math
from typing import Optional

import pandas as pd

from common import (
    CUFT_PER_DAY_TO_SCFM,
    RAW,
    SCFM_PER_MMSCFD,
    STATES,
    get_pkg_dir,
    in_us_bbox,
    write_json,
)
from build_generators import agstar_site_hash, clean_str
from geo_utils import Gazetteer

LMOP_SRC = "EPA Landfill Methane Outreach Program (LMOP) Landfill and Project Database (lmopcompositedata.xlsx)"
AGSTAR_SRC = (
    "EPA AgSTAR Livestock Anaerobic Digester Database (agstar-livestock-ad-database.xlsx); "
    "reference coordinates from US Census 2023 Gazetteer"
)
STATUS_MAP = {"Operational": "operational", "Construction": "under_construction", "Planned": "planned"}


def evaluate_upgrader_for_scenario_b(
    operational_status: str,
    accepts_third_party_biogas: str,
    spare_upgrading_capacity_scfm: Optional[float],
) -> dict:
    """Determine Scenario B eligibility and confirmed offtake capacity (P0-3 acceptance rule).

    An operating plant with reported flow and unknown third-party acceptance appears as an
    `unverified_lead`, contributes `0.0` confirmed offtake capacity, and has `scenario_b_eligible = False`.
    """
    if accepts_third_party_biogas == "no":
        return {
            "offtake_role_status": "ineligible_closed_to_third_party",
            "confirmed_offtake_capacity_scfm": 0.0,
            "scenario_b_eligible": False,
        }
    if (
        operational_status == "operational"
        and accepts_third_party_biogas == "yes"
        and spare_upgrading_capacity_scfm is not None
        and float(spare_upgrading_capacity_scfm) > 0.0
    ):
        return {
            "offtake_role_status": "confirmed_offtaker",
            "confirmed_offtake_capacity_scfm": round(float(spare_upgrading_capacity_scfm), 2),
            "scenario_b_eligible": True,
        }
    return {
        "offtake_role_status": "unverified_lead",
        "confirmed_offtake_capacity_scfm": 0.0,
        "scenario_b_eligible": False,
    }


def build_lmop():
    d = pd.read_excel(RAW / "lmop.xlsx", sheet_name="LMOP Database")
    rng_all = d[d["Project Type Category"] == "Renewable Natural Gas"]
    dropped = {
        "raw_lmop_rows": len(d),
        "rng_category_rows": len(rng_all),
        "excluded_status_shutdown_or_candidate": int((~rng_all["Current Project Status"].isin(STATUS_MAP)).sum()),
        "bad_geo_or_non_us51": 0,
    }
    sub = rng_all[rng_all["Current Project Status"].isin(STATUS_MAP)].copy()

    # Pre-count how many active/planned RNG projects exist per Landfill ID & per Project ID (combination projects)
    lf_counts = sub.groupby("Landfill ID").size().to_dict()
    proj_counts = sub.groupby("Project ID").size().to_dict()

    rows = []
    for _, r in sub.iterrows():
        st = clean_str(r.get("State"))
        lat = pd.to_numeric(r.get("Latitude"), errors="coerce")
        lon = pd.to_numeric(r.get("Longitude"), errors="coerce")
        if st not in STATES or pd.isna(lat) or pd.isna(lon) or not in_us_bbox(float(lat), float(lon)):
            dropped["bad_geo_or_non_us51"] += 1
            continue

        lf_id = int(r["Landfill ID"])
        proj_id = str(r["Project ID"]).strip()
        proj_name = clean_str(r.get("Project Name"))
        meth = str(r.get("RNG Delivery Method") or "")
        end_use = {"Pipeline Injection": "RNG_pipeline", "Local Use": "CNG"}.get(meth, "RNG_unspecified")
        op_status = STATUS_MAP[r["Current Project Status"]]

        flow = pd.to_numeric(r.get("LFG Flow to Project (mmscfd)"), errors="coerce")
        flow_val = round(float(flow), 5) if pd.notna(flow) else None
        flow_scfm = round(float(flow) * SCFM_PER_MMSCFD, 2) if pd.notna(flow) else None

        lf_collected = pd.to_numeric(r.get("LFG Collected (mmscfd)"), errors="coerce")
        gccs = pd.to_numeric(r.get("GCCS Capacity (cfm)"), errors="coerce")
        owners = clean_str(r.get("Project Owner(s)")) or clean_str(r.get("Project Developer(s)"))

        n_at_lf = int(lf_counts.get(lf_id, 1))
        n_lfs_for_proj = int(proj_counts.get(proj_id, 1))
        is_expansion = bool(proj_name and "expansion" in proj_name.lower())
        if n_lfs_for_proj > 1:
            rel = "combination_project_spanning_multiple_landfills"
        elif n_at_lf > 1 and is_expansion:
            rel = "expansion_project_at_multi_project_landfill"
        elif n_at_lf > 1:
            rel = "multiple_projects_at_landfill"
        else:
            rel = "single_project_at_landfill"

        scb = evaluate_upgrader_for_scenario_b(op_status, "unknown", None)

        rows.append({
            "upgrader_id": f"UPG-LMOP-{proj_id}-L{lf_id}",
            "site_id": f"SITE-LMOP-L{lf_id}",
            "name": f"{clean_str(r['Landfill Name'])} RNG" + (f" ({proj_name})" if proj_name else ""),
            "state_code": st,
            "county": clean_str(r.get("County")),
            "city": clean_str(r.get("City")),
            "lat": round(float(lat), 6),
            "lon": round(float(lon), 6),
            "facility_type": "landfill_gas_rng_plant",
            "end_use": end_use,
            "operational_status": op_status,
            "source_project_status": clean_str(r.get("Current Project Status")),
            # P0-3: Reported flow vs design capacity vs spare capacity vs willingness to buy
            "reported_gas_flow_value": flow_val,
            "reported_gas_flow_unit": "mmscfd_lfg" if flow_val is not None else None,
            "reported_gas_flow_scfm_equiv": flow_scfm,
            "reported_gas_flow_basis": "LMOP reported LFG flow to project (mmscfd -> SCFM @60F); NOT nameplate upgrader capacity" if flow_val is not None else None,
            "design_upgrading_capacity_scfm": None,
            "spare_upgrading_capacity_scfm": None,
            "accepts_third_party_biogas": "unknown",
            "offtake_role_status": scb["offtake_role_status"],
            "confirmed_offtake_capacity_scfm": scb["confirmed_offtake_capacity_scfm"],
            "scenario_b_eligible": scb["scenario_b_eligible"],
            # P1-5: Physical site & multi-project independence guards
            "source_site_identifier": str(lf_id),
            "source_project_identifier": proj_id,
            "site_project_count": n_at_lf,
            "project_relationship": rel,
            "can_sum_site_flows": False if n_at_lf > 1 else True,
            "site_lfg_collected_mmscfd": round(float(lf_collected), 4) if pd.notna(lf_collected) else None,
            "site_gccs_capacity_scfm": round(float(gccs), 1) if pd.notna(gccs) else None,
            "linked_generator_id": None,
            # Operator & dates
            "operator_or_owner": owners,
            "end_users": clean_str(r.get("End User(s)")),
            "start_date": str(r["Project Start Date"])[:10] if pd.notna(r.get("Project Start Date")) else None,
            # P1-6: Location provenance
            "location_precision": "landfill_site_coordinates",
            "location_uncertainty_km": 1.0,
            "location_uncertainty_basis": "epa_lmop_landfill_coordinates_plant_on_or_adjacent_heuristic",
            "gazetteer_geoid": None,
            "gazetteer_matched_name": None,
            "gazetteer_match_method": "source_coordinates",
            "gazetteer_ambiguous_place": False,
            "gazetteer_candidate_geoids": None,
            "data_source": LMOP_SRC,
            "confidence_level": "verified",
        })
    return pd.DataFrame(rows), dropped


def build_agstar_upgraders():
    a = pd.read_excel(RAW / "agstar.xlsx", sheet_name="Operational and Construction")
    a.columns = [c.strip() for c in a.columns]
    gz = Gazetteer()
    dropped = {"raw_agstar_rows": len(a), "not_rng_or_cng_end_use": 0, "no_location_match": 0, "non_us51_state": 0}

    rows = []
    for _, r in a.iterrows():
        use = str(r.get("Biogas End Use(s)") or "")
        pipe, cng = "Pipeline Gas" in use, "CNG" in use
        if not (pipe or cng):
            dropped["not_rng_or_cng_end_use"] += 1
            continue
        st = clean_str(r.get("State"))
        if st not in STATES:
            dropped["non_us51_state"] += 1
            continue
        city = clean_str(r.get("City"))
        county = clean_str(r.get("County"))
        loc = gz.locate(st, city, county)
        if loc is None:
            dropped["no_location_match"] += 1
            continue

        name = clean_str(r["Project Name"])
        sh = agstar_site_hash(name, city, st)
        op_status = STATUS_MAP[clean_str(r["Status"])]
        bg = pd.to_numeric(r.get("Biogas Generation Estimate (cu-ft/day)"), errors="coerce")
        bg_val = round(float(bg), 2) if pd.notna(bg) else None
        bg_scfm = round(float(bg) * CUFT_PER_DAY_TO_SCFM, 2) if pd.notna(bg) else None

        scb = evaluate_upgrader_for_scenario_b(op_status, "unknown", None)

        rows.append({
            "upgrader_id": f"UPG-AGS-{sh}",
            "site_id": f"SITE-AGS-{sh}",
            "name": name,
            "state_code": st,
            "county": county,
            "city": city,
            "lat": loc.lat,
            "lon": loc.lon,
            "facility_type": "farm_digester_with_rng_upgrading",
            "end_use": "RNG_pipeline" if pipe else "CNG",
            "operational_status": op_status,
            "source_project_status": clean_str(r.get("Status")),
            # P0-3
            "reported_gas_flow_value": bg_val,
            "reported_gas_flow_unit": "cuft_per_day_biogas" if bg_val is not None else None,
            "reported_gas_flow_scfm_equiv": bg_scfm,
            "reported_gas_flow_basis": "AgSTAR estimated farm biogas generation (cu-ft/day -> SCFM); NOT nameplate upgrader capacity" if bg_val is not None else None,
            "design_upgrading_capacity_scfm": None,
            "spare_upgrading_capacity_scfm": None,
            "accepts_third_party_biogas": "unknown",
            "offtake_role_status": scb["offtake_role_status"],
            "confirmed_offtake_capacity_scfm": scb["confirmed_offtake_capacity_scfm"],
            "scenario_b_eligible": scb["scenario_b_eligible"],
            # P1-5
            "source_site_identifier": f"AGS-{sh}",
            "source_project_identifier": f"AGS-{sh}",
            "site_project_count": 1,
            "project_relationship": "on_farm_digester_with_upgrading",
            "can_sum_site_flows": True,
            "site_lfg_collected_mmscfd": None,
            "site_gccs_capacity_scfm": None,
            "linked_generator_id": None,  # populated by build_sites.py
            # Operator & dates
            "operator_or_owner": clean_str(r.get("System Designer(s)/Developer(s) and Affiliates")),
            "end_users": clean_str(r.get("Receiving Utility")),
            "start_date": str(int(r["Year Operational"])) if pd.notna(r.get("Year Operational")) else None,
            # P1-6
            "location_precision": loc.location_precision,
            "location_uncertainty_km": loc.location_uncertainty_km,
            "location_uncertainty_basis": loc.location_uncertainty_basis,
            "gazetteer_geoid": loc.gazetteer_geoid,
            "gazetteer_matched_name": loc.gazetteer_matched_name,
            "gazetteer_match_method": loc.gazetteer_match_method,
            "gazetteer_ambiguous_place": loc.gazetteer_ambiguous_place,
            "gazetteer_candidate_geoids": ";".join(loc.gazetteer_candidate_geoids) if loc.gazetteer_ambiguous_place else None,
            "data_source": AGSTAR_SRC,
            "confidence_level": "estimated",
        })
    df = pd.DataFrame(rows).drop_duplicates("upgrader_id")
    return df, dropped


def write_upgraders_outputs(df: pd.DataFrame, pkg):
    df = df.sort_values(["state_code", "facility_type", "upgrader_id"]).reset_index(drop=True)
    records = []
    for rec in df.to_dict("records"):
        records.append({k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in rec.items()})

    out_df = pd.DataFrame(records, columns=list(df.columns))
    out_df["site_project_count"] = out_df["site_project_count"].astype("Int64")
    out_df.to_csv(pkg / "biogas_upgraders_and_offtakers.csv", index=False, encoding="utf-8", lineterminator="\n")

    feats = [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}, "properties": r}
        for r in records
    ]
    write_json(
        pkg / "biogas_upgraders_and_offtakers.geojson",
        {"type": "FeatureCollection", "name": "biogas_upgraders_and_offtakers", "features": feats},
        compact=True,
    )


def main():
    pkg = get_pkg_dir()
    l_df, l_drop = build_lmop()
    a_df, a_drop = build_agstar_upgraders()
    df = pd.concat([l_df, a_df], ignore_index=True)
    assert df["upgrader_id"].is_unique, "Duplicate upgrader_id"

    write_upgraders_outputs(df, pkg)
    write_json(
        RAW / "upgrader_filter_log.json",
        {"lmop": l_drop, "lmop_kept": len(l_df), "agstar": a_drop, "agstar_kept": len(a_df), "total_upgraders": len(df)},
    )
    print(f"biogas_upgraders_and_offtakers: {len(df)} (LMOP {len(l_df)}, AgSTAR {len(a_df)})")


if __name__ == "__main__":
    main()
