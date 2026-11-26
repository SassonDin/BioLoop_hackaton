"""Build us_state_biogas_policy.json for 50 states + DC.

Provenance (be honest about it): there is no single machine-readable national source for these
fields, so this is a curated table. Every record is `estimated` overall; `field_confidence`
shows which individual fields rest on a named public source. Verify with the state agency
before any regulatory/financial decision.
"""
from common import PKG, STATES, write_json

# Organics landfill disposal bans / mandatory diversion for large generators.
# Sources: Harvard Food Law & Policy Clinic / ReFED policy finder; state statutes (CA SB 1383, VT Act 148,
# MA 310 CMR 19.017, CT PA 11-217 as amended, RI R.I.G.L. 23-18.9-17, NY ECL 27-2201 et seq., NJ P.L.2020 c.24,
# MD HB 264 (2021), WA HB 1799 (2022)).
BANS = {
    "CA": "SB 1383: statewide mandatory organics collection/diversion (75% by 2025); applies to commercial food generators.",
    "VT": "Universal Recycling Law (Act 148): food scraps banned from landfill for all generators since 2020.",
    "MA": "Commercial organic waste ban for generators >= 0.5 ton/week (310 CMR 19.017).",
    "CT": "Commercial organics recycling law for large generators (threshold phased down) within range of a facility.",
    "RI": "Commercial organics diversion for large generators (> ~104 ton/yr) within 15 miles of a facility.",
    "NY": "Food Donation & Food Scraps Recycling Law: generators >= 2 ton/week within 25 miles of an organics recycler.",
    "NJ": "Food Waste Recycling Law: generators >= 52 ton/yr within 25 miles of an authorized facility.",
    "MD": "Large generator organics diversion requirement (HB 264, phased in; >= 2 ton/week) near a facility.",
    "WA": "HB 1799 organics management: phased commercial organics diversion requirements (enforced by jurisdictions).",
}
BAN_NOTE_DEFAULT = "No statewide organics landfill ban/mandate identified in this table (local mandates may exist, e.g. cities/counties)."

# Clean-fuel standards. credit prices are USD per tCO2e, rough recent-market assumptions.
CFS = {
    "CA": ("California Low Carbon Fuel Standard (LCFS)", 55.0),
    "OR": ("Oregon Clean Fuels Program (CFP)", 80.0),
    "WA": ("Washington Clean Fuel Standard (CFS)", 70.0),
}
CI_DIESEL_BENCH_G_MJ, EER_CNG_HDV = 85.0, 0.9
CI_MANURE_RNG, CI_FOODWASTE_RNG = -250.0, 10.0   # gCO2e/MJ, order-of-magnitude pathway CIs


def credit_per_mmbtu(price, ci_fuel):
    g_per_mj = CI_DIESEL_BENCH_G_MJ * EER_CNG_HDV - ci_fuel
    return round(max(0.0, g_per_mj * 1055.06 / 1e6 * price), 2)   # t/MMBtu * $/t


# EREF "Analysis of MSW Landfill Tipping Fees 2023": regional averages and a few state averages.
REGION_FEE = {"NE": 84.44, "PAC": 62.28, "MW": 57.24, "MTN": 49.86, "SC": 45.25, "SE": 43.18}
REGION = {}
for s in "CT DE DC ME MD MA NH NJ NY PA RI VT".split(): REGION[s] = "NE"
for s in "AK AZ CA HI ID NV OR WA".split(): REGION[s] = "PAC"
for s in "IL IN IA MI MN MO OH WI".split(): REGION[s] = "MW"
for s in "CO KS MT NE ND SD UT WY".split(): REGION[s] = "MTN"
for s in "AR LA NM OK TX".split(): REGION[s] = "SC"
for s in "AL FL GA KY MS NC SC TN VA WV".split(): REGION[s] = "SE"
STATE_FEE = {"AK": 107.64, "HI": 121.50, "CA": 71.73, "WA": 77.01, "OR": 53.12, "AZ": 42.54, "ID": 32.91, "NV": 25.64}

# Permitting complexity heuristic 1 (streamlined, ag-friendly) .. 5 (multi-agency, slow, litigious).
# Analyst judgement from state siting/air-permit/interconnection reputation: ESTIMATED.
PERMIT = {5: "CA NY NJ MA", 4: "CT RI WA OR MD PA IL DC HI VT ME NH DE", 2: "IA NE KS SD ND ID WY MT OK AR MS AL KY IN WV LA"}
PERMIT_SCORE = {s: k for k, v in PERMIT.items() for s in v.split()}

