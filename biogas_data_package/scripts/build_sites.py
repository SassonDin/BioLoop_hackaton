"""Build physical_sites.geojson/.csv and cross-link roles across generators & upgraders (P1-5).

Solves:
1. LMOP multi-project landfills (12 landfills with 2-4 projects/expansions): one physical site row
   per `SITE-LMOP-L<landfill_id>`, preserving `project_ids`, `project_statuses`, `site_lfg_collected_mmscfd`,
   and `can_sum_project_flows = False` when >1 project exists.
2. AgSTAR dual-role overlap (~236 sites appearing in BOTH `waste_generators` and
   `biogas_upgraders_and_offtakers`): unifies both roles under one `SITE-AGS-<hash>` and populates
   `linked_upgrader_id` on `waste_generators` and `linked_generator_id` on `biogas_upgraders_and_offtakers`.
3. EFOM food/beverage manufacturing sites: one physical site row per canonical merged EFOM site.
"""
import math

import pandas as pd

from common import get_pkg_dir, read_json, write_json
from build_generators import write_generators_outputs
from build_upgraders import write_upgraders_outputs


def main():
    pkg = get_pkg_dir()
    gen_gj = read_json(pkg / "waste_generators.geojson")
    upg_gj = read_json(pkg / "biogas_upgraders_and_offtakers.geojson")
    streams_df = pd.read_csv(pkg / "generator_feedstock_streams.csv", encoding="utf-8")

    gen_df = pd.DataFrame([f["properties"] for f in gen_gj["features"]])
    upg_df = pd.DataFrame([f["properties"] for f in upg_gj["features"]])

    # Map site_id -> generator_id / upgrader_ids
    site_to_gen = dict(zip(gen_df["site_id"], gen_df["facility_id"]))
    site_to_upgs = upg_df.groupby("site_id")["upgrader_id"].apply(lambda s: sorted(s.tolist())).to_dict()

    # Cross-link roles bidirectionally
    gen_df["linked_upgrader_id"] = gen_df["site_id"].map(
        lambda sid: ";".join(site_to_upgs[sid]) if sid in site_to_upgs else None
    )
    upg_df["linked_generator_id"] = upg_df["site_id"].map(lambda sid: site_to_gen.get(sid))

    # Re-write generators & upgraders with cross-links populated
    write_generators_outputs(gen_df, streams_df.to_dict("records"), pkg)
    write_upgraders_outputs(upg_df, pkg)

    # Assemble unified physical_sites table
    all_site_ids = sorted(set(gen_df["site_id"]).union(set(upg_df["site_id"])))
    gen_by_site = {sid: g for sid, g in gen_df.groupby("site_id")}
    upg_by_site = {sid: u for sid, u in upg_df.groupby("site_id")}

    site_rows = []
    for sid in all_site_ids:
        g_sub = gen_by_site.get(sid)
        u_sub = upg_by_site.get(sid)
        ref = g_sub.iloc[0] if g_sub is not None else u_sub.iloc[0]

        roles = []
        if g_sub is not None:
            roles.append("waste_generator")
            if ref["existing_digester_status"] in ("operational", "under_construction"):
                roles.append("anaerobic_digester")
        if u_sub is not None:
            roles.append("biogas_upgrader")

        gen_ids = sorted(g_sub["facility_id"].tolist()) if g_sub is not None else []
        upg_ids = sorted(u_sub["upgrader_id"].tolist()) if u_sub is not None else []

        # Aggregate statuses across all projects at the site without hiding conflicts
        statuses = set()
        if g_sub is not None:
            for s in g_sub["existing_digester_status"].dropna().tolist():
                if s != "unknown":
                    statuses.add(s)
        if u_sub is not None:
            for s in u_sub["operational_status"].dropna().tolist():
                statuses.add(s)
        has_conflicting_statuses = len(statuses) > 1

        is_multi_proj_lmop = sid.startswith("SITE-LMOP-") and len(upg_ids) > 1
        site_lfg_collected = None
        if u_sub is not None and "site_lfg_collected_mmscfd" in u_sub.columns:
            vals = u_sub["site_lfg_collected_mmscfd"].dropna().tolist()
            if vals:
                site_lfg_collected = vals[0]

        site_rows.append({
            "site_id": sid,
            "site_name": ref["name"].split(" RNG (")[0] if sid.startswith("SITE-LMOP-") else ref["name"],
            "site_source_system": "LMOP" if sid.startswith("SITE-LMOP-") else "AgSTAR" if sid.startswith("SITE-AGS-") else "EFOM",
            "state_code": ref["state_code"],
            "county": ref["county"],
            "city": ref["city"],
            "lat": ref["lat"],
            "lon": ref["lon"],
            "location_precision": ref["location_precision"],
            "location_uncertainty_km": ref["location_uncertainty_km"],
            "gazetteer_geoid": ref["gazetteer_geoid"],
            "gazetteer_match_method": ref["gazetteer_match_method"],
            "gazetteer_ambiguous_place": bool(ref["gazetteer_ambiguous_place"]),
            "site_roles": ";".join(roles),
            "is_dual_role_generator_and_upgrader": bool(gen_ids and upg_ids),
            "generator_ids": ";".join(gen_ids) if gen_ids else None,
            "upgrader_project_ids": ";".join(upg_ids) if upg_ids else None,
            "upgrader_project_count": len(upg_ids),
            "project_statuses_present": ";".join(sorted(statuses)) if statuses else "unknown",
            "has_multiple_project_statuses": has_conflicting_statuses,
            "can_sum_project_flows": False if is_multi_proj_lmop else True,
            "site_lfg_collected_mmscfd": site_lfg_collected,
            "confidence_level": ref["confidence_level"],
            "data_source": ref["data_source"],
        })

    sites_df = pd.DataFrame(site_rows).sort_values(["state_code", "site_id"]).reset_index(drop=True)
    clean_records = [
        {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()}
        for r in sites_df.to_dict("records")
    ]
    out_df = pd.DataFrame(clean_records, columns=list(sites_df.columns))
    out_df["upgrader_project_count"] = out_df["upgrader_project_count"].astype("Int64")
    out_df.to_csv(pkg / "physical_sites.csv", index=False, encoding="utf-8", lineterminator="\n")

    feats = [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}, "properties": r}
        for r in clean_records
    ]
    write_json(
        pkg / "physical_sites.geojson",
        {"type": "FeatureCollection", "name": "physical_sites", "features": feats},
        compact=True,
    )

    dual_n = int(sites_df["is_dual_role_generator_and_upgrader"].sum())
    multi_lmop_n = int((sites_df["site_source_system"].eq("LMOP") & sites_df["upgrader_project_count"].gt(1)).sum())
    print(f"physical_sites: {len(sites_df)} (dual-role AgSTAR sites: {dual_n}, multi-project LMOP landfills: {multi_lmop_n})")


if __name__ == "__main__":
    main()
