"""Build feedstock_biogas_specs.json (engineering conversion table).

Values are literature-typical mid-range figures (flagged `estimated`; they are NOT measured at
any specific facility). Derived columns are computed here so they stay internally consistent.
"""
from common import PKG, write_json

CP_KJ_PER_KG_K = 4.0          # specific heat of slurry ~ water (conservative for TS<25%)
INLET_TEMP_C = 10.0           # design annual-average feedstock inlet temperature (assumption)
HEAT_LOSS_FACTOR = 1.25       # +25% for reactor/pipe/ambient losses (insulated tank, temperate US)
CH4_KG_PER_M3, CO2_KG_PER_M3 = 0.717, 1.977

SRC_GEN = ("Typical ranges: Angelidaki & Sanders 2004 (Rev. Environ. Sci. Biotechnol. 3:117); "
           "Labatut, Angenent & Scott 2011 (Bioresour. Technol. 102:2255) ; EPA AgSTAR Project Development Handbook & EPA anaerobic-digestion-of-food-waste guidance; "
           "ASABE D384.2 (2005) manure production standard; Deublein & Steinhauser 'Biogas from Waste "
           "and Renewable Resources' (Wiley, 2008)")

# id: (name, TS%, VS% of TS, BMP m3CH4/t VS, regime, HRT d, CH4 %, realization factor, extras, note)
F = {
    "dairy_manure": ("Dairy cattle manure (scraped/flushed slurry)", 12, 80, 200, "mesophilic_37C", 25, 58, 0.80,
                     {"manure_excretion_ton_per_head_year": 24.5, "head_basis": "milking+dry cow (ASABE D384.2 ~150 lb/day)"},
                     "Standard mesophilic CSTR/plug-flow. Low heat demand; fully compatible with 60C/40C data-center loop."),
    "swine_manure": ("Swine manure (grow-finish slurry/lagoon)", 6, 75, 300, "mesophilic_37C", 25, 65, 0.80,
                     {"manure_excretion_ton_per_head_year": 1.9, "head_basis": "grow-finish pig (ASABE D384.2); sows are higher"},
                     "Dilute feed (high water) means high heat demand per ton of solids; covered lagoon common. "
                     "Compatible with 60C loop."),
    "beef_cattle_manure": ("Beef cattle / feedlot manure", 15, 80, 180, "mesophilic_37C", 30, 57, 0.75,
                           {"manure_excretion_ton_per_head_year": 9.6, "head_basis": "feedlot steer ~454 kg (ASABE D384.2)"},
                           "Higher TS, sand/soil contamination risk; may need dilution. Compatible with 60C loop."),
    "poultry_manure": ("Poultry (layer) manure", 25, 72, 250, "mesophilic_37C", 30, 60, 0.75,
                       {"manure_excretion_ton_per_head_year": 0.047, "head_basis": "layer ~2 kg bird (ASABE D384.2); broilers ~0.024"},
                       "Ammonia inhibition risk at high TS; run mesophilic with ammonia management. Compatible with 60C loop."),
    "dairy_processing_waste": ("Dairy processing residuals (whey, DAF sludge, cheese/milk waste)", 8, 90, 340, "mesophilic_37C", 20, 62, 0.90,
                               {}, "Readily degradable, acidification risk; buffer pH. Compatible with 60C loop."),
    "meat_processing_waste": ("Slaughterhouse / meat & poultry processing residuals (paunch, DAF, blood, fats)", 15, 88, 450, "mesophilic_37C", 30, 65, 0.85,
                              {}, "High lipid/protein yield but LCFA and ammonia inhibition risk; co-digest with manure. "
                                  "Compatible with 60C loop; any pasteurization step (70C/1h) is NOT met by 60C water alone."),
    "brewery_waste": ("Brewery residuals (spent grain, yeast, wastewater sludge)", 22, 95, 300, "mesophilic_37C", 25, 60, 0.85,
                      {}, "Spent grain is lignocellulosic, slower hydrolysis. Compatible with 60C loop."),
    "fruit_veg_waste": ("Fruit & vegetable processing residuals", 10, 90, 330, "mesophilic_37C", 20, 58, 0.90,
                        {}, "Fast acidification; seasonal supply; keep OLR moderate. Compatible with 60C loop."),
    "food_processing_residuals": ("Mixed food-processing residuals (bakery, snack, grain, sugar, confectionery, other)", 25, 88, 420, "mesophilic_37C", 25, 62, 0.90,
                                  {}, "High energy density; packaging contamination must be removed. Compatible with 60C loop."),
    "beverage_residuals": ("Beverage/distillery/winery residuals (stillage, pomace, soft-drink waste)", 8, 90, 350, "thermophilic_55C", 12, 60, 0.85,
                           {}, "Stillage often arrives hot and is typically run thermophilic. A 60C supply with 40C return leaves only "
                               "~3-5 K approach at 55C: needs heat-pump boost or a feed pre-heat-only configuration."),
}


