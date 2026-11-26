"""Census Gazetteer lookup (Places + County Subdivisions + Counties) with full provenance and ambiguity handling.

Fixes for P1-6:
- Strips ONLY a single trailing Census LSAD descriptor (e.g. 'Pearl City village' -> 'pearl city',
  NOT 'pearl'), preventing false collisions like Pearl City IL vs Pearl IL.
- Supports 2023 Census County Subdivisions (`gaz_cousub.txt`) for New England towns and Midwest townships.
- Never silently takes the largest same-name place when multiple places in a state share a name:
  flags `gazetteer_ambiguous_place = True`, records all `gazetteer_candidate_geoids`, and attempts
  county-proximity disambiguation (or falls back to county centroid if unresolved).
- Preserves `gazetteer_geoid`, `gazetteer_matched_name`, `gazetteer_lsad`, `gazetteer_match_method`,
  `gazetteer_unit_equiv_radius_km`, `location_uncertainty_km`, and `location_uncertainty_basis`.
"""
import math
import re
from dataclasses import dataclass
from typing import Optional

import pandas as pd

from common import RAW

SQMI_TO_SQKM = 2.589988110336

# Single trailing Census Legal/Statistical Area Description (LSAD) suffix ONLY.
_TRAILING_LSAD_RE = re.compile(
    r"\s+("
    r"city and borough|consolidated government|metropolitan government|unified government|"
    r"urban county|charter township|census area|municipality|comunidad|zona urbana|"
    r"plantation|township|borough|village|parish|county|town|city|cdp|ut|ccd|gore|grant|location|purchase"
    r")(\s*\(balance\))?$",
    re.IGNORECASE,
)

# Common typos observed in EPA AgSTAR county/city spellings (audited, transparent map)
COUNTY_TYPO_FIXES = {
    ("IL", "caroll"): "carroll",
    ("VT", "frankin"): "franklin",
    ("WI", "mantiowoc"): "manitowoc",
}
CITY_TYPO_FIXES = {
    ("CT", "east cannan"): "canaan",
    ("TX", "dimmit"): "dimmitt",
}


def norm_name(s: Optional[str], strip_lsad: bool = True) -> str:
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return ""
    text = str(s).strip().replace(".", "").replace("'", "")
    text = re.sub(r"\s+", " ", text)
    if strip_lsad:
        # Strip at most ONE trailing LSAD descriptor so "Pearl City village" -> "Pearl City"
        text = _TRAILING_LSAD_RE.sub("", text).strip()
    text = text.lower()
    text = re.sub(r"\bst\b", "saint", text)
    text = re.sub(r"\bste\b", "sainte", text)
    return re.sub(r"\s+", " ", text).strip()


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


@dataclass(frozen=True)
class GazMatch:
    lat: float
    lon: float
    location_precision: str
    location_uncertainty_km: float
    location_uncertainty_basis: str
    gazetteer_geoid: str
    gazetteer_matched_name: str
    gazetteer_lsad: Optional[str]
    gazetteer_match_method: str
    gazetteer_ambiguous_place: bool
    gazetteer_candidate_geoids: tuple[str, ...]
    gazetteer_unit_equiv_radius_km: float


def _equiv_radius_km(aland_sqmi: float, awater_sqmi: float) -> float:
    area_km2 = max(0.0, (aland_sqmi + awater_sqmi) * SQMI_TO_SQKM)
    return round(math.sqrt(area_km2 / math.pi), 2) if area_km2 > 0 else 0.0


def _load_gaz(path, has_lsad: bool = True) -> pd.DataFrame:
    df = pd.read_csv(path, sep="\t", dtype=str, encoding="utf-8")
    df.columns = [c.strip() for c in df.columns]
    df["lat"] = pd.to_numeric(df["INTPTLAT"], errors="coerce")
    df["lon"] = pd.to_numeric(df["INTPTLONG"], errors="coerce")
    df["aland_sqmi"] = pd.to_numeric(df["ALAND_SQMI"], errors="coerce").fillna(0.0)
    df["awater_sqmi"] = pd.to_numeric(df["AWATER_SQMI"], errors="coerce").fillna(0.0)
    df["key"] = df["NAME"].map(lambda x: norm_name(x, strip_lsad=True))
    df["raw_key"] = df["NAME"].map(lambda x: norm_name(x, strip_lsad=False))
    if not has_lsad and "LSAD" not in df.columns:
        df["LSAD"] = None
    return df.dropna(subset=["lat", "lon"]).reset_index(drop=True)


