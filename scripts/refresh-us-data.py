"""Refresh the real-data snapshots used by the U.S. atlas."""
import csv
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
GOOGLE = "https://www.datacenters.google/locations/"
GAZETTEER = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/"
NASA = "https://power.larc.nasa.gov/api/temporal/climatology/point"
USGS = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/monitoring-locations/items"
GRID = "https://services2.arcgis.com/6VIt2tukGNSxkmi6/arcgis/rest/services/DEMO_Substations/FeatureServer/8"


def fetch(url):
    request = Request(url, headers={"User-Agent": "BioLoop-Atlas/1.0 (public-data screening)"})
    with urlopen(request, timeout=15) as response:
        return response.read()


def gazetteer(kind):
    archive = ZipFile(io.BytesIO(fetch(GAZETTEER + f"2024_Gaz_{kind}_national.zip")))
    with archive.open(archive.namelist()[0]) as file:
        reader = csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig"), delimiter="\t")
        return [{key.strip(): value.strip() for key, value in row.items()} for row in reader]


def localities(places, counties):
    result = {}
    for rows, kind in ((places, "Census place reference point"), (counties, "Census county reference point")):
        for row in rows:
            name = row["NAME"]
            if kind.startswith("Census place"):
                name = re.sub(r" (?:city|town|village|borough|CDP|municipality)$", "", name)
            result[(row["USPS"], name.casefold())] = (
                [float(row["INTPTLONG"]), float(row["INTPTLAT"])], kind, row["GEOID"][:2]
            )
    return result


def operator_sites(html, gaz):
    decoder = json.JSONDecoder()
    names = dict(zip(
        "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(),
        "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming".split("|"),
    ))
    usps = {name: code for code, name in names.items()}
    state_fips = {code: value[2] for (code, _), value in gaz.items()}
    sites = {}
    omitted = []
    for match in re.finditer(r'\{\s*"location"\s*:', html):
        record, _ = decoder.raw_decode(html[match.start():])
        title = record["location"]
        parts = title.split(", ")
        code = usps.get(parts[-1])
        if len(parts) < 2 or code is None or record.get("inDevelopment") is not False:
            continue
        match_point = next((gaz[(code, part.casefold())] for part in parts[:-1]
                            if (code, part.casefold()) in gaz), None)
        lat, lon = record.get("latitude"), record.get("longitude")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
            coordinates, precision = [lon, lat], "Operator map reference point"
        elif match_point:
            coordinates, precision, _ = match_point
        else:
            omitted.append(title)
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        detail = record.get("detailPage") or ""
        source = urljoin(GOOGLE, detail.removeprefix("/..")) if detail else GOOGLE
        sites[slug] = {
            "id": "google-" + slug, "name": f"Google · {title}", "layer": "facilities",
            "operator": "Google", "status": "operating",
            "coordinates": coordinates, "precision": precision, "source": source,
            "state": state_fips[code], "type": "Facility type unknown", "facilityMw": None,
        }
    if not sites:
        raise ValueError("Operator inventory was empty or changed format")
    return sorted(sites.values(), key=lambda site: site["name"]), sorted(set(omitted))


def evidence(site):
    lon, lat = site["coordinates"]
    result = {"solar": None, "water": [], "grid": [], "solarStatus": "unavailable",
              "waterStatus": "unavailable", "gridStatus": "unavailable"}
    solar_url = NASA + "?" + urlencode({
        "parameters": "ALLSKY_SFC_SW_DWN", "community": "RE",
        "longitude": lon, "latitude": lat, "format": "JSON",
    })
    try:
        payload = json.loads(fetch(solar_url))
        value = payload["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]["ANN"]
        if isinstance(value, (float, int)) and value >= 0:
            result.update(solar=value, solarStatus="available", solarSource=solar_url)
    except (OSError, KeyError, ValueError) as error:
        print(f"{site['id']} solar: {error}")
    water_url = USGS + "?" + urlencode({
        "bbox": f"{lon-.15},{lat-.15},{lon+.15},{lat+.15}", "limit": 20,
    })
    try:
        payload = json.loads(fetch(water_url))
        result.update(waterStatus="available", waterSource=water_url)
        for feature in payload["features"]:
            geometry = feature.get("geometry")
            if not geometry or geometry["type"] != "Point":
                continue
            properties = feature["properties"]
            identifier = properties["id"]
            result["water"].append({
                "id": "water-" + identifier,
                "coordinates": geometry["coordinates"][:2],
                "name": properties.get("monitoring_location_name") or identifier,
                "layer": "water",
                "source": f"https://waterdata.usgs.gov/monitoring-location/{identifier}/",
                "precision": properties.get("site_type") or "Monitoring location",
            })
    except (OSError, KeyError, ValueError) as error:
        print(f"{site['id']} water: {error}")
    grid_url = GRID + "/query?" + urlencode({
        "geometry": f"{lon-.15},{lat-.15},{lon+.15},{lat+.15}",
        "geometryType": "esriGeometryEnvelope", "inSR": 4326, "outSR": 4326,
        "outFields": "OBJECTID,NAME,CITY,STATE", "where": "STATUS='IN SERVICE' AND TYPE='SUBSTATION'",
        "orderByFields": "OBJECTID", "resultRecordCount": 20, "f": "geojson",
    })
    try:
        payload = json.loads(fetch(grid_url))
        for feature in payload["features"]:
            properties = feature["properties"]
            identifier = properties["OBJECTID"]
            name = properties.get("NAME") or ""
            if not name or name.upper().startswith("UNKNOWN"):
                name = f"Substation near {properties.get('CITY') or 'mapped site'} (record {identifier})"
            result["grid"].append({
                "id": f"grid-{identifier}", "name": name.title(), "layer": "grid",
                "coordinates": feature["geometry"]["coordinates"][:2],
                "source": GRID + "/" + str(identifier),
                "precision": "Mapped substation · HIFLD-derived snapshot",
            })
        result.update(gridStatus="available", gridSource=grid_url)
    except (OSError, KeyError, ValueError) as error:
        print(f"{site['id']} grid: {error}")
    return site["id"], result


def main():
    places, counties = gazetteer("place"), gazetteer("counties")
    sites, omitted = operator_sites(fetch(GOOGLE).decode(), localities(places, counties))
    curated = json.loads((ROOT / "data" / "curated-facilities.json").read_text(encoding="utf-8"))
    ids = {site["id"] for site in sites}
    for site in curated:
        lon, lat = site["coordinates"]
        if (site["id"] in ids or site["status"] != "operating" or site["layer"] != "facilities"
                or not (-180 <= lon <= 180 and -90 <= lat <= 90)
                or not all(site[key].startswith("https://") for key in ("source", "locationSource"))):
            raise ValueError(f"Invalid or duplicate curated facility: {site['id']}")
        ids.add(site["id"])
    sites = sorted(sites + curated, key=lambda site: site["name"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        observed = dict(pool.map(evidence, sites))
    snapshot = {
        "retrieved": datetime.now(timezone.utc).date().isoformat(),
        "inventorySource": GOOGLE, "omittedLocations": omitted,
        "sites": sites, "evidence": observed,
    }
    path = ROOT / "data" / "us-sites.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    print(f"Saved {len(sites)} facilities; {sum(item['solar'] is not None for item in observed.values())} solar readings")


if __name__ == "__main__":
    main()
