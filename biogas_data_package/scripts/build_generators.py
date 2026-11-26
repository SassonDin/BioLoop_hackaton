"""Assemble waste_generators.geojson/.csv and generator_feedstock_streams.csv.

Fixes implemented:
- P0-1: Preserves reported mass value & unit (`short_tons_per_year` for EFOM, `metric_tonnes_per_year`
  for AgSTAR) and publishes consistently normalized `estimated_generation_wet_tonnes_per_year` (plus
  normalized low/high bounds for EFOM) using exact factor 0.90718474.
- P0-2: Separates gross estimated generation from project-available feedstock (`collectible`,
  `contracted_or_committed`, `uncommitted_available` all null without evidence). Preserves AgSTAR
  `source_project_status` (`Operational` vs `Construction`), sets `has_operating_digester` true ONLY
  for Operational projects. Retains per-species head counts & manure tonnes for mixed-species farms
  and emits `generator_feedstock_streams.csv` so multi-species sites never apply dominant-species BMP
  to total mass. Fixes back-calculation error direction to `indeterminate_bidirectional`.
- P0-4: Removes 3121 stillage catch-all. Preserves source NAICS; maps unambiguous 6-digit NAICS to
  explicitly labeled `*_proxy` feedstocks; assigns `unknown_waste_stream` (`recommended_regime='unknown'`)
  to ambiguous NAICS (including `312111` Soft Drink Mfg, `311999` Misc Food, `311942` Spices, `311930`
  Flavoring Syrup, `311920` Coffee/Tea).
- P1-5: Assigns stable `site_id` (`SITE-EFOM-...` / `SITE-AGS-...`) and replaces rounded-coordinate
  dedup with an auditable exact normalized `(state, city, street_address, naics_6)` merge rule that
  retains all original `UniqueID`s and logs every merge.
- P1-6: Preserves full Census Gazetteer match provenance (`gazetteer_geoid`, `gazetteer_matched_name`,
  `gazetteer_match_method`, `gazetteer_ambiguous_place`, `gazetteer_candidate_geoids`, uncertainty basis).
"""
import hashlib
import math
import re
from typing import Optional

import pandas as pd

from common import (
    NM3_0C_PER_SCF_60F,
    RAW,
    STATES,
    get_pkg_dir,
    in_us_bbox,
    normalize_mass_to_metric_tonnes,
    read_json,
    write_json,
)
from geo_utils import Gazetteer

MIN_SHORT_TONS_MID = 1000.0
MAX_SHORT_TONS_HIGH = 250_000.0

EFOM_SRC = (
    "EPA Excess Food Opportunities Map v3.1 - Generators FeatureServer layer 70 "
    "'Food Manufacturers and Processors' (services.arcgis.com/cJ9YHowT8TU7DUyn/.../Generators_Map_3_1/FeatureServer/70)"
)
AGSTAR_SRC = (
    "EPA AgSTAR Livestock Anaerobic Digester Database (agstar-livestock-ad-database.xlsx); "
    "reference coordinates from US Census 2023 Gazetteer (Places, County Subdivisions, Counties)"
)