class Gazetteer:
    """US Census 2023 Gazetteer matcher for Places, County Subdivisions, and Counties."""

    def __init__(self, raw_dir=RAW):
        pl = _load_gaz(raw_dir / "gaz_place.txt", has_lsad=True)
        co = _load_gaz(raw_dir / "gaz_county.txt", has_lsad=False)
        cs_path = raw_dir / "gaz_cousub.txt"
        cs = _load_gaz(cs_path, has_lsad=True) if cs_path.exists() else pd.DataFrame()

        self.places: dict[tuple[str, str], list[dict]] = {}
        for r in pl.to_dict("records"):
            self.places.setdefault((r["USPS"], r["key"]), []).append(r)

        self.counties: dict[tuple[str, str], list[dict]] = {}
        for r in co.to_dict("records"):
            self.counties.setdefault((r["USPS"], r["key"]), []).append(r)

        self.cousubs: dict[tuple[str, str], list[dict]] = {}
        if not cs.empty:
            for r in cs.to_dict("records"):
                self.cousubs.setdefault((r["USPS"], r["key"]), []).append(r)

    def _match_county(self, state: str, county: Optional[str]) -> Optional[dict]:
        ck = norm_name(county, strip_lsad=True)
        if not ck:
            return None
        ck = COUNTY_TYPO_FIXES.get((state, ck), ck)
        hits = self.counties.get((state, ck), [])
        if len(hits) == 1:
            return hits[0]
        return hits[0] if hits else None

    def _resolve_candidates(
        self,
        candidates: list[dict],
        county_row: Optional[dict],
        unit_kind: str,
        typo_corrected: bool = False,
    ) -> GazMatch:
        ambiguous = len(candidates) > 1
        cand_geoids = tuple(sorted(str(c["GEOID"]) for c in candidates))
        suffix = "_typo_corrected" if typo_corrected else ""

        if not ambiguous:
            chosen = candidates[0]
            r_eq = _equiv_radius_km(chosen["aland_sqmi"], chosen["awater_sqmi"])
            unc = round(max(10.0, r_eq), 1)
            return GazMatch(
                lat=round(float(chosen["lat"]), 6),
                lon=round(float(chosen["lon"]), 6),
                location_precision=f"{unit_kind}_centroid",
                location_uncertainty_km=unc,
                location_uncertainty_basis="rural_mailing_city_heuristic_min_10km_or_unit_equiv_radius",
                gazetteer_geoid=str(chosen["GEOID"]),
                gazetteer_matched_name=str(chosen["NAME"]),
                gazetteer_lsad=str(chosen["LSAD"]) if pd.notna(chosen.get("LSAD")) else None,
                gazetteer_match_method=f"census_{unit_kind}_unique{suffix}",
                gazetteer_ambiguous_place=False,
                gazetteer_candidate_geoids=cand_geoids,
                gazetteer_unit_equiv_radius_km=r_eq,
            )

        # Multiple candidates share the normalized name in this state.
        # NEVER silently pick the largest! Disambiguate using reported county if available.
        if county_row is not None:
            c_lat, c_lon = float(county_row["lat"]), float(county_row["lon"])
            c_req = _equiv_radius_km(county_row["aland_sqmi"], county_row["awater_sqmi"])
            scored = sorted(
                ((haversine_km(float(c["lat"]), float(c["lon"]), c_lat, c_lon), c) for c in candidates),
                key=lambda x: x[0],
            )
            best_dist, best_c = scored[0]
            second_dist = scored[1][0]
            # Accept county disambiguation only if best candidate is plausibly in/near county and clearly closer
            if best_dist <= max(45.0, c_req * 1.5) and (second_dist - best_dist) >= 15.0:
                r_eq = _equiv_radius_km(best_c["aland_sqmi"], best_c["awater_sqmi"])
                unc = round(max(10.0, r_eq), 1)
                return GazMatch(
                    lat=round(float(best_c["lat"]), 6),
                    lon=round(float(best_c["lon"]), 6),
                    location_precision=f"{unit_kind}_centroid",
                    location_uncertainty_km=unc,
                    location_uncertainty_basis="disambiguated_by_county_proximity_rural_mailing_heuristic",
                    gazetteer_geoid=str(best_c["GEOID"]),
                    gazetteer_matched_name=str(best_c["NAME"]),
                    gazetteer_lsad=str(best_c["LSAD"]) if pd.notna(best_c.get("LSAD")) else None,
                    gazetteer_match_method=f"census_{unit_kind}_county_disambiguated{suffix}",
                    gazetteer_ambiguous_place=True,
                    gazetteer_candidate_geoids=cand_geoids,
                    gazetteer_unit_equiv_radius_km=r_eq,
                )
            # Could not cleanly disambiguate -> fall back to county centroid and preserve ambiguity flag
            unc = round(max(15.0, c_req * 1.25), 1)
            return GazMatch(
                lat=round(c_lat, 6),
                lon=round(c_lon, 6),
                location_precision="county_centroid",
                location_uncertainty_km=unc,
                location_uncertainty_basis="county_area_equiv_radius_x1.25_heuristic_ambiguous_place_fallback",
                gazetteer_geoid=str(county_row["GEOID"]),
                gazetteer_matched_name=str(county_row["NAME"]),
                gazetteer_lsad=None,
                gazetteer_match_method=f"census_county_fallback_ambiguous_{unit_kind}{suffix}",
                gazetteer_ambiguous_place=True,
                gazetteer_candidate_geoids=cand_geoids,
                gazetteer_unit_equiv_radius_km=c_req,
            )

        # No county available to disambiguate -> pick deterministic mean point with full bounding uncertainty
        mean_lat = sum(float(c["lat"]) for c in candidates) / len(candidates)
        mean_lon = sum(float(c["lon"]) for c in candidates) / len(candidates)
        max_spread = max(haversine_km(mean_lat, mean_lon, float(c["lat"]), float(c["lon"])) for c in candidates)
        return GazMatch(
            lat=round(mean_lat, 6),
            lon=round(mean_lon, 6),
            location_precision="ambiguous_place_unresolved",
            location_uncertainty_km=round(max(15.0, max_spread + 10.0), 1),
            location_uncertainty_basis="ambiguous_same_name_places_unresolved_bounding_radius",
            gazetteer_geoid=";".join(cand_geoids),
            gazetteer_matched_name=" | ".join(sorted(str(c["NAME"]) for c in candidates)),
            gazetteer_lsad=None,
            gazetteer_match_method=f"census_{unit_kind}_ambiguous_unresolved{suffix}",
            gazetteer_ambiguous_place=True,
            gazetteer_candidate_geoids=cand_geoids,
            gazetteer_unit_equiv_radius_km=round(max_spread, 2),
        )

    def locate(self, state: str, city: Optional[str], county: Optional[str]) -> Optional[GazMatch]:
        county_row = self._match_county(state, county)
        # Try exact proper name (strip_lsad=False) first so "Pearl City" matches "Pearl City village"
        # before ever stripping a trailing word like "City" / "Town".
        ck_exact = norm_name(city, strip_lsad=False)
        ck_stripped = norm_name(city, strip_lsad=True)
        typo_corrected = False
        if (state, ck_exact) in CITY_TYPO_FIXES:
            ck_exact = CITY_TYPO_FIXES[(state, ck_exact)]
            ck_stripped = ck_exact
            typo_corrected = True
        elif (state, ck_stripped) in CITY_TYPO_FIXES:
            ck_stripped = CITY_TYPO_FIXES[(state, ck_stripped)]
            typo_corrected = True

        for ck in dict.fromkeys([k for k in (ck_exact, ck_stripped) if k]):
            # 1. Incorporated Places / CDPs
            place_hits = self.places.get((state, ck), [])
            if place_hits:
                return self._resolve_candidates(place_hits, county_row, "place", typo_corrected=typo_corrected)
            # 2. County Subdivisions (New England towns, Midwest townships)
            cousub_hits = self.cousubs.get((state, ck), [])
            if cousub_hits:
                return self._resolve_candidates(cousub_hits, county_row, "cousub", typo_corrected=typo_corrected)

        # 3. County centroid fallback
        if county_row is not None:
            c_req = _equiv_radius_km(county_row["aland_sqmi"], county_row["awater_sqmi"])
            unc = round(max(15.0, c_req * 1.25), 1)
            return GazMatch(
                lat=round(float(county_row["lat"]), 6),
                lon=round(float(county_row["lon"]), 6),
                location_precision="county_centroid",
                location_uncertainty_km=unc,
                location_uncertainty_basis="county_area_equiv_radius_x1.25_heuristic",
                gazetteer_geoid=str(county_row["GEOID"]),
                gazetteer_matched_name=str(county_row["NAME"]),
                gazetteer_lsad=None,
                gazetteer_match_method="census_county_centroid",
                gazetteer_ambiguous_place=False,
                gazetteer_candidate_geoids=(str(county_row["GEOID"]),),
                gazetteer_unit_equiv_radius_km=c_req,
            )

        return None
