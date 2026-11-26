# Biogas Data Package — Developer Handoff Guide

Data for a US-wide platform that evaluates using data-center waste heat (**60 °C supply / 40 °C return**) to run anaerobic digestion (AD) at nearby large organic-waste generators, with either on-site RNG upgrading (Scenario A) or raw-biogas supply to an existing upgrader (Scenario B).

Stack assumed: PostgreSQL + PostGIS, FastAPI, MapLibre/React. All coordinates are **WGS84 (EPSG:4326)**, GeoJSON order `[lon, lat]`.

## 1. Folder structure

```
biogas_data_package/
├── waste_generators.geojson            # 1,414 large organic-waste generators (Point)
├── waste_generators.csv                # same rows, flat (lat/lon columns)
├── biogas_upgraders_and_offtakers.geojson   # 483 RNG/CNG upgrading & injection sites (Point)
├── feedstock_biogas_specs.json         # 10 feedstocks, engineering conversion table (PK = feedstock_id)
├── us_state_biogas_policy.json         # 51 records: 50 states + DC (PK = state_code)
├── biogas_economics_config.json        # configurable financial assumptions (all `estimated`)
├── build_manifest.json                 # source endpoints, status, filters, known limitations
└── DATA_DICTIONARY.md                  # this file
scripts/                                # reproducible ETL (run_all.py), validate_package.py
```

Rebuild: `python3 scripts/run_all.py` (needs network; `SKIP_FETCH=1` reuses `raw_cache/`). Validate: `python3 scripts/validate_package.py`.

### Relationships

```
waste_generators.primary_feedstock_id ──► feedstock_biogas_specs.<feedstock_id>
waste_generators.state_code           ──► us_state_biogas_policy.state_code
biogas_upgraders_and_offtakers.state_code ─► us_state_biogas_policy.state_code
economics_config.logistics.*_by_feedstock keys ─► feedstock_id
```

## 2. Data integrity & confidence semantics (read this first)

Nothing is mocked. Every record has `data_source` and `confidence_level` (`verified` | `estimated`).

* **`verified`** = the existence and location come straight from a public registry record.
* **`estimated`** = any modeled, derived, or centroid-based value is involved. The record-level value is the **weakest** component. Component flags `location_confidence` / `volume_confidence` are also given.

| Dataset | Record-level confidence | Why |
|---|---|---|
| Generators from EPA Excess Food Opportunities Map (EFOM) | `estimated` | Location geocoded by EPA (`location_confidence=verified`); **tonnage is EPA's modeled excess-food estimate** (midpoint of low/high), not metered |
| Generators from EPA AgSTAR | `estimated` | AgSTAR has **no coordinates** → Census place/county centroid; tonnage from head counts × ASABE factor |
| Upgraders from EPA LMOP (landfill-gas RNG) | `verified` | EPA-published coordinates (landfill site; plant on/adjacent) |
| Upgraders from EPA AgSTAR (pipeline/CNG digesters) | `estimated` | Centroid coordinates |
| Feedstock specs, policy, economics | `estimated` | Literature/curated values |

**Known limitations (important for UI/UX):**
1. **AgSTAR locations are centroids** (`location_precision` = `city_centroid` ≈ ±10 km, or `county_centroid` ≈ ±30 km; see `location_uncertainty_km`). 386 of 437 farm generators use city centroids, 51 use county centroids. Show an uncertainty circle and do not claim street-level accuracy. 30 km radius queries on these points can mis-include/exclude sites.
2. **CAFO coverage is limited to AgSTAR-listed operations (existing digester projects, operational + construction).** No national public CAFO dataset with head counts exists (EPA NPDES data lacks animal counts). CAFOs without digesters are not included. Livestock with an existing digester has `has_existing_digester=true` (the feedstock may already be committed).
3. **EFOM volumes are modeled** (employee-count-based) “excess food” estimates, a proxy for process residuals, not measured. Sites with midpoint < 1,000 t/yr, retail bakeries, animal-feed plants, bottled water/ice and sites with no estimate were removed. 24 sites above 250,000 t/yr were removed as corporate-wide artifacts attached to one address (e.g. an HQ). Duplicate registrants at one site were collapsed to the largest.
4. AgSTAR rows without head counts get tonnage **back-calculated from reported biogas** (`volume_basis` says which); this is a lower bound for co-digesting systems.
5. The AgSTAR spreadsheet at EPA's stable URL is the latest published release at build time (see `build_manifest.json`); LMOP is the 2024-09 composite file.
6. Policy values (ban status, clean-fuel credit values, tipping fees, permitting scores) are curated; see `field_confidence` per field. Tipping fees for most states are **EREF regional averages**, not state measurements (`tipping_fee_basis`). Verify with state agencies before regulatory/financial decisions.
7. `accepts_third_party_biogas` for upgraders is `unknown` for every site (no public registry publishes this). Treat as a sales-lead flag, not an assurance.

