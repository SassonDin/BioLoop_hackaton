"""Build explicit municipal organics inventory & state-by-state coverage map (P1-7).

Outputs inside biogas_data_package/:
1. municipal_organics_programs_and_audits.geojson / .csv
   - Measured municipal organics collection & municipal WRRF co-digestion records fetched live
     from official city/county Socrata Open Data APIs (NYC DSNY 5 boroughs 2025, NYC DEP Newtown
     Creek WRRF co-digestion 2025, Seattle SPU 2025, Cambridge MA 2024, Ramsey County MN latest,
     Providence RI latest). All volumes normalized from US short tons -> wet metric tonnes/yr!
   - EPA EFOM Recipients v3.1 Layer 100 (`Communities with Source Separated Organics Programs`,
     275 communities across the US): preserves households served, material accepted, existing
     processor/hauler commitments, source year, and polygon-derived centroid + area radius,
     while keeping `measured_wet_tonnes_per_year = None` (EPA does not publish tonnage!).
2. municipal_organics_processors.geojson / .csv
   - EPA EFOM Recipients v3.1 Layer 102 (Composting Facilities) & Layer 101 (non-AgSTAR municipal
     WRRF & standalone food-waste AD facilities) so BioLoop sees existing regional organics
     processing capacity/competition.
3. municipal_organics_coverage_by_state.json / .csv
   - Covers ALL 50 states + DC so an empty spatial search NEVER implies zero municipal waste!
"""
import math
import re
from typing import Optional

import pandas as pd

from common import (
    RAW,
    STATE_NAME_TO_CODE,
    STATES,
    get_pkg_dir,
    in_us_bbox,
    normalize_mass_to_metric_tonnes,
    read_json,
    write_json,
)
from build_generators import clean_str