def build():
    out = {}
    for fid, (name, ts, vs, bmp, regime, hrt, ch4pct, real, extra, note) in F.items():
        t_react = 37.0 if regime == "mesophilic_37C" else 55.0
        dT = t_react - INLET_TEMP_C
        heat = round(CP_KJ_PER_KG_K * 1000 * dT / 3600 * HEAT_LOSS_FACTOR, 1)  # kWh_th/t wet
        vs_t = ts / 100 * vs / 100                                    # t VS per t wet
        ch4_max = vs_t * bmp                                          # m3 CH4 / t wet (lab BMP)
        ch4 = ch4_max * real                                          # expected field yield
        biogas = ch4 / (ch4pct / 100)
        gas_mass_t = (ch4 * CH4_KG_PER_M3 + (biogas - ch4) * CO2_KG_PER_M3) / 1000
        if regime == "mesophilic_37C":
            compat = "direct_use"
            compat_note = ("60C supply vs 37C reactor: 23K approach, 20K loop dT available -> direct heat exchanger, "
                           "no heat pump needed.")
        else:
            compat = "marginal_needs_heat_pump_boost"
            compat_note = ("60C supply vs 55C reactor: only ~5K approach; returning 40C water is not achievable by direct "
                           "exchange. Use for feed pre-heating (to ~50C) + heat pump / auxiliary boiler for the last step.")
        out[fid] = {
            "display_name": name,
            "total_solids_pct": ts,
            "volatile_solids_pct_of_ts": vs,
            "bmp_m3_ch4_per_ton_vs": bmp,
            "recommended_regime": regime,
            "thermal_demand_kwh_th_per_ton_wet": heat,
            "thermal_demand_assumptions": {
                "feed_inlet_temp_C": INLET_TEMP_C, "reactor_temp_C": t_react,
                "specific_heat_kj_per_kg_K": CP_KJ_PER_KG_K, "heat_loss_factor": HEAT_LOSS_FACTOR},
            "datacenter_water_compatibility": compat,
            "datacenter_water_note": compat_note + " Data-center loop assumed 60C supply / 40C return.",
            "hrt_days": hrt,
            "digestate_yield_ton_per_ton_wet": round(1 - gas_mass_t, 3),
            "methane_content_pct": ch4pct,
            "bmp_realization_factor": real,
            "derived_ch4_m3_per_ton_wet": round(ch4, 2),
            "derived_biogas_m3_per_ton_wet": round(biogas, 2),
            "derived_energy_mmbtu_ch4_hhv_per_ton_wet": round(ch4 * 0.03572, 3),  # 37.7 MJ/m3 HHV
            "design_note": note,
            **extra,
            "literature_source": SRC_GEN,
            "data_source": "Literature-typical engineering values (see literature_source); derived columns calculated in scripts/build_feedstocks.py",
            "confidence_level": "estimated",
        }
    write_json(PKG / "feedstock_biogas_specs.json", out)
    print(f"feedstock_biogas_specs.json: {len(out)} feedstocks")
    return out


if __name__ == "__main__":
    build()
