"""Download and validate all required raw public datasets into raw_cache/.

Fail-closed guarantees (P2-11):
- Checks ArcGIS HTTP 200 responses for embedded JSON `error` payloads.
- Queries `returnCountOnly=true` before paginating ArcGIS layers and asserts exact count match.
- Validates response schemas (required columns/sheets/fields) before accepting any file.
- Records SHA-256 hashes, source URLs, HTTP Last-Modified dates, and raw row counts in
  `raw_cache/source_registry.json`.
- Exits non-zero if ANY required source fails or is incomplete.
"""
import io
import json
import sys
import zipfile
from pathlib import Path

import pandas as pd

from common import (
    RAW,
    REGISTRY_FILE,
    check_arcgis_json_response,
    get_build_timestamp_utc,
    get_http,
    log_status,
    read_json,
    sha256_file,
    write_json,
    write_text_utf8,
)

EFOM_GEN = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Generators_Map_3_1/FeatureServer"
EFOM_REC = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Recipients_Map_3_1/FeatureServer"
EPA_POLICY = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/State-Level_Recycling_Policies_2022/FeatureServer"

AGSTAR_URL = "https://www.epa.gov/sites/default/files/2020-10/agstar-livestock-ad-database.xlsx"
LMOP_URL = "https://www.epa.gov/system/files/documents/2024-09/lmopcompositedata.xlsx"
GAZ_PLACE_URL = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_place_national.zip"
GAZ_COUNTY_URL = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_counties_national.zip"
GAZ_COUSUB_URL = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_cousubs_national.zip"

SOCRATA_SOURCES = [
    {
        "key": "muni_nyc_dsny_2025",
        "out": "muni_nyc_dsny_2025.json",
        "url": "https://data.cityofnewyork.us/resource/ebb7-mvp5.json",
        "params": {
            "$select": "borough, count(*) as n_rows, sum(resorganicstons) as res_tons, "
                       "sum(schoolorganictons) as school_tons, sum(leavesorganictons) as leaf_tons, "
                       "sum(otherorganicstons) as other_tons",
            "$where": "month like '2025%'",
            "$group": "borough",
        },
        "required_keys": {"borough", "res_tons"},
        "min_rows": 5,
    },
    {
        "key": "muni_nyc_dep_codigestion",
        "out": "muni_nyc_dep_codigestion.json",
        "url": "https://data.cityofnewyork.us/resource/b3mq-yvvr.json",
        "params": {"$limit": 500, "$order": "year DESC"},
        "required_keys": {"facility", "year", "food_scraps_digested_wet", "sludge_digested_wet_tons"},
        "min_rows": 12,
    },
    {
        "key": "muni_seattle_spu_2025",
        "out": "muni_seattle_spu_2025.json",
        "url": "https://cos-data.seattle.gov/resource/293h-ej5h.json",
        "params": {
            "$select": "year, sector, commodity, sum(tons) as tons",
            "$where": "year='2025' AND commodity='Organics'",
            "$group": "year,sector,commodity",
        },
        "required_keys": {"year", "sector", "commodity", "tons"},
        "min_rows": 1,
    },
    {
        "key": "muni_cambridge_ma_2024",
        "out": "muni_cambridge_ma_2024.json",
        "url": "https://data.cambridgema.gov/resource/a249-j2dd.json",
        "params": {
            "$where": "date >= '2024-01-01T00:00:00' AND date < '2025-01-01T00:00:00'",
            "$limit": 24,
        },
        "required_keys": {"date", "compost", "yard_waste"},
        "min_rows": 12,
    },
    {
        "key": "muni_ramsey_mn",
        "out": "muni_ramsey_mn.json",
        "url": "https://data.ramseycountymn.gov/resource/ray2-jmyf.json",
        "params": {"$limit": 100},
        "required_keys": {"year", "organics_tons"},
        "min_rows": 5,
    },
    {
        "key": "muni_providence_ri",
        "out": "muni_providence_ri.json",
        "url": "https://data.providenceri.gov/resource/mr3j-eu43.json",
        "params": {"$limit": 100},
        "required_keys": {"fiscal_year", "l_yw_tons"},
        "min_rows": 3,
    },
]


