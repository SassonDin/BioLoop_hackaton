"""Build biogas_economics_config.json. ALL values are ESTIMATED planning assumptions with units/ranges.
Every parameter is {value, unit, low, high, confidence_level, source} so the app can expose them as sliders.
"""
from common import PKG, write_json

SRC_CAPEX = ("Analyst synthesis of published ranges (EPA AgSTAR Project Development Handbook; public RNG project cost "
             "reports) and vendor-quoted ranges; NOT a citation of a single study - replace with project quotes")


def p(value, unit, low=None, high=None, source=SRC_CAPEX, note=None):
    d = {"value": value, "unit": unit, "confidence_level": "estimated", "source": source}
    if low is not None:
        d["low"], d["high"] = low, high
    if note:
        d["note"] = note
    return d


def build():
    cfg = {
        "_meta": {
            "currency": "USD (2024 real)",
            "confidence_level": "estimated",
            "warning": "Planning-grade assumptions for screening only. Replace with project quotes/market data before investment decisions.",
            "energy_conversions": {
                "mmbtu_per_m3_ch4_hhv": 0.03572, "mj_per_mmbtu": 1055.06,
                "scfm_per_mmscfd": 694.4, "m3_per_scf": 0.0283168,
                "gge_per_mmbtu": 8.77, "rins_per_mmbtu_rng": 11.727},
            "datacenter_waste_heat": {"supply_temp_C": 60, "return_temp_C": 40,
                                      "heat_price_usd_per_mwh_th": p(5.0, "USD/MWh_th", 0, 15,
                                                                      "Analyst assumption (low-grade waste heat, negotiated)")},
            "finance": {"discount_rate": p(0.08, "fraction/yr", 0.06, 0.12), "project_life_years": p(20, "years", 15, 25)},
        },
        "scenario_A_onsite_biogas_and_rng_upgrading": {
            "capex": {
                "digester_system_usd_per_mwth_biogas": p(2800000, "USD per MWth of raw-biogas energy (LHV)", 1800000, 4500000,
                                                         note="Digester, gas handling, heat exchangers, controls. 1 MWth of methane (LHV 35.8 MJ/m3) ~ 2,400 m3 CH4/day."),
                "upgrading_usd_per_scfm_raw_biogas": p(6000, "USD per SCFM raw-biogas inlet", 3500, 9000,
                                                       note="Membrane/PSA/amine incl. cleanup (H2S/siloxane). Higher at small (<500 SCFM) scale."),
                "pipeline_interconnect_usd_fixed": p(1500000, "USD per project", 800000, 3500000,
                                                      note="Utility interconnect, gas quality monitoring, compression; excludes lateral pipeline"),
                "gas_lateral_to_grid_usd_per_km": p(400000, "USD/km", 200000, 900000),
            },
            "opex": {
                "annual_opex_pct_of_capex": p(7.0, "% of total CAPEX per year", 5.0, 10.0),
                "parasitic_electricity_digester_kwh_per_m3_biogas": p(0.06, "kWh_e/m3 raw biogas", 0.03, 0.10),
                "parasitic_electricity_upgrading_kwh_per_m3_biogas": p(0.28, "kWh_e/m3 raw biogas", 0.20, 0.40),
                "electricity_price_usd_per_kwh": p(0.08, "USD/kWh_e", 0.05, 0.15),
            },
            "revenue": {
                "rng_commodity_price_usd_per_mmbtu": p(3.50, "USD/MMBtu", 2.5, 6.0, "Henry Hub-linked wholesale gas, analyst assumption"),
                "rin_d3_price_usd_per_rin": p(2.30, "USD/RIN", 1.5, 3.0, "EPA EMTS / market reports 2024 range (volatile)"),
                "rin_d5_price_usd_per_rin": p(1.10, "USD/RIN", 0.7, 1.5, "EPA EMTS / market reports 2024 range (volatile)"),
                "rins_per_mmbtu": p(11.727, "RIN/MMBtu RNG", source="EPA RFS equivalence value for CNG/LNG from biogas"),
                "rin_pathway_note": "D3 (cellulosic) for qualifying digester/landfill RNG; D5 (advanced) for non-cellulosic pathways. Use one, not both.",
                "ira_45z_clean_fuel_production_credit": {
                    "base_credit_usd_per_gge": p(1.00, "USD per gasoline-gallon-equivalent at emissions factor 1.0 (PWA wage multiplier met)", 0.20, 1.00,
                                                  "IRC section 45Z (as amended 2025); Treasury guidance - verify current status"),
                    "assumed_emissions_factor": p(0.8, "dimensionless (0 .. 1)", 0.0, 1.0,
                                                   note="Depends on CI from 45ZCF-GREET; credit scales with (50-CI)/50, capped by statute"),
                    "usd_per_mmbtu_effective": p(7.0, "USD/MMBtu", 0.0, 8.77, note="= 1.00 * 8.77 gge/MMBtu * 0.8; verify no stacking limits with other credits (e.g., ITC)"),
                },
                "state_clean_fuel_credits": "See us_state_biogas_policy.json -> clean_fuel_credit_usd_per_mmbtu",
                "digestate_liquid_usd_per_ton": p(3.0, "USD/ton wet", 0, 8, "Nutrient value at farm gate; USDA/university fertilizer-value studies (analyst synthesis)"),
                "digestate_solid_fiber_usd_per_ton": p(15.0, "USD/ton wet", 5, 30, "Bedding/compost market"),
                "digestate_solid_fraction": p(0.20, "fraction of digestate mass", 0.10, 0.35),
            },
        },
        "scenario_B_raw_biogas_to_external_upgrader": {
            "capex": {
                "digester_system_usd_per_mwth_biogas": p(2800000, "USD per MWth of raw-biogas energy (LHV)", 1800000, 4500000,
                                                         note="Same as scenario A digester; NO on-site upgrading capex"),
                "gas_cleanup_light_usd_per_scfm": p(900, "USD per SCFM", 500, 1500, note="Dehydration + H2S removal + blower for pipeline transfer"),
                "raw_biogas_pipeline_usd_per_km": p(250000, "USD/km", 120000, 600000, note="Low-pressure HDPE, trenching; terrain dependent"),
            },
            "opex": {
                "annual_opex_pct_of_capex": p(6.0, "% of CAPEX per year", 4.0, 9.0),
                "transfer_blower_kwh_per_m3_biogas": p(0.05, "kWh_e/m3 raw biogas", 0.02, 0.10),
            },
            "revenue": {
                "raw_biogas_transfer_price_usd_per_mmbtu": p(8.0, "USD/MMBtu raw biogas (CH4 energy basis)", 4.0, 12.0,
                                                              "Negotiated; upgrader keeps RIN/credits and pays a share. Analyst assumption"),
                "digestate_liquid_usd_per_ton": p(3.0, "USD/ton wet", 0, 8),
            },
            "max_pipeline_distance_km": p(15, "km", 5, 30, note="Beyond this, trucked CNG/virtual pipeline or on-site upgrading usually wins"),
        },
        "logistics": {
            "trucking_cost_usd_per_ton_km": p(0.12, "USD/ton-km", 0.07, 0.20, "ATRI operational cost reports / USDA AMS truck rate reports (analyst synthesis)"),
            "loading_fixed_cost_usd_per_ton": p(3.0, "USD/ton", 1.0, 6.0),
            "max_economical_haul_radius_km_default": p(50, "km", 20, 100),
            "max_economical_haul_radius_km_by_feedstock": {
                "dairy_manure": p(15, "km", 5, 30, note="Low energy density (~20 m3 CH4/t); mostly on-site/adjacent"),
                "swine_manure": p(10, "km", 3, 20, note="Very dilute"),
                "beef_cattle_manure": p(25, "km", 10, 40),
                "poultry_manure": p(40, "km", 15, 70),
                "dairy_processing_waste": p(80, "km", 30, 150),
                "meat_processing_waste": p(100, "km", 40, 200),
                "brewery_waste": p(60, "km", 25, 120),
                "fruit_veg_waste": p(60, "km", 25, 120),
                "food_processing_residuals": p(100, "km", 40, 200),
                "beverage_residuals": p(60, "km", 25, 120),
            },
            "tipping_fee_revenue": {
                "capture_fraction_of_state_landfill_fee": p(0.6, "fraction of avg_landfill_tipping_fee_usd_per_ton", 0.3, 0.9,
                                                              "Digester gate fees for food-industry residuals typically below landfill rates"),
                "applies_to_feedstocks": ["dairy_processing_waste", "meat_processing_waste", "brewery_waste",
                                          "fruit_veg_waste", "food_processing_residuals", "beverage_residuals"],
                "manure_tipping_fee_usd_per_ton": p(0.0, "USD/ton", 0, 0, note="Manure normally carries no gate fee"),
            },
        },
    }
    write_json(PKG / "biogas_economics_config.json", cfg)
    print("biogas_economics_config.json written")


if __name__ == "__main__":
    build()
