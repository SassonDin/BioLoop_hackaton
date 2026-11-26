"""Build feedstock_biogas_specs.json (engineering conversion table).

Fixes implemented:
- P0-1: All mass-based parameters explicitly normalized to WET METRIC TONNES (1,000 kg) and gas
  volumes explicitly anchored to Normal cubic meters (Nm3 at 0C, 101.325 kPa, dry).
- P0-4: Removes 3121 stillage catch-all. Clearly labels NAICS industry proxies (`is_industry_proxy=true`),
  separates winery/brewery/distillery/seafood/bakery/fats/sugar proxies, and adds first-class
  `unknown_waste_stream` (recommended_regime='unknown', nullable yields) and
  `mixed_livestock_manure_blend` (computed per-site from species breakdown, not single-species BMP).
- P1-8: Removes blanket `datacenter_water_compatibility` flags. Separates modeled feedstock
  PREHEATING demand from reactor TEMPERATURE MAINTENANCE (standing loss) demand, and treats the
  60C/40C loop strictly as a reference case evaluated via `thermal_screen.py`.
"""
from common import (
    CH4_DENSITY_KG_PER_NM3_0C,
    CH4_HHV_MMBTU_PER_NM3_0C,
    CH4_LHV_MMBTU_PER_NM3_0C,
    CO2_DENSITY_KG_PER_NM3_0C,
    get_pkg_dir,
    write_json,
)

CP_KJ_PER_KG_K = 4.0       # specific heat of slurry ~ water (conservative for TS <= 25%)
REF_INLET_TEMP_C = 10.0    # reference annual-average inlet temperature (override per site)
REF_AMBIENT_TEMP_C = 10.0  # reference annual-average ambient temperature (override per site)
# Standing tank heat loss coefficient: kWh_th per wet tonne per day of HRT per K of (T_reactor - T_ambient)
# Equivalent to ~0.015 kWh_th / (m3_reactor * day * K) for an insulated concrete/steel CSTR (U ~ 0.45 W/m2-K, A/V ~ 0.35 m2/m3).
REF_MAINT_LOSS_KWH_PER_T_DAY_K = 0.015

SRC_GEN = (
    "Literature-typical ranges: Angelidaki & Sanders 2004 (Rev. Environ. Sci. Biotechnol. 3:117); "
    "Labatut, Angenent & Scott 2011 (Bioresour. Technol. 102:2255); EPA AgSTAR Project Development "
    "Handbook; ASABE D384.2 (2005) manure production standard; Deublein & Steinhauser 'Biogas from "
    "Waste and Renewable Resources' (Wiley, 2008)."
)