## 3. File schemas

### 3.1 `waste_generators.geojson` / `.csv`

| Field | Type | Unit / values | Notes |
|---|---|---|---|
| `facility_id` | string PK | `EFOM-<id>` or `AGS-<hash>` | stable across rebuilds |
| `name` | string | | as published |
| `state_code` | string FK | USPS 2-letter | → policy |
| `county` | string | | |
| `lat`, `lon` | float | decimal degrees WGS84 | also in geometry |
| `facility_category` | enum | `dairy_farm`, `swine_farm`, `beef_farm`, `poultry_farm`, `dairy_processing`, `meatpacking`, `brewery`, `beverage_processing`, `fruit_veg_processing`, `food_processing` | |
| `primary_feedstock_id` | string FK | see §3.3 | |
| `estimated_wet_tons_per_year` | float | tons of wet feedstock per year (see unit note below) | EFOM: midpoint of low/high; AgSTAR: see `volume_basis` |
| `data_source` | string | | |
| `confidence_level` | enum | `verified`/`estimated` | |
| `location_confidence`, `volume_confidence` | enum | | |
| `location_precision` | string | `geocoded_street_address`, `city_centroid`, `county_centroid` | |
| `location_uncertainty_km` | float | km | 0.1 for geocoded addresses |
| `volume_basis` | string | | how the tonnage was derived |
| `volume_low_tons_per_year`, `volume_high_tons_per_year` | float | | EFOM only (null for AgSTAR) |
| `naics_code`, `naics_description`, `address`, `city` | string | | EFOM only (`city` also AgSTAR) |
| `animal_count` | int | heads | AgSTAR only (sum of reported species) |
| `has_existing_digester` | bool | | `true` for AgSTAR, null for EFOM |

> Unit note: EFOM publishes “tons per year” (US short tons in EPA documentation) and AgSTAR factors are metric. The difference is ~10%, well inside the `estimated` uncertainty; the app should treat the column as a consistent “t/yr” planning number.

### 3.2 `biogas_upgraders_and_offtakers.geojson`

| Field | Type | Values / unit |
|---|---|---|
| `upgrader_id` | string PK | `LMOP-<projectid>-L<landfillid>` or `AGS-<hash>` |
| `name`, `state_code` (FK), `county`, `city`, `lat`, `lon` | | |
| `facility_type` | enum | `landfill_gas_rng_plant`, `farm_digester_with_rng_upgrading` |
| `end_use` | enum | `RNG_pipeline`, `CNG` (vehicle fuel / local use), `RNG_unspecified` |
| `operational_status` | enum | `operational`, `under_construction`, `planned` |
| `raw_biogas_capacity_scfm` | int | SCFM raw biogas into the project (from reported flow); may be null |
| `capacity_basis` | string | how capacity was derived |
| `operator_or_owner`, `end_users` | string | as published (AgSTAR: developer / receiving utility) |
| `accepts_third_party_biogas` | string | always `unknown` |
| `start_date` | string | year or ISO date |
| `location_precision`, `location_uncertainty_km` | | |
| `data_source`, `confidence_level` | | |

Shut-down projects are excluded. Combination LMOP projects appear once per landfill location.

### 3.3 `feedstock_biogas_specs.json`

Object keyed by `feedstock_id` (`dairy_manure`, `swine_manure`, `beef_cattle_manure`, `poultry_manure`, `dairy_processing_waste`, `meat_processing_waste`, `brewery_waste`, `fruit_veg_waste`, `food_processing_residuals`, `beverage_residuals`).

