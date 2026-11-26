"""Build biogas_economics_config.json (auditable 2026 real USD base economics).

Fixes implemented (P2-9 & P0-1):
- Reconciles 2024 real USD literature ranges to BioLoop's 2026 real USD base year via explicit,
  transparent escalation factors (`source_value_2024_usd` + `escalation_factor_2024_to_2026` -> `value`).
- Declares `mass_basis`, `gas_condition_basis`, and `heating_value_basis` (HHV/LHV) on EVERY input.
- Keeps confirmed zero at-gate waste purchase price (`0.0 USD/wet tonne`) strictly separate from
  hauling, loading/handling, and digestate disposal costs.
- Defaults tipping fees, digestate sales, and policy credits (RINs, 45Z, state LCFS/CFS) to
  UNCONFIRMED (`enabled_by_default = False`, `confirmation_status = 'unconfirmed_requires_evidence'`).
- Gates Scenario B raw-biogas sales (`requires_confirmed_offtake_basis = True`, `enabled_by_default = False`).
- Explicitly documents what percentage-based fixed O&M covers (`includes` vs `excludes`) so parasitic
  electricity and labor are NEVER double-counted.
"""
from common import (
    CH4_HHV_MJ_PER_NM3_0C,
    CH4_HHV_MMBTU_PER_NM3_0C,
    CH4_LHV_MJ_PER_NM3_0C,
    CH4_LHV_MMBTU_PER_NM3_0C,
    MJ_PER_MMBTU,
    NM3_0C_PER_SCF_60F,
    SCFM_PER_MMSCFD,
    SHORT_TON_TO_METRIC_TONNE,
    SM3_60F_PER_SCF_60F,
    get_pkg_dir,
    write_json,
)

# Transparent 2024 -> 2026 real USD escalation factors (illustrative US CPI/producer-price adjustment ~2.7%/yr compounded 2 yrs = 1.055)
ESCALATION_2024_TO_2026_GENERAL = 1.055
ESCALATION_2024_TO_2026_CAPEX = 1.060

SRC_CAPEX = (
    "Analyst synthesis of published ranges (EPA AgSTAR Project Development Handbook; public RNG cost "
    "studies) and vendor-quoted ranges (2024 real USD escalated to 2026 real USD); replace with project quotes."
)


def money_param(
    val_2024: float,
    unit: str,
    *,
    low_2024: float = None,
    high_2024: float = None,
    esc: float = ESCALATION_2024_TO_2026_GENERAL,
    mass_basis: str = "not_applicable",
    gas_condition_basis: str = "not_applicable",
    heating_value_basis: str = "not_applicable",
    enabled_by_default: bool = True,
    confirmation_status: str = "estimated_screening_default",
    source: str = SRC_CAPEX,
    note: str = None,
    extra: dict = None,
) -> dict:
    d = {
        "value": round(val_2024 * esc, 4),
        "unit": unit,
        "currency": "USD",
        "base_year": 2026,
        "source_value_2024_usd": val_2024,
        "escalation_factor_2024_to_2026": esc,
        "mass_basis": mass_basis,
        "gas_condition_basis": gas_condition_basis,
        "heating_value_basis": heating_value_basis,
        "enabled_by_default": enabled_by_default,
        "confirmation_status": confirmation_status,
        "confidence_level": "estimated",
        "source": source,
    }
    if low_2024 is not None and high_2024 is not None:
        d["low"] = round(low_2024 * esc, 4)
        d["high"] = round(high_2024 * esc, 4)
        d["source_low_2024_usd"] = low_2024
        d["source_high_2024_usd"] = high_2024
    if note:
        d["note"] = note
    if extra:
        d.update(extra)
    return d


def phys_param(
    val: float,
    unit: str,
    *,
    low: float = None,
    high: float = None,
    mass_basis: str = "not_applicable",
    gas_condition_basis: str = "not_applicable",
    heating_value_basis: str = "not_applicable",
    enabled_by_default: bool = True,
    confirmation_status: str = "estimated_screening_default",
    source: str = SRC_CAPEX,
    note: str = None,
    extra: dict = None,
) -> dict:
    d = {
        "value": val,
        "unit": unit,
        "mass_basis": mass_basis,
        "gas_condition_basis": gas_condition_basis,
        "heating_value_basis": heating_value_basis,
        "enabled_by_default": enabled_by_default,
        "confirmation_status": confirmation_status,
        "confidence_level": "estimated",
        "source": source,
    }
    if low is not None and high is not None:
        d["low"] = low
        d["high"] = high
    if note:
        d["note"] = note
    if extra:
        d.update(extra)
    return d


