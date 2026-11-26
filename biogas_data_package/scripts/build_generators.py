"""Assemble waste_generators.geojson/.csv from EPA Excess Food Opportunities Map (food/bev manufacturers)
and EPA AgSTAR (livestock operations)."""
import hashlib
import json
import math

import pandas as pd

from common import PKG, RAW, STATES, in_us_bbox, log_status
from geo_utils import Gazetteer

# ---- Filters (documented in DATA_DICTIONARY.md) ----
MIN_TONS_MID = 1000          # keep EFOM sites whose midpoint excess-food estimate >= 1,000 t/yr (industrial scale)
MAX_TONS_HIGH = 250_000      # drop EFOM sites above this: they are corporate-wide employee counts attached to one address

EFOM_SRC = ("EPA Excess Food Opportunities Map v3.1 - Generators FeatureServer layer 70 'Food Manufacturers and Processors' "
            "(services.arcgis.com/cJ9YHowT8TU7DUyn/.../Generators_Map_3_1/FeatureServer/70)")
AGSTAR_SRC = "EPA AgSTAR Livestock Anaerobic Digester Database (agstar-livestock-ad-database.xlsx); coordinates from US Census Gazetteer 2023"

# NAICS -> (facility_category, feedstock_id). Longest prefix wins. None => excluded.
NAICS_MAP = [
    ("311811", None),                                    # retail bakeries = small commercial
    ("31111", None),                                     # animal food mfg (not food residuals)
    ("312112", None), ("312113", None),                  # bottled water, ice
    ("3115", ("dairy_processing", "dairy_processing_waste")),
    ("3116", ("meatpacking", "meat_processing_waste")),
    ("3114", ("fruit_veg_processing", "fruit_veg_waste")),
    ("312120", ("brewery", "brewery_waste")),
    ("3121", ("beverage_processing", "beverage_residuals")),
    ("3122", None),                                      # tobacco
    ("311", ("food_processing", "food_processing_residuals")),
]


def classify(naics):
    n = str(naics)
    for pref, val in NAICS_MAP:
        if n.startswith(pref):
            return val
    return None


def clean_name(s):
    return " ".join(str(s).split()).strip()


def build_efom():
    feats = json.loads((RAW / "efom_food_mfg.geojson").read_text())["features"]
    rows, dropped = [], {"no_estimate": 0, "excluded_naics": 0, "small": 0, "corporate_artifact": 0, "bad_geo_or_state": 0}
    for f in feats:
        p, g = f["properties"], f.get("geometry")
        lo, hi = pd.to_numeric(p.get("ExcessFood"), errors="coerce"), pd.to_numeric(p.get("ExcessFo_1"), errors="coerce")
        if pd.isna(lo) or pd.isna(hi):
            dropped["no_estimate"] += 1; continue
        cls = classify(p.get("NAICS_Co_1"))
        if not cls:
            dropped["excluded_naics"] += 1; continue
        mid = (lo + hi) / 2
        if mid < MIN_TONS_MID:
            dropped["small"] += 1; continue
        if hi > MAX_TONS_HIGH:
            dropped["corporate_artifact"] += 1; continue
        st = p.get("State")
        if not g or st not in STATES:
            dropped["bad_geo_or_state"] += 1; continue
        lon, lat = g["coordinates"][:2]
        if not in_us_bbox(lat, lon):
            dropped["bad_geo_or_state"] += 1; continue
        rows.append({
            "facility_id": f"EFOM-{p['UniqueID']}",
            "name": clean_name(p["Name"]),
            "state_code": st,
            "county": clean_name(p.get("County") or "").title() or None,
            "lat": round(lat, 6), "lon": round(lon, 6),
            "facility_category": cls[0],
            "primary_feedstock_id": cls[1],
            "estimated_wet_tons_per_year": round(float(mid), 1),
            "data_source": EFOM_SRC,
            "confidence_level": "estimated",
            "location_confidence": "verified",
            "volume_confidence": "estimated",
            "location_precision": "geocoded_street_address",
            "volume_basis": "EPA EFOM modeled excess-food estimate (employee-based); value = midpoint of low/high",
            "volume_low_tons_per_year": round(float(lo), 1),
            "volume_high_tons_per_year": round(float(hi), 1),
            "naics_code": str(p.get("NAICS_Co_1")),
            "naics_description": p.get("NAICS_Code"),
            "address": clean_name(p.get("Address") or ""),
            "city": clean_name(p.get("City") or ""),
            "animal_count": None,
            "has_existing_digester": None,
        })
    df = pd.DataFrame(rows)
    # same physical site reported under several corporate names/registrants -> keep the largest estimate
    before = len(df)
    df["_k"] = df["lat"].round(4).astype(str) + df["lon"].round(4).astype(str) + df["naics_code"].str[:4]
    df = df.sort_values("estimated_wet_tons_per_year", ascending=False).drop_duplicates("_k").drop(columns="_k")
    dropped["duplicate_site"] = before - len(df)
    return df, dropped


