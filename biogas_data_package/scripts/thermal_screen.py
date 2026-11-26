"""Thermal coupling screen between a data center waste-heat loop and an anaerobic digester (P1-8).

Key principles:
- Treats 60C supply / 40C return as a REFERENCE CASE only, never as a universal site truth.
- Keeps measured/documented data-center thermal supply strictly separate from modeled annual
  digester heat demand.
- Evaluates feedstock PREHEATING separately from reactor TEMPERATURE MAINTENANCE (standing losses),
  accounting for supply temperature, pipe route thermal loss, heat-exchanger minimum approach, and
  data-center return-temperature constraints.
- Acceptance rule: an operating data center with unknown recoverable heat stays
  `heat_supply_status = 'heat_supply_unverified'`, even when a waste generator is nearby.
"""
from typing import Optional

REFERENCE_DC_LOOP = {
    "is_reference_case_only": True,
    "supply_temp_c": 60.0,
    "max_return_temp_c": 40.0,
    "min_hx_approach_k": 5.0,
    "pipe_temp_drop_c_per_km": 0.4,
    "note": "Reference liquid-cooled AI data-center secondary loop (60C supply / 40C return). "
            "Must NOT be assumed for any real facility without documented cooling telemetry or engineering spec.",
}


def evaluate_thermal_coupling(
    *,
    dc_operational_status: str,
    dc_recoverable_heat_mw_th: Optional[float],
    dc_supply_temp_c: Optional[float],
    dc_max_return_temp_c: Optional[float],
    dc_heat_measurement_status: str,  # 'measured' | 'design_spec' | 'reference_assumption' | 'unknown'
    pipe_route_distance_km: Optional[float],
    annual_wet_tonnes: Optional[float],
    target_reactor_temp_c: Optional[float],
    specific_heat_kj_per_kg_k: float = 4.0,
    modeled_maintenance_kwh_th_per_wet_tonne: Optional[float] = None,
    feed_inlet_temp_c: float = 10.0,
    min_hx_approach_k: float = 5.0,
    pipe_temp_drop_c_per_km: float = 0.4,
) -> dict:
    """Evaluate waste-heat coupling with separate preheat vs. reactor-maintenance screening."""
    # 1. Modeled digester heat demand (computed independently of DC supply!)
    modeled_demand = {
        "basis": "modeled_annual_digester_demand_not_measured",
        "feed_inlet_temp_c": feed_inlet_temp_c,
        "target_reactor_temp_c": target_reactor_temp_c,
        "preheat_mwh_th_per_year": None,
        "maintenance_mwh_th_per_year": None,
        "total_mwh_th_per_year": None,
        "avg_preheat_mw_th": None,
        "avg_maintenance_mw_th": None,
        "avg_total_mw_th": None,
    }
    if annual_wet_tonnes is not None and target_reactor_temp_c is not None:
        dt_feed = max(0.0, target_reactor_temp_c - feed_inlet_temp_c)
        preheat_kwh_per_t = specific_heat_kj_per_kg_k * 1000.0 * dt_feed / 3600.0
        preheat_mwh = annual_wet_tonnes * preheat_kwh_per_t / 1000.0
        modeled_demand.update({
            "preheat_mwh_th_per_year": round(preheat_mwh, 2),
            "avg_preheat_mw_th": round(preheat_mwh / 8760.0, 4),
        })
        if modeled_maintenance_kwh_th_per_wet_tonne is not None:
            maint_mwh = annual_wet_tonnes * modeled_maintenance_kwh_th_per_wet_tonne / 1000.0
            total_mwh = preheat_mwh + maint_mwh
            modeled_demand.update({
                "maintenance_mwh_th_per_year": round(maint_mwh, 2),
                "total_mwh_th_per_year": round(total_mwh, 2),
                "avg_maintenance_mw_th": round(maint_mwh / 8760.0, 4),
                "avg_total_mw_th": round(total_mwh / 8760.0, 4),
            })

    # 2. Data-center supply verification gate (P1-8 acceptance criterion!)
    if (
        dc_recoverable_heat_mw_th is None
        or dc_supply_temp_c is None
        or dc_heat_measurement_status not in {"measured", "design_spec", "reference_assumption"}
    ):
        return {
            "dc_operational_status": dc_operational_status,
            "dc_heat_measurement_status": dc_heat_measurement_status,
            "heat_supply_status": "heat_supply_unverified",
            "overall_thermal_feasibility": "unverified",
            "reason": "Recoverable thermal output or supply temperature at the data center is undocumented.",
            "documented_dc_supply_mw_th": dc_recoverable_heat_mw_th,
            "delivered_supply_temp_c": None,
            "preheat_screen": {"status": "unverified", "direct_hx_fraction": None, "trim_boost_required": None},
            "maintenance_screen": {"status": "unverified", "direct_hx_feasible": None, "return_temp_constraint_met": None},
            "modeled_digester_demand": modeled_demand,
        }

    missing = [
        name for name, value in {
            "reactor temperature": target_reactor_temp_c,
            "feedstock tonnage": annual_wet_tonnes,
            "reactor maintenance load": modeled_maintenance_kwh_th_per_wet_tonne,
            "pipe route distance": pipe_route_distance_km,
            "data center return temperature limit": dc_max_return_temp_c,
        }.items() if value is None
    ]
    if missing:
        return {
            "dc_operational_status": dc_operational_status,
            "dc_heat_measurement_status": dc_heat_measurement_status,
            "heat_supply_status": "heat_supply_unverified",
            "overall_thermal_feasibility": "unverified",
            "reason": "Missing " + ", ".join(missing) + ".",
            "documented_dc_supply_mw_th": dc_recoverable_heat_mw_th,
            "delivered_supply_temp_c": None,
            "preheat_screen": {"status": "unverified", "direct_hx_fraction": None, "trim_boost_required": None},
            "maintenance_screen": {"status": "unverified", "direct_hx_feasible": None, "return_temp_constraint_met": None},
            "modeled_digester_demand": modeled_demand,
        }

    # 3. Route temperature loss & pinch calculations
    dist_km = float(pipe_route_distance_km)
    delivered_temp_c = round(dc_supply_temp_c - pipe_temp_drop_c_per_km * dist_km, 2)
    max_achievable_process_c = round(delivered_temp_c - min_hx_approach_k, 2)

    # 3a. Feedstock preheating screen (cold slurry at feed_inlet_temp_c -> target_reactor_temp_c)
    dt_needed = max(0.0, target_reactor_temp_c - feed_inlet_temp_c)
    if dt_needed == 0.0:
        preheat_frac = 1.0
        preheat_status = "no_preheat_needed"
    elif max_achievable_process_c <= feed_inlet_temp_c:
        preheat_frac = 0.0
        preheat_status = "infeasible_supply_below_inlet_plus_approach"
    elif max_achievable_process_c >= target_reactor_temp_c:
        preheat_frac = 1.0
        preheat_status = "direct_hx_full_preheat"
    else:
        preheat_frac = round((max_achievable_process_c - feed_inlet_temp_c) / dt_needed, 4)
        preheat_status = "direct_hx_partial_preheat_trim_needed"

    # 3b. Reactor temperature maintenance screen (isothermal jacket at target_reactor_temp_c)
    maint_direct_feasible = delivered_temp_c >= (target_reactor_temp_c + min_hx_approach_k)
    maint_return_water_min_c = target_reactor_temp_c + min_hx_approach_k
    return_ok_standalone = maint_return_water_min_c <= dc_max_return_temp_c

    if not maint_direct_feasible:
        maint_status = "needs_heat_pump_or_auxiliary_boiler"
    elif return_ok_standalone is False:
        maint_status = "direct_hx_feasible_only_in_series_with_cold_preheater"
    else:
        maint_status = "direct_hx_feasible"

    # 3c. Capacity adequacy check (documented supply MWth vs modeled demand MWth)
    avg_total_mw = modeled_demand["avg_total_mw_th"]
    capacity_sufficient = dc_recoverable_heat_mw_th >= avg_total_mw

    if not capacity_sufficient:
        overall = "partial_heat_supply_capacity_limited"
    elif preheat_frac == 1.0 and maint_direct_feasible:
        overall = "screening_pass_direct_hx" if return_ok_standalone else "series_hx_heat_balance_required"
    elif preheat_frac > 0.0:
        overall = "partial_preheat_direct_hx_plus_boost_required"
    else:
        overall = "thermally_infeasible_direct_hx"

    is_scenario = dc_operational_status != "operational" or dc_heat_measurement_status != "measured"
    return {
        "dc_operational_status": dc_operational_status,
        "dc_heat_measurement_status": dc_heat_measurement_status,
        "heat_supply_status": (
            "verified_measured_supply" if dc_heat_measurement_status == "measured"
            else "design_spec_supply" if dc_heat_measurement_status == "design_spec"
            else "reference_case_assumption_not_site_verified"
        ),
        "overall_thermal_feasibility": "illustrative_scenario" if is_scenario else overall,
        "scenario_screen_result": overall if is_scenario else None,
        "documented_dc_supply_mw_th": dc_recoverable_heat_mw_th,
        "pipe_route_distance_km": pipe_route_distance_km,
        "delivered_supply_temp_c": delivered_temp_c,
        "max_achievable_process_temp_c": max_achievable_process_c,
        "capacity_sufficient_for_modeled_avg_load": capacity_sufficient,
        "preheat_screen": {
            "status": preheat_status,
            "direct_hx_fraction": preheat_frac,
            "trim_boost_required": preheat_frac < 1.0,
        },
        "maintenance_screen": {
            "status": maint_status,
            "direct_hx_feasible": maint_direct_feasible,
            "min_jacket_return_temp_c": round(maint_return_water_min_c, 2),
            "return_temp_constraint_met_standalone": return_ok_standalone,
        },
        "modeled_digester_demand": modeled_demand,
    }