| Field | Unit | Meaning |
|---|---|---|
| `display_name` | | |
| `total_solids_pct` | % of wet mass | TS |
| `volatile_solids_pct_of_ts` | % of TS | VS |
| `bmp_m3_ch4_per_ton_vs` | m³ CH₄ / t VS | lab-scale maximum (BMP) |
| `bmp_realization_factor` | 0–1 | fraction of BMP achieved in full-scale |
| `methane_content_pct` | % vol | CH₄ in raw biogas |
| `recommended_regime` | `mesophilic_37C` \| `thermophilic_55C` | |
| `thermal_demand_kwh_th_per_ton_wet` | kWh_th / t wet | = cp × (T_reactor − 10 °C inlet) × 1.25 losses; assumptions in `thermal_demand_assumptions` |
| `datacenter_water_compatibility` | `direct_use` \| `marginal_needs_heat_pump_boost` | vs 60 °C supply / 40 °C return; explanation in `datacenter_water_note` |
| `hrt_days` | days | hydraulic retention time |
| `digestate_yield_ton_per_ton_wet` | t / t wet | mass balance (feed minus biogas mass) |
| `derived_ch4_m3_per_ton_wet` | m³ CH₄ / t wet | = TS × VS × BMP × realization |
| `derived_biogas_m3_per_ton_wet` | m³ biogas / t wet | |
| `derived_energy_mmbtu_ch4_hhv_per_ton_wet` | MMBtu / t wet | HHV, 0.03572 MMBtu/m³ |
| `manure_excretion_ton_per_head_year` | t / head / yr | livestock only; basis in `head_basis` |
| `design_note`, `literature_source`, `data_source`, `confidence_level` | | |

Only `beverage_residuals` is thermophilic (stillage-type feed): a 60 °C supply cannot reach a 55 °C reactor directly with a 40 °C return → feed pre-heat plus heat pump / boiler boost. All mesophilic feedstocks are directly serviceable.

### 3.4 `us_state_biogas_policy.json`

Array of 51 objects. Key fields: `state_code` (PK), `state_name`, `has_organic_landfill_ban` (+`organic_landfill_ban_note`), `has_clean_fuel_standard` (+`clean_fuel_standard_name`, `clean_fuel_credit_price_usd_per_tco2e`, **`clean_fuel_credit_usd_per_mmbtu`** [manure/ag RNG] and `..._food_waste_rng`, method in `clean_fuel_credit_method`), `state_biogas_incentives_summary`, `avg_landfill_tipping_fee_usd_per_ton` (+`tipping_fee_basis`), `permitting_complexity_score` (1 easiest … 5 hardest; analyst heuristic), `field_confidence` (per field), `data_source`, `confidence_level`.

Clean-fuel standards flagged: CA (LCFS), OR (CFP), WA (CFS). Credit values are order-of-magnitude estimates; real value requires a certified carbon-intensity pathway.

### 3.5 `biogas_economics_config.json`

Every parameter object has the shape `{ "value", "unit", "low", "high", "confidence_level": "estimated", "source" }` so it can drive UI sliders. Sections: `_meta` (conversions, data-center loop, discount rate), `scenario_A_onsite_biogas_and_rng_upgrading` (CAPEX per MWth and per SCFM, OPEX %, parasitic kWh, RNG price, D3/D5 RINs, 45Z, digestate), `scenario_B_raw_biogas_to_external_upgrader` (digester-only CAPEX, pipeline $/km, raw-gas transfer price), `logistics` (trucking $/ton-km, haul radii per feedstock, tipping-fee capture fraction). Policy-driven credits live in the policy file. Treat all values as screening-grade and replace with quotes.

## 4. Loading into PostgreSQL / PostGIS

```bash
createdb biogas && psql biogas -c "CREATE EXTENSION IF NOT EXISTS postgis;"
cd biogas_data_package
```

### 4a. Spatial layers with `ogr2ogr`

```bash
ogr2ogr -f PostgreSQL PG:"dbname=biogas host=localhost user=postgres" waste_generators.geojson \
  -nln waste_generators -nlt POINT -lco GEOMETRY_NAME=geom -lco FID=gid -lco SPATIAL_INDEX=GIST \
  -lco PRECISION=NO -t_srs EPSG:4326 -overwrite

ogr2ogr -f PostgreSQL PG:"dbname=biogas host=localhost user=postgres" biogas_upgraders_and_offtakers.geojson \
  -nln biogas_upgraders -nlt POINT -lco GEOMETRY_NAME=geom -lco FID=gid -lco SPATIAL_INDEX=GIST \
  -lco PRECISION=NO -t_srs EPSG:4326 -overwrite
```

