"""Build us_state_biogas_policy.json for all 50 US states + DC.

Fixes implemented (P2-10 & P0-1):
- Field-level verification: replaces unsourced `false` and `0.0` defaults with explicit `null` / `"unknown"`
  where a state was not statute-audited.
- Resolves the New Mexico inconsistency: NM Clean Transportation Fuel Standard (20.2.92 NMAC, enacted
  HB 41, effective 2026-04-01) has `has_clean_fuel_standard = True`, `clean_fuel_standard_status = "active"`,
  and `illustrative_credit_price_usd_per_tco2e = None` (null, NOT 0.0, because market credit prices are
  not yet established).
- Publishes `official_source`, `official_url`, `effective_date`, `applicability`, and `review_date`
  for every documented program or credit.
- Keeps regional EREF 2023 tipping-fee proxies explicitly labeled as `"regional_proxy"` (`tipping_fee_is_regional_proxy = True`)
  AND cross-references EPA's published 2020 state tipping fees (`epa_tipping_fees_2020.json`) where available,
  converting $/US short ton -> $/metric tonne consistently.
- Removes unsourced default permitting scores (`permitting_complexity_score = null` — no official national index).
"""
from common import (
    RAW,
    STATE_NAME_TO_CODE,
    STATES,
    get_pkg_dir,
    normalize_price_per_short_ton_to_metric_tonne,
    read_json,
    write_json,
)

REVIEW_DATE = "2026-11-26"