# Explicit 6-digit / 4-digit NAICS classification table: longest prefix wins.
# Returns None (exclude non-industrial/non-organic) or (facility_category, primary_feedstock_id, feedstock_basis).
NAICS_RULES = [
    # Excluded small retail / non-food-residual industries
    ("311811", None),  # Retail Bakeries
    ("31111", None),   # Animal Food Manufacturing
    ("312112", None),  # Bottled Water Manufacturing
    ("312113", None),  # Ice Manufacturing
    ("3122", None),    # Tobacco Manufacturing
    # Ambiguous NAICS -> MUST NOT inherit stillage or slurry thermal model from NAICS alone (P0-4)
    ("312111", ("soft_drink_manufacturing", "unknown_waste_stream", "unclassified_naics_requires_audit")),
    ("311999", ("misc_food_manufacturing", "unknown_waste_stream", "unclassified_naics_requires_audit")),
    ("311942", ("spice_extract_manufacturing", "unknown_waste_stream", "unclassified_naics_requires_audit")),
    ("311930", ("flavoring_syrup_manufacturing", "unknown_waste_stream", "unclassified_naics_requires_audit")),
    ("311920", ("coffee_tea_manufacturing", "unknown_waste_stream", "unclassified_naics_requires_audit")),
    # Justified NAICS industry proxies (clearly labeled as proxies)
    ("312120", ("brewery", "brewery_residuals_proxy", "naics_industry_proxy")),
    ("312130", ("winery", "winery_residuals_proxy", "naics_industry_proxy")),
    ("312140", ("distillery", "distillery_stillage_proxy", "naics_industry_proxy")),
    ("3115", ("dairy_processing", "dairy_processing_residuals_proxy", "naics_industry_proxy")),
    ("3116", ("meatpacking", "meat_poultry_processing_residuals_proxy", "naics_industry_proxy")),
    ("311710", ("seafood_processing", "seafood_processing_residuals_proxy", "naics_industry_proxy")),
    ("311411", ("fruit_veg_processing", "fruit_veg_processing_residuals_proxy", "naics_industry_proxy")),
    ("311421", ("fruit_veg_processing", "fruit_veg_processing_residuals_proxy", "naics_industry_proxy")),
    ("311423", ("fruit_veg_processing", "fruit_veg_processing_residuals_proxy", "naics_industry_proxy")),
    ("311225", ("fats_oils_refining", "fats_oils_refining_residuals_proxy", "naics_industry_proxy")),
    ("3112", ("grain_milling_oilseed", "bakery_grain_residuals_proxy", "naics_industry_proxy")),
    ("3118", ("commercial_bakery", "bakery_grain_residuals_proxy", "naics_industry_proxy")),
    ("3113", ("sugar_confectionery", "sugar_confectionery_residuals_proxy", "naics_industry_proxy")),
    ("311412", ("prepared_food_processing", "mixed_prepared_food_residuals_proxy", "naics_industry_proxy")),
    ("311422", ("prepared_food_processing", "mixed_prepared_food_residuals_proxy", "naics_industry_proxy")),
    ("311911", ("prepared_food_processing", "mixed_prepared_food_residuals_proxy", "naics_industry_proxy")),
    ("311919", ("prepared_food_processing", "mixed_prepared_food_residuals_proxy", "naics_industry_proxy")),
    ("311941", ("prepared_food_processing", "mixed_prepared_food_residuals_proxy", "naics_industry_proxy")),
    ("311991", ("prepared_food_processing", "mixed_prepared_food_residuals_proxy", "naics_industry_proxy")),
]


def classify_naics(naics_code: str):
    """Classify an EFOM NAICS code using longest-prefix match. Unrecognized codes return unknown_waste_stream."""
    n = str(naics_code or "").strip()
    matches = [(pref, val) for pref, val in NAICS_RULES if n.startswith(pref)]
    if matches:
        matches.sort(key=lambda x: len(x[0]), reverse=True)
        return matches[0][1]
    if n.startswith("311") or n.startswith("3121"):
        return ("other_food_beverage", "unknown_waste_stream", "unclassified_naics_requires_audit")
    return None


def clean_str(s) -> Optional[str]:
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return None
    out = " ".join(str(s).split()).strip()
    return out or None


def norm_addr(s: Optional[str]) -> str:
    if not s:
        return ""
    t = s.lower().strip()
    t = re.sub(r"[.,#]", " ", t)
    t = re.sub(r"\b(suite|ste|unit|fl|floor|bldg|building)\b.*$", "", t)
    repl = {"street": "st", "avenue": "ave", "boulevard": "blvd", "drive": "dr",
            "road": "rd", "parkway": "pkwy", "highway": "hwy", "lane": "ln", "place": "pl",
            "north": "n", "south": "s", "east": "e", "west": "w"}
    toks = [repl.get(w, w) for w in t.split()]
    return " ".join(toks)