Then keys, a **geography** index (so distances are in metres):

```sql
ALTER TABLE waste_generators   ADD CONSTRAINT waste_generators_pk   PRIMARY KEY (facility_id);
ALTER TABLE biogas_upgraders   ADD CONSTRAINT biogas_upgraders_pk   PRIMARY KEY (upgrader_id);
CREATE INDEX waste_generators_geog_idx ON waste_generators USING GIST ((geom::geography));
CREATE INDEX biogas_upgraders_geog_idx ON biogas_upgraders USING GIST ((geom::geography));
CREATE INDEX waste_generators_state_idx ON waste_generators (state_code);
```

### 4b. Alternative: explicit `CREATE TABLE` + CSV (generators)

```sql
CREATE TABLE waste_generators_csv (
  facility_id text PRIMARY KEY, name text, state_code char(2), county text,
  lat double precision NOT NULL, lon double precision NOT NULL,
  facility_category text, primary_feedstock_id text,
  estimated_wet_tons_per_year double precision, data_source text, confidence_level text,
  location_confidence text, volume_confidence text, location_precision text,
  location_uncertainty_km double precision, volume_basis text,
  volume_low_tons_per_year double precision, volume_high_tons_per_year double precision,
  naics_code text, naics_description text, address text, city text,
  animal_count integer, has_existing_digester boolean,
  geom geometry(Point, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)) STORED
);
\copy waste_generators_csv (facility_id,name,state_code,county,lat,lon,facility_category,primary_feedstock_id,estimated_wet_tons_per_year,data_source,confidence_level,location_confidence,volume_confidence,location_precision,location_uncertainty_km,volume_basis,volume_low_tons_per_year,volume_high_tons_per_year,naics_code,naics_description,address,city,animal_count,has_existing_digester) FROM 'waste_generators.csv' CSV HEADER
CREATE INDEX waste_generators_csv_gix ON waste_generators_csv USING GIST (geom);
```

### 4c. Feedstock and policy tables (JSON → SQL via `psql`)

```sql
\set specs `cat feedstock_biogas_specs.json`
CREATE TABLE feedstock_biogas_specs AS
SELECT key AS feedstock_id,
       value->>'display_name'                                     AS display_name,
       (value->>'total_solids_pct')::numeric                      AS total_solids_pct,
       (value->>'volatile_solids_pct_of_ts')::numeric             AS volatile_solids_pct_of_ts,
       (value->>'bmp_m3_ch4_per_ton_vs')::numeric                 AS bmp_m3_ch4_per_ton_vs,
       value->>'recommended_regime'                               AS recommended_regime,
       (value->>'thermal_demand_kwh_th_per_ton_wet')::numeric     AS thermal_demand_kwh_th_per_ton_wet,
       (value->>'hrt_days')::numeric                              AS hrt_days,
       (value->>'digestate_yield_ton_per_ton_wet')::numeric       AS digestate_yield_ton_per_ton_wet,
       (value->>'derived_ch4_m3_per_ton_wet')::numeric            AS derived_ch4_m3_per_ton_wet,
       (value->>'derived_biogas_m3_per_ton_wet')::numeric         AS derived_biogas_m3_per_ton_wet,
       value->>'datacenter_water_compatibility'                   AS datacenter_water_compatibility,
       value->>'literature_source'                                AS literature_source,
       value->>'confidence_level'                                 AS confidence_level
FROM jsonb_each(:'specs'::jsonb);
ALTER TABLE feedstock_biogas_specs ADD PRIMARY KEY (feedstock_id);

\set pol `cat us_state_biogas_policy.json`
CREATE TABLE us_state_biogas_policy AS
SELECT * FROM jsonb_to_recordset(:'pol'::jsonb) AS t(
  state_code text, state_name text, has_organic_landfill_ban boolean, organic_landfill_ban_note text,
  has_clean_fuel_standard boolean, clean_fuel_standard_name text,
  clean_fuel_credit_usd_per_mmbtu numeric, clean_fuel_credit_usd_per_mmbtu_food_waste_rng numeric,
  state_biogas_incentives_summary text, avg_landfill_tipping_fee_usd_per_ton numeric,
  permitting_complexity_score int, confidence_level text);
ALTER TABLE us_state_biogas_policy ADD PRIMARY KEY (state_code);

ALTER TABLE waste_generators ADD FOREIGN KEY (primary_feedstock_id) REFERENCES feedstock_biogas_specs(feedstock_id);
ALTER TABLE waste_generators ADD FOREIGN KEY (state_code) REFERENCES us_state_biogas_policy(state_code);
ALTER TABLE biogas_upgraders ADD FOREIGN KEY (state_code) REFERENCES us_state_biogas_policy(state_code);
```

