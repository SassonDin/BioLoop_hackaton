"""Write biogas_data_package/build_manifest.json with full source provenance, hashes, counts, and remaining unknowns (P2-11)."""
from common import (
    RAW,
    REGISTRY_FILE,
    STATUS_FILE,
    get_build_timestamp_utc,
    get_pkg_dir,
    read_json,
    write_json,
)


def main():
    pkg = get_pkg_dir()
    manifest = {
        "package_version": "2.0.0",
        "built_at_utc": get_build_timestamp_utc(),
        "source_registry": read_json(REGISTRY_FILE) if REGISTRY_FILE.exists() else {},
        "endpoint_status": read_json(STATUS_FILE) if STATUS_FILE.exists() else {},
        "filter_and_merge_counts": {
            "generators": read_json(RAW / "generator_filter_log.json") if (RAW / "generator_filter_log.json").exists() else {},
            "upgraders": read_json(RAW / "upgrader_filter_log.json") if (RAW / "upgrader_filter_log.json").exists() else {},
            "municipal_organics": read_json(RAW / "municipal_organics_log.json") if (RAW / "municipal_organics_log.json").exists() else {},
            "efom_merge_clusters": len(read_json(RAW / "efom_merge_audit.json")) if (RAW / "efom_merge_audit.json").exists() else 0,
        },
        "explicit_remaining_unknowns": [
            "Collectible, contracted, and uncommitted feedstock tonnes are unknown (null) for all EFOM and AgSTAR generators without site-level waste audits and hauler contracts.",
            "Existing third-party biogas acceptance and spare upgrading capacity are unknown (null) for all 483 upgrader leads; Scenario B has zero confirmed offtake capacity until verified.",
            "Non-AgSTAR CAFOs (livestock farms without an existing/under-construction digester) are absent because no national public CAFO head-count dataset exists.",
            "EFOM food/beverage tonnages are employee-based modeled estimates (not metered); NAICS 312111 (soft drinks), 311999, 311942, 311930, and 311920 remain unclassified (`unknown_waste_stream`) pending site audit.",
            "AgSTAR farm locations are Census place/cousub/county centroids (not parcel-verified coordinates); uncertainty intervals overlap search boundaries and are flagged `distance_uncertain`.",
            "Measured municipal organics collection tonnage is present for 5 substate jurisdictions (NYC, Seattle, Cambridge MA, Ramsey County MN, Providence RI); all other US geographies are explicitly flagged `none_in_package`.",
            "Data-center recoverable thermal power, supply/return temperatures, and seasonal availability are not in this package and remain `heat_supply_unverified` until paired with verified data-center telemetry.",
            "Route distances (road trucking / pipe trenching) are `null` (`unrouted`) unless computed by a routing engine; straight-line distances are never substituted as route distances.",
            "State organics-ban and clean-fuel-standard status is `unknown` for states not individually statute-audited; New Mexico CTFP is active (effective 2026-04-01) with unestablished spot credit price (`null`); permitting complexity has no official national index (`null`).",
            "All policy credits (RINs, 45Z, LCFS/CFP/CFS/CTFP), tipping-fee revenues, and digestate sales default to unconfirmed (`enabled_by_default = false`).",
        ],
    }
    write_json(pkg / "build_manifest.json", manifest)
    print("build_manifest.json written")


if __name__ == "__main__":
    main()
