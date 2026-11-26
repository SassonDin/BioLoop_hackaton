# Proposed architecture

## Facility inventory intake

The current app reads a local snapshot. Use `data/curated-facilities.json` for the first reviewed additions and run `python scripts/refresh-us-data.py` to rebuild it. A submitted record needs a name, operator, state, and source URL. Add an address or coordinates and their source when known. The curated map feed accepts sourced coordinates and confirmed operating status. Records lacking either can be collected for review before publication. Capacity is optional and remains null unless the value and its basis are documented.

Use PostgreSQL with PostGIS for shared editing and spatial queries once the team starts feeding records. Keep these tables separate:

| Table | Purpose |
|---|---|
| `facilities` | Stable ID, operator, name, parent campus, lifecycle status, country and subdivision, nullable WGS84 point and location precision. |
| `sources` | Publisher, URL, retrieval date, published date, license or access terms, and source record identifier where available. |
| `observations` | Source-backed assertions about location, status, capacity, or other attributes. Store the value, unit, scope (IT load, facility electrical load, or planned campus capacity), and observed date. Keep conflicting claims for review. |
| `import_batches` and `staged_records` | Original intake, validation errors, duplicate candidates, review status, and publishing history. |

Accept CSV or JSON into staging. Validate coordinates, status, source URLs and units. Match by stable source ID first, then flag operator/name/address matches for review. Treat proximity alone as insufficient to merge adjacent campuses. Upsert accepted rows in one transaction and index published coordinates with GiST. The read API can expose operating locations by country/subdivision or bounding box while keeping staging private. Keep the current snapshot as a local export. [PostGIS distance queries](https://postgis.net/docs/ST_DWithin.html)

## Application components
React + TypeScript + MapLibre GL JS frontend; Python FastAPI backend; PostgreSQL/PostGIS for production spatial queries; local GeoJSON fixtures for first milestone. Alternatives permitted with documented rationale. Separate adapters, normalized data, spatial screening, thermal/economic models and presentation. Use versioned configuration and deterministic pure model functions. Cache source snapshots; never expose credentials.
Entities: Facility(id, geometry, name, operator, status, type, facility_mw, it_mw, source); GridNode(id, geometry, voltage_kv, available_load_mw, capacity_status, available_year, source); WaterResource(type, geometry, quantity, access_status); Resource(type, geometry, quantity, units, attributes, source); Evaluation(site_id, option_id, status, reasons, inputs, outputs, confidence, config_version). All numeric fields nullable; null is not zero. Source records include URL, retrieval date, license, method and confidence.
API proposal: GET /map/facilities?bbox=; /map/grid?bbox=; /map/water?bbox=; POST /evaluate with facility ID or coordinates and grid node ID; return seven results. Spatial queries use indexed geometries and geodesic distance in meters. Separate straight-line screening from actual route estimates. No API keys in frontend. Validate input and handle missing data.