# Verified statewide organic/food waste landfill bans or mandatory diversion statutes
BANS_VERIFIED = {
    "CA": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "SB 1383 Short-Lived Climate Pollutants Organic Waste Methane Emissions Reduction",
        "official_source": "Cal. Health & Safety Code § 39730.6; 14 CCR Div. 7, Ch. 12 (CalRecycle)",
        "official_url": "https://calrecycle.ca.gov/organics/slcp/",
        "effective_date": "2022-01-01",
        "applicability": "Statewide mandatory residential and commercial organic waste collection and edible food recovery (enforcement began 2024-01-01; 75% disposal reduction target 2025-01-01).",
    },
    "VT": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Universal Recycling Law (Act 148)",
        "official_source": "10 V.S.A. § 6605k (Vermont Agency of Natural Resources)",
        "official_url": "https://dec.vermont.gov/waste-management/solid/universal-recycling",
        "effective_date": "2020-07-01",
        "applicability": "Universal statewide ban on landfilling food scraps for all residential and commercial generators (phased from large commercial generators starting 2014-07-01).",
    },
    "MA": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Commercial Organic Material Waste Disposal Ban",
        "official_source": "310 CMR 19.017 (MassDEP)",
        "official_url": "https://www.mass.gov/guides/commercial-food-material-disposal-ban",
        "effective_date": "2014-10-01",
        "applicability": "Commercial and institutional facilities disposing >= 0.5 short tons/week of food material (threshold lowered from 1.0 short ton/week effective 2022-11-01).",
    },
    "CT": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Commercial Organics Recycling Law",
        "official_source": "Conn. Gen. Stat. § 22a-226e (PA 11-217, amended by PA 21-16 & PA 23-170; CT DEEP)",
        "official_url": "https://portal.ct.gov/deep/reduce-reuse-recycle/organics/commercial-organics-recycling-law",
        "effective_date": "2014-01-01",
        "applicability": "Commercial food wholesalers, manufacturers, supermarkets, and covered institutions generating >= 26 short tons/yr within 20 miles of an authorized facility (expanded 2025-01-01 and 2026-07-01).",
    },
    "RI": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Refuse Disposal Food Waste Ban",
        "official_source": "R.I. Gen. Laws § 23-18.9-17 (RI DEM)",
        "official_url": "https://dem.ri.gov/environmental-protection-bureau/land-revitalization-and-sustainable-materials-management/food-waste-ban",
        "effective_date": "2016-01-01",
        "applicability": "Covered commercial entities generating >= 104 short tons/yr (and educational institutions >= 30 short tons/yr as of 2023-01-01) within 15 miles of an authorized composting or AD facility.",
    },
    "NY": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Food Donation and Food Scraps Recycling Law",
        "official_source": "N.Y. ECL § 27-2201 et seq.; 6 NYCRR Part 350 (NYSDEC)",
        "official_url": "https://dec.ny.gov/environmental-protection/recycling-composting/organic-materials-management/food-donation-food-scraps-recycling-law",
        "effective_date": "2022-01-01",
        "applicability": "Designated commercial/institutional food scraps generators >= 2 short tons/week within 25 miles of an organics recycler (excludes NYC which runs local rules; threshold lowers to 1 ton/week 2027-01-01).",
    },
    "NJ": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Food Waste Recycling and Food Waste-to-Energy Production Law",
        "official_source": "N.J.S.A. 13:1E-99.122 et seq. (P.L. 2020, c. 24; NJDEP)",
        "official_url": "https://dep.nj.gov/dshw/recycling/food-waste-recycling/",
        "effective_date": "2021-10-14",
        "applicability": "Large food waste generators producing >= 52 short tons/yr within 25 road miles of an authorized food waste recycling facility.",
    },
    "MD": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Organics Recycling and Waste Diversion - Food Residuals",
        "official_source": "Md. Code, Envir. § 9-1724.1 (HB 264 of 2021; MDE)",
        "official_url": "https://mde.maryland.gov/programs/land/RecyclingandOperationsprogram/Pages/Organics-Recycling-and-Waste-Diversion.aspx",
        "effective_date": "2023-01-01",
        "applicability": "Covered commercial/institutional food residual generators producing >= 1 short ton/week (effective 2024-01-01; initially 2 short tons/week in 2023) within 30 miles of an organics recycling facility.",
    },
    "WA": {
        "status": "enacted_statewide",
        "has_ban": True,
        "program_name": "Organics Management Law",
        "official_source": "Wash. Rev. Code § 70A.205.540 & § 70A.205.545 (HB 1799 of 2022; HB 2301 of 2024; WA Ecology)",
        "official_url": "https://ecology.wa.gov/waste-toxics/reducing-recycling-waste/organics-and-food-waste",
        "effective_date": "2024-01-01",
        "applicability": "Phased business organics management requirements (2024-2026) in covered jurisdictions with available organics collection/processing; jurisdiction-wide residential/commercial service mandate effective 2027-04-01.",
    },
    "OR": {
        "status": "enacted_regional_only",
        "has_ban": False,
        "program_name": "Oregon Metro Business Food Scraps Requirement (regional, not statewide)",
        "official_source": "Metro Code Chapter 5.10 (Oregon Metro — Portland metro area only)",
        "official_url": "https://www.oregonmetro.gov/tools-working/business-food-scraps-requirement",
        "effective_date": "2020-03-31",
        "applicability": "Applies ONLY to food-related businesses inside the Portland Metro region (Clackamas, Multnomah, Washington counties), phased through 2023-09-30; no statewide landfill ban verified.",
    },
    "DC": {
        "status": "enacted_local_jurisdiction",
        "has_ban": True,
        "program_name": "Sustainable Solid Waste Management Amendment Act — Commercial Food Waste Separation",
        "official_source": "D.C. Code § 8-1031.03a (D.C. Law 20-154 / Zero Waste Omnibus Amendment Act; DOEE)",
        "official_url": "https://doee.dc.gov/service/commercial-food-waste-requirements",
        "effective_date": "2023-01-01",
        "applicability": "Large commercial food waste generators in the District of Columbia (phased starting with arenas/colleges/large retail; verify current DOEE enforcement rules).",
    },
}