def agstar_site_hash(name: str, city: Optional[str], state: str) -> str:
    """Stable site hash shared between build_generators.py and build_upgraders.py."""
    return hashlib.sha1(f"{name}|{city or ''}|{state}".encode("utf-8")).hexdigest()[:10]


def infer_agstar_manure_from_biogas(
    animal_kind: str,
    biogas_cuft_per_day: Optional[float],
    codigestion: Optional[str],
    specs: dict,
) -> dict:
    """Back-calculate wet manure tonnes/yr from reported AgSTAR biogas when head counts are absent.

    Fixes P0-2:
    - If unquantified co-digestion is reported, refuses to attribute total biogas to manure alone.
    - Otherwise uses explicit 60F -> 0C Nm3 conversion and labels error direction as
      `indeterminate_bidirectional` (NOT a lower bound!).
    """
    fmap = {
        "dairy": "dairy_manure",
        "beef": "beef_cattle_manure",
        "swine": "swine_manure",
        "poultry": "poultry_manure",
    }
    if biogas_cuft_per_day is None or (isinstance(biogas_cuft_per_day, float) and math.isnan(biogas_cuft_per_day)):
        return {
            "inferred_wet_tonnes_per_year": None,
            "volume_basis": "missing_head_count_and_biogas_estimate",
            "error_direction": "unestimated",
            "codigestion_distorts_backcalc": bool(clean_str(codigestion)),
        }
    if clean_str(codigestion):
        return {
            "inferred_wet_tonnes_per_year": None,
            "volume_basis": "biogas_reported_with_unquantified_codigestion_cannot_backcalc_manure",
            "error_direction": "indeterminate_codigestion_present",
            "codigestion_distorts_backcalc": True,
        }
    feed_id = fmap[animal_kind]
    nm3_per_t = specs[feed_id]["derived_biogas_nm3_per_wet_tonne"]
    annual_nm3 = float(biogas_cuft_per_day) * NM3_0C_PER_SCF_60F * 365.0
    tonnes = round(annual_nm3 / nm3_per_t, 5)
    return {
        "inferred_wet_tonnes_per_year": tonnes,
        "volume_basis": (
            "back-calculated from AgSTAR biogas estimate (cu-ft/day @60F -> Nm3/yr @0C) / reference "
            "biogas yield; error direction is indeterminate_bidirectional (upward bias if unreported "
            "co-digestion or higher VS destruction; downward bias if partial manure bypass or low efficiency)"
        ),
        "error_direction": "indeterminate_bidirectional",
        "codigestion_distorts_backcalc": False,
    }


