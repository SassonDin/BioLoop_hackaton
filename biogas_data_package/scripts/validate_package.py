"""Validate biogas_data_package/ and print a summary report. Exit code 1 on any failure."""
import csv
import json
import sys
from collections import Counter

from common import PKG, STATES, STATUS_FILE, in_us_bbox

errors, warnings = [], []
CONF = {"verified", "estimated"}


def err(m): errors.append(m)


def load(name):
    try:
        return json.loads((PKG / name).read_text())
    except Exception as e:  # noqa: BLE001
        err(f"{name}: does not parse ({e})")
        return None


def check_features(name, idfield, required):
    gj = load(name)
    if gj is None:
        return []
    feats = gj.get("features", [])
    ids = set()
    for i, f in enumerate(feats):
        p, g = f.get("properties", {}), f.get("geometry")
        tag = f"{name}[{i}] {p.get(idfield)}"
        if not g or g.get("type") != "Point" or len(g.get("coordinates", [])) != 2:
            err(f"{tag}: bad geometry"); continue
        lon, lat = g["coordinates"]
        if lat is None or lon is None or not in_us_bbox(lat, lon):
            err(f"{tag}: coordinate outside US bbox ({lat},{lon})")
        if p.get("lat") != lat or p.get("lon") != lon:
            err(f"{tag}: lat/lon properties differ from geometry")
        for k in required:
            if p.get(k) in (None, ""):
                err(f"{tag}: null/empty required field {k}")
        if p.get("confidence_level") not in CONF:
            err(f"{tag}: invalid confidence_level {p.get('confidence_level')}")
        if p.get(idfield) in ids:
            err(f"{tag}: duplicate id")
        ids.add(p.get(idfield))
    return [f["properties"] for f in feats]


def walk_estimated(node, path=""):
    """every parameter object (has 'value') must be flagged estimated"""
    if isinstance(node, dict):
        if "value" in node and "unit" in node:
            if node.get("confidence_level") != "estimated":
                err(f"economics {path}: not marked estimated")
            if "source" not in node:
                err(f"economics {path}: missing source")
        for k, v in node.items():
            walk_estimated(v, f"{path}/{k}")


def main():
    gens = check_features("waste_generators.geojson", "facility_id",
                          ["facility_id", "name", "state_code", "lat", "lon", "facility_category", "primary_feedstock_id",
                           "estimated_wet_tons_per_year", "data_source", "confidence_level"])
    ups = check_features("biogas_upgraders_and_offtakers.geojson", "upgrader_id",
                         ["upgrader_id", "name", "state_code", "lat", "lon", "facility_type", "end_use",
                          "operational_status", "data_source", "confidence_level"])
    feed = load("feedstock_biogas_specs.json") or {}
    pol = load("us_state_biogas_policy.json") or []
    econ = load("biogas_economics_config.json")
    load("build_manifest.json")

    # feedstock spec completeness
    need = ["display_name", "total_solids_pct", "volatile_solids_pct_of_ts", "bmp_m3_ch4_per_ton_vs", "recommended_regime",
            "thermal_demand_kwh_th_per_ton_wet", "hrt_days", "digestate_yield_ton_per_ton_wet", "literature_source",
            "data_source", "confidence_level"]
    for fid, s in feed.items():
        for k in need:
            if s.get(k) in (None, ""):
                err(f"feedstock {fid}: missing {k}")
        if s.get("recommended_regime") not in ("mesophilic_37C", "thermophilic_55C"):
            err(f"feedstock {fid}: bad regime")

    # policy coverage
    pcodes = [p["state_code"] for p in pol]
    if set(pcodes) != set(STATES) or len(pcodes) != len(set(pcodes)):
        err(f"policy: states mismatch, missing={sorted(set(STATES)-set(pcodes))}, extra={sorted(set(pcodes)-set(STATES))}")
    for p in pol:
        for k in ("state_name", "has_organic_landfill_ban", "has_clean_fuel_standard", "state_biogas_incentives_summary",
                  "avg_landfill_tipping_fee_usd_per_ton", "permitting_complexity_score", "confidence_level"):
            if p.get(k) is None:
                err(f"policy {p['state_code']}: null {k}")
        if not 1 <= p["permitting_complexity_score"] <= 5:
            err(f"policy {p['state_code']}: score out of range")

    # foreign keys
    for g in gens:
        if g["primary_feedstock_id"] not in feed:
            err(f"FK: {g['facility_id']} feedstock {g['primary_feedstock_id']} not in specs")
        if g["state_code"] not in pcodes:
            err(f"FK: {g['facility_id']} state {g['state_code']} not in policy")
        if not (g["estimated_wet_tons_per_year"] and g["estimated_wet_tons_per_year"] > 0):
            err(f"{g['facility_id']}: non-positive tonnage")
    for u in ups:
        if u["state_code"] not in pcodes:
            err(f"FK: {u['upgrader_id']} state {u['state_code']} not in policy")

    if econ:
        walk_estimated(econ)

    # CSV matches GeoJSON
    with open(PKG / "waste_generators.csv", newline="") as fh:
        n_csv = sum(1 for _ in csv.DictReader(fh))
    if n_csv != len(gens):
        err(f"waste_generators.csv rows ({n_csv}) != geojson features ({len(gens)})")

    # ---------- report ----------
    print("=" * 72, "\nBIOGAS DATA PACKAGE - VALIDATION REPORT\n" + "=" * 72)
    print(f"\nWaste generators: {len(gens)}   Upgraders/offtakers: {len(ups)}   Feedstocks: {len(feed)}   Policy states: {len(pol)}")
    by_state = Counter(g["state_code"] for g in gens)
    up_state = Counter(u["state_code"] for u in ups)
    print("\nState  generators  upgraders")
    for s in sorted(STATES):
        print(f"  {s}   {by_state.get(s, 0):9d}  {up_state.get(s, 0):9d}")
    zero = [s for s in STATES if by_state.get(s, 0) == 0]
    if zero:
        print(f"\nStates with 0 generators (data gap, not error): {', '.join(zero)}")
    print("\nGenerators by category:", dict(Counter(g["facility_category"] for g in gens)))
    print("Generators by source:  ", dict(Counter(g["data_source"][:40] for g in gens)))
    print("Generators confidence: ", dict(Counter(g["confidence_level"] for g in gens)))
    print("Upgraders by type:     ", dict(Counter((u["facility_type"], u["operational_status"]) for u in ups)))
    print("Upgraders confidence:  ", dict(Counter(u["confidence_level"] for u in ups)))
    print("\nFile sizes:")
    for p in sorted(PKG.iterdir()):
        if p.is_file():
            print(f"  {p.name:42s} {p.stat().st_size/1024:10.1f} KB")
    print("\nSource endpoints (collapsed):")
    if STATUS_FILE.exists():
        for k, v in json.loads(STATUS_FILE.read_text()).items():
            flag = "OK  " if v["ok"] else "FAIL"
            fb = " [FALLBACK]" if "FALLBACK" in v.get("note", "") else ""
            print(f"  {flag} {k}{fb}  {v['url'][:90]}  {'' if v['ok'] else v['note'][:100]}")
        failed = [k for k, v in json.loads(STATUS_FILE.read_text()).items() if not v["ok"]]
        print(f"  -> failed endpoints: {failed or 'none'}")
    for w in warnings:
        print("WARN:", w)
    print("\n" + ("VALIDATION FAILED: %d error(s)" % len(errors) if errors else "VALIDATION PASSED"))
    for e in errors[:50]:
        print("  ERROR:", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