# Verified active statewide Clean Fuel Standards (LCFS/CFP/CFS/CTFS)
CFS_VERIFIED = {
    "CA": {
        "status": "active",
        "has_cfs": True,
        "program_name": "California Low Carbon Fuel Standard (LCFS)",
        "official_source": "17 CCR §§ 95480-95503 (California Air Resources Board - CARB)",
        "official_url": "https://ww2.arb.ca.gov/our-work/programs/low-carbon-fuel-standard",
        "effective_date": "2011-01-01",
        "applicability": "Transportation fuels sold/supplied in California; RNG eligibility requires certified CA-GREET pathway and compliance with CARB book-and-claim deliverability rules (2024 amendments effective 2025-07-01).",
        "illustrative_credit_price_usd_per_tco2e": 55.0,
    },
    "OR": {
        "status": "active",
        "has_cfs": True,
        "program_name": "Oregon Clean Fuels Program (CFP)",
        "official_source": "OAR Chapter 340, Division 253 (Oregon DEQ)",
        "official_url": "https://www.oregon.gov/deq/ghgp/cfp/pages/default.aspx",
        "effective_date": "2016-01-01",
        "applicability": "Transportation fuels imported/dispensed in Oregon; requires certified OR-GREET pathway.",
        "illustrative_credit_price_usd_per_tco2e": 80.0,
    },
    "WA": {
        "status": "active",
        "has_cfs": True,
        "program_name": "Washington Clean Fuel Standard (CFS)",
        "official_source": "RCW 70A.535; WAC Chapter 173-424 (Washington Dept. of Ecology)",
        "official_url": "https://ecology.wa.gov/air-climate/reducing-greenhouse-gas-emissions/clean-fuel-standard",
        "effective_date": "2023-01-01",
        "applicability": "Transportation fuels supplied in Washington; requires certified WA-GREET pathway.",
        "illustrative_credit_price_usd_per_tco2e": 70.0,
    },
    "NM": {
        "status": "active",
        "has_cfs": True,
        "program_name": "New Mexico Clean Transportation Fuel Program (CTFP)",
        "official_source": "NMSA 1978 § 74-1-18 (HB 41 of 2024); 20.2.92 NMAC (NM Environment Department - NMED)",
        "official_url": "https://www.env.nm.gov/climate-change-bureau/clean-fuel-standard/",
        "effective_date": "2026-04-01",
        "applicability": "Transportation fuels supplied in New Mexico (20% CI reduction by 2030, 30% by 2040 vs 2018 baseline); credit trading market newly launching -> spot credit price unverified (null).",
        "illustrative_credit_price_usd_per_tco2e": None,
    },
}

# Verified additional state biogas/RNG statutes (non-exhaustive; other states explicitly marked unaudited)
OTHER_INCENTIVES_VERIFIED = {
    "CA": [
        {
            "program_name": "CDFA Dairy Digester Research and Development Program (DDRDP)",
            "official_source": "California Department of Food and Agriculture (CDFA)",
            "official_url": "https://www.cdfa.ca.gov/oefi/ddrdp/",
            "effective_date": "2015-01-01",
            "applicability": "Competitive capital grants for California dairy digesters (subject to annual budget appropriations).",
            "review_date": REVIEW_DATE,
        },
        {
            "program_name": "SB 1440 Biomethane Procurement Targets",
            "official_source": "Cal. Pub. Util. Code § 651; CPUC D.22-02-025",
            "official_url": "https://www.cpuc.ca.gov/industries-and-topics/natural-gas/renewable-natural-gas",
            "effective_date": "2022-02-24",
            "applicability": "Requires California investor-owned gas utilities to procure biomethane toward 2025/2030 statutory targets.",
            "review_date": REVIEW_DATE,
        },
    ],
    "OR": [
        {
            "program_name": "SB 98 Voluntary Renewable Natural Gas Utility Procurement",
            "official_source": "ORS 757.390-757.398 (Oregon PUC OAR 860-150)",
            "official_url": "https://www.oregon.gov/puc/utilities/Pages/Renewable-Natural-Gas.aspx",
            "effective_date": "2020-07-23",
            "applicability": "Authorizes Oregon natural gas utilities to procure RNG up to voluntary portfolio targets with rate recovery.",
            "review_date": REVIEW_DATE,
        },
    ],
    "VT": [
        {
            "program_name": "Green Mountain Power Cow Power Voluntary Tariff",
            "official_source": "Vermont Public Utility Commission / Green Mountain Power",
            "official_url": "https://greenmountainpower.com/product/cow-power/",
            "effective_date": "2004-01-01",
            "applicability": "Voluntary customer tariff paying Vermont dairy farms for biogas-generated electricity.",
            "review_date": REVIEW_DATE,
        },
    ],
}

CI_DIESEL_BENCH_G_MJ = 85.0
EER_CNG_HDV = 0.9
CI_MANURE_RNG = -250.0
CI_FOODWASTE_RNG = 10.0


def credit_per_mmbtu(price_usd_per_tco2e, ci_fuel):
    if price_usd_per_tco2e is None:
        return None
    g_per_mj = CI_DIESEL_BENCH_G_MJ * EER_CNG_HDV - ci_fuel
    return round(max(0.0, g_per_mj * 1055.05585 / 1e6 * float(price_usd_per_tco2e)), 2)


# EREF "Analysis of MSW Landfill Tipping Fees - 2023" (USD per US short ton)
EREF_2023_REGION_FEE = {"NE": 84.44, "PAC": 62.28, "MW": 57.24, "MTN": 49.86, "SC": 45.25, "SE": 43.18}
EREF_2023_STATE_FEE = {
    "AK": 107.64, "HI": 121.50, "CA": 71.73, "WA": 77.01,
    "OR": 53.12, "AZ": 42.54, "ID": 32.91, "NV": 25.64,
}
REGION = {}
for s in "CT DE DC ME MD MA NH NJ NY PA RI VT".split():
    REGION[s] = "NE"
