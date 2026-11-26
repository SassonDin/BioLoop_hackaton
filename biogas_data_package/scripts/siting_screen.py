"""Siting & distance screening with uncertainty propagation and three explicit legs (P1-6).

Three distinct legs:
1. dc_to_digester       (waste-heat loop)
2. generator_to_digester (feedstock hauling)
3. digester_to_upgrader  (raw biogas transfer, Scenario B)

Guarantees:
- Distinguishes straight-line geodesic distance from route distance (never silently substitutes
  straight-line for route distance).
- Propagates endpoint location uncertainty (`unc_a_km + unc_b_km`) into every distance result.
- Marks any site whose uncertainty interval overlaps the search radius boundary as
  `distance_uncertain = True` (`within_radius_status = 'boundary_overlap_uncertain'`).
- Performs spatial search purely by geodesic coordinates (never filters by state_code), so a
  matching site across a state line is always returned.
"""
from dataclasses import asdict, dataclass
from typing import Optional

from geo_utils import haversine_km


@dataclass(frozen=True)
class LegDistanceResult:
    leg_name: str
    straight_line_distance_km: float
    combined_uncertainty_km: float
    straight_line_min_possible_km: float
    straight_line_max_possible_km: float
    route_distance_km: Optional[float]
    estimated_route_distance_km: Optional[float]
    route_distance_basis: str
    search_radius_km: Optional[float]
    within_radius_status: str
    distance_uncertain: bool
    crosses_state_line: Optional[bool]

    def to_dict(self) -> dict:
        return asdict(self)


def compute_leg_distance(
    leg_name: str,
    lat_a: float,
    lon_a: float,
    unc_a_km: float,
    lat_b: float,
    lon_b: float,
    unc_b_km: float,
    search_radius_km: Optional[float] = None,
    route_distance_km: Optional[float] = None,
    circuity_factor: Optional[float] = None,
    state_a: Optional[str] = None,
    state_b: Optional[str] = None,
) -> LegDistanceResult:
    """Compute straight-line distance with uncertainty bounds and explicit route-distance labeling."""
    d_km = round(haversine_km(lat_a, lon_a, lat_b, lon_b), 3)
    comb_unc = round(max(0.0, float(unc_a_km)) + max(0.0, float(unc_b_km)), 3)
    d_min = round(max(0.0, d_km - comb_unc), 3)
    d_max = round(d_km + comb_unc, 3)

    if route_distance_km is not None:
        r_km = round(float(route_distance_km), 3)
        est_r_km = r_km
        r_basis = "network_routed_measured"
    elif circuity_factor is not None:
        r_km = None
        est_r_km = round(d_km * float(circuity_factor), 3)
        r_basis = f"circuity_multiplier_x{circuity_factor}_estimate_not_routed"
    else:
        r_km = None
        est_r_km = None
        r_basis = "unrouted_straight_line_only"

    if search_radius_km is None:
        status = "no_radius_threshold"
        uncertain = comb_unc > 0.5
    else:
        rad = float(search_radius_km)
        if d_max <= rad:
            status = "within_radius_confident"
            uncertain = False
        elif d_min <= rad < d_max:
            status = "boundary_overlap_uncertain"
            uncertain = True
        else:
            status = "outside_radius"
            uncertain = False

    crosses = (state_a != state_b) if (state_a and state_b) else None
    return LegDistanceResult(
        leg_name=leg_name,
        straight_line_distance_km=d_km,
        combined_uncertainty_km=comb_unc,
        straight_line_min_possible_km=d_min,
        straight_line_max_possible_km=d_max,
        route_distance_km=r_km,
        estimated_route_distance_km=est_r_km,
        route_distance_basis=r_basis,
        search_radius_km=search_radius_km,
        within_radius_status=status,
        distance_uncertain=uncertain,
        crosses_state_line=crosses,
    )


def evaluate_three_leg_siting(
    dc: dict,
    digester: dict,
    generator: dict,
    upgrader: Optional[dict] = None,
    heat_radius_km: float = 5.0,
    haul_radius_km: float = 30.0,
    biogas_pipe_radius_km: float = 15.0,
    road_circuity_factor: float = 1.25,
) -> dict:
    """Calculate the three separate BioLoop distances with uncertainty & route labeling."""
    dc_to_dig = compute_leg_distance(
        leg_name="dc_to_digester_heat_loop",
        lat_a=dc["lat"], lon_a=dc["lon"], unc_a_km=dc.get("location_uncertainty_km", 0.1),
        lat_b=digester["lat"], lon_b=digester["lon"], unc_b_km=digester.get("location_uncertainty_km", 0.1),
        search_radius_km=heat_radius_km,
        circuity_factor=1.15,
        state_a=dc.get("state_code"), state_b=digester.get("state_code"),
    )
    gen_to_dig = compute_leg_distance(
        leg_name="generator_to_digester_feedstock_haul",
        lat_a=generator["lat"], lon_a=generator["lon"], unc_a_km=generator.get("location_uncertainty_km", 0.1),
        lat_b=digester["lat"], lon_b=digester["lon"], unc_b_km=digester.get("location_uncertainty_km", 0.1),
        search_radius_km=haul_radius_km,
        circuity_factor=road_circuity_factor,
        state_a=generator.get("state_code"), state_b=digester.get("state_code"),
    )
    dig_to_upg = None
    if upgrader is not None:
        dig_to_upg = compute_leg_distance(
            leg_name="digester_to_upgrader_raw_biogas_pipe",
            lat_a=digester["lat"], lon_a=digester["lon"], unc_a_km=digester.get("location_uncertainty_km", 0.1),
            lat_b=upgrader["lat"], lon_b=upgrader["lon"], unc_b_km=upgrader.get("location_uncertainty_km", 0.1),
            search_radius_km=biogas_pipe_radius_km,
            circuity_factor=1.15,
            state_a=digester.get("state_code"), state_b=upgrader.get("state_code"),
        )
    return {
        "dc_to_digester": dc_to_dig.to_dict(),
        "generator_to_digester": gen_to_dig.to_dict(),
        "digester_to_upgrader": dig_to_upg.to_dict() if dig_to_upg else None,
    }


def search_sites_within_radius(
    origin_lat: float,
    origin_lon: float,
    records: list[dict],
    radius_km: float,
    origin_uncertainty_km: float = 0.0,
    origin_state_code: Optional[str] = None,
    leg_name: str = "search_radius",
) -> list[dict]:
    """Return all sites whose minimum possible distance <= radius_km (ignoring state boundaries).

    Sites whose uncertainty interval overlaps `radius_km` are returned with `distance_uncertain=True`
    and `within_radius_status='boundary_overlap_uncertain'`.
    """
    hits = []
    for rec in records:
        res = compute_leg_distance(
            leg_name=leg_name,
            lat_a=origin_lat, lon_a=origin_lon, unc_a_km=origin_uncertainty_km,
            lat_b=rec["lat"], lon_b=rec["lon"], unc_b_km=rec.get("location_uncertainty_km", 0.0),
            search_radius_km=radius_km,
            state_a=origin_state_code, state_b=rec.get("state_code"),
        )
        if res.within_radius_status != "outside_radius":
            hits.append({**rec, "distance_screen": res.to_dict()})
    hits.sort(key=lambda r: r["distance_screen"]["straight_line_distance_km"])
    return hits
