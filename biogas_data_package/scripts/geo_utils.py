"""Census Gazetteer lookup for AgSTAR records, which publish City/County but NO coordinates.

We never invent coordinates: we use the official US Census internal-point (centroid) of the named
place, falling back to the named county. Records get `location_precision` + an uncertainty estimate.
"""
import re

import pandas as pd

from common import RAW

_SUFFIX = r"\s+(city and borough|consolidated government|metropolitan government|unified government|urban county|" \
          r"city|town|village|borough|municipality|cdp|plantation|township|charter township|comunidad|zona urbana|" \
          r"county|parish|census area)(\s*\(balance\))?$"


def norm(s):
    s = str(s).lower().strip().replace(".", "").replace("'", "")
    s = re.sub(r"\bst\b", "saint", s)
    s = re.sub(r"\bste\b", "sainte", s)
    for _ in range(2):
        s = re.sub(_SUFFIX, "", s)
    return re.sub(r"\s+", " ", s).strip()


def _load(path, namecol="NAME"):
    d = pd.read_csv(path, sep="\t", dtype=str)
    d.columns = [c.strip() for c in d.columns]
    d["lat"] = pd.to_numeric(d["INTPTLAT"], errors="coerce")
    d["lon"] = pd.to_numeric(d["INTPTLONG"], errors="coerce")
    d["aland"] = pd.to_numeric(d["ALAND"], errors="coerce")
    d["key"] = d[namecol].map(norm)
    return d.sort_values("aland", ascending=False)  # largest first -> keep on duplicate names


class Gazetteer:
    def __init__(self):
        pl, co = _load(RAW / "gaz_place.txt"), _load(RAW / "gaz_county.txt")
        # first (largest by land area) wins on duplicate names
        self.place = {}
        for r in pl.itertuples():
            self.place.setdefault((r.USPS, r.key), (r.lat, r.lon))
        self.county = {}
        for r in co.itertuples():
            self.county.setdefault((r.USPS, r.key), (r.lat, r.lon))

    def locate(self, state, city, county):
        """returns (lat, lon, precision, uncertainty_km) or None"""
        hit = self.place.get((state, norm(city))) if city else None
        if hit:
            return hit[0], hit[1], "city_centroid", 10
        hit = self.county.get((state, norm(county))) if county else None
        if hit:
            return hit[0], hit[1], "county_centroid", 30
        return None