for s in "AK AZ CA HI ID NV OR WA".split():
    REGION[s] = "PAC"
for s in "IL IN IA MI MN MO OH WI".split():
    REGION[s] = "MW"
for s in "CO KS MT NE ND SD UT WY".split():
    REGION[s] = "MTN"
for s in "AR LA NM OK TX".split():
    REGION[s] = "SC"
for s in "AL FL GA KY MS NC SC TN VA WV".split():
    REGION[s] = "SE"


def _load_epa_2020_state_fees() -> dict[str, float]:
    p = RAW / "epa_tipping_fees_2020.json"
    if not p.exists():
        return {}
    raw = read_json(p)
    fees = {}
    for feat in raw.get("features", []):
        attrs = feat.get("attributes") or feat.get("properties") or {}
        st_name = str(attrs.get("State") or "").strip().upper()
        code = STATE_NAME_TO_CODE.get(st_name)
        val = attrs.get("Average_Ti")
        if code and val is not None:
            try:
                fval = float(val)
                if fval > 0:
                    fees[code] = round(fval, 2)
            except (TypeError, ValueError):
                pass
    return fees


def build():
    pkg = get_pkg_dir()
    epa_2020 = _load_epa_2020_state_fees()
    out = []

    for code, name in sorted(STATES.items()):
        # 1. Organics landfill ban
        if code in BANS_VERIFIED:
            b = BANS_VERIFIED[code]
            ban_prog = {
                "status": b["status"],
                "program_name": b["program_name"],
                "official_source": b["official_source"],
                "official_url": b["official_url"],
                "effective_date": b["effective_date"],
                "applicability": b["applicability"],
                "review_date": REVIEW_DATE,
            }
            has_ban = b["has_ban"]
            ban_conf = "verified"
        else:
            ban_prog = {
                "status": "unknown",
                "program_name": None,
                "official_source": None,
                "official_url": None,
                "effective_date": None,
                "applicability": "State solid-waste statutes were not individually audited in this package revision; do not assume absence of state or local organics mandates.",
                "review_date": REVIEW_DATE,
            }
            has_ban = None
            ban_conf = "unknown"

        # 2. Clean Fuel Standard (LCFS / CFP / CFS / CTFP)
        if code in CFS_VERIFIED:
            c = CFS_VERIFIED[code]
            price = c["illustrative_credit_price_usd_per_tco2e"]
            cfs_prog = {
                "status": c["status"],
                "program_name": c["program_name"],
                "official_source": c["official_source"],
                "official_url": c["official_url"],
                "effective_date": c["effective_date"],
                "applicability": c["applicability"],
                "review_date": REVIEW_DATE,
                "credit_confirmation_status": "unconfirmed_requires_certified_pathway",
                "illustrative_credit_price_usd_per_tco2e": price,
                "illustrative_manure_rng_usd_per_mmbtu_hhv": credit_per_mmbtu(price, CI_MANURE_RNG),
                "illustrative_food_waste_rng_usd_per_mmbtu_hhv": credit_per_mmbtu(price, CI_FOODWASTE_RNG),
                "confirmed_credit_usd_per_mmbtu_hhv": None,
                "credit_calculation_note": (
                    f"Illustrative only: (CI_bench {CI_DIESEL_BENCH_G_MJ} * EER {EER_CNG_HDV} - CI_fuel) gCO2e/MJ * 1055.06e-6 * price. "
                    "Requires certified GREET pathway and fuel deliverability." if price is not None
                    else "Program active; market credit price not yet established in public indices (kept null, not 0)."
                ),
            }
            has_cfs = True
            cfs_conf = "verified"
        else:
            cfs_prog = {
                "status": "unknown_not_individually_audited",
                "program_name": None,
                "official_source": None,
                "official_url": None,
                "effective_date": None,
                "applicability": "No active statewide LCFS/CFS identified in curated registry; check state legislature/energy office for pending or newly enacted programs.",
                "review_date": REVIEW_DATE,
                "credit_confirmation_status": "unconfirmed_no_verified_program",
                "illustrative_credit_price_usd_per_tco2e": None,
                "illustrative_manure_rng_usd_per_mmbtu_hhv": None,
                "illustrative_food_waste_rng_usd_per_mmbtu_hhv": None,
                "confirmed_credit_usd_per_mmbtu_hhv": None,
                "credit_calculation_note": None,
            }
            has_cfs = None
            cfs_conf = "unknown"

        # 3. Tipping fee: EREF 2023 state average > EREF 2023 regional proxy (clearly labeled as regional!)
        # Also publish EPA 2022 layer (EREF 2020 state snapshot) as a separate audited field.
        if code in EREF_2023_STATE_FEE:
            tip_short = EREF_2023_STATE_FEE[code]
            tip_scope = "state_average"
            tip_is_regional = False
            tip_source = "EREF Analysis of MSW Landfill Tipping Fees 2023 (state average, USD/US short ton)"
            tip_year = 2023
            tip_conf = "verified"
        else:
            reg = REGION[code]
            tip_short = EREF_2023_REGION_FEE[reg]
            tip_scope = "regional_proxy"
            tip_is_regional = True
            tip_source = f"EREF Analysis of MSW Landfill Tipping Fees 2023 — {reg} regional average proxy (NOT a state measurement)"
            tip_year = 2023
            tip_conf = "estimated"

        epa_2020_short = epa_2020.get(code)
        other_inc = OTHER_INCENTIVES_VERIFIED.get(code, [])

        rec = {
            "state_code": code,
            "state_name": name,
            "review_date": REVIEW_DATE,
            # Organic landfill ban
            "has_organic_landfill_ban": has_ban,
            "organic_landfill_ban_status": ban_prog["status"],
            "organic_landfill_ban_program": ban_prog,
            # Clean fuel standard
            "has_clean_fuel_standard": has_cfs,
            "clean_fuel_standard_status": cfs_prog["status"],
            "clean_fuel_standard_program": cfs_prog,
            # Other incentives
            "state_biogas_incentives_status": "verified_partial_list" if other_inc else "unknown_not_audited",
            "other_verified_biogas_incentives": other_inc,
            "federal_programs_note": "Federal programs (EPA RFS RINs D3/D5, IRC § 45Z, USDA REAP) may apply subject to pathway/statutory eligibility; default unconfirmed in economics.",
            # Tipping fee (both short ton and metric tonne, regional proxy explicitly labeled)
            "avg_landfill_tipping_fee_usd_per_short_ton": tip_short,
            "avg_landfill_tipping_fee_usd_per_metric_tonne": normalize_price_per_short_ton_to_metric_tonne(tip_short),
            "tipping_fee_source_year": tip_year,
            "tipping_fee_scope": tip_scope,
            "tipping_fee_is_regional_proxy": tip_is_regional,
            "tipping_fee_source": tip_source,
            "tipping_fee_eregion": REGION[code],
            "supplemental_epa_2020_state_tipping_fee_usd_per_short_ton": epa_2020_short,
            "supplemental_epa_2020_state_tipping_fee_usd_per_metric_tonne": normalize_price_per_short_ton_to_metric_tonne(epa_2020_short),
            "supplemental_epa_2020_source": (
                "EPA State-Level Recycling Policies 2022 FeatureServer/1 (sourced from EREF 2020)"
                if epa_2020_short is not None else None
            ),
            # Permitting: no official national numeric index exists -> null rather than unsourced score
            "permitting_complexity_score": None,
            "permitting_complexity_status": "unknown_no_official_index",
            "field_confidence": {
                "has_organic_landfill_ban": ban_conf,
                "has_clean_fuel_standard": cfs_conf,
                "clean_fuel_credit_value": "estimated" if cfs_prog["illustrative_credit_price_usd_per_tco2e"] is not None else "unknown",
                "avg_landfill_tipping_fee": tip_conf,
                "supplemental_epa_2020_state_tipping_fee": "verified" if epa_2020_short is not None else "unknown",
                "permitting_complexity_score": "unknown",
                "other_verified_biogas_incentives": "verified" if other_inc else "unknown",
            },
            "data_source": (
                "Field-level verified statutes (CalRecycle, VT ANR, MassDEP, CT DEEP, RI DEM, NYSDEC, NJDEP, MDE, WA Ecology, "
                "Oregon Metro, DC DOEE, CARB, ODEQ, NMED); EREF 2023 Tipping Fees; EPA Recycling Policies 2022 (EREF 2020)."
            ),
            "confidence_level": "estimated",
        }
        out.append(rec)

    write_json(pkg / "us_state_biogas_policy.json", out)
    print(f"us_state_biogas_policy.json: {len(out)} states")
    return out


if __name__ == "__main__":
    build()
