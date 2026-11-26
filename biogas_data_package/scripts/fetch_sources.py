"""Download all raw public datasets into raw_cache/. Network required."""
import json
import sys
import zipfile
import io

from common import RAW, get, log_status

EFOM = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Generators_Map_3_1/FeatureServer"
REC = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Recipients_Map_3_1/FeatureServer"
AGSTAR_URLS = [
    "https://www.epa.gov/sites/default/files/2020-10/agstar-livestock-ad-database.xlsx",
]
LMOP_URLS = [
    "https://www.epa.gov/system/files/documents/2024-09/lmopcompositedata.xlsx",
]
GAZ_PLACE = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_place_national.zip"
GAZ_COUNTY = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_counties_national.zip"


def fetch_arcgis_layer(base, layer, out_name, page=2000):
    """Paginate an ArcGIS FeatureServer layer as GeoJSON in WGS84."""
    url = f"{base}/{layer}/query"
    feats, offset = [], 0
    while True:
        r = get(url, f"arcgis:{out_name}", params={
            "where": "1=1", "outFields": "*", "outSR": 4326, "f": "geojson",
            "resultOffset": offset, "resultRecordCount": page, "orderByFields": "OBJECTID"})
        j = r.json()
        batch = j.get("features", [])
        feats += batch
        print(f"  {out_name}: {len(feats)}")
        if len(batch) < page and not j.get("exceededTransferLimit"):
            break
        if not batch:
            break
        offset += len(batch)
    (RAW / f"{out_name}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    return len(feats)


def fetch_first(urls, name, out):
    """Try URLs in order (fallback chain)."""
    for i, u in enumerate(urls):
        try:
            r = get(u, name, retries=2)
            (RAW / out).write_bytes(r.content)
            if i:
                log_status(name, u, True, f"FALLBACK url #{i} used")
            return u
        except Exception as e:  # noqa: BLE001
            print("  failed", u, e)
    return None


def main():
    results = {}
    for label, fn in [
        ("efom_food_mfg", lambda: fetch_arcgis_layer(EFOM, 70, "efom_food_mfg")),
    ]:
        try:
            results[label] = fn()
        except Exception as e:  # noqa: BLE001
            results[label] = f"FAILED {e}"
    results["agstar"] = fetch_first(AGSTAR_URLS, "AgSTAR xlsx", "agstar.xlsx")
    results["lmop"] = fetch_first(LMOP_URLS, "LMOP xlsx", "lmop.xlsx")
    for name, url, out in (("Census gazetteer places", GAZ_PLACE, "gaz_place.txt"),
                           ("Census gazetteer counties", GAZ_COUNTY, "gaz_county.txt")):
        try:
            r = get(url, name)
            z = zipfile.ZipFile(io.BytesIO(r.content))
            (RAW / out).write_bytes(z.read(z.namelist()[0]))
            results[name] = "ok"
        except Exception as e:  # noqa: BLE001
            results[name] = f"FAILED {e}"
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    sys.exit(main())
