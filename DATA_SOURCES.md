# Sources used by the U.S. atlas

## Datastore-only imports

- `data/current-grid-load-screening.json` contains published three-phase circuit segments in an Acton, Maine pilot area. It uses the utility's existing distribution circuit layer and stores the published remaining thermal load in kW and MW. Confirmed facility MW stays null. Network upgrades, forecast capacity, and generation hosting values are excluded. A single segment's thermal result cannot be treated as firm service or added to another segment's value. Verify upstream capacity and parcel suitability separately. Refresh with `python scripts/refresh-current-grid.py`. [Central Maine Power load hosting map](https://www.cmpco.com/w/transmission-and-distribution-maps)
- `data/spirulina-sites-import.json` preserves the supplied worksheet and original rows. `scripts/refresh-spirulina-atlas.py` extracts candidate centroids and boundaries, adds documented farm benchmarks and the four shortlisted facility leads, and downloads annual air temperature and sunlight from NASA POWER. `data/spirulina-atlas.json` is the runtime snapshot. Farm pins use a project-site or labeled area reference point. Workbook availability, water rights, economics, and recoverable heat have not been verified.

## Map feeds

The optional **Biogas sites** layer uses the reviewed package's deduplicated generator and upgrader physical sites. Run `python scripts/export-biogas-atlas.py` to refresh the small map snapshot. Pins are geographic screening leads. Location precision can be a gazetteer reference point, and site presence does not establish available feedstock, third-party offtake or a heat connection. Municipal records and processing facility inventories are available in the package.

The industrial heat snapshot in `data/industrial-heat-atlas.json` adds 17 district heating inventory locations and nine relationships from the reviewed team workbook. Only Seattle's Westin–Amazon connection is documented operating. The reported 5 MWth is an upper transfer limit. Route lengths are screening estimates, and other district records retain their workbook location precision and screening status. [EIA district energy study](https://www.eia.gov/analysis/studies/districtservices/pdf/districtservices.pdf)

The same snapshot imports 73 historical steel leads from the team's EPA GHGRP 2023 inventory, with a link to each facility report. The panel ranks nearby heat sources by straight-line distance to the nearest operating data center in the partial atlas inventory, including imported district heating data centers. A nearest match can be distant or use a city or county reference point. The screen does not determine a route or availability of heat, slag, or CO₂. The Cleveland panel uses an illustrative scenario from the corrected workbook. National workbook estimates derived from emissions are excluded from sizing. [EPA GHGRP facility inventory](https://ghgdata.epa.gov/ghgp/main.do)

| Data | Source and method | Coverage and limits |
|---|---|---|
| State boundaries | [U.S. Atlas 3.0.1](https://github.com/topojson/us-atlas), 1:10 million Census cartographic boundaries | 50 states and DC. Simplified shapes for navigation. |
| State basemap | [Google Maps JavaScript API](https://developers.google.com/maps/documentation/javascript/overview), dark roadmap | Loaded live with a user-provided browser key. The facility pins still use the atlas inventory coordinates and provenance. |
| Existing locations | [Google Data Centers locations](https://www.datacenters.google/locations/) and [2024 Census Gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html). Operating U.S. entries use published operator coordinates if present, otherwise a Census reference point joined by locality and state. | Google-only snapshot. No inferred electrical MW, AI classification, or parcel coordinates. |
| Curated Nevada facilities | [Switch Las Vegas](https://www.switch.com/las-vegas/), the [Clark County operating permit](https://files.clarkcountynv.gov/Environmental%20Sustainability/Permitting/Title_V/16304_20250515_PER.pdf), [Switch Tahoe Reno opening](https://www.switch.com/switch-tahoe-reno-data-center-now-open/) and a [Nevada regulator document](https://ndep.nv.gov/uploads/documents/NS2024517_Permit_Draft_2.pdf). | The Core uses a Census street address geocode. Citadel uses the regulator-published coordinates. Both are campus-level records. |
| Solar climatology | [NASA POWER](https://power.larc.nasa.gov/docs/services/api/temporal/climatology/), annual `ALLSKY_SFC_SW_DWN`, kWh/m²/day | Grid-based annual climatology at the available reference point. Screening for sunlight only. |
| Water monitoring | [USGS Water Data APIs](https://api.waterdata.usgs.gov/), monitoring locations within ±0.15° of each facility reference point, capped at 20 per query | Monitoring records may be historical. No determination of supply, allocation, or access. |
| Grid infrastructure | [Public HIFLD-derived substation service](https://services2.arcgis.com/6VIt2tukGNSxkmi6/arcgis/rest/services/DEMO_Substations/FeatureServer/8), in-service substation records within ±0.15° of each reference point, capped at 20 per query | Snapshot of mapped infrastructure. No firm load capacity or connection approval. |

The data snapshot records retrieval date, source URLs and per-query availability. Coverage beyond the sampled areas was not assessed. A state with no points in the bundled inventory can still contain data centers, substations, or water resources.

## Additional candidate sources
- LandGate https://www.landgate.com/energy-markets/offtake-capacity : commercial load/offtake capacity estimates.
- GridCensus https://gridcensus.com/ : candidate sites/substations; investigate export and licensing.
- American Compute https://www.amcompute.com/data-center-site-finder : regional screening, not authoritative site MW.
- MapYourGrid https://mapyourgrid.org/global-grid-data/ : grid dataset directory.
- Data Center Map https://www.datacentermap.com/ and operator disclosures: facility inventory; reconcile duplicate campuses and planned vs operational sites.
- Utility load interconnection studies: authoritative connection approval; public availability varies.
- EIA https://www.eia.gov/electricity/data/ : power infrastructure and electricity pricing; generation capacity is not load capacity.
- OpenStreetMap https://www.openstreetmap.org/ and HIFLD where accessible: infrastructure geometry; respect licenses and attribution.
- USGS https://www.usgs.gov/ : water, terrain and mineral resources; mine occurrence is not active solution mining.
- NOAA https://www.noaa.gov/ : coastline/climate; NASA POWER https://power.larc.nasa.gov/ : solar/climate.
- Census https://www.census.gov/ : population; EPA https://www.epa.gov/ : waste, water and industrial records; USDA https://www.usda.gov/ : agriculture/biomass; WRI Aqueduct https://www.wri.org/aqueduct : water stress.
- Local utilities, municipal waste audits, mine operators, district heat networks, industrial directories and zoning: validate actual demand, available feedstock and access.
For additional adapters, verify API/export availability, license, geographic coverage, units, update date and whether commercial access is needed. Record missing coverage and never infer absence from missing records.
