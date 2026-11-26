"""Assemble biogas_upgraders_and_offtakers.geojson from:
 1. EPA LMOP database: landfill-gas-to-RNG projects (coordinates published by EPA)
 2. EPA AgSTAR: farm/regional digesters whose biogas end use is pipeline injection or CNG (RNG upgrading)
"""
import hashlib
import json
import math

import pandas as pd

from common import PKG, RAW, STATES, in_us_bbox
from geo_utils import Gazetteer

LMOP_SRC = "EPA Landfill Methane Outreach Program (LMOP) Landfill and Project Database (lmopcompositedata.xlsx)"
AGSTAR_SRC = "EPA AgSTAR Livestock Anaerobic Digester Database (xlsx); coordinates from US Census Gazetteer 2023"
STATUS = {"Operational": "operational", "Construction": "under_construction", "Planned": "planned"}
SCFM_PER_MMSCFD = 1e6 / 1440


def lmop():
    d = pd.read_excel(RAW / "lmop.xlsx", sheet_name="LMOP Database")
    d = d[(d["Project Type Category"] == "Renewable Natural Gas") & d["Current Project Status"].isin(STATUS)]
    rows = []
    for _, r in d.iterrows():
        st = r["State"]
        lat, lon = r["Latitude"], r["Longitude"]
        if st not in STATES or pd.isna(lat) or pd.isna(lon) or not in_us_bbox(lat, lon):
            continue
        meth = str(r["RNG Delivery Method"])
        end_use = {"Pipeline Injection": "RNG_pipeline", "Local Use": "CNG"}.get(meth, "RNG_unspecified")
        flow = r["LFG Flow to Project (mmscfd)"]
        owners = r["Project Owner(s)"] if pd.notna(r["Project Owner(s)"]) else r["Project Developer(s)"]
        rows.append({
            "upgrader_id": f"LMOP-{r['Project ID']}-L{int(r['Landfill ID'])}",
            "name": f"{r['Landfill Name']} RNG" + ("" if pd.isna(r["Project Name"]) else f" ({r['Project Name']})"),
            "state_code": st,
            "lat": round(float(lat), 6), "lon": round(float(lon), 6),
            "facility_type": "landfill_gas_rng_plant",
            "end_use": end_use,
            "operational_status": STATUS[r["Current Project Status"]],
            "data_source": LMOP_SRC,
            "confidence_level": "verified",
            "county": r["County"] if pd.notna(r["County"]) else None,
            "city": r["City"] if pd.notna(r["City"]) else None,
            "operator_or_owner": owners if pd.notna(owners) else None,
            "end_users": r["End User(s)"] if pd.notna(r["End User(s)"]) else None,
            "raw_biogas_capacity_scfm": round(float(flow) * SCFM_PER_MMSCFD) if pd.notna(flow) else None,
            "capacity_basis": "LMOP 'LFG flow to project' (mmscfd) converted to SCFM" if pd.notna(flow) else None,
            "accepts_third_party_biogas": "unknown",
            "start_date": str(r["Project Start Date"])[:10] if pd.notna(r["Project Start Date"]) else None,
            "location_precision": "landfill_site_coordinates (EPA); plant is on/adjacent to landfill",
            "location_uncertainty_km": 1,
        })
    return pd.DataFrame(rows)


def agstar():
    a = pd.read_excel(RAW / "agstar.xlsx", sheet_name="Operational and Construction")
    a.columns = [c.strip() for c in a.columns]
    gz = Gazetteer()
    rows = []
    for _, r in a.iterrows():
        use = str(r["Biogas End Use(s)"])
        pipe, cng = "Pipeline Gas" in use, "CNG" in use
        if not (pipe or cng) or r["State"] not in STATES:
            continue
        loc = gz.locate(r["State"], r["City"], r["County"])
        if not loc:
            continue
        lat, lon, prec, unc = loc
        name = " ".join(str(r["Project Name"]).split())
        bg = r["Biogas Generation Estimate (cu-ft/day)"]
        rows.append({
            "upgrader_id": "AGS-" + hashlib.sha1(f"{name}|{r['City']}|{r['State']}".encode()).hexdigest()[:10],
            "name": name,
            "state_code": r["State"],
            "lat": round(lat, 6), "lon": round(lon, 6),
            "facility_type": "farm_digester_with_rng_upgrading",
            "end_use": "RNG_pipeline" if pipe else "CNG",
            "operational_status": STATUS[r["Status"]],
            "data_source": AGSTAR_SRC,
            "confidence_level": "estimated",
            "county": r["County"] if pd.notna(r["County"]) else None,
            "city": r["City"] if pd.notna(r["City"]) else None,
            "operator_or_owner": r["System Designer(s)/Developer(s) and Affiliates"] if pd.notna(r["System Designer(s)/Developer(s) and Affiliates"]) else None,
            "end_users": r["Receiving Utility"] if pd.notna(r["Receiving Utility"]) else None,
            "raw_biogas_capacity_scfm": round(float(bg) / 1440) if pd.notna(bg) else None,
            "capacity_basis": "AgSTAR reported biogas generation (cu-ft/day)/1440" if pd.notna(bg) else None,
            "accepts_third_party_biogas": "unknown",
            "start_date": str(int(r["Year Operational"])) if pd.notna(r["Year Operational"]) else None,
            "location_precision": prec,
            "location_uncertainty_km": unc,
        })
    return pd.DataFrame(rows)


def main():
    df = pd.concat([lmop(), agstar()], ignore_index=True)
    assert df.upgrader_id.is_unique, df[df.upgrader_id.duplicated()].upgrader_id.tolist()[:5]
    df = df.sort_values(["state_code", "facility_type", "name"]).reset_index(drop=True)
    feats = []
    for rec in df.to_dict("records"):
        rec = {k: (None if (isinstance(v, float) and math.isnan(v)) else v) for k, v in rec.items()}
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [rec["lon"], rec["lat"]]}, "properties": rec})
    (PKG / "biogas_upgraders_and_offtakers.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "name": "biogas_upgraders_and_offtakers", "features": feats},
        ensure_ascii=False, separators=(",", ":")))
    print(f"biogas_upgraders_and_offtakers: {len(df)}")
    print(df.groupby(["facility_type", "operational_status", "end_use"]).size().to_string())


if __name__ == "__main__":
    main()
