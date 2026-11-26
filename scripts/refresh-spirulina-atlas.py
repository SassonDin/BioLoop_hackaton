"""Build the Spirulina location inventory and NASA annual climate cache."""
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

DATA = Path(__file__).resolve().parents[1] / "data"
NASA = "https://power.larc.nasa.gov/api/temporal/climatology/point"
STATES = dict(NM="35", TX="48", OK="40", NV="32", WY="56", NE="31", UT="49", AZ="04",
              GA="13", FL="12", CA="06", HI="15")
FARMS = [
    ("earthrise", "Earthrise · Calipatria, California", "06",
     [-(115 + 31 / 60 + .37 / 3600), 33 + 9 / 60 + 56.5 / 3600],
     "https://ceqanet.lci.ca.gov/2017061058", "California project-site reference point"),
    ("cyanotech", "Cyanotech · Keahole Point, Hawaii", "15", [-156.046, 19.732],
     "https://www.cyanotech.com/spirulina/", "Keahole Point workbook reference point"),
    ("apogee", "Apogee Spirulina · Santa Fe, New Mexico", "35", [-105.94, 35.69],
     "https://www.co.santa-fe.nm.us/profiles/apogee-spirulina", "Santa Fe area reference point"),
    ("oasia", "Oasia Farms · California Central Coast", "06", [-120.48, 35.04],
     "https://oasiafarms.com/pages/who-we-are", "Nipomo area reference point; farm parcel unverified"),
]
SHORTLIST = {"google-mesa-arizona", "google-berkeley-county-south-carolina",
             "google-douglas-county-georgia", "google-lenoir-north-carolina"}


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def climate(point):
    lon, lat = point
    url = NASA + "?" + urlencode({"parameters": "T2M,ALLSKY_SFC_SW_DWN", "community": "RE",
                                  "longitude": lon, "latitude": lat, "format": "JSON"})
    try:
        with urlopen(url, timeout=15) as response:
            payload = json.load(response)
        parameters = payload["properties"]["parameter"]
        ambient = parameters["T2M"]["ANN"]
        solar = parameters["ALLSKY_SFC_SW_DWN"]["ANN"]
        if not (math.isfinite(ambient) and -90 < ambient < 60 and math.isfinite(solar) and solar >= 0):
            raise ValueError("Missing NASA climatology")
        return {"ambientC": ambient, "solar": solar, "source": url,
                "period": payload.get("header", {}).get("range")}
    except (OSError, ValueError, KeyError) as error:
        print(f"Climate unavailable for {point}: {error}")
        return {"ambientC": None, "solar": None, "source": url}


def main():
    sheet = load("spirulina-sites-import.json")["sheets"][0]
    sites = []
    for row in sheet["rows"]:
        fields = dict(zip(sheet["columns"], row["cells"], strict=True))
        sites.append({
            "id": f"spirulina-zone-{row['row']}", "kind": "spirulina-candidate",
            "name": fields["Location_Name"], "state": STATES[fields["State"]],
            "coordinates": [fields["Centroid_Lon"], fields["Centroid_Lat"]],
            "precision": "Workbook candidate centroid", "workbookRow": row["row"],
            "geometry": json.loads(fields["Polygon_GeoJSON"]),
            "referenceHeatMw": fields["Ref_DC_Waste_Heat_MWth"],
            "referenceSupplyC": fields["Ref_DC_Outlet_Temp_C"],
        })
    sites.extend({"id": f"spirulina-farm-{site_id}", "kind": "spirulina-farm", "name": name,
                  "state": state, "coordinates": point, "source": source, "precision": precision}
                 for site_id, name, state, point, source, precision in FARMS)
    facilities = load("us-sites.json")["sites"]
    points = {tuple(site["coordinates"]) for site in sites + facilities}
    with ThreadPoolExecutor(max_workers=5) as pool:
        readings = dict(zip(points, pool.map(climate, points), strict=True))
    evidence = {site["id"]: readings[tuple(site["coordinates"])] for site in sites + facilities}
    shortlist = sorted(SHORTLIST & {site["id"] for site in facilities})
    path = DATA / "spirulina-atlas.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({
        "retrieved": datetime.now(timezone.utc).date().isoformat(),
        "locations": sites, "climate": evidence, "shortlistedFacilities": shortlist,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)
    print(f"Cached {sum(r['ambientC'] is not None for r in evidence.values())}/{len(evidence)} annual climate readings.")


if __name__ == "__main__":
    main()