# (display_name, is_proxy, TS%, VS% of TS, BMP Nm3_CH4/t_VS, regime, target_temp_C, HRT_days, CH4%, realization, extras, note)
FEEDSTOCK_DEFS = {
    "dairy_manure": (
        "Dairy cattle manure (scraped/flushed slurry)", False, 12.0, 80.0, 200.0,
        "mesophilic_37C", 37.0, 25.0, 58.0, 0.80,
        {"manure_excretion_wet_tonnes_per_head_year": 24.5, "head_basis": "milking+dry cow (ASABE D384.2 ~67 kg/day = 24.5 metric t/yr)"},
        "Standard mesophilic CSTR/plug-flow. Evaluate actual heat coupling via thermal_screen.py.",
    ),
    "swine_manure": (
        "Swine manure (grow-finish slurry/lagoon)", False, 6.0, 75.0, 300.0,
        "mesophilic_37C", 37.0, 25.0, 65.0, 0.80,
        {"manure_excretion_wet_tonnes_per_head_year": 1.9, "head_basis": "grow-finish pig (ASABE D384.2 ~5.2 kg/day = 1.9 metric t/yr)"},
        "Dilute slurry (high water) -> high preheat demand per tonne of volatile solids.",
    ),
    "beef_cattle_manure": (
        "Beef cattle / feedlot manure", False, 15.0, 80.0, 180.0,
        "mesophilic_37C", 37.0, 30.0, 57.0, 0.75,
        {"manure_excretion_wet_tonnes_per_head_year": 9.6, "head_basis": "feedlot steer ~454 kg (ASABE D384.2 ~26.3 kg/day = 9.6 metric t/yr)"},
        "Higher TS with grit/sand risk; may require dilution water (which increases preheat load).",
    ),
    "poultry_manure": (
        "Poultry (layer) manure", False, 25.0, 72.0, 250.0,
        "mesophilic_37C", 37.0, 30.0, 60.0, 0.75,
        {"manure_excretion_wet_tonnes_per_head_year": 0.047, "head_basis": "layer ~2 kg bird (ASABE D384.2; broilers ~0.024 metric t/yr)"},
        "High nitrogen/ammonia inhibition risk; requires dilution or co-digestion.",
    ),
    "dairy_processing_residuals_proxy": (
        "Dairy processing residuals proxy (whey, DAF sludge, cheese/milk waste)", True, 8.0, 90.0, 340.0,
        "mesophilic_37C", 37.0, 20.0, 62.0, 0.90, {},
        "NAICS 3115 industry proxy. Readily degradable; actual stream may be whey, wastewater, or already sent to animal feed.",
    ),
    "meat_poultry_processing_residuals_proxy": (
        "Meat & poultry processing residuals proxy (paunch, DAF, blood, fats)", True, 15.0, 88.0, 450.0,
        "mesophilic_37C", 37.0, 30.0, 65.0, 0.85, {},
        "NAICS 3116 industry proxy. High lipid/protein yield; LCFA/ammonia risk; pasteurization (70C/1h) if required exceeds 60C reference loop.",
    ),
    "seafood_processing_residuals_proxy": (
        "Seafood processing residuals proxy (offal, viscera, wash solids)", True, 20.0, 82.0, 400.0,
        "mesophilic_37C", 37.0, 30.0, 64.0, 0.80, {},
        "NAICS 311710 industry proxy. High protein/salinity/ammonia risk; typically co-digested with carbon-rich substrates.",
    ),
    "fruit_veg_processing_residuals_proxy": (
        "Fruit & vegetable processing residuals proxy (peels, pomace, culls)", True, 10.0, 90.0, 330.0,
        "mesophilic_37C", 37.0, 20.0, 58.0, 0.90, {},
        "NAICS 311411/311421/311423 industry proxy. Seasonal supply; rapid acidification risk.",
    ),
    "brewery_residuals_proxy": (
        "Brewery residuals proxy (spent grain, trub, yeast)", True, 22.0, 95.0, 300.0,
        "mesophilic_37C", 37.0, 25.0, 60.0, 0.85, {},
        "NAICS 312120 industry proxy. Many breweries already sell spent grain as livestock feed; verify uncommitted availability.",
    ),
    "winery_residuals_proxy": (
        "Winery residuals proxy (grape pomace, lees, process solids)", True, 28.0, 88.0, 260.0,
        "mesophilic_37C", 37.0, 25.0, 58.0, 0.80, {},
        "NAICS 312130 industry proxy. Highly seasonal (harvest crush); lignocellulosic pomace, mesophilic (NOT distillery stillage).",
    ),
    "distillery_stillage_proxy": (
        "Distillery stillage proxy (grain/ethanol stillage)", True, 8.0, 90.0, 350.0,
        "site_dependent_mesophilic_or_thermophilic", 37.0, 20.0, 60.0, 0.85, {},
        "NAICS 312140 industry proxy ONLY. Stillage may arrive hot or already be dried to DDGS; mesophilic 37C shown as conservative screening baseline, verify regime on site.",
    ),
    "bakery_grain_residuals_proxy": (
        "Bakery & grain milling residuals proxy (dough, starch, off-spec bread/flour)", True, 35.0, 92.0, 400.0,
        "mesophilic_37C", 37.0, 25.0, 58.0, 0.88, {},
        "NAICS 3112/3118 industry proxy. High dry-matter starch; often diverted to animal feed; requires water dilution in CSTR.",
    ),
    "fats_oils_refining_residuals_proxy": (
        "Fats & oils refining residuals proxy (soapstock, bleaching earth, FOG)", True, 30.0, 92.0, 650.0,
        "mesophilic_37C", 37.0, 30.0, 68.0, 0.80, {},
        "NAICS 311225 industry proxy. Co-digestion booster only (typically capped <=20-30% of VS load to avoid LCFA inhibition).",
    ),
    "sugar_confectionery_residuals_proxy": (
        "Sugar & confectionery residuals proxy (molasses, beet pulp, off-spec sugar)", True, 25.0, 92.0, 360.0,
        "mesophilic_37C", 37.0, 20.0, 56.0, 0.90, {},
        "NAICS 3113 industry proxy. Rapidly acidifying soluble carbohydrates; buffer pH or co-digest.",
    ),
    "mixed_prepared_food_residuals_proxy": (
        "Mixed prepared/specialty food residuals proxy (sauces, snacks, frozen meals)", True, 22.0, 88.0, 410.0,
        "mesophilic_37C", 37.0, 25.0, 62.0, 0.88, {},
        "NAICS 311412/311422/311911/311919/311941/311991 industry proxy. Depackaging frequently required.",
    ),
    "municipal_source_separated_organics_proxy": (
        "Municipal source-separated organics proxy (food scraps + yard trimmings)", True, 25.0, 82.0, 320.0,
        "mesophilic_37C", 37.0, 25.0, 60.0, 0.82, {},
        "Reference proxy for source-separated municipal organics (SS-OFMSW); actual yield depends heavily on yard-waste vs food-scrap share and contamination.",
    ),
}