def build_efom():
    feats = read_json(RAW / "efom_food_mfg.geojson")["features"]
    rows = []
    dropped = {
        "raw_input_rows": len(feats),
        "no_estimate": 0,
        "excluded_naics": 0,
        "below_min_threshold_1000_short_tons": 0,
        "corporate_artifact_above_250k_short_tons": 0,
        "bad_geo_or_non_us51": 0,
        "merged_exact_address_naics6": 0,
    }

    for f in feats:
        p, g = f["properties"], f.get("geometry")
        lo = pd.to_numeric(p.get("ExcessFood"), errors="coerce")
        hi = pd.to_numeric(p.get("ExcessFo_1"), errors="coerce")
        if pd.isna(lo) or pd.isna(hi):
            dropped["no_estimate"] += 1
            continue
        cls = classify_naics(p.get("NAICS_Co_1"))
        if cls is None:
            dropped["excluded_naics"] += 1
            continue
        mid_short = (float(lo) + float(hi)) / 2.0
        if mid_short < MIN_SHORT_TONS_MID:
            dropped["below_min_threshold_1000_short_tons"] += 1
            continue
        if float(hi) > MAX_SHORT_TONS_HIGH:
            dropped["corporate_artifact_above_250k_short_tons"] += 1
            continue
        st = clean_str(p.get("State"))
        if not g or st not in STATES:
            dropped["bad_geo_or_non_us51"] += 1
            continue
        lon, lat = float(g["coordinates"][0]), float(g["coordinates"][1])
        if not in_us_bbox(lat, lon):
            dropped["bad_geo_or_non_us51"] += 1
            continue

        uid = f"EFOM-{p['UniqueID']}"
        addr = clean_str(p.get("Address"))
        city = clean_str(p.get("City"))
        naics6 = str(p.get("NAICS_Co_1")).strip()

        rows.append({
            "facility_id": uid,
            "site_id": None,  # assigned after auditable merge
            "name": clean_str(p["Name"]),
            "state_code": st,
            "county": clean_str(p.get("County")).title() if clean_str(p.get("County")) else None,
            "city": city,
            "address": addr,
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "facility_category": cls[0],
            "primary_feedstock_id": cls[1],
            "feedstock_classification_basis": cls[2],
            # P0-1 mass fields (original + normalized wet metric tonnes)
            "reported_mass_value": round(mid_short, 5),
            "reported_mass_unit": "short_tons_per_year",
            "reported_low_value": round(float(lo), 5),
            "reported_high_value": round(float(hi), 5),
            "estimated_generation_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(mid_short, "short_tons_per_year"),
            "estimated_generation_low_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(float(lo), "short_tons_per_year"),
            "estimated_generation_high_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(float(hi), "short_tons_per_year"),
            # P0-2 availability & commitment fields
            "collectible_wet_tonnes_per_year": None,
            "contracted_or_committed_wet_tonnes_per_year": None,
            "uncommitted_available_wet_tonnes_per_year": None,
            "feedstock_availability_status": "unverified_disposition",
            "source_project_status": None,
            "existing_digester_status": "unknown",
            "has_operating_digester": None,
            "reported_codigestion_feedstocks": None,
            "volume_basis": "EPA EFOM employee-based modeled excess-food estimate (short tons/yr midpoint normalized to wet metric tonnes/yr)",
            "volume_error_direction": "indeterminate_modeled_range",
            # NAICS & livestock species breakdown
            "naics_code": naics6,
            "naics_description": clean_str(p.get("NAICS_Code")),
            "is_multi_species_livestock": False,
            "dairy_head": None, "beef_head": None, "swine_head": None, "poultry_head": None,
            "dairy_manure_wet_tonnes_per_year": None, "beef_manure_wet_tonnes_per_year": None,
            "swine_manure_wet_tonnes_per_year": None, "poultry_manure_wet_tonnes_per_year": None,
            # P1-6 location provenance
            "location_confidence": "verified",
            "volume_confidence": "estimated",
            "location_precision": "geocoded_street_address",
            "location_uncertainty_km": 0.1,
            "location_uncertainty_basis": "epa_efom_geocoded_address_nominal_heuristic",
            "gazetteer_geoid": None,
            "gazetteer_matched_name": None,
            "gazetteer_match_method": "source_coordinates",
            "gazetteer_ambiguous_place": False,
            "gazetteer_candidate_geoids": None,
            # P1-5 site linkage & auditable merge
            "linked_upgrader_id": None,
            "merged_source_ids": uid,
            "merged_record_count": 1,
            "merge_rule_applied": "none",
            "data_source": EFOM_SRC,
            "confidence_level": "estimated",
            "_merge_key": f"{st}|{norm_addr(city)}|{norm_addr(addr)}|{naics6}" if addr else f"NOADDR|{uid}",
        })

    df = pd.DataFrame(rows)
    # Auditable merge: ONLY merge records sharing exact normalized (state, city, street_address, naics_6)
    merge_audit = []
    kept_rows = []
    for mk, grp in df.groupby("_merge_key", sort=True):
        grp_sorted = grp.sort_values(["estimated_generation_wet_tonnes_per_year", "facility_id"], ascending=[False, True])
        top = grp_sorted.iloc[0].to_dict()
        if len(grp_sorted) > 1:
            all_ids = sorted(grp_sorted["facility_id"].tolist())
            all_names = grp_sorted["name"].tolist()
            top["merged_source_ids"] = ";".join(all_ids)
            top["merged_record_count"] = len(all_ids)
            top["merge_rule_applied"] = "exact_norm_address_city_state_naics6"
            dropped["merged_exact_address_naics6"] += len(all_ids) - 1
            merge_audit.append({
                "canonical_facility_id": top["facility_id"],
                "merge_key": mk,
                "merged_source_ids": all_ids,
                "merged_source_names": all_names,
                "kept_wet_tonnes_per_year": top["estimated_generation_wet_tonnes_per_year"],
            })
        top["site_id"] = "SITE-" + top["facility_id"]
        del top["_merge_key"]
        kept_rows.append(top)

    out_df = pd.DataFrame(kept_rows)
    write_json(RAW / "efom_merge_audit.json", merge_audit)

    # Streams for EFOM (1 stream per facility)
    streams = [
        {
            "facility_id": r["facility_id"],
            "site_id": r["site_id"],
            "feedstock_id": r["primary_feedstock_id"],
            "estimated_generation_wet_tonnes_per_year": r["estimated_generation_wet_tonnes_per_year"],
            "stream_basis": r["feedstock_classification_basis"],
        }
        for r in kept_rows
    ]
    return out_df, streams, dropped