def parse_arcgis_page(payload: dict, expected_fields: set, context: str, require_geometry: bool = True) -> tuple[list, bool]:
    """Validate a single ArcGIS GeoJSON or JSON query page. Fail closed on error or bad schema."""
    check_arcgis_json_response(payload, context)
    if "features" not in payload or not isinstance(payload["features"], list):
        raise RuntimeError(f"{context}: missing or non-list 'features' key")
    feats = payload["features"]
    for idx, feat in enumerate(feats):
        if not isinstance(feat, dict):
            raise RuntimeError(f"{context}[{idx}]: feature is not a dict")
        props = feat.get("properties") if "properties" in feat else feat.get("attributes")
        if not isinstance(props, dict):
            raise RuntimeError(f"{context}[{idx}]: missing properties/attributes dict")
        missing = expected_fields - set(props.keys())
        if missing:
            raise RuntimeError(f"{context}[{idx}]: missing required fields {sorted(missing)}")
        if require_geometry and "geometry" not in feat:
            raise RuntimeError(f"{context}[{idx}]: missing geometry key")
    exceeded = bool(payload.get("exceededTransferLimit") or (payload.get("properties") or {}).get("exceededTransferLimit"))
    return feats, exceeded


def fetch_arcgis_layer(
    base: str,
    layer: int,
    out_name: str,
    required_fields: set,
    page: int = 2000,
    return_geometry: bool = True,
    fmt: str = "geojson",
) -> dict:
    """Query expected count, paginate all records deterministically, validate schema & exact count."""
    query_url = f"{base}/{layer}/query"
    r_cnt = get_http(query_url, f"arcgis_count:{out_name}", params={"where": "1=1", "returnCountOnly": "true", "f": "json"})
    cnt_json = check_arcgis_json_response(r_cnt.json(), f"arcgis_count:{out_name}")
    if "count" not in cnt_json or not isinstance(cnt_json["count"], int):
        raise RuntimeError(f"{out_name}: count query did not return integer 'count': {cnt_json}")
    expected_count = cnt_json["count"]
    if expected_count <= 0:
        raise RuntimeError(f"{out_name}: expected_count={expected_count} <= 0")

    feats = []
    offset = 0
    while True:
        params = {
            "where": "1=1",
            "outFields": "*",
            "outSR": 4326,
            "f": fmt,
            "resultOffset": offset,
            "resultRecordCount": page,
            "orderByFields": "OBJECTID",
            "returnGeometry": "true" if return_geometry else "false",
        }
        r = get_http(query_url, f"arcgis:{out_name}", params=params)
        batch, exceeded = parse_arcgis_page(
            r.json(), required_fields, f"arcgis:{out_name}@offset={offset}", require_geometry=return_geometry
        )
        feats.extend(batch)
        print(f"  {out_name}: {len(feats)} / {expected_count}", flush=True)
        if not batch:
            break
        offset += len(batch)
        if len(feats) >= expected_count and not exceeded:
            break
        if len(batch) < page and not exceeded:
            break

    if len(feats) != expected_count:
        raise RuntimeError(f"{out_name}: incomplete pagination! fetched {len(feats)} != expected {expected_count}")

    ext = "geojson" if fmt == "geojson" else "json"
    out_path = RAW / f"{out_name}.{ext}"
    if fmt == "geojson":
        write_json(out_path, {"type": "FeatureCollection", "features": feats}, compact=True)
    else:
        write_json(out_path, {"features": feats}, compact=True)

    return {
        "file": out_path.name,
        "url": query_url,
        "raw_row_count": len(feats),
        "expected_row_count": expected_count,
        "sha256": sha256_file(out_path),
        "bytes": out_path.stat().st_size,
        "retrieved_at_utc": get_build_timestamp_utc(),
    }


