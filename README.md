# AI Factory Atlas

BioLoop's geographic decision-support app explores locations for data centers and industrial uses of their low-temperature waste heat. The home page starts at the United States overview. Hover over a state to highlight it, then select it to see mapped locations. The State menu also works with touch and keyboard.

## Run locally

From the repository root, start the app with Python 3.

```sh
python -m http.server 8000 --bind 127.0.0.1
```

Open [the local atlas](http://127.0.0.1:8000/). There are no dependencies to install and no API keys to configure.

- Select a state, then select a server icon for an existing data center. A short line connects an offset icon to its sourced map point when nearby pins would overlap.
- The state view uses Google Maps in dark mode. The national state picker and facility panel use the existing BioLoop design.
- The state map shows operating facilities only. The Spirulina card compares NASA POWER annual solar climatology with the configured threshold and explains what remains unverified.
- The **Synthetic demo** link opens the original fictional Cedar Basin scenario, including illustrative grid circles and example economics.

## Connect Google Maps

For automatic connection on this computer, create `google-maps.local.json` in the repository root with `{"browserKey": "YOUR_KEY"}`. The local atlas reads it on refresh and connects when you select a state. The file is Git-ignored. Use a Maps JavaScript browser key restricted to your loopback URL. This file is served by the local HTTP server, so keep it out of shared hosting and never put server credentials in it. A key previously entered through the browser form takes priority. Use **Forget Google Maps key** to clear that browser override.

Open a state and enter a Google Maps browser key in the **Connect** form. Choose **Remember on this browser** to keep the key across tabs and restarts for the same browser profile and site origin. Without that choice, it stays in the current tab. **Forget Google Maps key** clears the stored key. [Get a Maps Demo Key](https://developers.google.com/maps/documentation/javascript/demo-key) for prototyping, or [set up Maps JavaScript API](https://developers.google.com/maps/documentation/javascript/get-api-key) on a billing-enabled Google Cloud project and restrict the browser key to your website origin. For this local server, allow `http://127.0.0.1:8000/*`. Production should use a project-specific map ID in `app/google-map.js`.

Until Google Maps connects, the state outline and clickable facility icons are available. Google markers use the stored coordinates, including labeled city or county reference points where that is the available location precision.

## Tests

Run `npm test` with Node.js 22 or newer. Tests cover the synthetic scenario, state geometry and fitting, placement of sourced records, and Spirulina screening behavior. Browser verification covered opening the U.S. view, selecting Virginia, selecting the Loudoun County location, reading the evidence panel, and returning to the national overview.

## Real-data snapshot

The bundled snapshot contains 23 Google operating locations across 15 states and two verified Switch campuses in Nevada. Coverage is partial. Location precision is shown for each pin, ranging from a regulator-published campus point or geocoded street address to a city or county reference point. The snapshot also holds solar, water and grid evidence for screening. Only facilities appear on the real map.

Run `python scripts/refresh-us-data.py` to refresh the operator, solar, grid, and water snapshot. The app uses the bundled snapshot at runtime. The source inventory describes provenance and limits. [DATA_SOURCES.md](DATA_SOURCES.md)

To contribute data, send the facility name, operator, city/state/country, operating status and a source link. Include the address or coordinates and their source if available. The [database and intake plan](ARCHITECTURE.md) describes how reviewed records move from intake to the map.

Firm incremental load capacity, water rights and usable volume, viable parcels, seasonal suitability, and delivered waste heat remain unverified. The real map omits construction zones until utility capacity data is available. None of the real sites are currently shown as eligible for Spirulina.

## Milestone 1 scope

- `app/geography.js` contains projection, distance, and buffering. `app/scenario.js` reads the fixture and validates the grid radius stated in `assumptions.json`.
- `app/evaluation.js` supplies fixture-backed eligibility and computes simple payback and annual operating profit. The engineering and process sizing models are deferred to milestones 3 and 4. The thermal and economic assumptions remain in `assumptions.json` for those stages.
- `data/scenario.geojson`, `data/evaluations.json`, and `data/terrain.svg` are entirely synthetic. Capacity, water access, eligibility, and costs are illustrative. Candidate-point eligibility is unknown until spatial screening is implemented. Grid-circle overlap represents alternative connections, and displayed capacity is for the selected node.
- Milestone 1 uses browser modules and static files, so the team can run and review the demo locally without a build step or map service. The schematic projection can stretch circles on screens with a different aspect ratio. Real basemaps, source adapters, and API endpoints are future stages.
- Real facility inventory, utility load capacity, water access, industrial feedstock and demand, source licensing, and geographic scope remain open. See [DATA_SOURCES.md](DATA_SOURCES.md) and [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).