def build():
    pkg = get_pkg_dir()
    out = {}

    for fid, (name, is_proxy, ts, vs, bmp, regime, t_react, hrt, ch4pct, real, extra, note) in FEEDSTOCK_DEFS.items():
        dt_feed = t_react - REF_INLET_TEMP_C
        dt_amb = t_react - REF_AMBIENT_TEMP_C
        preheat_kwh = round(CP_KJ_PER_KG_K * 1000.0 * dt_feed / 3600.0, 2)
        maint_kwh = round(REF_MAINT_LOSS_KWH_PER_T_DAY_K * hrt * dt_amb, 2)
        total_heat_kwh = round(preheat_kwh + maint_kwh, 2)

        vs_t = (ts / 100.0) * (vs / 100.0)
        ch4_nm3 = vs_t * bmp * real
        biogas_nm3 = ch4_nm3 / (ch4pct / 100.0)
        gas_mass_t = (ch4_nm3 * CH4_DENSITY_KG_PER_NM3_0C + (biogas_nm3 - ch4_nm3) * CO2_DENSITY_KG_PER_NM3_0C) / 1000.0

        out[fid] = {
            "display_name": name,
            "is_industry_proxy": is_proxy,
            "is_unclassified": False,
            "is_multi_species_blend": False,
            "mass_basis": "wet_metric_tonne",
            "gas_standard_conditions": "Nm3_at_0C_101.325kPa_dry",
            "total_solids_pct": ts,
            "volatile_solids_pct_of_ts": vs,
            "bmp_nm3_ch4_per_tonne_vs": bmp,
            "bmp_realization_factor": real,
            "methane_content_pct": ch4pct,
            "recommended_regime": regime,
            "target_reactor_temp_c": t_react,
            "hrt_days": hrt,
            "specific_heat_kj_per_kg_k": CP_KJ_PER_KG_K,
            "modeled_preheat_kwh_th_per_wet_tonne_ref": preheat_kwh,
            "modeled_maintenance_loss_kwh_th_per_wet_tonne_ref": maint_kwh,
            "modeled_total_heat_demand_kwh_th_per_wet_tonne_ref": total_heat_kwh,
            "thermal_demand_reference_assumptions": {
                "is_reference_climate_not_measured": True,
                "feed_inlet_temp_c": REF_INLET_TEMP_C,
                "ambient_temp_c": REF_AMBIENT_TEMP_C,
                "maint_loss_coeff_kwh_per_tonne_day_k": REF_MAINT_LOSS_KWH_PER_T_DAY_K,
                "evaluation_note": "Use scripts/thermal_screen.py with site-specific DC recoverable heat, supply/return temps, route loss, and HX approach.",
            },
            "reference_60c_40c_loop_note": (
                "Reference case only (60C supply / 40C return, 5K approach): preheating and reactor maintenance "
                "must be evaluated separately via thermal_screen.py; DC recoverable heat must be verified on site."
            ),
            "digestate_yield_tonne_per_wet_tonne": round(1.0 - gas_mass_t, 4),
            "derived_ch4_nm3_per_wet_tonne": round(ch4_nm3, 3),
            "derived_biogas_nm3_per_wet_tonne": round(biogas_nm3, 3),
            "derived_energy_mmbtu_ch4_hhv_per_wet_tonne": round(ch4_nm3 * CH4_HHV_MMBTU_PER_NM3_0C, 4),
            "derived_energy_mmbtu_ch4_lhv_per_wet_tonne": round(ch4_nm3 * CH4_LHV_MMBTU_PER_NM3_0C, 4),
            "design_note": note,
            **extra,
            "literature_source": SRC_GEN,
            "data_source": "Literature-typical engineering values (see literature_source); derived values computed in scripts/build_feedstocks.py",
            "confidence_level": "estimated",
        }

    # First-class unclassified entry (P0-4): prevents ambiguous NAICS (e.g. 312111 Soft Drink Mfg) from inheriting a wrong thermal/gas model
    out["unknown_waste_stream"] = {
        "display_name": "Unclassified organic waste stream (NAICS insufficient; site waste audit required)",
        "is_industry_proxy": False,
        "is_unclassified": True,
        "is_multi_species_blend": False,
        "mass_basis": "wet_metric_tonne",
        "gas_standard_conditions": "Nm3_at_0C_101.325kPa_dry",
        "total_solids_pct": None,
        "volatile_solids_pct_of_ts": None,
        "bmp_nm3_ch4_per_tonne_vs": None,
        "bmp_realization_factor": None,
        "methane_content_pct": None,
        "recommended_regime": "unknown",
        "target_reactor_temp_c": None,
        "hrt_days": None,
        "specific_heat_kj_per_kg_k": None,
        "modeled_preheat_kwh_th_per_wet_tonne_ref": None,
        "modeled_maintenance_loss_kwh_th_per_wet_tonne_ref": None,
        "modeled_total_heat_demand_kwh_th_per_wet_tonne_ref": None,
        "thermal_demand_reference_assumptions": None,
        "reference_60c_40c_loop_note": "Waste stream and thermal regime are unknown; cannot evaluate thermal coupling without a site waste characterization.",
        "digestate_yield_tonne_per_wet_tonne": None,
        "derived_ch4_nm3_per_wet_tonne": None,
        "derived_biogas_nm3_per_wet_tonne": None,
        "derived_energy_mmbtu_ch4_hhv_per_wet_tonne": None,
        "derived_energy_mmbtu_ch4_lhv_per_wet_tonne": None,
        "design_note": "Assigned when NAICS alone (e.g. 312111 Soft Drink Mfg, 311999 Misc Food, 311942 Spices) cannot identify waste composition or AD technology (slurry CSTR vs wastewater UASB/AnMBR).",
        "literature_source": "Not applicable (unclassified pending site waste audit)",
        "data_source": "Classification rule in scripts/build_generators.py",
        "confidence_level": "estimated",
    }

    # First-class multi-species livestock blend entry (P0-2): forces downstream queries to use per-species streams rather than dominant-species BMP
    out["mixed_livestock_manure_blend"] = {
        "display_name": "Mixed multi-species livestock manure (use site species breakdown / generator_feedstock_streams)",
        "is_industry_proxy": False,
        "is_unclassified": False,
        "is_multi_species_blend": True,
        "mass_basis": "wet_metric_tonne",
        "gas_standard_conditions": "Nm3_at_0C_101.325kPa_dry",
        "total_solids_pct": None,
        "volatile_solids_pct_of_ts": None,
        "bmp_nm3_ch4_per_tonne_vs": None,
        "bmp_realization_factor": None,
        "methane_content_pct": None,
        "recommended_regime": "mesophilic_37C",
        "target_reactor_temp_c": 37.0,
        "hrt_days": None,
        "specific_heat_kj_per_kg_k": CP_KJ_PER_KG_K,
        "modeled_preheat_kwh_th_per_wet_tonne_ref": round(CP_KJ_PER_KG_K * 1000.0 * (37.0 - REF_INLET_TEMP_C) / 3600.0, 2),
        "modeled_maintenance_loss_kwh_th_per_wet_tonne_ref": None,
        "modeled_total_heat_demand_kwh_th_per_wet_tonne_ref": None,
        "thermal_demand_reference_assumptions": {
            "is_reference_climate_not_measured": True,
            "evaluation_note": "Compute exact gas and maintenance heat from generator_feedstock_streams.csv (per-species wet metric tonnes).",
        },
        "reference_60c_40c_loop_note": "All constituent livestock manures are mesophilic (37C); compute species-weighted yields from generator_feedstock_streams.",
        "digestate_yield_tonne_per_wet_tonne": None,
        "derived_ch4_nm3_per_wet_tonne": None,
        "derived_biogas_nm3_per_wet_tonne": None,
        "derived_energy_mmbtu_ch4_hhv_per_wet_tonne": None,
        "derived_energy_mmbtu_ch4_lhv_per_wet_tonne": None,
        "design_note": "Site has >1 livestock species in AgSTAR. Single-feedstock yield columns are intentionally null so SQL/apps join generator_feedstock_streams instead of applying one species' BMP to total mass.",
        "literature_source": SRC_GEN,
        "data_source": "Multi-species aggregation rule in scripts/build_generators.py",
        "confidence_level": "estimated",
    }

    write_json(pkg / "feedstock_biogas_specs.json", out)
    print(f"feedstock_biogas_specs.json: {len(out)} feedstocks")
    return out


if __name__ == "__main__":
    build()