def build_agstar(specs: dict, raw_dir=RAW):
    a = pd.read_excel(raw_dir / "agstar.xlsx", sheet_name="Operational and Construction")
    a.columns = [c.strip() for c in a.columns]
    gz = Gazetteer(raw_dir=raw_dir)

    rows = []
    streams = []
    dropped = {
        "raw_input_rows": len(a),
        "research_project": 0,
        "no_head_count_or_backcalc_volume": 0,
        "no_location_match": 0,
        "non_us51_state": 0,
        "backcalc_rows_used": 0,
    }

    fmap = {
        "dairy": ("dairy_farm", "dairy_manure", "Dairy"),
        "beef": ("beef_farm", "beef_cattle_manure", "Cattle"),
        "swine": ("swine_farm", "swine_manure", "Swine"),
        "poultry": ("poultry_farm", "poultry_manure", "Poultry"),
    }

    for _, r in a.iterrows():
        if clean_str(r.get("Project Type")) == "Research":
            dropped["research_project"] += 1
            continue
        st = clean_str(r.get("State"))
        if st not in STATES:
            dropped["non_us51_state"] += 1
            continue

        heads = {}
        species_tonnes = {}
        for k, (_, fid_spec, col) in fmap.items():
            val = pd.to_numeric(r.get(col), errors="coerce")
            if pd.notna(val) and float(val) > 0:
                heads[k] = float(val)
                species_tonnes[k] = round(float(val) * specs[fid_spec]["manure_excretion_wet_tonnes_per_head_year"], 5)

        codig = clean_str(r.get("Co-Digestion"))
        error_dir = "indeterminate_excretion_factor_estimate"

        if species_tonnes:
            total_tonnes = round(sum(species_tonnes.values()), 5)
            basis = "AgSTAR animal head counts x ASABE D384.2 metric excretion factors (species-level retained)"
            is_multi = len(species_tonnes) > 1
            if is_multi:
                cat = "mixed_livestock_farm"
                prim_feed = "mixed_livestock_manure_blend"
                feed_basis = "agstar_multi_species_head_counts"
            else:
                only_k = next(iter(species_tonnes))
                cat = fmap[only_k][0]
                prim_feed = fmap[only_k][1]
                feed_basis = "agstar_single_species_head_count"
        else:
            # Back-calculation branch (exercised by fixture when head counts absent & biogas reported)
            t = str(r.get("Animal/Farm Type(s)") or "").lower()
            kind = "dairy" if "dairy" in t else "swine" if "swine" in t else "poultry" if ("poultry" in t or "broiler" in t) else "beef" if "cattle" in t else None
            bg = pd.to_numeric(r.get("Biogas Generation Estimate (cu-ft/day)"), errors="coerce")
            if kind is None or pd.isna(bg):
                dropped["no_head_count_or_backcalc_volume"] += 1
                continue
            bc = infer_agstar_manure_from_biogas(kind, float(bg), codig, specs)
            if bc["inferred_wet_tonnes_per_year"] is None:
                dropped["no_head_count_or_backcalc_volume"] += 1
                continue
            total_tonnes = bc["inferred_wet_tonnes_per_year"]
            basis = bc["volume_basis"]
            error_dir = bc["error_direction"]
            is_multi = False
            cat = fmap[kind][0]
            prim_feed = fmap[kind][1]
            feed_basis = "agstar_biogas_backcalc_unverified"
            species_tonnes = {kind: total_tonnes}
            dropped["backcalc_rows_used"] += 1

        city = clean_str(r.get("City"))
        county = clean_str(r.get("County"))
        loc = gz.locate(st, city, county)
        if loc is None:
            dropped["no_location_match"] += 1
            continue

        name = clean_str(r["Project Name"])
        sh = agstar_site_hash(name, city, st)
        fid = f"GEN-AGS-{sh}"
        sid = f"SITE-AGS-{sh}"

        src_status = clean_str(r.get("Status"))
        if src_status == "Operational":
            dig_status = "operational"
            has_op_dig = True
            avail_status = "committed_to_existing_digester"
        elif src_status == "Construction":
            dig_status = "under_construction"
            has_op_dig = False
            avail_status = "committed_to_under_construction_digester"
        else:
            dig_status = "unknown"
            has_op_dig = None
            avail_status = "unverified_disposition"

        rows.append({
            "facility_id": fid,
            "site_id": sid,
            "name": name,
            "state_code": st,
            "county": county,
            "city": city,
            "address": None,
            "lat": loc.lat,
            "lon": loc.lon,
            "facility_category": cat,
            "primary_feedstock_id": prim_feed,
            "feedstock_classification_basis": feed_basis,
            # P0-1 mass fields (native metric tonnes from ASABE D384.2)
            "reported_mass_value": total_tonnes,
            "reported_mass_unit": "metric_tonnes_per_year",
            "reported_low_value": None,
            "reported_high_value": None,
            "estimated_generation_wet_tonnes_per_year": normalize_mass_to_metric_tonnes(total_tonnes, "metric_tonnes_per_year"),
            "estimated_generation_low_wet_tonnes_per_year": None,
            "estimated_generation_high_wet_tonnes_per_year": None,
            # P0-2 availability & commitment
            "collectible_wet_tonnes_per_year": None,
            "contracted_or_committed_wet_tonnes_per_year": None,
            "uncommitted_available_wet_tonnes_per_year": None,
            "feedstock_availability_status": avail_status,
            "source_project_status": src_status,
            "existing_digester_status": dig_status,
            "has_operating_digester": has_op_dig,
            "reported_codigestion_feedstocks": codig,
            "volume_basis": basis,
            "volume_error_direction": error_dir,
            # NAICS & species breakdown
            "naics_code": None,
            "naics_description": None,
            "is_multi_species_livestock": is_multi,
            "dairy_head": int(heads["dairy"]) if "dairy" in heads else None,
            "beef_head": int(heads["beef"]) if "beef" in heads else None,
            "swine_head": int(heads["swine"]) if "swine" in heads else None,
            "poultry_head": int(heads["poultry"]) if "poultry" in heads else None,
            "dairy_manure_wet_tonnes_per_year": species_tonnes.get("dairy"),
            "beef_manure_wet_tonnes_per_year": species_tonnes.get("beef"),
            "swine_manure_wet_tonnes_per_year": species_tonnes.get("swine"),
            "poultry_manure_wet_tonnes_per_year": species_tonnes.get("poultry"),
            # P1-6 Gazetteer provenance
            "location_confidence": "estimated",
            "volume_confidence": "estimated",
            "location_precision": loc.location_precision,
            "location_uncertainty_km": loc.location_uncertainty_km,
            "location_uncertainty_basis": loc.location_uncertainty_basis,
            "gazetteer_geoid": loc.gazetteer_geoid,
            "gazetteer_matched_name": loc.gazetteer_matched_name,
            "gazetteer_match_method": loc.gazetteer_match_method,
            "gazetteer_ambiguous_place": loc.gazetteer_ambiguous_place,
            "gazetteer_candidate_geoids": ";".join(loc.gazetteer_candidate_geoids) if loc.gazetteer_ambiguous_place else None,
            # P1-5 site linkage
            "linked_upgrader_id": None,  # populated by build_sites.py
            "merged_source_ids": fid,
            "merged_record_count": 1,
            "merge_rule_applied": "none",
            "data_source": AGSTAR_SRC,
            "confidence_level": "estimated",
        })

        for sp_k, sp_t in sorted(species_tonnes.items()):
            streams.append({
                "facility_id": fid,
                "site_id": sid,
                "feedstock_id": fmap[sp_k][1],
                "estimated_generation_wet_tonnes_per_year": sp_t,
                "stream_basis": feed_basis,
            })

    out_df = pd.DataFrame(rows).drop_duplicates("facility_id")
    # Deduplicate streams if any duplicate AgSTAR project name occurred
    valid_ids = set(out_df["facility_id"])
    seen_s = set()
    clean_streams = []
    for s in streams:
        key = (s["facility_id"], s["feedstock_id"])
        if s["facility_id"] in valid_ids and key not in seen_s:
            seen_s.add(key)
            clean_streams.append(s)
    return out_df, clean_streams, dropped


