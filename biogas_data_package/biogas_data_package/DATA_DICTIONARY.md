# Biogas Data Package (v2.0) — BioLoop Developer Handoff Guide

Production-ready, auditable US-wide biogas & waste-heat valorization data package for BioLoop (React, MapLibre, FastAPI, PostgreSQL/PostGIS).

All coordinates are **WGS84 (EPSG:4326)**, GeoJSON order `[lon, lat]`. All normalized mass columns are **wet metric tonnes (`1,000 kg`) per year**. All monetary parameters are reconciled to **USD (2026 real)**.

---

## 1. Package Inventory

```text
biogas_data_package/
├── waste_generators.geojson / .csv                    # 1,435 industrial food/bev + AgSTAR livestock generators
├── generator_feedstock_streams.csv                    # 1,446 normalized feedstock streams (splits multi-species farms)
├── biogas_upgraders_and_offtakers.geojson / .csv      # 485 LMOP + AgSTAR RNG/CNG upgrader leads
├── physical_sites.geojson / .csv                      # 1,665 unified physical sites (links dual-role & multi-project sites)
├── municipal_organics_programs_and_audits.geojson/.csv# 285 records: 10 measured Socrata municipal streams + 275 EPA SSO programs
├── municipal_organics_processors.geojson / .csv       # 6,520 existing composting (5,140) & non-farm AD (1,380) processors
├── municipal_organics_coverage_by_state.json / .csv   # 51 rows (50 states + DC): explicit geographic coverage & empty-search guard
├── feedstock_biogas_specs.json                        # 18 feedstocks (incl. explicit proxies, unknown_waste_stream, mixed_livestock_manure_blend)
├── us_state_biogas_policy.json                        # 51 jurisdictions: field-level verified statutes, regional tipping-fee flags
├── biogas_economics_config.json                       # 2026 real USD screening config (unconfirmed credits/tipping/digestate disabled by default)
├── bioloop_biogas_inventory.xlsx                      # BioLoop 6-sheet audit workbook (Locations, Evidence, Pairings, Sources, Assumptions, Coverage_QA)
├── build_manifest.json                                # Source URLs, HTTP dates, SHA-256 hashes, filter/merge counts, remaining unknowns
└── DATA_DICTIONARY.md                                 # This file
scripts/                                               # Modular ETL, siting_screen.py, thermal_screen.py, validate_package.py, test_package.py
```

Rebuild & verify (atomic stage → validate → test → publish):
```bash
python3 scripts/run_all.py                 # full fetch + build + validate + test + atomic publish
SKIP_FETCH=1 python3 scripts/run_all.py    # deterministic offline rebuild from raw_cache/
python3 scripts/validate_package.py        # substantive validation & CSV/GeoJSON cell-by-cell parity
python3 scripts/test_package.py            # 12 acceptance & integrity tests
```

---

## 2. Core Data-Integrity Semantics (Read Before Integration)

1. **Mass unit normalization (P0-1)**:
   - EPA EFOM publishes **U.S. short tons/year**; AgSTAR ASABE D384.2 factors are **metric tonnes/year**.
   - Original values & units are preserved (`reported_mass_value`, `reported_mass_unit`, `reported_low_value`, `reported_high_value`).
   - Normalized fields (`estimated_generation_wet_tonnes_per_year`, `estimated_generation_low_wet_tonnes_per_year`, `estimated_generation_high_wet_tonnes_per_year`) convert U.S. short tons using `0.90718474` (`1,000 short tons -> 907.18474 metric tonnes`). All downstream gas, heat, hauling, tipping-fee, and economic calculations use **wet metric tonnes**.
2. **Gross generation ≠ available project feedstock (P0-2)**:
   - `estimated_generation_wet_tonnes_per_year` is modeled gross generation.
   - `collectible_wet_tonnes_per_year`, `contracted_or_committed_wet_tonnes_per_year`, and `uncommitted_available_wet_tonnes_per_year` are **`null`** without site audit/contract evidence.
   - AgSTAR `source_project_status` (`Operational` vs `Construction`) is preserved: `has_operating_digester = true` ONLY for `Operational`, `false` for `Construction`, and `null` for EFOM (`unknown`).
   - Multi-species livestock farms (`is_multi_species_livestock = true`) retain per-species heads and wet tonnes AND map to `primary_feedstock_id = "mixed_livestock_manure_blend"` (null single-species BMP) so queries MUST join `generator_feedstock_streams.csv` instead of applying one species' BMP to total mass.