def _parse_year(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    m = re.findall(r"\b(20\d{2}|19\d{2})\b", str(text))
    return max(int(y) for y in m) if m else None


def _polygon_centroid(geom: dict) -> Optional[tuple[float, float]]:
    """Compute simple bounding-box/vertex mean centroid for GeoJSON Polygon/MultiPolygon in WGS84."""
    if not geom or "coordinates" not in geom:
        return None
    gtype = geom.get("type")
    pts = []
    if gtype == "Point":
        return float(geom["coordinates"][1]), float(geom["coordinates"][0])
    if gtype == "Polygon":
        for ring in geom["coordinates"][:1]:
            pts.extend(ring)
    elif gtype == "MultiPolygon":
        # Pick largest outer ring by vertex count
        best = max((poly[0] for poly in geom["coordinates"] if poly), key=len, default=[])
        pts.extend(best)
    if not pts:
        return None
    lons = [float(p[0]) for p in pts]
    lats = [float(p[1]) for p in pts]
    return round((min(lats) + max(lats)) / 2.0, 6), round((min(lons) + max(lons)) / 2.0, 6)


def _norm_state(raw_st: Optional[str]) -> Optional[str]:
    s = clean_str(raw_st)
    if not s:
        return None
    up = s.upper()
    if up in STATES:
        return up
    return STATE_NAME_TO_CODE.get(up)


def build_measured_socrata_records() -> list[dict]:
    """Assemble measured municipal organics collection & WRRF co-digestion records from Socrata JSONs."""
    rows = []

    # 1. NYC DSNY 2025 borough-level measured curbside/school/leaf/other organics (US short tons -> metric tonnes)
    nyc_coords = {
        "Bronx": (40.8448, -73.8648, "Bronx"),
        "Brooklyn": (40.6782, -73.9442, "Kings"),
        "Manhattan": (40.7831, -73.9712, "New York"),
        "Queens": (40.7282, -73.7949, "Queens"),
        "Staten Island": (40.5795, -74.1502, "Richmond"),
    }
    nyc_data = read_json(RAW / "muni_nyc_dsny_2025.json")
    for r in nyc_data:
        boro = clean_str(r.get("borough"))
        if boro not in nyc_coords:
            continue
        res_t = float(r.get("res_tons") or 0.0)
        sch_t = float(r.get("school_tons") or 0.0)
        leaf_t = float(r.get("leaf_tons") or 0.0)
        oth_t = float(r.get("other_tons") or 0.0)
        total_short = round(res_t + sch_t + leaf_t + oth_t, 2)
        lat, lon, county = nyc_coords[boro]
        rows.append({
            "record_id": f"MUNI-NYC-DSNY-{boro.upper().replace(' ', '_')}-2025",
            "jurisdiction_name": f"New York City — {boro} (DSNY Curbside & School Organics)",
            "state_code": "NY",
            "county": county,
            "lat": lat, "lon": lon,
            "record_type": "measured_municipal_collection",
            "source_year": 2025,
            "material_type": "source_separated_food_scraps_school_and_yard_organics",
            "raw_material_description": f"Residential organics ({res_t:.1f} st), school organics ({sch_t:.1f} st), leaves ({leaf_t:.1f} st), other organics ({oth_t:.1f} st)",
            "volume_measurement_type": "measured_scalehouse_collection",
            "reported_volume_value": total_short,
            "reported_volume_unit": "short_tons_per_year",
            "measured_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(total_short, "short_tons_per_year"),
            "modeled_wet_tonnes_per_year": None,
            "households_with_access": None,
            "existing_processor_or_commitment": "NYC DSNY municipal composting & WRRF co-digestion contracts (Staten Island Compost, Newtown Creek, regional processors)",
            "commitment_status": "committed_municipal_contract",
            "uncommitted_available_wet_tonnes_per_year": None,
            "location_precision": "borough_centroid",
            "location_uncertainty_km": 10.0,
            "data_source": "NYC Open Data — DSNY Monthly Tonnage Data (data.cityofnewyork.us/resource/ebb7-mvp5.json, 2025 full-year sum)",
            "confidence_level": "verified",
        })

    # 2. NYC DEP Newtown Creek WRRF measured food-scrap co-digestion (latest full calendar year)
    dep_data = read_json(RAW / "muni_nyc_dep_codigestion.json")
    dep_by_yr: dict[int, list[dict]] = {}
    for r in dep_data:
        yr = pd.to_numeric(r.get("year"), errors="coerce")
        if pd.notna(yr):
            dep_by_yr.setdefault(int(yr), []).append(r)
    full_yrs = [y for y, items in dep_by_yr.items() if len(items) >= 12]
    if full_yrs:
        yr = max(full_yrs)
        items = dep_by_yr[yr]
        food_short = round(sum(float(x.get("food_scraps_digested_wet") or 0.0) for x in items), 2)
        sludge_short = round(sum(float(x.get("sludge_digested_wet_tons") or 0.0) for x in items), 2)
        rng_mmbtu = round(sum(float(x.get("rng_production_mmbtu") or 0.0) for x in items), 1)
        rows.append({
            "record_id": f"MUNI-NYC-DEP-NEWTOWN_CREEK-{yr}",
            "jurisdiction_name": "NYC DEP Newtown Creek WRRF (Co-Digestion Food Scraps Intake)",
            "state_code": "NY",
            "county": "Kings",
            "lat": 40.7316, "lon": -73.9478,
            "record_type": "measured_municipal_wrrf_codigestion",
            "source_year": yr,
            "material_type": "commercial_and_municipal_food_scrap_slurry_codigested",
            "raw_material_description": f"Food scraps digested: {food_short:.1f} wet short tons/yr (plus {sludge_short:.1f} wet short tons sludge; {rng_mmbtu:.0f} MMBtu RNG produced)",
            "volume_measurement_type": "measured_facility_intake",
            "reported_volume_value": food_short,
            "reported_volume_unit": "short_tons_per_year",
            "measured_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(food_short, "short_tons_per_year"),
            "modeled_wet_tonnes_per_year": None,
            "households_with_access": None,
            "existing_processor_or_commitment": "NYC DEP Newtown Creek WRRF anaerobic digesters & National Grid RNG interconnect",
            "commitment_status": "already_digested_at_municipal_wrrf",
            "uncommitted_available_wet_tonnes_per_year": 0.0,
            "location_precision": "verified_facility_point",
            "location_uncertainty_km": 0.2,
            "data_source": "NYC Open Data — Wastewater Co-digestion and Biogas-to-grid Performance Indicators (data.cityofnewyork.us/resource/b3mq-yvvr.json)",
            "confidence_level": "verified",
        })

    # 3. Seattle Public Utilities 2025 measured Organics
    sea_data = read_json(RAW / "muni_seattle_spu_2025.json")
    for r in sea_data:
        tons = float(r.get("tons") or 0.0)
        sector = clean_str(r.get("sector")) or "Municipal"
        rows.append({
            "record_id": f"MUNI-SEATTLE-SPU-{sector.upper()}-2025",
            "jurisdiction_name": f"City of Seattle — SPU {sector} Organics",
            "state_code": "WA",
            "county": "King",
            "lat": 47.6062, "lon": -122.3321,
            "record_type": "measured_municipal_collection",
            "source_year": 2025,
            "material_type": "source_separated_food_and_yard_organics",
            "raw_material_description": f"SPU {sector} Organics commodity collected (2025 full calendar year)",
            "volume_measurement_type": "measured_scalehouse_collection",
            "reported_volume_value": round(tons, 2),
            "reported_volume_unit": "short_tons_per_year",
            "measured_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(tons, "short_tons_per_year"),
            "modeled_wet_tonnes_per_year": None,
            "households_with_access": None,
            "existing_processor_or_commitment": "Seattle Public Utilities contracted regional organics processors (Lenz Enterprises / Cedar Grove)",
            "commitment_status": "committed_municipal_contract",
            "uncommitted_available_wet_tonnes_per_year": None,
            "location_precision": "city_centroid",
            "location_uncertainty_km": 10.0,
            "data_source": "Seattle Open Data — SPU Solid Waste Tons and Trips (cos-data.seattle.gov/resource/293h-ej5h.json, 2025)",
            "confidence_level": "verified",
        })

    # 4. Cambridge MA 2024 measured monthly municipal compost + yard waste
    cam_data = read_json(RAW / "muni_cambridge_ma_2024.json")
    comp_short = round(sum(float(x.get("compost") or 0.0) for x in cam_data), 2)
    yard_short = round(sum(float(x.get("yard_waste") or 0.0) for x in cam_data), 2)
    rows.append({
        "record_id": "MUNI-CAMBRIDGE-MA-2024",
        "jurisdiction_name": "City of Cambridge, MA — Municipal Curbside Compost & Yard Waste",
        "state_code": "MA",
        "county": "Middlesex",
        "lat": 42.3736, "lon": -71.1097,
        "record_type": "measured_municipal_collection",
        "source_year": 2024,
        "material_type": "source_separated_food_scraps_and_yard_waste",
        "raw_material_description": f"Curbside food compost ({comp_short:.1f} short tons) + yard waste ({yard_short:.1f} short tons), 12 months 2024",
        "volume_measurement_type": "measured_scalehouse_collection",
        "reported_volume_value": round(comp_short + yard_short, 2),
        "reported_volume_unit": "short_tons_per_year",
        "measured_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(comp_short + yard_short, "short_tons_per_year"),
        "modeled_wet_tonnes_per_year": None,
        "households_with_access": None,
        "existing_processor_or_commitment": "Cambridge DPW contracted organics processing (Save That Stuff / regional AD & composting)",
        "commitment_status": "committed_municipal_contract",
        "uncommitted_available_wet_tonnes_per_year": None,
        "location_precision": "city_centroid",
        "location_uncertainty_km": 4.0,
        "data_source": "Cambridge Open Data — Monthly Municipal Waste (data.cambridgema.gov/resource/a249-j2dd.json, 2024)",
        "confidence_level": "verified",
    })

    # 5. Ramsey County MN latest year measured organics diversion
    ram_data = read_json(RAW / "muni_ramsey_mn.json")
    ram_valid = [x for x in ram_data if x.get("year") and x.get("organics_tons")]
    if ram_valid:
        latest = max(ram_valid, key=lambda x: int(float(x["year"])))
        yr = int(float(latest["year"]))
        tons = round(float(latest["organics_tons"]), 2)
        rows.append({
            "record_id": f"MUNI-RAMSEY-MN-{yr}",
            "jurisdiction_name": "Ramsey County, MN — Diverted Organics",
            "state_code": "MN",
            "county": "Ramsey",
            "lat": 45.0170, "lon": -93.0996,
            "record_type": "measured_county_diversion",
            "source_year": yr,
            "material_type": "municipal_organics_yard_and_food",
            "raw_material_description": f"County-reported diverted organics ({tons:.1f} short tons in {yr})",
            "volume_measurement_type": "measured_county_diversion",
            "reported_volume_value": tons,
            "reported_volume_unit": "short_tons_per_year",
            "measured_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(tons, "short_tons_per_year"),
            "modeled_wet_tonnes_per_year": None,
            "households_with_access": None,
            "existing_processor_or_commitment": "Ramsey/Washington Recycling & Energy / regional composting contracts",
            "commitment_status": "committed_county_program",
            "uncommitted_available_wet_tonnes_per_year": None,
            "location_precision": "county_centroid",
            "location_uncertainty_km": 15.0,
            "data_source": "Ramsey County Open Data — Waste Diverted from Landfills (data.ramseycountymn.gov/resource/ray2-jmyf.json)",
            "confidence_level": "verified",
        })

    # 6. Providence RI latest fiscal year measured leaf & yard waste
    prov_data = read_json(RAW / "muni_providence_ri.json")
    prov_valid = [x for x in prov_data if x.get("fiscal_year") and x.get("l_yw_tons")]
    if prov_valid:
        latest = max(prov_valid, key=lambda x: str(x["fiscal_year"]))
        fy = str(latest["fiscal_year"])
        yr = _parse_year(fy)
        tons = round(float(latest["l_yw_tons"]), 2)
        rows.append({
            "record_id": f"MUNI-PROVIDENCE-RI-{re.sub(r'[^0-9A-Za-z]', '', fy)}",
            "jurisdiction_name": f"City of Providence, RI — Municipal Leaf & Yard Waste ({fy})",
            "state_code": "RI",
            "county": "Providence",
            "lat": 41.8240, "lon": -71.4128,
            "record_type": "measured_municipal_collection",
            "source_year": yr,
            "material_type": "leaf_and_yard_waste_only",
            "raw_material_description": f"Municipal leaf and yard waste ({tons:.1f} short tons; woody/lignocellulosic — low AD suitability alone)",
            "volume_measurement_type": "measured_scalehouse_collection",
            "reported_volume_value": tons,
            "reported_volume_unit": "short_tons_per_year",
            "measured_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(tons, "short_tons_per_year"),
            "modeled_wet_tonnes_per_year": None,
            "households_with_access": None,
            "existing_processor_or_commitment": "Rhode Island Resource Recovery Corporation (RIRRC) municipal leaf/yard composting",
            "commitment_status": "committed_municipal_contract",
            "uncommitted_available_wet_tonnes_per_year": None,
            "location_precision": "city_centroid",
            "location_uncertainty_km": 6.0,
            "data_source": "Providence Open Data — Annual Waste Diversion and Recycling Rates (data.providenceri.gov/resource/mr3j-eu43.json)",
            "confidence_level": "verified",
        })

    return rows


def build_epa_sso_communities() -> tuple[list[dict], dict]:
    """Convert EPA Recipients_Map_3_1 Layer 100 (275 SSO communities) into standardized records."""
    feats = read_json(RAW / "efom_sso_communities.geojson")["features"]
    rows = []
    stats = {"raw_rows": len(feats), "dropped_bad_state_or_geom": 0, "kept": 0}
    src_base = (
        "EPA Excess Food Opportunities Map v3.1 — Recipients FeatureServer layer 100 "
        "'Communities with Source Separated Organics Programs'"
    )

    for f in feats:
        p, g = f["properties"], f.get("geometry")
        st = _norm_state(p.get("State"))
        pt = _polygon_centroid(g)
        if st not in STATES or pt is None or not in_us_bbox(pt[0], pt[1]):
            stats["dropped_bad_state_or_geom"] += 1
            continue
        lat, lon = pt
        area_m2 = pd.to_numeric(p.get("Shape__Area"), errors="coerce")
        req_km = round(math.sqrt(float(area_m2) / 1e6 / math.pi), 1) if pd.notna(area_m2) and float(area_m2) > 0 else 15.0
        hh = pd.to_numeric(p.get("Households"), errors="coerce")
        proc = clean_str(p.get("Processor"))
        feed = clean_str(p.get("FeedAcpted"))
        src = clean_str(p.get("Source"))
        uid = clean_str(p.get("Unique_Identifier")) or f"OID{p.get('OBJECTID')}"

        rows.append({
            "record_id": f"MUNI-SSO-{uid}",
            "jurisdiction_name": clean_str(p.get("NAME")) or uid,
            "state_code": st,
            "county": None,
            "lat": lat, "lon": lon,
            "record_type": "sso_collection_program",
            "source_year": _parse_year(src),
            "material_type": "source_separated_municipal_organics",
            "raw_material_description": feed,
            "volume_measurement_type": "unreported_volume_program_presence_only",
            "reported_volume_value": None,
            "reported_volume_unit": None,
            "measured_wet_tonnes_per_year": None,
            "modeled_wet_tonnes_per_year": None,
            "households_with_access": int(hh) if pd.notna(hh) and float(hh) > 0 else None,
            "existing_processor_or_commitment": proc,
            "commitment_status": "committed_to_named_processor" if proc else "commitment_unknown",
            "uncommitted_available_wet_tonnes_per_year": None,
            "location_precision": "jurisdiction_polygon_centroid",
            "location_uncertainty_km": max(5.0, min(50.0, req_km)),
            "data_source": f"{src_base} (underlying source: {src or 'unspecified'})",
            "confidence_level": "estimated",
        })
    stats["kept"] = len(rows)
    return rows, stats


def build_organics_processors() -> tuple[pd.DataFrame, dict]:
    """Assemble existing composting facilities & non-AgSTAR municipal/food-waste AD facilities."""
    rows = []
    stats = {"composting_raw": 0, "composting_kept": 0, "ad_raw": 0, "ad_non_agstar_kept": 0, "dropped_bad_geo_or_state": 0}

    # Layer 102: Composting facilities
    comp_feats = read_json(RAW / "efom_composting_facilities.geojson")["features"]
    stats["composting_raw"] = len(comp_feats)
    for f in comp_feats:
        p, g = f["properties"], f.get("geometry")
        st = _norm_state(p.get("State"))
        lon = g["coordinates"][0] if (g and g.get("type") == "Point") else pd.to_numeric(p.get("Longitude"), errors="coerce")
        lat = g["coordinates"][1] if (g and g.get("type") == "Point") else pd.to_numeric(p.get("Latitude"), errors="coerce")
        if st not in STATES or pd.isna(lat) or pd.isna(lon) or not in_us_bbox(float(lat), float(lon)):
            stats["dropped_bad_geo_or_state"] += 1
            continue
        uid = clean_str(p.get("Unique_Identifier")) or f"CMP{p.get('OBJECTID')}"
        rows.append({
            "processor_id": f"PROC-{uid}",
            "name": clean_str(p.get("Name")) or uid,
            "state_code": st,
            "county": clean_str(p.get("County")),
            "city": clean_str(p.get("City")),
            "lat": round(float(lat), 6), "lon": round(float(lon), 6),
            "processor_type": "composting_facility",
            "food_waste_accepted": clean_str(p.get("Food_Waste_Accepted_")) or "unknown",
            "feedstock_accepted_raw": clean_str(p.get("Feedstock")),
            "reported_throughput_wet_tonnes_per_year": None,
            "data_source": f"EPA EFOM Recipients v3.1 Layer 102 Composting Facilities (registry source: {clean_str(p.get('Source')) or 'unspecified'})",
            "confidence_level": "verified",
        })
        stats["composting_kept"] += 1

    # Layer 101: Non-AgSTAR AD facilities (WRRFs, standalone food-waste AD, industrial AD)
    ad_feats = read_json(RAW / "efom_ad_facilities.geojson")["features"]
    stats["ad_raw"] = len(ad_feats)
    for f in ad_feats:
        p, g = f["properties"], f.get("geometry")
        if clean_str(p.get("Source")) == "AgStar" or clean_str(p.get("Facility_Type")) == "Farm":
            continue  # Farm AD is already tracked in waste_generators / biogas_upgraders via AgSTAR
        st = _norm_state(p.get("State"))
        lon = g["coordinates"][0] if (g and g.get("type") == "Point") else pd.to_numeric(p.get("Longitude"), errors="coerce")
        lat = g["coordinates"][1] if (g and g.get("type") == "Point") else pd.to_numeric(p.get("Latitude"), errors="coerce")
        if st not in STATES or pd.isna(lat) or pd.isna(lon) or not in_us_bbox(float(lat), float(lon)):
            stats["dropped_bad_geo_or_state"] += 1
            continue
        uid = clean_str(p.get("Unique_Identifier")) or f"AD{p.get('OBJECTID')}"
        ftype = clean_str(p.get("Facility_Type")) or "Other"
        rows.append({
            "processor_id": f"PROC-{uid}",
            "name": clean_str(p.get("Name")) or uid,
            "state_code": st,
            "county": clean_str(p.get("County")),
            "city": clean_str(p.get("City")),
            "lat": round(float(lat), 6), "lon": round(float(lon), 6),
            "processor_type": f"anaerobic_digester_{re.sub(r'[^a-z0-9]+', '_', ftype.lower()).strip('_')}",
            "food_waste_accepted": clean_str(p.get("Food_Waste_Accepted_")) or "unknown",
            "feedstock_accepted_raw": clean_str(p.get("Feedstock")),
            "reported_throughput_wet_tonnes_per_year": None,
            "data_source": f"EPA EFOM Recipients v3.1 Layer 101 AD Facilities (registry source: {clean_str(p.get('Source')) or 'unspecified'})",
            "confidence_level": "verified",
        })
        stats["ad_non_agstar_kept"] += 1

    df = pd.DataFrame(rows).drop_duplicates("processor_id").sort_values(["state_code", "processor_type", "processor_id"]).reset_index(drop=True)
    return df, stats


def main():
    pkg = get_pkg_dir()
    measured = build_measured_socrata_records()
    sso, sso_stats = build_epa_sso_communities()
    all_muni = pd.DataFrame(measured + sso).drop_duplicates("record_id").sort_values(["state_code", "record_type", "record_id"]).reset_index(drop=True)

    # Clean NaN -> None
    muni_recs = [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()} for r in all_muni.to_dict("records")]
    muni_df = pd.DataFrame(muni_recs, columns=list(all_muni.columns))
    for col in ("source_year", "households_with_access"):
        muni_df[col] = muni_df[col].astype("Int64")
    muni_df.to_csv(pkg / "municipal_organics_programs_and_audits.csv", index=False, encoding="utf-8", lineterminator="\n")
    write_json(
        pkg / "municipal_organics_programs_and_audits.geojson",
        {
            "type": "FeatureCollection",
            "name": "municipal_organics_programs_and_audits",
            "features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}, "properties": r} for r in muni_recs],
        },
        compact=True,
    )

    # Processors
    proc_df, proc_stats = build_organics_processors()
    proc_recs = [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()} for r in proc_df.to_dict("records")]
    pd.DataFrame(proc_recs, columns=list(proc_df.columns)).to_csv(pkg / "municipal_organics_processors.csv", index=False, encoding="utf-8", lineterminator="\n")
    write_json(
        pkg / "municipal_organics_processors.geojson",
        {
            "type": "FeatureCollection",
            "name": "municipal_organics_processors",
            "features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}, "properties": r} for r in proc_recs],
        },
        compact=True,
    )

    # Explicit geographic coverage table for ALL 50 states + DC
    cov_rows = []
    for code, name in sorted(STATES.items()):
        m_sub = muni_df[muni_df["state_code"] == code]
        m_meas = m_sub[m_sub["measured_wet_tonnes_per_year"].notna()]
        m_sso = m_sub[m_sub["record_type"] == "sso_collection_program"]
        p_sub = proc_df[proc_df["state_code"] == code]
        p_comp = p_sub[p_sub["processor_type"] == "composting_facility"]
        p_ad = p_sub[p_sub["processor_type"] != "composting_facility"]

        cov_rows.append({
            "state_code": code,
            "state_name": name,
            "measured_municipal_volume_coverage": "partial_substate_measured" if len(m_meas) > 0 else "none_in_package",
            "measured_municipal_records_count": int(len(m_meas)),
            "measured_jurisdictions_included": ";".join(sorted(m_meas["jurisdiction_name"].tolist())) if len(m_meas) > 0 else None,
            "measured_wet_tonnes_per_year_sum": round(float(m_meas["measured_wet_tonnes_per_year"].sum()), 2) if len(m_meas) > 0 else None,
            "sso_program_registry_coverage": "partial_epa_biocycle_snapshot" if len(m_sso) > 0 else "no_records_in_epa_layer_not_confirmed_absent",
            "sso_programs_count": int(len(m_sso)),
            "composting_facilities_count": int(len(p_comp)),
            "non_farm_ad_facilities_count": int(len(p_ad)),
            "empty_search_interpretation": "absence_of_evidence_not_absence_of_municipal_waste",
            "coverage_note": (
                "An empty spatial search in this state means municipal collection tonnage has NOT been ingested "
                "for that municipality (not that municipal organic waste is absent). State/county waste audits "
                "and municipal hauler contracts are required for local MSW organics feasibility."
            ),
        })

    write_json(pkg / "municipal_organics_coverage_by_state.json", cov_rows)
    pd.DataFrame(cov_rows).to_csv(pkg / "municipal_organics_coverage_by_state.csv", index=False, encoding="utf-8", lineterminator="\n")

    write_json(
        RAW / "municipal_organics_log.json",
        {"measured_socrata_records": len(measured), "epa_sso": sso_stats, "epa_processors": proc_stats},
    )
    print(f"municipal_organics_programs_and_audits: {len(muni_df)} (measured={len(measured)}, EPA SSO={len(sso)})")
    print(f"municipal_organics_processors: {len(proc_df)} (composting={proc_stats['composting_kept']}, non-farm AD={proc_stats['ad_non_agstar_kept']})")


if __name__ == "__main__":
    main()