INCENTIVES = {
    "CA": "LCFS credits; CDFA Dairy Digester Research & Development Program grants; SB 1383 methane/organics targets; "
          "SB 1440 RNG procurement targets for gas utilities.",
    "OR": "Clean Fuels Program credits; SB 98 (2019) lets gas utilities procure RNG with cost recovery.",
    "WA": "Clean Fuel Standard credits; HB 1799 organics management drives food-waste feedstock.",
    "NY": "Food Scraps Recycling Law drives feedstock; NYSERDA has funded anaerobic-digestion/biogas projects (check open solicitations).",
    "MA": "Commercial organics ban drives feedstock; state renewable-energy programs have recognized anaerobic digestion (verify current eligibility).",
    "VT": "Universal Recycling Law drives feedstock; utility 'Cow Power' voluntary tariff (Green Mountain Power) for farm biogas electricity.",
    "CT": "Commercial organics law drives feedstock; state procurement/RPS has recognized anaerobic digestion (verify).",
    "NJ": "Food Waste Recycling Law drives feedstock; state clean-energy programs (verify biogas eligibility).",
    "MD": "Large-generator organics diversion drives feedstock; state clean-energy/ag programs (verify).",
    "NM": "Clean Transportation Fuel Standard rulemaking (adopted 2024; verify credit-generation start date).",
}
INCENTIVE_DEFAULT = ("No state-specific biogas incentive curated here. Federal programs apply: RFS RINs (D3/D5), "
                     "IRA 45Z clean fuel production credit, USDA REAP/Rural Development grants and loans. Check state energy/ag office.")


def build():
    out = []
    for code, name in STATES.items():
        ban = code in BANS
        cfs = CFS.get(code)
        fee_state = code in STATE_FEE
        rec = {
            "state_code": code,
            "state_name": name,
            "has_organic_landfill_ban": ban,
            "organic_landfill_ban_note": BANS.get(code, BAN_NOTE_DEFAULT),
            "has_clean_fuel_standard": bool(cfs),
            "clean_fuel_standard_name": cfs[0] if cfs else None,
            "clean_fuel_credit_price_usd_per_tco2e": cfs[1] if cfs else None,
            "clean_fuel_credit_usd_per_mmbtu": credit_per_mmbtu(cfs[1], CI_MANURE_RNG) if cfs else 0.0,
            "clean_fuel_credit_usd_per_mmbtu_food_waste_rng": credit_per_mmbtu(cfs[1], CI_FOODWASTE_RNG) if cfs else 0.0,
            "clean_fuel_credit_method": (
                f"(CI_benchmark {CI_DIESEL_BENCH_G_MJ}*EER {EER_CNG_HDV} - CI_pathway) gCO2e/MJ * 1055.06 MJ/MMBtu * price; "
                f"CI_pathway = {CI_MANURE_RNG} (manure, default column) or {CI_FOODWASTE_RNG} (food waste). Order-of-magnitude; "
                "real CI comes from a certified pathway (CA-GREET / OR-GREET / WA-GREET)."),
            "state_biogas_incentives_summary": INCENTIVES.get(code, INCENTIVE_DEFAULT),
            "avg_landfill_tipping_fee_usd_per_ton": STATE_FEE.get(code, REGION_FEE[REGION[code]]),
            "tipping_fee_basis": ("EREF 2023 state average" if fee_state else
                                  f"EREF 2023 regional average ({REGION[code]}) applied to state - not a state measurement"),
            "permitting_complexity_score": PERMIT_SCORE.get(code, 3),
            "permitting_score_basis": "Analyst heuristic (siting, air permit, interconnection reputation); not a published index",
            "field_confidence": {
                "has_organic_landfill_ban": "verified" if ban else "estimated",
                "has_clean_fuel_standard": "verified" if code in CFS else "estimated",
                "clean_fuel_credit_usd_per_mmbtu": "estimated",
                "avg_landfill_tipping_fee_usd_per_ton": "verified" if fee_state else "estimated",
                "permitting_complexity_score": "estimated",
                "state_biogas_incentives_summary": "estimated",
            },
            "data_source": ("Curated: Harvard FLPC/ReFED organics policy tracker; state statutes; EREF Analysis of MSW Landfill "
                            "Tipping Fees 2023; CARB/ODEQ/Ecology clean-fuel programs; analyst heuristics (see field_confidence)"),
            "confidence_level": "estimated",
        }
        out.append(rec)
    write_json(PKG / "us_state_biogas_policy.json", out)
    print(f"us_state_biogas_policy.json: {len(out)} states")


if __name__ == "__main__":
    build()