3. **Upgrader reported flow ≠ capacity ≠ willingness to buy (P0-3)**:
   - Legacy `raw_biogas_capacity_scfm` has been **removed** and replaced by `reported_gas_flow_value`, `reported_gas_flow_unit`, `reported_gas_flow_scfm_equiv`, and `reported_gas_flow_basis`.
   - `design_upgrading_capacity_scfm` and `spare_upgrading_capacity_scfm` are **`null`** (neither LMOP nor AgSTAR publishes nameplate or spare upgrading capacity).
   - Every LMOP/AgSTAR record currently has `accepts_third_party_biogas = "unknown"`, `offtake_role_status = "unverified_lead"`, `confirmed_offtake_capacity_scfm = 0.0`, and `scenario_b_eligible = false`. An operating plant with reported flow and unknown third-party acceptance appears as a lead and **cannot enable Scenario B**.
4. **NAICS feedstock classification (P0-4)**:
   - Source `naics_code` and `naics_description` are always preserved.
   - Unambiguous food/beverage industries map to explicitly labeled `*_proxy` feedstocks (`is_industry_proxy = true`).
   - Ambiguous NAICS codes — including **`312111` (Soft Drink Manufacturing)**, `311999`, `311942`, `311930`, and `311920` — map to `unknown_waste_stream` (`recommended_regime = "unknown"`, `null` gas/heat yields). Soft-drink plants can never inherit a distillery stillage or thermophilic thermal model from NAICS alone.
5. **Physical sites vs. projects (P1-5)**:
   - `physical_sites.geojson` / `.csv` is the canonical site entity (`SITE-LMOP-L<id>`, `SITE-AGS-<hash>`, `SITE-EFOM-<id>`).
   - 12 LMOP landfills host 2–4 distinct RNG projects/expansions (with mixed operational/planned statuses preserved in `project_statuses_present`). Multi-project landfills have `can_sum_project_flows = false` so queries never double-count landfill gas flows across expansions.
   - 238 AgSTAR sites that appear in both `waste_generators` and `biogas_upgraders_and_offtakers` share one `site_id` (`is_dual_role_generator_and_upgrader = true`) and cross-link via `linked_upgrader_id` ↔ `linked_generator_id`.
   - EFOM deduplication uses an auditable exact normalized `(state, city, street_address, naics_6)` merge rule that retains every merged `UniqueID` in `merged_source_ids` and logs all clusters in `raw_cache/efom_merge_audit.json`.
6. **Location uncertainty, three distances, and cross-state search (P1-6)**:
   - AgSTAR sites carry `gazetteer_geoid`, `gazetteer_matched_name`, `gazetteer_match_method`, `gazetteer_ambiguous_place`, `gazetteer_candidate_geoids`, `location_uncertainty_km`, and `location_uncertainty_basis`.
   - Same-name places in a state are NEVER silently resolved by largest land area; they are flagged `gazetteer_ambiguous_place = true` and disambiguated by county proximity (or fall back to county centroid).
   - Distance screening (`scripts/siting_screen.py` & SQL below) evaluates **three separate legs** (`dc_to_digester`, `generator_to_digester`, `digester_to_upgrader`), labels `straight_line_distance_km` separately from `route_distance_km` (`null` unless routed), flags boundary overlaps as `distance_uncertain = true`, and NEVER filters out cross-state matches.
7. **Municipal organics & empty-search guard (P1-7)**:
   - `municipal_organics_programs_and_audits` separates metered municipal collection/WRRF co-digestion (`measured_wet_tonnes_per_year`, 10 verified records across NYC, Seattle, Cambridge MA, Ramsey County MN, Providence RI) from EPA SSO program presence (275 communities with households & existing processor commitments, `measured_wet_tonnes_per_year = null`).
   - `municipal_organics_coverage_by_state.json` covers all 50 states + DC with `empty_search_interpretation = "absence_of_evidence_not_absence_of_municipal_waste"`.