def build_agstar(specs):
    a = pd.read_excel(RAW / "agstar.xlsx", sheet_name="Operational and Construction")
    gz = Gazetteer()
    rows, dropped = [], {"research": 0, "no_volume": 0, "no_location": 0, "other_state": 0}
    a.columns = [c.strip() for c in a.columns]
    for _, r in a.iterrows():
        if r["Project Type"] == "Research":
            dropped["research"] += 1; continue
        st = r["State"]
        if st not in STATES:
            dropped["other_state"] += 1; continue
        # animal heads
        heads = {k: float(r[c]) for k, c in (("dairy", "Dairy"), ("beef", "Cattle"), ("swine", "Swine"), ("poultry", "Poultry"))
                 if pd.notna(r[c]) and float(r[c]) > 0}
        fmap = {"dairy": ("dairy_farm", "dairy_manure"), "beef": ("beef_farm", "beef_cattle_manure"),
                "swine": ("swine_farm", "swine_manure"), "poultry": ("poultry_farm", "poultry_manure")}
        if not heads:  # derive animal type from text when counts are absent
            t = str(r["Animal/Farm Type(s)"]).lower()
            kind = "dairy" if "dairy" in t else "swine" if "swine" in t else "poultry" if ("poultry" in t or "broiler" in t) else "beef" if "cattle" in t else None
            if not kind:
                dropped["no_volume"] += 1; continue
            heads = {kind: None}
        tons = {k: (h * specs[fmap[k][1]]["manure_excretion_ton_per_head_year"] if h else 0) for k, h in heads.items()}
        if sum(tons.values()) > 0:
            basis = "head count (AgSTAR) x ASABE D384.2 excretion factor (feedstock specs)"
            kind = max(tons, key=tons.get)
            total = sum(tons.values())
        else:
            kind = next(iter(heads))
            bg = r["Biogas Generation Estimate (cu-ft/day)"]
            if pd.isna(bg):
                dropped["no_volume"] += 1; continue
            m3_per_t = specs[fmap[kind][1]]["derived_biogas_m3_per_ton_wet"]
            total = float(bg) * 0.0283168 * 365 / m3_per_t
            basis = "back-calculated from AgSTAR reported biogas (cu-ft/day) / feedstock biogas yield per ton (lower bound for co-digested systems)"
        loc = gz.locate(st, r["City"], r["County"])
        if not loc:
            dropped["no_location"] += 1; continue
        lat, lon, prec, unc = loc
        name = clean_name(r["Project Name"])
        fid = "AGS-" + hashlib.sha1(f"{name}|{r['City']}|{st}".encode()).hexdigest()[:10]
        rows.append({
            "facility_id": fid, "name": name, "state_code": st,
            "county": clean_name(r["County"]) if pd.notna(r["County"]) else None,
            "lat": round(lat, 6), "lon": round(lon, 6),
            "facility_category": fmap[kind][0], "primary_feedstock_id": fmap[kind][1],
            "estimated_wet_tons_per_year": round(total, 1),
            "data_source": AGSTAR_SRC,
            "confidence_level": "estimated",
            "location_confidence": "estimated",
            "volume_confidence": "estimated",
            "location_precision": prec,
            "location_uncertainty_km": unc,
            "volume_basis": basis,
            "volume_low_tons_per_year": None, "volume_high_tons_per_year": None,
            "naics_code": None, "naics_description": None, "address": None,
            "city": clean_name(r["City"]) if pd.notna(r["City"]) else None,
            "animal_count": int(sum(h for h in heads.values() if h)) if any(heads.values()) else None,
            "has_existing_digester": True,
        })
    df = pd.DataFrame(rows).drop_duplicates("facility_id")
    return df, dropped


def main():
    specs = json.loads((PKG / "feedstock_biogas_specs.json").read_text())
    e, de = build_efom()
    g, dg = build_agstar(specs)
    df = pd.concat([e, g], ignore_index=True)
    if "location_uncertainty_km" not in df:
        df["location_uncertainty_km"] = None
    df["location_uncertainty_km"] = df["location_uncertainty_km"].fillna(0.1)  # geocoded address ~100 m
    assert df.primary_feedstock_id.isin(specs).all()
    assert df.facility_id.is_unique
    df = df.sort_values(["state_code", "facility_category", "name"]).reset_index(drop=True)
    cols = ["facility_id", "name", "state_code", "county", "lat", "lon", "facility_category", "primary_feedstock_id",
            "estimated_wet_tons_per_year", "data_source", "confidence_level"] + \
           [c for c in df.columns if c not in ("facility_id", "name", "state_code", "county", "lat", "lon", "facility_category",
                                              "primary_feedstock_id", "estimated_wet_tons_per_year", "data_source", "confidence_level")]
    df = df[cols]
    df.to_csv(PKG / "waste_generators.csv", index=False)
    feats = []
    for rec in df.to_dict("records"):
        rec = {k: (None if (isinstance(v, float) and math.isnan(v)) else v) for k, v in rec.items()}
        lat, lon = rec["lat"], rec["lon"]
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": rec})
    (PKG / "waste_generators.geojson").write_text(json.dumps({"type": "FeatureCollection", "name": "waste_generators", "features": feats},
                                                              ensure_ascii=False, separators=(",", ":")))
    print(f"waste_generators: {len(df)} (EFOM {len(e)}, AgSTAR {len(g)})")
    print("EFOM drops:", de); print("AgSTAR drops:", dg)
    print(df.groupby("facility_category").size().to_string())
    json.dump({"efom": de, "agstar": dg}, open(RAW / "generator_filter_log.json", "w"), indent=2)


if __name__ == "__main__":
    main()