## 5. Sample query: everything within 30 km of a data center

Replace `:dc_lat`, `:dc_lon` (e.g. `psql -v dc_lat=39.0438 -v dc_lon=-77.4874`). Geography casts give a true-metre radius and use the GiST indexes from §4a.

**Query 1 — generators within 30 km, with per-site potential and a totals row**

```sql
WITH dc AS (
  SELECT ST_SetSRID(ST_MakePoint(:dc_lon, :dc_lat), 4326)::geography AS g
),
gens AS (
  SELECT w.facility_id, w.name, w.facility_category, w.primary_feedstock_id,
         w.estimated_wet_tons_per_year AS tons,
         w.location_uncertainty_km,
         ROUND((ST_Distance(w.geom::geography, dc.g) / 1000)::numeric, 1)                 AS km,
         w.estimated_wet_tons_per_year * f.derived_ch4_m3_per_ton_wet                     AS ch4_m3_per_year,
         w.estimated_wet_tons_per_year * f.derived_biogas_m3_per_ton_wet                  AS biogas_m3_per_year,
         w.estimated_wet_tons_per_year * f.thermal_demand_kwh_th_per_ton_wet / 1000.0     AS heat_mwh_th_per_year
  FROM waste_generators w
  JOIN feedstock_biogas_specs f ON f.feedstock_id = w.primary_feedstock_id
  CROSS JOIN dc
  WHERE ST_DWithin(w.geom::geography, dc.g, 30000)
)
SELECT COALESCE(facility_id, 'TOTAL')                       AS facility_id,
       MAX(name)                                            AS name,
       MAX(facility_category)                               AS facility_category,
       MIN(km)                                              AS km,
       ROUND(SUM(tons))                                     AS wet_tons_per_year,
       ROUND(SUM(ch4_m3_per_year))                          AS ch4_m3_per_year,
       ROUND(SUM(biogas_m3_per_year))                       AS biogas_m3_per_year,
       ROUND(SUM(ch4_m3_per_year) * 0.03572)                AS ch4_mmbtu_per_year,
       ROUND(SUM(heat_mwh_th_per_year))                     AS digester_heat_demand_mwh_th_per_year,
       ROUND(SUM(heat_mwh_th_per_year) / 8.76)              AS avg_heat_load_kw_th
FROM gens
GROUP BY ROLLUP (facility_id)
ORDER BY (facility_id IS NULL), km;
```

`avg_heat_load_kw_th` = annual MWh_th ÷ 8,760 h × 1,000, i.e. the average thermal load the 60 °C/40 °C loop must supply to the digesters. Treat `location_uncertainty_km` as each point's positional error.

**Query 2 — existing upgraders / offtakers within 30 km**

```sql
SELECT u.upgrader_id, u.name, u.facility_type, u.end_use, u.operational_status,
       u.raw_biogas_capacity_scfm, u.confidence_level,
       ROUND((ST_Distance(u.geom::geography, p.g) / 1000)::numeric, 1) AS km
FROM biogas_upgraders u
CROSS JOIN (SELECT ST_SetSRID(ST_MakePoint(:dc_lon, :dc_lat), 4326)::geography AS g) p
WHERE ST_DWithin(u.geom::geography, p.g, 30000)
ORDER BY km;
```

## 6. MapLibre tips

* Serve `waste_generators` and `biogas_upgraders` as vector tiles (`ST_AsMVT`) or load the GeoJSON directly (1.4 MB + 0.4 MB, fine for MapLibre).
* Style by `confidence_level`, draw uncertainty circles from `location_uncertainty_km`, and show `data_source` in popups.