def write_generators_outputs(df: pd.DataFrame, streams: list[dict], pkg):
    df = df.sort_values(["state_code", "facility_category", "facility_id"]).reset_index(drop=True)
    # Normalize pandas NaN -> None cleanly before writing BOTH CSV and GeoJSON
    records = []
    for rec in df.to_dict("records"):
        clean = {}
        for k, v in rec.items():
            if isinstance(v, float) and math.isnan(v):
                clean[k] = None
            else:
                clean[k] = v
        records.append(clean)

    # Write CSV with explicit UTF-8 and LF
    out_df = pd.DataFrame(records, columns=list(df.columns))
    for col in ("dairy_head", "beef_head", "swine_head", "poultry_head", "merged_record_count"):
        if col in out_df.columns:
            out_df[col] = out_df[col].astype("Int64")
    out_df.to_csv(pkg / "waste_generators.csv", index=False, encoding="utf-8", lineterminator="\n")

    feats = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": r,
        }
        for r in records
    ]
    write_json(
        pkg / "waste_generators.geojson",
        {"type": "FeatureCollection", "name": "waste_generators", "features": feats},
        compact=True,
    )

    streams_df = pd.DataFrame(streams).sort_values(["facility_id", "feedstock_id"]).reset_index(drop=True)
    streams_df.to_csv(pkg / "generator_feedstock_streams.csv", index=False, encoding="utf-8", lineterminator="\n")


def main():
    pkg = get_pkg_dir()
    specs = read_json(pkg / "feedstock_biogas_specs.json")
    e_df, e_streams, e_drop = build_efom()
    g_df, g_streams, g_drop = build_agstar(specs)

    df = pd.concat([e_df, g_df], ignore_index=True)
    assert df["primary_feedstock_id"].isin(specs).all(), "Unknown feedstock ID produced"
    assert df["facility_id"].is_unique, "Duplicate facility_id produced"

    write_generators_outputs(df, e_streams + g_streams, pkg)

    filter_log = {
        "efom": e_drop,
        "efom_kept": len(e_df),
        "agstar": g_drop,
        "agstar_kept": len(g_df),
        "total_generators": len(df),
        "total_feedstock_streams": len(e_streams) + len(g_streams),
    }
    write_json(RAW / "generator_filter_log.json", filter_log)
    print(f"waste_generators: {len(df)} (EFOM {len(e_df)}, AgSTAR {len(g_df)}), streams: {len(e_streams) + len(g_streams)}")
    print("EFOM stats:", e_drop)
    print("AgSTAR stats:", g_drop)


if __name__ == "__main__":
    main()
