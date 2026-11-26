"""Export a compact map snapshot from the reviewed biogas inventory."""
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "biogas_data_package" / "biogas_data_package"
STATE_IDS = dict(zip(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(),
    "01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56".split(),
))
SOURCES = {
    "EFOM": "https://www.epa.gov/sustainable-management-food/excess-food-opportunities-map",
    "AgSTAR": "https://www.epa.gov/agstar/livestock-anaerobic-digester-database",
    "LMOP": "https://www.epa.gov/lmop/landfill-and-project-database",
}


def main():
    collection = json.loads((PACKAGE / "physical_sites.geojson").read_text(encoding="utf-8"))
    sites = []
    for feature in collection["features"]:
        site = feature["properties"]
        sites.append({
            "id": site["site_id"],
            "kind": "biogas-site",
            "name": site["site_name"],
            "state": STATE_IDS[site["state_code"]],
            "coordinates": feature["geometry"]["coordinates"],
            "precision": site["location_precision"].replace("_", " "),
            "uncertaintyKm": site["location_uncertainty_km"],
            "roles": site["site_roles"].split(";"),
            "source": SOURCES[site["site_source_system"]],
        })
    if len({site["id"] for site in sites}) != len(sites):
        raise ValueError("Duplicate biogas physical site ID")
    (ROOT / "data" / "biogas-atlas.json").write_text(
        json.dumps(sites, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