8. **Thermal coupling screen (P1-8)**:
   - Blanket `datacenter_water_compatibility` flags have been removed.
   - `feedstock_biogas_specs.json` splits modeled `modeled_preheat_kwh_th_per_wet_tonne_ref` from `modeled_maintenance_loss_kwh_th_per_wet_tonne_ref` (both modeled reference-climate demand, separate from measured DC supply).
   - `scripts/thermal_screen.py` treats 60 °C / 40 °C as a reference case. Missing heat supply, pipe distance, return limit, or reactor maintenance demand leaves feasibility unverified. Explicit zeros remain valid inputs. Planned facilities and design-only or reference inputs produce illustrative scenarios. A series exchanger arrangement requires a separate heat balance.
9. **Auditable 2026 economics (P2-9) & field-level policy (P2-10)**:
   - All monetary parameters in `biogas_economics_config.json` are escalated to **2026 real USD** with `source_value_2024_usd` and `escalation_factor_2024_to_2026` preserved, plus explicit `mass_basis`, `gas_condition_basis`, and `heating_value_basis`.
   - Confirmed `$0/wet tonne` at-gate waste purchase price is separate from hauling, handling, and disposal. Tipping fees, digestate sales, and policy credits default to `enabled_by_default = false`. Percentage fixed O&M (`non_energy_fixed_om_pct_of_capex`) explicitly lists `includes` (labor/maintenance) and `excludes` (parasitic electricity) to prevent double-counting.
   - `us_state_biogas_policy.json` uses `null`/`"unknown"` (never unsourced `false`/`0`) for unaudited states, marks **New Mexico CTFP** (`20.2.92 NMAC`, effective `2026-04-01`) as `has_clean_fuel_standard = true` with `illustrative_credit_price_usd_per_tco2e = null`, publishes `official_source`/`effective_date`/`applicability`/`review_date` per verified program, and explicitly flags EREF regional tipping-fee proxies (`tipping_fee_is_regional_proxy = true`).

---

## 3. Old-to-New Field Map (v1 → v2)

| File | Old Field (v1) | New Field(s) (v2) | Notes |
|---|---|---|---|
| `waste_generators` | `facility_id` (`AGS-...`) | `facility_id` (`GEN-AGS-...`), `site_id` (`SITE-AGS-...`), `linked_upgrader_id` | Separates generator role from shared physical site |
| `waste_generators` | `estimated_wet_tons_per_year` | `reported_mass_value`, `reported_mass_unit`, `estimated_generation_wet_tonnes_per_year` | Exact short-ton (`0.90718474`) normalization |
| `waste_generators` | `volume_low/high_tons_per_year` | `reported_low/high_value`, `estimated_generation_low/high_wet_tonnes_per_year` | Normalized metric bounds |
| `waste_generators` | `has_existing_digester` | `source_project_status`, `existing_digester_status`, `has_operating_digester`, `feedstock_availability_status` | Distinguishes Operational vs Construction |
| `waste_generators` | `animal_count` | `is_multi_species_livestock`, `dairy_head`, `beef_head`, `swine_head`, `poultry_head`, `*_manure_wet_tonnes_per_year` | Retains species-level mass + `generator_feedstock_streams.csv` |
| `waste_generators` | *(none)* | `collectible_wet_tonnes_per_year`, `contracted_or_committed_wet_tonnes_per_year`, `uncommitted_available_wet_tonnes_per_year` | Explicitly `null` without audit/contract |
| `waste_generators` | *(none)* | `gazetteer_geoid`, `gazetteer_matched_name`, `gazetteer_match_method`, `gazetteer_ambiguous_place`, `gazetteer_candidate_geoids` | Full Census Gazetteer provenance |
| `waste_generators` | *(none)* | `merged_source_ids`, `merged_record_count`, `merge_rule_applied` | Auditable EFOM merge trail |
| `biogas_upgraders` | `raw_biogas_capacity_scfm` | `reported_gas_flow_value`, `reported_gas_flow_unit`, `reported_gas_flow_scfm_equiv`, `reported_gas_flow_basis` | Renamed; NOT design capacity |
| `biogas_upgraders` | `capacity_basis` | `design_upgrading_capacity_scfm` (null), `spare_upgrading_capacity_scfm` (null), `offtake_role_status`, `confirmed_offtake_capacity_scfm` (0.0), `scenario_b_eligible` (false) | Explicit lead vs confirmed offtaker gating |
| `biogas_upgraders` | `upgrader_id` (`LMOP-...`/`AGS-...`) | `upgrader_id` (`UPG-LMOP-...`/`UPG-AGS-...`), `site_id`, `site_project_count`, `project_relationship`, `can_sum_site_flows`, `linked_generator_id` | Site vs project separation |
| `feedstock_biogas_specs` | `datacenter_water_compatibility` | *(removed)*; replaced by `modeled_preheat_kwh_th_per_wet_tonne_ref`, `modeled_maintenance_loss_kwh_th_per_wet_tonne_ref`, `thermal_screen.py` | No blanket compatibility flags |
| `feedstock_biogas_specs` | `beverage_residuals` | `brewery_residuals_proxy`, `winery_residuals_proxy`, `distillery_stillage_proxy`, `unknown_waste_stream` | Soft drinks (`312111`) -> `unknown_waste_stream` |
| `us_state_biogas_policy` | `clean_fuel_credit_usd_per_mmbtu` (0.0 default) | `clean_fuel_standard_program.{status, official_source, effective_date, applicability, review_date, illustrative_*_usd_per_mmbtu_hhv, confirmed_credit_usd_per_mmbtu_hhv}` | `null` when unknown/unestablished; NM active `2026-04-01` |
| `us_state_biogas_policy` | `avg_landfill_tipping_fee_usd_per_ton` | `avg_landfill_tipping_fee_usd_per_short_ton`, `avg_landfill_tipping_fee_usd_per_metric_tonne`, `tipping_fee_scope`, `tipping_fee_is_regional_proxy` | Regional proxies explicitly flagged |
| `biogas_economics_config` | `annual_opex_pct_of_capex` (7.0%) | `non_energy_fixed_om_pct_of_capex` (4.0%, explicit `includes`/`excludes`) | Prevents double-counting parasitic power |