def fetch_xlsx(url: str, name: str, out_file: str, required_sheets: dict) -> dict:
    r = get_http(url, name, retries=3)
    out_path = RAW / out_file
    out_path.write_bytes(r.content)
    xl = pd.ExcelFile(out_path)
    counts = {}
    for sheet, req_cols in required_sheets.items():
        if sheet not in xl.sheet_names:
            raise RuntimeError(f"{name}: missing required sheet {sheet!r} (found {xl.sheet_names})")
        df = xl.parse(sheet)
        cols = {str(c).strip() for c in df.columns}
        missing = req_cols - cols
        if missing:
            raise RuntimeError(f"{name}[{sheet}]: missing required columns {sorted(missing)}")
        counts[sheet] = len(df)
    return {
        "file": out_file,
        "url": url,
        "http_last_modified": r.headers.get("Last-Modified"),
        "sheet_row_counts": counts,
        "raw_row_count": sum(counts.values()),
        "sha256": sha256_file(out_path),
        "bytes": out_path.stat().st_size,
        "retrieved_at_utc": get_build_timestamp_utc(),
    }


def fetch_gazetteer_zip(url: str, name: str, out_file: str, required_cols: set) -> dict:
    r = get_http(url, name, retries=3)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    txt_bytes = z.read(z.namelist()[0])
    out_path = RAW / out_file
    out_path.write_bytes(txt_bytes)
    df = pd.read_csv(out_path, sep="\t", dtype=str, encoding="utf-8")
    cols = {c.strip() for c in df.columns}
    missing = required_cols - cols
    if missing:
        raise RuntimeError(f"{name}: missing required columns {sorted(missing)}")
    return {
        "file": out_file,
        "url": url,
        "http_last_modified": r.headers.get("Last-Modified"),
        "raw_row_count": len(df),
        "sha256": sha256_file(out_path),
        "bytes": out_path.stat().st_size,
        "retrieved_at_utc": get_build_timestamp_utc(),
    }


def fetch_socrata(spec: dict) -> dict:
    r = get_http(spec["url"], f"socrata:{spec['key']}", params=spec["params"], retries=3)
    data = r.json()
    if isinstance(data, dict) and (data.get("error") or data.get("message")):
        raise RuntimeError(f"socrata:{spec['key']}: API error payload {data}")
    if not isinstance(data, list) or len(data) < spec["min_rows"]:
        raise RuntimeError(f"socrata:{spec['key']}: expected >= {spec['min_rows']} rows, got {len(data) if isinstance(data, list) else type(data)}")
    for idx, row in enumerate(data):
        missing = spec["required_keys"] - set(row.keys())
        if missing:
            raise RuntimeError(f"socrata:{spec['key']}[{idx}]: missing required keys {sorted(missing)}")
    out_path = RAW / spec["out"]
    write_json(out_path, data)
    return {
        "file": spec["out"],
        "url": spec["url"],
        "params": spec["params"],
        "raw_row_count": len(data),
        "sha256": sha256_file(out_path),
        "bytes": out_path.stat().st_size,
        "retrieved_at_utc": get_build_timestamp_utc(),
    }


