"""Shared helpers: paths, unit conversions, UTF-8 I/O, HTTP with fail-closed validation, US constants."""
import hashlib
import json
import os
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw_cache"
DEFAULT_PKG = ROOT / "biogas_data_package"
STATUS_FILE = RAW / "endpoint_status.json"
REGISTRY_FILE = RAW / "source_registry.json"

RAW.mkdir(exist_ok=True)
DEFAULT_PKG.mkdir(exist_ok=True)

UA = {"User-Agent": "biogas-data-package-etl/2.0 (BioLoop research; public data)"}

# Exact physical / unit conversion constants
SHORT_TON_TO_METRIC_TONNE = 0.90718474  # 2,000 lb * 0.45359237 kg/lb / 1,000 kg/t
METRIC_TONNE_TO_SHORT_TON = 1.0 / SHORT_TON_TO_METRIC_TONNE
SCFM_PER_MMSCFD = 1_000_000.0 / 1440.0  # 694.4444...
CUFT_PER_DAY_TO_SCFM = 1.0 / 1440.0

# Gas reference conditions (declared explicitly to prevent 0C vs 60F mismatch)
# Standard U.S. gas industry conditions (60F = 15.56C, 14.696 psia = 101.325 kPa, dry)
# Normal metric conditions (0C = 273.15K, 101.325 kPa, dry): 1 Nm3 = 1.0569 sm3 (60F)
CH4_DENSITY_KG_PER_NM3_0C = 0.7168
CO2_DENSITY_KG_PER_NM3_0C = 1.9769
CH4_HHV_MJ_PER_NM3_0C = 39.82
CH4_LHV_MJ_PER_NM3_0C = 35.80
MJ_PER_MMBTU = 1055.05585
CH4_HHV_MMBTU_PER_NM3_0C = CH4_HHV_MJ_PER_NM3_0C / MJ_PER_MMBTU  # 0.037742
CH4_LHV_MMBTU_PER_NM3_0C = CH4_LHV_MJ_PER_NM3_0C / MJ_PER_MMBTU  # 0.033932
NM3_0C_PER_SCF_60F = 0.026853  # 0.02831685 * (273.15 / 288.706)
SM3_60F_PER_SCF_60F = 0.0283168466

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
STATE_NAME_TO_CODE = {v.upper(): k for k, v in STATES.items()}

# Loose US bounding boxes (lon_min, lat_min, lon_max, lat_max)
BBOX_CONUS = (-125.0, 24.0, -66.5, 49.9)
BBOX_AK = (-180.0, 51.0, -129.0, 71.9)
BBOX_HI = (-161.0, 18.5, -154.5, 22.5)


def get_pkg_dir() -> Path:
    """Return active output directory (supports staging via BIOGAS_OUT_DIR env var)."""
    env = os.environ.get("BIOGAS_OUT_DIR")
    p = Path(env) if env else DEFAULT_PKG
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_build_timestamp_utc() -> str:
    """Return pinned BUILD_TIMESTAMP_UTC for deterministic builds, else current UTC ISO-8601."""
    pinned = os.environ.get("BUILD_TIMESTAMP_UTC")
    if pinned:
        return pinned
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def normalize_mass_to_metric_tonnes(value, unit: str):
    """Convert a reported mass value into wet metric tonnes (1,000 kg).

    Acceptance:
      normalize_mass_to_metric_tonnes(1000, 'short_tons_per_year') == 907.18474
      normalize_mass_to_metric_tonnes(1000, 'metric_tonnes_per_year') == 1000.0
    Returns None if value is None. Raises ValueError on unsupported unit.
    """
    if value is None:
        return None
    v = float(value)
    u = unit.strip().lower()
    if u in ("short_tons_per_year", "short_tons", "us_short_tons", "us_short_tons_per_year"):
        return round(v * SHORT_TON_TO_METRIC_TONNE, 5)
    if u in ("metric_tonnes_per_year", "metric_tonnes", "tonnes", "tonnes_per_year"):
        return round(v, 5)
    raise ValueError(f"Unsupported mass unit for normalization: {unit!r}")


def normalize_price_per_short_ton_to_metric_tonne(usd_per_short_ton):
    """Convert $/US short ton to $/metric tonne ($/t = $/short_ton / 0.90718474)."""
    if usd_per_short_ton is None:
        return None
    return round(float(usd_per_short_ton) / SHORT_TON_TO_METRIC_TONNE, 2)


def in_us_bbox(lat, lon) -> bool:
    if lat is None or lon is None:
        return False
    for (x0, y0, x1, y1) in (BBOX_CONUS, BBOX_AK, BBOX_HI):
        if x0 <= lon <= x1 and y0 <= lat <= y1:
            return True
    return False


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text_utf8(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def write_text_utf8(path: Path, text: str) -> None:
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def read_json(path: Path):
    return json.loads(read_text_utf8(path))


def write_json(path: Path, obj, compact: bool = False) -> None:
    if compact:
        s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=False)
    else:
        s = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
    write_text_utf8(path, s + "\n")


def log_status(name: str, url: str, ok: bool, note: str = "") -> None:
    data = {}
    if STATUS_FILE.exists():
        data = read_json(STATUS_FILE)
    data[name] = {
        "url": url,
        "ok": ok,
        "note": note,
        "ts": get_build_timestamp_utc(),
    }
    write_json(STATUS_FILE, data)


def get_http(url: str, name: str, params=None, retries: int = 3, timeout: int = 90) -> requests.Response:
    """GET with retries. Raises RuntimeError on failure and logs status."""
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            r.raise_for_status()
            log_status(name, url, True, f"HTTP {r.status_code}")
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries - 1:
                time.sleep(2 * (i + 1))
    log_status(name, url, False, repr(last))
    raise RuntimeError(f"{name} failed: {last}")


def check_arcgis_json_response(payload: dict, context: str) -> dict:
    """Fail closed if an ArcGIS HTTP 200 payload contains an embedded 'error' object."""
    if not isinstance(payload, dict):
        raise RuntimeError(f"{context}: expected JSON object from ArcGIS, got {type(payload).__name__}")
    if "error" in payload and payload["error"]:
        err = payload["error"]
        raise RuntimeError(f"{context}: ArcGIS embedded error {err}")
    return payload
