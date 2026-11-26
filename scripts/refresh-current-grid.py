"""Refresh the Acton-area existing-network load screening snapshot."""
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

LAYER = "https://services.arcgis.com/c0HK6TaWF3mGiNhc/ArcGIS/rest/services/CMP_HC_EV/FeatureServer/0"
MAP = "https://www.cmpco.com/w/transmission-and-distribution-maps"
FILTER = "Phase = '3'"
BBOX = "-71.03,43.40,-70.86,43.56"
OUTPUT = Path(__file__).resolve().parents[1] / "data" / "current-grid-load-screening.json"


def fetch(url, **params):
    with urlopen(url + "?" + urlencode(params), timeout=30) as response:
        data = json.load(response)
    if "error" in data:
        raise ValueError(data["error"])
    return data


def screening_record(feature):
    props = feature["properties"]
    reported = props["Remaining_Load_Capacity"] or ""
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*kW\s*", reported, re.IGNORECASE)
    if not match or feature["geometry"] is None:
        return None
    kw = Decimal(match.group(1))
    return {
        "id": f"cmp-3phase-{props['OBJECTID']}",
        "segmentName": props["Name"],
        "circuit": props["Circuit"],
        "geometry": feature["geometry"],
        "remainingThermalLoadKw": float(kw),
        "remainingThermalLoadMw": float(kw / 1000),
        "confirmedFacilityMw": None,
        "status": "screening_only" if kw > 0 else "no_thermal_headroom_reported",
    }


def main():
    metadata = fetch(LAYER, f="json")
    offset = 0
    records = []
    omitted = 0
    while True:
        page = fetch(
            LAYER + "/query", where=FILTER, outFields="OBJECTID,Name,Circuit,Remaining_Load_Capacity",
            geometry=BBOX, geometryType="esriGeometryEnvelope", inSR=4326,
            orderByFields="OBJECTID", outSR=4326, resultOffset=offset, resultRecordCount=1000, f="geojson",
        )
        features = page["features"]
        for feature in features:
            record = screening_record(feature)
            if record:
                records.append(record)
            else:
                omitted += 1
        if not (page.get("properties", {}).get("exceededTransferLimit") or page.get("exceededTransferLimit")):
            break
        if not features:
            raise ValueError("CMP returned an empty page before finishing.")
        offset += len(features)
    if not records or len({record["id"] for record in records}) != len(records):
        raise ValueError("Missing or duplicate CMP segment records.")
    edited = metadata["editingInfo"]["dataLastEditDate"]
    snapshot = {
        "retrievedDate": datetime.now(timezone.utc).date().isoformat(),
        "sourceEditDateUtc": datetime.fromtimestamp(edited / 1000, timezone.utc).isoformat(),
        "utility": "Central Maine Power",
        "state": "ME",
        "coverage": "Pilot covering three-phase circuits intersecting the Acton, Maine area search bounds.",
        "networkBasis": "existing_utility_distribution_circuits",
        "includesFutureNetworkUpgrades": False,
        "capacityBasis": "Utility-reported remaining thermal load capacity; segments are not additive.",
        "firmCapacityStatus": "Requires a utility interconnection study and parcel due diligence.",
        "source": {"map": MAP, "layer": LAYER, "where": FILTER, "boundingBoxWgs84": BBOX},
        "omittedNonNumericOrUnmappedRecords": omitted,
        "records": records,
    }
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    temporary.replace(OUTPUT)
    print(f"Stored {len(records)} segments across {len({item['circuit'] for item in records})} circuits.")
    print(f"Highest reported remaining thermal load: {max(item['remainingThermalLoadMw'] for item in records)} MW.")


if __name__ == "__main__":
    main()