def main() -> int:
    """Fetch all required sources. Fail closed (non-zero exit) on any error."""
    registry = read_json(REGISTRY_FILE) if REGISTRY_FILE.exists() else {}
    only_missing = "--only-missing" in sys.argv

    def run_or_reuse(key: str, filename: str, fn):
        p = RAW / filename
        if only_missing and p.exists() and key in registry and registry[key].get("sha256") == sha256_file(p):
            print(f"[cached] {key}: {filename}")
            return
        print(f"[fetch] {key} -> {filename}", flush=True)
        registry[key] = fn()
        write_json(REGISTRY_FILE, registry)

    # 1. EPA EFOM Generators Layer 70 (Food Manufacturers & Processors)
    run_or_reuse(
        "efom_food_mfg",
        "efom_food_mfg.geojson",
        lambda: fetch_arcgis_layer(
            EFOM_GEN,
            70,
            "efom_food_mfg",
            {"OBJECTID", "Name", "NAICS_Code", "NAICS_Co_1", "State", "ExcessFood", "ExcessFo_1", "UniqueID"},
        ),
    )

    # 2. EPA AgSTAR Livestock AD Database
    run_or_reuse(
        "agstar",
        "agstar.xlsx",
        lambda: fetch_xlsx(
            AGSTAR_URL,
            "AgSTAR xlsx",
            "agstar.xlsx",
            {
                "Operational and Construction": {
                    "Project Name", "Project Type", "City", "County", "State", "Status",
                    "Animal/Farm Type(s)", "Cattle", "Dairy", "Poultry", "Swine",
                    "Co-Digestion", "Biogas Generation Estimate (cu-ft/day)", "Biogas End Use(s)",
                }
            },
        ),
    )

    # 3. EPA LMOP Composite Database
    run_or_reuse(
        "lmop",
        "lmop.xlsx",
        lambda: fetch_xlsx(
            LMOP_URL,
            "LMOP xlsx",
            "lmop.xlsx",
            {
                "LMOP Database": {
                    "Landfill ID", "Landfill Name", "State", "Latitude", "Longitude",
                    "Project ID", "Current Project Status", "Project Type Category",
                    "RNG Delivery Method", "LFG Flow to Project (mmscfd)", "LFG Collected (mmscfd)",
                }
            },
        ),
    )

    # 4. US Census 2023 Gazetteers (Places, Counties, County Subdivisions / Towns)
    run_or_reuse(
        "gaz_place",
        "gaz_place.txt",
        lambda: fetch_gazetteer_zip(GAZ_PLACE_URL, "Census Gazetteer Places 2023", "gaz_place.txt", {"USPS", "GEOID", "NAME", "LSAD", "ALAND_SQMI", "INTPTLAT", "INTPTLONG"}),
    )
    run_or_reuse(
        "gaz_county",
        "gaz_county.txt",
        lambda: fetch_gazetteer_zip(GAZ_COUNTY_URL, "Census Gazetteer Counties 2023", "gaz_county.txt", {"USPS", "GEOID", "NAME", "ALAND_SQMI", "INTPTLAT", "INTPTLONG"}),
    )
    run_or_reuse(
        "gaz_cousub",
        "gaz_cousub.txt",
        lambda: fetch_gazetteer_zip(GAZ_COUSUB_URL, "Census Gazetteer County Subdivisions 2023", "gaz_cousub.txt", {"USPS", "GEOID", "NAME", "ALAND_SQMI", "INTPTLAT", "INTPTLONG"}),
    )

    # 5. EPA EFOM Recipients v3.1 (Municipal SSO Programs, Composting Facilities, AD Facilities)
    run_or_reuse(
        "efom_sso_communities",
        "efom_sso_communities.geojson",
        lambda: fetch_arcgis_layer(
            EFOM_REC,
            100,
            "efom_sso_communities",
            {"OBJECTID", "NAME", "State", "Households", "Processor", "FeedAcpted", "Source", "Unique_Identifier"},
        ),
    )
    run_or_reuse(
        "efom_ad_facilities",
        "efom_ad_facilities.geojson",
        lambda: fetch_arcgis_layer(
            EFOM_REC,
            101,
            "efom_ad_facilities",
            {"OBJECTID", "Name", "Facility_Type", "State", "Feedstock", "Source", "Unique_Identifier"},
        ),
    )
    run_or_reuse(
        "efom_composting_facilities",
        "efom_composting_facilities.geojson",
        lambda: fetch_arcgis_layer(
            EFOM_REC,
            102,
            "efom_composting_facilities",
            {"OBJECTID", "Name", "State", "Food_Waste_Accepted_", "Feedstock", "Source", "Unique_Identifier"},
        ),
    )

    # 6. EPA State-Level Recycling Policies 2022 - Landfill Tipping Fee by State (EREF 2020)
    run_or_reuse(
        "epa_tipping_fees_2020",
        "epa_tipping_fees_2020.json",
        lambda: fetch_arcgis_layer(
            EPA_POLICY,
            1,
            "epa_tipping_fees_2020",
            {"OBJECTID", "State", "Average_Ti"},
            return_geometry=False,
            fmt="json",
        ),
    )

    # 7. Socrata Measured Municipal Organics Collection & Co-Digestion APIs
    for spec in SOCRATA_SOURCES:
        run_or_reuse(spec["key"], spec["out"], lambda s=spec: fetch_socrata(s))

    print(f"All {len(registry)} required sources fetched and validated -> {REGISTRY_FILE}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"FATAL FETCH ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
