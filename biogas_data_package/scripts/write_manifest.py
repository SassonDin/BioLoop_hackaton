"""Write biogas_data_package/build_manifest.json: source endpoints + status + filter thresholds (provenance for the dev team)."""
import json
import time

from common import PKG, RAW, STATUS_FILE, write_json


def main():
    status = json.loads(STATUS_FILE.read_text()) if STATUS_FILE.exists() else {}
    # collapse per-page ArcGIS entries
    manifest = {
        "built_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "endpoints": status,
        "filters": json.loads((RAW / "generator_filter_log.json").read_text()) if (RAW / "generator_filter_log.json").exists() else {},
        "known_limitations": [
            "Probed and rejected: geopub.epa.gov/arcgis/rest/services/Generators_Map_3_1 returns HTTP 404 'Service not found'; the canonical EPA_GEO ArcGIS Online host (services.arcgis.com/cJ9YHowT8TU7DUyn) is used instead.",
            "AgSTAR publishes no coordinates; farm/digester locations are Census place/county centroids (see location_precision, location_uncertainty_km).",
            "Livestock generators cover only AgSTAR-listed operations: no national public CAFO dataset with head counts exists, so CAFOs without digesters are NOT included.",
            "EFOM volumes are EPA modeled estimates (employee-based), not metered waste; corporate-wide artifacts above 250,000 t/yr were removed.",
            "AgSTAR file at the EPA URL is the most recent published xlsx; check the EPA page for newer releases.",
            "Policy values, economics and engineering factors are curated estimates, not live market data.",
        ],
    }
    write_json(PKG / "build_manifest.json", manifest)
    print("build_manifest.json written")


if __name__ == "__main__":
    main()
