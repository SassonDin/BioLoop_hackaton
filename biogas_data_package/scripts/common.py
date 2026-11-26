"""Shared helpers: paths, HTTP with retry/fallback logging, US state constants."""
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw_cache"
PKG = ROOT / "biogas_data_package"
STATUS_FILE = RAW / "endpoint_status.json"

RAW.mkdir(exist_ok=True)
PKG.mkdir(exist_ok=True)

UA = {"User-Agent": "biogas-data-package-etl/1.0 (research; public data)"}

# 50 states + DC
STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}

# Loose US bounding boxes (lon_min, lat_min, lon_max, lat_max) used for validation
BBOX_CONUS = (-125.0, 24.0, -66.5, 49.9)
BBOX_AK = (-180.0, 51.0, -129.0, 71.9)
BBOX_HI = (-161.0, 18.5, -154.5, 22.5)


def in_us_bbox(lat, lon):
    for (x0, y0, x1, y1) in (BBOX_CONUS, BBOX_AK, BBOX_HI):
        if x0 <= lon <= x1 and y0 <= lat <= y1:
            return True
    return False


def log_status(name, url, ok, note=""):
    data = {}
    if STATUS_FILE.exists():
        data = json.loads(STATUS_FILE.read_text())
    data[name] = {"url": url, "ok": ok, "note": note, "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    STATUS_FILE.write_text(json.dumps(data, indent=2))


def get(url, name, params=None, retries=3, timeout=90, binary=False):
    """GET with retries. Logs success/failure to endpoint_status.json."""
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            r.raise_for_status()
            log_status(name, url, True, f"HTTP {r.status_code}")
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    log_status(name, url, False, repr(last))
    raise RuntimeError(f"{name} failed: {last}")


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False))