---

## 4. Loading into PostgreSQL / PostGIS

```bash
createdb bioloop && psql bioloop -c "CREATE EXTENSION IF NOT EXISTS postgis;"
cd biogas_data_package

for layer in physical_sites waste_generators biogas_upgraders_and_offtakers municipal_organics_programs_and_audits municipal_organics_processors; do
  ogr2ogr -f PostgreSQL PG:"dbname=bioloop host=localhost user=postgres" "${layer}.geojson" \
    -nln "${layer}" -nlt POINT -lco GEOMETRY_NAME=geom -lco FID=gid -lco SPATIAL_INDEX=GIST \
    -lco PRECISION=NO -t_srs EPSG:4326 -overwrite
done
```

```sql
ALTER TABLE physical_sites                         ADD PRIMARY KEY (site_id);
ALTER TABLE waste_generators                       ADD PRIMARY KEY (facility_id);
ALTER TABLE biogas_upgraders_and_offtakers         ADD PRIMARY KEY (upgrader_id);
ALTER TABLE municipal_organics_programs_and_audits ADD PRIMARY KEY (record_id);
ALTER TABLE municipal_organics_processors          ADD PRIMARY KEY (processor_id);

CREATE INDEX waste_generators_geog_idx  ON waste_generators USING GIST ((geom::geography));
CREATE INDEX biogas_upgraders_geog_idx  ON biogas_upgraders_and_offtakers USING GIST ((geom::geography));
CREATE INDEX muni_programs_geog_idx     ON municipal_organics_programs_and_audits USING GIST ((geom::geography));
```

---

## 5. Sample PostGIS Query: Uncertainty-Aware Cross-State 30 km Screen

Note:
- **No `state_code` filter** -> matching sites across state borders are always returned.
- Uses `ST_DWithin(geom::geography, origin, 30000 + location_uncertainty_km * 1000)` so centroids whose uncertainty overlaps the 30 km boundary are returned and marked `distance_uncertain = TRUE`.
- Joins `generator_feedstock_streams` (not single-species `primary_feedstock_id`) so mixed-species farms compute exact species-level yields and `unknown_waste_stream` contributes `NULL` (not fabricated stillage gas!).
- Never sums `reported_gas_flow_scfm_equiv` across multi-project landfills (`can_sum_site_flows = FALSE`) and reports `confirmed_offtake_capacity_scfm` separately from `reported_gas_flow_scfm_equiv`.