def build():
    pkg = get_pkg_dir()
    cfg = {
        "_meta": {
            "currency": "USD (2026 real)",
            "package_base_year": 2026,
            "source_reference_year": 2024,
            "escalation_factors_2024_to_2026": {
                "general_cpi_proxy": ESCALATION_2024_TO_2026_GENERAL,
                "industrial_capex_proxy": ESCALATION_2024_TO_2026_CAPEX,
                "note": "Explicitly reconciles 2024 real USD literature ranges to BioLoop's 2026 real USD base year; every monetary input preserves source_value_2024_usd.",
            },
            "confidence_level": "estimated",
            "warning": "Screening-grade assumptions only. Unconfirmed revenue streams (tipping fees, digestate sales, RINs, 45Z, state LCFS/CFS) default to enabled_by_default=false.",
            "standard_conditions": {
                "mass_basis": "wet_metric_tonne (1,000 kg as-received wet mass)",
                "short_ton_to_metric_tonne": SHORT_TON_TO_METRIC_TONNE,
                "normal_cubic_meter_Nm3": "0 C (273.15 K), 101.325 kPa, dry gas",
                "us_standard_cubic_foot_scf": "60 F (15.56 C), 14.696 psia (101.325 kPa), dry gas",
                "ch4_hhv_mj_per_nm3_0c": CH4_HHV_MJ_PER_NM3_0C,
                "ch4_lhv_mj_per_nm3_0c": CH4_LHV_MJ_PER_NM3_0C,
                "ch4_hhv_mmbtu_per_nm3_0c": round(CH4_HHV_MMBTU_PER_NM3_0C, 6),
                "ch4_lhv_mmbtu_per_nm3_0c": round(CH4_LHV_MMBTU_PER_NM3_0C, 6),
                "mj_per_mmbtu": MJ_PER_MMBTU,
                "nm3_0c_per_scf_60f": NM3_0C_PER_SCF_60F,
                "sm3_60f_per_scf_60f": SM3_60F_PER_SCF_60F,
                "scfm_per_mmscfd": round(SCFM_PER_MMSCFD, 4),
                "gge_per_mmbtu_hhv": 8.77,
                "rins_per_mmbtu_rng_hhv": 11.727,
            },
            "reference_datacenter_waste_heat_loop": {
                "is_reference_case_only": True,
                "supply_temp_c": 60.0,
                "max_return_temp_c": 40.0,
                "heat_transfer_price_usd_per_mwh_th": money_param(
                    5.0, "USD/MWh_th", low_2024=0.0, high_2024=15.0,
                    heating_value_basis="thermal_enthalpy",
                    source="Analyst assumption (negotiated waste-heat transfer tariff; $0 if co-owned).",
                ),
            },
            "finance": {
                "discount_rate": phys_param(0.08, "fraction/yr", low=0.06, high=0.12, source="Screening WACC assumption"),
                "project_life_years": phys_param(20, "years", low=15, high=25, source="Standard AD/RNG asset life"),
            },
        },
        "feedstock_acquisition_and_logistics": {
            "at_gate_feedstock_purchase_price_usd_per_wet_tonne": money_param(
                0.0, "USD/wet_metric_tonne", low_2024=0.0, high_2024=0.0, esc=1.0,
                mass_basis="wet_metric_tonne",
                enabled_by_default=True,
                confirmation_status="confirmed_zero_at_gate_waste_price_assumption",
                source="Confirmed BioLoop baseline convention: organic waste is not purchased at the generator gate ($0/t), kept strictly separate from hauling, handling, and disposal.",
            ),
            "trucking_hauling_cost_usd_per_wet_tonne_km": money_param(
                0.132, "USD/(wet_metric_tonne*km)", low_2024=0.077, high_2024=0.220,
                mass_basis="wet_metric_tonne",
                source="ATRI operational cost reports / USDA AMS truck rates (~$0.12/short_ton-km = $0.132/metric_tonne-km in 2024 USD, escalated to 2026).",
            ),
            "loading_and_receiving_handling_cost_usd_per_wet_tonne": money_param(
                3.31, "USD/wet_metric_tonne", low_2024=1.10, high_2024=6.61,
                mass_basis="wet_metric_tonne",
                source="Analyst synthesis (~$3/short ton = $3.31/metric tonne in 2024 USD; excludes heavy depackaging).",
            ),
            "digestate_disposal_or_land_application_cost_usd_per_wet_tonne": money_param(
                5.0, "USD/wet_metric_tonne_digestate", low_2024=0.0, high_2024=20.0,
                mass_basis="wet_metric_tonne",
                enabled_by_default=True,
                source="Conservative default handling/land-application cost when no confirmed digestate buyer exists.",
            ),
            "max_economical_haul_radius_km_default": phys_param(50, "km", low=20, high=100, source="Screening heuristic (route km)"),
            "max_economical_haul_radius_km_by_feedstock": {
                "dairy_manure": phys_param(15, "km", low=5, high=30, note="Low energy density; typically on-site/adjacent"),
                "swine_manure": phys_param(10, "km", low=3, high=20, note="Very dilute slurry"),
                "beef_cattle_manure": phys_param(25, "km", low=10, high=40),
                "poultry_manure": phys_param(40, "km", low=15, high=70),
                "dairy_processing_residuals_proxy": phys_param(80, "km", low=30, high=150),
                "meat_poultry_processing_residuals_proxy": phys_param(100, "km", low=40, high=200),
                "seafood_processing_residuals_proxy": phys_param(80, "km", low=30, high=150),
                "fruit_veg_processing_residuals_proxy": phys_param(60, "km", low=25, high=120),
                "brewery_residuals_proxy": phys_param(60, "km", low=25, high=120),
                "winery_residuals_proxy": phys_param(60, "km", low=25, high=120),
                "distillery_stillage_proxy": phys_param(60, "km", low=25, high=120),
                "bakery_grain_residuals_proxy": phys_param(100, "km", low=40, high=200),
                "fats_oils_refining_residuals_proxy": phys_param(150, "km", low=60, high=250),
                "sugar_confectionery_residuals_proxy": phys_param(80, "km", low=30, high=150),
                "mixed_prepared_food_residuals_proxy": phys_param(100, "km", low=40, high=200),
                "municipal_source_separated_organics_proxy": phys_param(60, "km", low=20, high=100),
            },
        },
        "scenario_A_onsite_biogas_and_rng_upgrading": {
            "enabled_by_default": True,
            "capex": {
                "digester_system_usd_per_mwth_biogas_lhv": money_param(
                    2_800_000, "USD/MWth_raw_biogas_LHV", low_2024=1_800_000, high_2024=4_500_000,
                    esc=ESCALATION_2024_TO_2026_CAPEX,
                    gas_condition_basis="Nm3_at_0C_101.325kPa_dry",
                    heating_value_basis="LHV",
                    note="Digester tanks, mixing, gas handling, heat exchangers, controls. 1 MWth LHV CH4 = 2,413 Nm3 CH4/day.",
                ),
                "upgrading_usd_per_scfm_raw_biogas": money_param(
                    6_000, "USD/SCFM_raw_biogas_inlet", low_2024=3_500, high_2024=9_000,
                    esc=ESCALATION_2024_TO_2026_CAPEX,
                    gas_condition_basis="scf_at_60F_14.696psia_dry",
                    heating_value_basis="not_applicable",
                    note="Membrane/PSA/amine + H2S/siloxane cleanup. Unit cost rises steeply below 500 SCFM.",
                ),
                "pipeline_interconnect_usd_fixed": money_param(
                    1_500_000, "USD/project", low_2024=800_000, high_2024=3_500_000,
                    esc=ESCALATION_2024_TO_2026_CAPEX,
                    note="Utility interconnect, gas quality monitoring, compression; excludes lateral pipeline.",
                ),
                "gas_lateral_to_grid_usd_per_km": money_param(
                    400_000, "USD/km", low_2024=200_000, high_2024=900_000,
                    esc=ESCALATION_2024_TO_2026_CAPEX,
                ),
            },
            "opex": {
                "non_energy_fixed_om_pct_of_capex": phys_param(
                    4.0, "% of total CAPEX/year", low=2.5, high=6.0,
                    source="Decomposed fixed O&M (excluding electricity & fuel) to prevent double-counting with parasitic power.",
                    extra={
                        "includes": [
                            "plant_operating_labor",
                            "routine_mechanical_and_electrical_maintenance",
                            "upgrading_media_and_membrane_replacement_reserve",
                            "insurance_permitting_and_site_admin",
                        ],
                        "excludes": [
                            "parasitic_electricity (modeled separately below)",
                            "auxiliary_heating_fuel",
                            "feedstock_hauling_and_handling",
                            "digestate_hauling_or_disposal",
                        ],
                        "double_counting_guard": "DO NOT add a separate plant-labor line item on top of non_energy_fixed_om_pct_of_capex; DO add parasitic_electricity.",
                    },
                ),
                "parasitic_electricity_digester_kwh_per_nm3_raw_biogas": phys_param(
                    0.06, "kWh_e/Nm3_raw_biogas", low=0.03, high=0.10,
                    gas_condition_basis="Nm3_at_0C_101.325kPa_dry",
                    extra={"accounting_rule": "additive_to_non_energy_fixed_om_pct_of_capex"},
                ),
                "parasitic_electricity_upgrading_kwh_per_nm3_raw_biogas": phys_param(
                    0.28, "kWh_e/Nm3_raw_biogas", low=0.20, high=0.40,
                    gas_condition_basis="Nm3_at_0C_101.325kPa_dry",
                    extra={"accounting_rule": "additive_to_non_energy_fixed_om_pct_of_capex"},
                ),
                "electricity_price_usd_per_kwh": money_param(
                    0.08, "USD/kWh_e", low_2024=0.05, high_2024=0.15,
                    source="EIA industrial electricity average range (2024 USD escalated to 2026).",
                ),
            },
            "base_revenue_enabled_by_default": {
                "rng_commodity_price_usd_per_mmbtu_hhv": money_param(
                    3.50, "USD/MMBtu_HHV", low_2024=2.50, high_2024=6.00,
                    gas_condition_basis="scf_at_60F_14.696psia_dry",
                    heating_value_basis="HHV",
                    enabled_by_default=True,
                    confirmation_status="base_commodity_screening_assumption",
                    source="Henry Hub-linked wholesale natural gas commodity reference.",
                ),
            },
            "unconfirmed_upside_revenues_disabled_by_default": {
                "tipping_fee_capture_fraction_of_state_landfill_fee": phys_param(
                    0.60, "fraction of state avg_landfill_tipping_fee_usd_per_metric_tonne", low=0.30, high=0.90,
                    mass_basis="wet_metric_tonne",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_local_contract_evidence",
                    source="Illustrative gate-fee capture for food-industry residuals only (manure = $0); disabled by default until evidenced.",
                ),
                "digestate_liquid_sale_price_usd_per_wet_tonne": money_param(
                    3.31, "USD/wet_metric_tonne", low_2024=0.0, high_2024=8.82,
                    mass_basis="wet_metric_tonne",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_offtake_agreement",
                    source="Illustrative nutrient value; disabled by default (use disposal cost in logistics unless buyer verified).",
                ),
                "digestate_solid_fiber_sale_price_usd_per_wet_tonne": money_param(
                    16.53, "USD/wet_metric_tonne", low_2024=5.51, high_2024=33.07,
                    mass_basis="wet_metric_tonne",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_offtake_agreement",
                    source="Illustrative bedding/compost value; disabled by default.",
                ),
                "digestate_solid_fraction": phys_param(
                    0.20, "fraction of wet digestate mass", low=0.10, high=0.35,
                    mass_basis="wet_metric_tonne",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_offtake_agreement",
                ),
                "rin_d3_price_usd_per_rin": money_param(
                    2.30, "USD/RIN", low_2024=1.50, high_2024=3.00,
                    heating_value_basis="HHV",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_epa_rfs_pathway",
                    source="EPA EMTS D3 cellulosic RIN illustrative range (volatile); mutually exclusive with D5.",
                ),
                "rin_d5_price_usd_per_rin": money_param(
                    1.10, "USD/RIN", low_2024=0.70, high_2024=1.50,
                    heating_value_basis="HHV",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_epa_rfs_pathway",
                    source="EPA EMTS D5 advanced biofuel RIN illustrative range (volatile); mutually exclusive with D3.",
                ),
                "ira_45z_clean_fuel_production_credit_usd_per_mmbtu_hhv": money_param(
                    7.00, "USD/MMBtu_HHV", low_2024=0.0, high_2024=8.77, esc=1.0,
                    heating_value_basis="HHV",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_45zcf_greet_ci_and_statutory_check",
                    source="IRC § 45Z illustrative effective credit ($1.00/GGE * 8.77 GGE/MMBtu * 0.8 emissions factor); statutory expiration/amendments and prevailing-wage rules must be verified.",
                ),
                "state_clean_fuel_credits": {
                    "enabled_by_default": False,
                    "confirmation_status": "unconfirmed_requires_certified_state_pathway",
                    "reference": "us_state_biogas_policy.json -> clean_fuel_standard_program.illustrative_*_usd_per_mmbtu_hhv",
                },
            },
        },
        "scenario_B_raw_biogas_to_external_upgrader": {
            "enabled_by_default": False,
            "requires_confirmed_offtake_basis": True,
            "gating_rule": (
                "Scenario B CANNOT be enabled solely from proximity to an LMOP/AgSTAR upgrader lead. "
                "Requires either upgrader.scenario_b_eligible == true (operating + confirmed third-party acceptance + verified spare capacity) "
                "or an explicit user-supplied bilateral raw-biogas offtake term sheet."
            ),
            "capex": {
                "digester_system_usd_per_mwth_biogas_lhv": money_param(
                    2_800_000, "USD/MWth_raw_biogas_LHV", low_2024=1_800_000, high_2024=4_500_000,
                    esc=ESCALATION_2024_TO_2026_CAPEX,
                    gas_condition_basis="Nm3_at_0C_101.325kPa_dry",
                    heating_value_basis="LHV",
                    note="Digester only; excludes on-site RNG upgrading.",
                ),
                "gas_cleanup_light_usd_per_scfm": money_param(
                    900, "USD/SCFM_raw_biogas", low_2024=500, high_2024=1_500,
                    esc=ESCALATION_2024_TO_2026_CAPEX,
                    gas_condition_basis="scf_at_60F_14.696psia_dry",
                    note="Dehydration + H2S scrubbing + transfer blower.",
                ),
                "raw_biogas_pipeline_usd_per_km": money_param(
                    250_000, "USD/km", low_2024=120_000, high_2024=600_000,
                    esc=ESCALATION_2024_TO_2026_CAPEX,
                    note="Low-pressure HDPE pipeline; right-of-way and terrain dependent.",
                ),
            },
            "opex": {
                "non_energy_fixed_om_pct_of_capex": phys_param(
                    3.5, "% of total CAPEX/year", low=2.0, high=5.5,
                    source="Decomposed fixed O&M (includes labor/maintenance/insurance; excludes transfer blower electricity).",
                    extra={
                        "includes": ["plant_operating_labor", "routine_maintenance", "insurance_and_admin"],
                        "excludes": ["transfer_blower_electricity", "feedstock_hauling", "digestate_disposal"],
                    },
                ),
                "transfer_blower_kwh_per_nm3_raw_biogas": phys_param(
                    0.05, "kWh_e/Nm3_raw_biogas", low=0.02, high=0.10,
                    gas_condition_basis="Nm3_at_0C_101.325kPa_dry",
                    extra={"accounting_rule": "additive_to_non_energy_fixed_om_pct_of_capex"},
                ),
            },
            "revenue": {
                "raw_biogas_transfer_price_usd_per_mmbtu_hhv": money_param(
                    8.00, "USD/MMBtu_HHV_raw_biogas_CH4_basis", low_2024=4.00, high_2024=12.00,
                    gas_condition_basis="scf_at_60F_14.696psia_dry",
                    heating_value_basis="HHV",
                    enabled_by_default=False,
                    confirmation_status="unconfirmed_requires_bilateral_offtake_contract",
                    source="Illustrative negotiated transfer price (upgrader retains environmental credits); gated on confirmed offtake basis.",
                ),
            },
            "max_pipeline_distance_km": phys_param(15, "km", low=5, high=30, note="Screening heuristic (route km)"),
        },
    }

    write_json(pkg / "biogas_economics_config.json", cfg)
    print("biogas_economics_config.json written")
    return cfg


if __name__ == "__main__":
    build()