```sql
-- Query 1: Waste generators within 30 km of a candidate digester/DC site (with uncertainty & species-level streams)
WITH origin AS (
  SELECT ST_SetSRID(ST_MakePoint(:dig_lon, :dig_lat), 4326)::geography AS g,
         :origin_unc_km::double precision AS unc_km,
         30.0::double precision AS radius_km
),
cand AS (
  SELECT w.facility_id, w.site_id, w.name, w.state_code, w.facility_category,
         w.primary_feedstock_id, w.feedstock_availability_status,
         w.estimated_generation_wet_tonnes_per_year AS gross_wet_t_yr,
         ROUND((ST_Distance(w.geom::geography, o.g) / 1000.0)::numeric, 2) AS straight_line_km,
         NULL::numeric AS route_distance_km,
         ROUND((w.location_uncertainty_km + o.unc_km)::numeric, 2) AS combined_unc_km,
         CASE
           WHEN (ST_Distance(w.geom::geography, o.g) / 1000.0) + w.location_uncertainty_km + o.unc_km <= o.radius_km
             THEN 'within_radius_confident'
           ELSE 'boundary_overlap_uncertain'
         END AS within_radius_status,
         ((ST_Distance(w.geom::geography, o.g) / 1000.0) + w.location_uncertainty_km + o.unc_km > o.radius_km) AS distance_uncertain
  FROM waste_generators w
  CROSS JOIN origin o
  WHERE ST_DWithin(w.geom::geography, o.g, (o.radius_km + o.unc_km + w.location_uncertainty_km) * 1000.0)
)
SELECT c.*,
       ROUND(SUM(s.estimated_generation_wet_tonnes_per_year * f.derived_ch4_nm3_per_wet_tonne)::numeric, 0) AS modeled_gross_ch4_nm3_yr,
       ROUND(SUM(s.estimated_generation_wet_tonnes_per_year * f.modeled_preheat_kwh_th_per_wet_tonne_ref / 1000.0)::numeric, 1) AS modeled_preheat_mwh_th_yr,
       ROUND(SUM(s.estimated_generation_wet_tonnes_per_year * f.modeled_maintenance_loss_kwh_th_per_wet_tonne_ref / 1000.0)::numeric, 1) AS modeled_maint_mwh_th_yr
FROM cand c
JOIN generator_feedstock_streams s ON s.facility_id = c.facility_id
JOIN feedstock_biogas_specs f ON f.feedstock_id = s.feedstock_id
GROUP BY c.facility_id, c.site_id, c.name, c.state_code, c.facility_category, c.primary_feedstock_id,
         c.feedstock_availability_status, c.gross_wet_t_yr, c.straight_line_km, c.route_distance_km,
         c.combined_unc_km, c.within_radius_status, c.distance_uncertain
ORDER BY c.straight_line_km;

-- Query 2: Upgrader leads within 30 km (never sums multi-project landfill flows; keeps Scenario B gated)
WITH origin AS (
  SELECT ST_SetSRID(ST_MakePoint(:dig_lon, :dig_lat), 4326)::geography AS g, 30.0::double precision AS radius_km
)
SELECT u.upgrader_id, u.site_id, u.name, u.state_code, u.operational_status,
       u.offtake_role_status, u.scenario_b_eligible,
       u.reported_gas_flow_scfm_equiv, u.design_upgrading_capacity_scfm,
       u.spare_upgrading_capacity_scfm, u.confirmed_offtake_capacity_scfm,
       u.can_sum_site_flows,
       ROUND((ST_Distance(u.geom::geography, o.g) / 1000.0)::numeric, 2) AS straight_line_km,
       ((ST_Distance(u.geom::geography, o.g) / 1000.0) + u.location_uncertainty_km > o.radius_km) AS distance_uncertain
FROM biogas_upgraders_and_offtakers u
CROSS JOIN origin o
WHERE ST_DWithin(u.geom::geography, o.g, (o.radius_km + u.location_uncertainty_km) * 1000.0)
ORDER BY straight_line_km;
```
