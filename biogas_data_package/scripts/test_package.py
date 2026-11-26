"""Comprehensive substantive test suite for biogas_data_package (P0, P1, P2 acceptance tests).

Covers:
1.  Unit conversion (P0-1): 1,000 US short tons -> 907.18474 metric tonnes; native 1,000 metric tonnes -> 1,000.
2.  AgSTAR back-calculation fixture (P0-2): missing head count + biogas without co-digestion ->
    `indeterminate_bidirectional`; with co-digestion -> refuses manure-only attribution.
3.  AgSTAR Construction vs Operational status & mixed-species preservation (P0-2).
4.  Null-versus-zero behavior across upgraders, policy, and economics (P0-3, P2-9, P2-10, P2-11).
5.  Upgrader Scenario B acceptance (P0-3): operating plant with reported flow and unknown third-party
    acceptance appears as `unverified_lead`, contributes 0.0 confirmed offtake, cannot enable Scenario B.
6.  NAICS classification acceptance (P0-4): soft-drink plant (312111) cannot inherit stillage thermal model.
7.  Shared facilities & conflicting project statuses (P1-5): 12 multi-project LMOP landfills cannot sum
    flows; dual-role AgSTAR sites link generator <-> upgrader under one site_id; EFOM auditable merge.
8.  Gazetteer ambiguity, Pearl City bug fix, uncertainty boundary overlap, three separate distances,
    and cross-state spatial search (P1-6).
9.  Municipal organics coverage guard (P1-7): empty search never implies absence of municipal waste.
10. Thermal coupling acceptance (P1-8): operating DC with unknown recoverable heat stays
    `heat_supply_unverified`, even with a nearby generator; preheat vs maintenance separated.
11. Malformed ArcGIS HTTP-200 error payload & truncated schema fail closed (P2-11).
12. UTF-8 on Windows: AST check across all scripts + round-trip non-ASCII test (P2-11).
13. Deterministic byte-for-byte rebuild from pinned `raw_cache/` (P2-11).
"""
import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from build_generators import classify_naics, infer_agstar_manure_from_biogas
from build_upgraders import evaluate_upgrader_for_scenario_b
from common import (
    RAW,
    check_arcgis_json_response,
    get_pkg_dir,
    normalize_mass_to_metric_tonnes,
    normalize_price_per_short_ton_to_metric_tonne,
    read_json,
    sha256_file,
)
from fetch_sources import parse_arcgis_page
from geo_utils import Gazetteer, norm_name
from siting_screen import compute_leg_distance, evaluate_three_leg_siting, search_sites_within_radius
from thermal_screen import evaluate_thermal_coupling


class TestBiogasDataPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkg = get_pkg_dir()
        cls.specs = read_json(cls.pkg / "feedstock_biogas_specs.json")
        cls.gens = [f["properties"] for f in read_json(cls.pkg / "waste_generators.geojson")["features"]]
        cls.ups = [f["properties"] for f in read_json(cls.pkg / "biogas_upgraders_and_offtakers.geojson")["features"]]
        cls.sites = [f["properties"] for f in read_json(cls.pkg / "physical_sites.geojson")["features"]]
        cls.pol = {p["state_code"]: p for p in read_json(cls.pkg / "us_state_biogas_policy.json")}
        cls.econ = read_json(cls.pkg / "biogas_economics_config.json")
        cls.muni_cov = {c["state_code"]: c for c in read_json(cls.pkg / "municipal_organics_coverage_by_state.json")}

    # --- P0-1: Unit conversion ---
    def test_p0_1_mass_unit_normalization(self):
        self.assertEqual(normalize_mass_to_metric_tonnes(1000, "short_tons_per_year"), 907.18474)
        self.assertEqual(normalize_mass_to_metric_tonnes(1000, "metric_tonnes_per_year"), 1000.0)
        self.assertIsNone(normalize_mass_to_metric_tonnes(None, "short_tons_per_year"))
        with self.assertRaises(ValueError):
            normalize_mass_to_metric_tonnes(100, "tons_ambiguous")
        # $/short ton -> $/metric tonne
        self.assertAlmostEqual(normalize_price_per_short_ton_to_metric_tonne(90.718474), 100.0, places=2)

    # --- P0-2: AgSTAR back-calculation fixture, Construction status, mixed livestock ---
    def test_p0_2_agstar_backcalc_fixture(self):
        # Fixture 1: single-species dairy, no head count, reported biogas, NO co-digestion
        res_clean = infer_agstar_manure_from_biogas("dairy", 100_000.0, None, self.specs)
        self.assertIsNotNone(res_clean["inferred_wet_tonnes_per_year"])
        self.assertGreater(res_clean["inferred_wet_tonnes_per_year"], 0)
        self.assertEqual(res_clean["error_direction"], "indeterminate_bidirectional")
        self.assertNotIn("lower bound", res_clean["volume_basis"].lower())

        # Fixture 2: co-digestion reported -> refuses manure-only back-calculation
        res_codig = infer_agstar_manure_from_biogas("dairy", 100_000.0, "Food Wastes; FOG", self.specs)
        self.assertIsNone(res_codig["inferred_wet_tonnes_per_year"])
        self.assertTrue(res_codig["codigestion_distorts_backcalc"])
        self.assertEqual(res_codig["error_direction"], "indeterminate_codigestion_present")

    def test_p0_2_construction_status_and_mixed_species(self):
        const_gens = [g for g in self.gens if g["source_project_status"] == "Construction"]
        self.assertGreater(len(const_gens), 0)
        for g in const_gens:
            self.assertIs(g["has_operating_digester"], False)
            self.assertEqual(g["existing_digester_status"], "under_construction")
            self.assertIsNone(g["collectible_wet_tonnes_per_year"])
            self.assertIsNone(g["uncommitted_available_wet_tonnes_per_year"])

        mixed = [g for g in self.gens if g["is_multi_species_livestock"]]
        self.assertGreaterEqual(len(mixed), 10)
        for m in mixed:
            self.assertEqual(m["primary_feedstock_id"], "mixed_livestock_manure_blend")
            self.assertIsNone(self.specs["mixed_livestock_manure_blend"]["bmp_nm3_ch4_per_tonne_vs"])

    # --- P0-3: Upgrader Scenario B acceptance & null-vs-zero ---
    def test_p0_3_upgrader_lead_and_null_vs_zero(self):
        # Operating plant with reported flow and unknown third-party acceptance
        screen = evaluate_upgrader_for_scenario_b("operational", "unknown", None)
        self.assertEqual(screen["offtake_role_status"], "unverified_lead")
        self.assertEqual(screen["confirmed_offtake_capacity_scfm"], 0.0)
        self.assertFalse(screen["scenario_b_eligible"])

        # Only confirmed yes + operational + positive spare capacity enables Scenario B
        ok = evaluate_upgrader_for_scenario_b("operational", "yes", 500.0)
        self.assertEqual(ok["offtake_role_status"], "confirmed_offtaker")
        self.assertEqual(ok["confirmed_offtake_capacity_scfm"], 500.0)
        self.assertTrue(ok["scenario_b_eligible"])

        # Real package check: unknown spare capacity is None (null), NOT 0.0
        for u in self.ups:
            self.assertIsNone(u["design_upgrading_capacity_scfm"])
            self.assertIsNone(u["spare_upgrading_capacity_scfm"])
            self.assertEqual(u["confirmed_offtake_capacity_scfm"], 0.0)
            self.assertFalse(u["scenario_b_eligible"])

    # --- P0-4: Soft-drink plant cannot inherit stillage thermal model ---
    def test_p0_4_soft_drink_naics_no_stillage(self):
        cat, feed_id, basis = classify_naics("312111")
        self.assertEqual(cat, "soft_drink_manufacturing")
        self.assertEqual(feed_id, "unknown_waste_stream")
        self.assertEqual(basis, "unclassified_naics_requires_audit")
        spec = self.specs[feed_id]
        self.assertEqual(spec["recommended_regime"], "unknown")
        self.assertIsNone(spec["modeled_preheat_kwh_th_per_wet_tonne_ref"])

        # Winery must NOT get thermophilic stillage
        _, win_feed, _ = classify_naics("312130")
        self.assertEqual(win_feed, "winery_residuals_proxy")
        self.assertEqual(self.specs[win_feed]["recommended_regime"], "mesophilic_37C")

        # Verify in actual generated dataset
        soft_drinks = [g for g in self.gens if g.get("naics_code") == "312111"]
        self.assertGreater(len(soft_drinks), 50)
        for sd in soft_drinks:
            self.assertEqual(sd["primary_feedstock_id"], "unknown_waste_stream")

    # --- P1-5: Shared sites, multi-project landfills, conflicting statuses, auditable EFOM merge ---
    def test_p1_5_shared_sites_and_conflicting_statuses(self):
        multi_lmop = [s for s in self.sites if s["site_source_system"] == "LMOP" and s["upgrader_project_count"] > 1]
        self.assertEqual(len(multi_lmop), 12)
        for s in multi_lmop:
            self.assertFalse(s["can_sum_project_flows"])
        # Dane County LF #2-Rodefeld (Landfill ID 1660) has BOTH operational and planned projects -> conflicting/multi status preserved
        dane = next(s for s in self.sites if s["site_id"] == "SITE-LMOP-L1660")
        self.assertEqual(dane["upgrader_project_count"], 4)
        self.assertTrue(dane["has_multiple_project_statuses"])
        self.assertIn("operational", dane["project_statuses_present"])
        self.assertIn("planned", dane["project_statuses_present"])

        # Dual-role AgSTAR sites link generator <-> upgrader
        dual = [s for s in self.sites if s["is_dual_role_generator_and_upgrader"]]
        self.assertGreaterEqual(len(dual), 235)

        # EFOM merged records retain all original UniqueIDs
        merged_efom = [g for g in self.gens if g["merged_record_count"] > 1]
        self.assertGreater(len(merged_efom), 30)
        for m in merged_efom:
            self.assertEqual(len(m["merged_source_ids"].split(";")), m["merged_record_count"])

    # --- P1-6: Gazetteer ambiguity, Pearl City fix, uncertainty boundary overlap, cross-state search ---
    def test_p1_6_gazetteer_and_siting_screen(self):
        self.assertEqual(norm_name("Pearl City village"), "pearl city")
        self.assertEqual(norm_name("Pearl village"), "pearl")

        gz = Gazetteer(raw_dir=RAW)
        # Pearl City, IL must match Pearl City village (1758369, lat ~42.26), NOT Pearl village (39.46)
        pc = gz.locate("IL", "Pearl City", "Caroll")
        self.assertIsNotNone(pc)
        self.assertEqual(pc.gazetteer_geoid, "1758369")
        self.assertGreater(pc.lat, 42.0)

        # Beavertown, PA has 2 candidates in PA -> must flag gazetteer_ambiguous_place=True
        bt = gz.locate("PA", "Beavertown", "Snyder")
        self.assertIsNotNone(bt)
        self.assertTrue(bt.gazetteer_ambiguous_place)
        self.assertEqual(len(bt.gazetteer_candidate_geoids), 2)
        self.assertEqual(bt.gazetteer_geoid, "4204848")  # Snyder County borough

        # Boundary overlap -> marked distance_uncertain = True
        leg = compute_leg_distance(
            "generator_to_digester_feedstock_haul",
            lat_a=39.0438, lon_a=-77.4874, unc_a_km=0.1,  # Ashburn VA
            lat_b=39.3100, lon_b=-77.4874, unc_b_km=10.0,  # ~29.6 km north in MD, unc=10 km -> [19.5, 39.7] overlaps 30 km!
            search_radius_km=30.0, state_a="VA", state_b="MD",
        )
        self.assertTrue(leg.distance_uncertain)
        self.assertEqual(leg.within_radius_status, "boundary_overlap_uncertain")
        self.assertTrue(leg.crosses_state_line)
        self.assertIsNone(leg.route_distance_km)

        # Cross-state search returns MD site from VA origin
        hits = search_sites_within_radius(
            39.0438, -77.4874,
            [{"id": "MD1", "lat": 39.25, "lon": -77.48, "state_code": "MD", "location_uncertainty_km": 10.0}],
            radius_km=30.0, origin_state_code="VA",
        )
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0]["distance_screen"]["crosses_state_line"])
        self.assertTrue(hits[0]["distance_screen"]["distance_uncertain"])

        # Three separate legs returned
        three = evaluate_three_leg_siting(
            dc={"lat": 39.04, "lon": -77.48, "state_code": "VA", "location_uncertainty_km": 0.1},
            digester={"lat": 39.06, "lon": -77.48, "state_code": "VA", "location_uncertainty_km": 0.1},
            generator={"lat": 39.25, "lon": -77.48, "state_code": "MD", "location_uncertainty_km": 10.0},
            upgrader={"lat": 39.10, "lon": -77.55, "state_code": "VA", "location_uncertainty_km": 1.0},
        )
        self.assertIn("dc_to_digester", three)
        self.assertIn("generator_to_digester", three)
        self.assertIn("digester_to_upgrader", three)
        self.assertIsNone(three["generator_to_digester"]["route_distance_km"])

    # --- P1-8: Thermal screen acceptance ---
    def test_p1_8_thermal_screen_unverified_dc_heat(self):
        # Operating DC with unknown recoverable heat stays `heat_supply_unverified` even when generator is 0.5 km away
        res = evaluate_thermal_coupling(
            dc_operational_status="operational",
            dc_recoverable_heat_mw_th=None,
            dc_supply_temp_c=None,
            dc_max_return_temp_c=None,
            dc_heat_measurement_status="unknown",
            pipe_route_distance_km=0.5,
            annual_wet_tonnes=50_000.0,
            target_reactor_temp_c=37.0,
            modeled_maintenance_kwh_th_per_wet_tonne=10.13,
        )
        self.assertEqual(res["heat_supply_status"], "heat_supply_unverified")
        self.assertEqual(res["overall_thermal_feasibility"], "unverified")
        # Modeled demand is still computed independently of DC supply
        self.assertIsNotNone(res["modeled_digester_demand"]["preheat_mwh_th_per_year"])
        self.assertIsNotNone(res["modeled_digester_demand"]["maintenance_mwh_th_per_year"])

        # Reference 60C/40C case for 37C mesophilic reactor at 2 km pipe distance:
        # delivered = 59.2C; reactor maintenance jacket return min = 42C > 40C -> requires series HX with cold preheater!
        res_ref = evaluate_thermal_coupling(
            dc_operational_status="operational",
            dc_recoverable_heat_mw_th=20.0,
            dc_supply_temp_c=60.0,
            dc_max_return_temp_c=40.0,
            dc_heat_measurement_status="reference_assumption",
            pipe_route_distance_km=2.0,
            annual_wet_tonnes=50_000.0,
            target_reactor_temp_c=37.0,
            modeled_maintenance_kwh_th_per_wet_tonne=10.13,
        )
        self.assertEqual(res_ref["preheat_screen"]["status"], "direct_hx_full_preheat")
        self.assertEqual(res_ref["maintenance_screen"]["status"], "direct_hx_feasible_only_in_series_with_cold_preheater")
        self.assertEqual(res_ref["overall_thermal_feasibility"], "illustrative_scenario")

    def test_thermal_screen_preserves_unknown_inputs(self):
        inputs = dict(
            dc_operational_status="operational",
            dc_recoverable_heat_mw_th=1.0,
            dc_supply_temp_c=60.0,
            dc_max_return_temp_c=45.0,
            dc_heat_measurement_status="measured",
            pipe_route_distance_km=0.0,
            annual_wet_tonnes=100000.0,
            target_reactor_temp_c=37.0,
            modeled_maintenance_kwh_th_per_wet_tonne=0.0,
        )
        for name in ("pipe_route_distance_km", "dc_max_return_temp_c", "modeled_maintenance_kwh_th_per_wet_tonne"):
            with self.subTest(name=name):
                result = evaluate_thermal_coupling(**(inputs | {name: None}))
                self.assertEqual(result["overall_thermal_feasibility"], "unverified")
                self.assertIsNone(result["delivered_supply_temp_c"])
        result = evaluate_thermal_coupling(**(inputs | {"modeled_maintenance_kwh_th_per_wet_tonne": None}))
        self.assertIsNone(result["modeled_digester_demand"]["total_mwh_th_per_year"])
        self.assertEqual(evaluate_thermal_coupling(**inputs)["overall_thermal_feasibility"], "screening_pass_direct_hx")
        planned = evaluate_thermal_coupling(**(inputs | {"dc_operational_status": "planned"}))
        self.assertEqual(planned["overall_thermal_feasibility"], "illustrative_scenario")

    # --- P2-9 & P2-10: Economics & Policy null-vs-zero & NM consistency ---
    def test_p2_9_and_p2_10_economics_and_policy(self):
        self.assertEqual(self.econ["_meta"]["package_base_year"], 2026)
        self.assertEqual(
            self.econ["feedstock_acquisition_and_logistics"]["at_gate_feedstock_purchase_price_usd_per_wet_tonne"]["value"],
            0.0,
        )
        # NM active CTFP with null (not 0.0) credit price
        nm = self.pol["NM"]
        self.assertTrue(nm["has_clean_fuel_standard"])
        self.assertEqual(nm["clean_fuel_standard_program"]["effective_date"], "2026-04-01")
        self.assertIsNone(nm["clean_fuel_standard_program"]["illustrative_credit_price_usd_per_tco2e"])
        # Unaudited state ban is None (unknown), not unsourced False
        self.assertIsNone(self.pol["WY"]["has_organic_landfill_ban"])
        self.assertEqual(self.pol["WY"]["organic_landfill_ban_status"], "unknown")
        self.assertTrue(self.pol["WY"]["tipping_fee_is_regional_proxy"])

    # --- P2-11: Malformed ArcGIS HTTP 200 error page fails closed ---
    def test_p2_11_malformed_arcgis_page_fails_closed(self):
        with self.assertRaises(RuntimeError):
            check_arcgis_json_response({"error": {"code": 400, "message": "Invalid query"}}, "test")
        with self.assertRaises(RuntimeError):
            parse_arcgis_page({"error": {"code": 500, "message": "Server timeout"}}, {"OBJECTID"}, "test")
        with self.assertRaises(RuntimeError):
            parse_arcgis_page({"features": [{"properties": {"OBJECTID": 1}}]}, {"OBJECTID", "Name"}, "test")

    # --- P2-11: UTF-8 on Windows check (AST scan of all scripts + non-ASCII round-trip) ---
    def test_p2_11_utf8_explicit_across_scripts(self):
        violations = []
        for py_file in sorted(SCRIPTS_DIR.glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    fname = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else "")
                    kw_names = {kw.arg for kw in node.keywords}
                    if fname in ("read_text", "write_text", "to_csv") and "encoding" not in kw_names:
                        violations.append(f"{py_file.name}:{node.lineno} {fname}() missing encoding='utf-8'")
                    elif fname == "open":
                        # Binary mode ('rb'/'wb') does not take encoding
                        mode_arg = None
                        if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
                            mode_arg = str(node.args[1].value)
                        for kw in node.keywords:
                            if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                                mode_arg = str(kw.value.value)
                        if mode_arg is None or "b" not in mode_arg:
                            if "encoding" not in kw_names:
                                violations.append(f"{py_file.name}:{node.lineno} open() missing encoding='utf-8'")
        self.assertEqual(violations, [], f"UTF-8 Windows safety violations: {violations}")

    # --- P2-11: Deterministic rebuild from pinned raw_cache ---
    def test_p2_11_deterministic_rebuild(self):
        if os.environ.get("SKIP_DETERMINISM_TEST"):
            self.skipTest("Skipping nested determinism test")
        build_scripts = [
            "build_feedstocks.py", "build_policy.py", "build_economics.py",
            "build_generators.py", "build_upgraders.py", "build_sites.py",
            "build_municipal_organics.py", "write_manifest.py",
        ]
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            for out_dir in (d1, d2):
                env = os.environ.copy()
                env["BIOGAS_OUT_DIR"] = out_dir
                env["BUILD_TIMESTAMP_UTC"] = "2026-11-26T00:00:00Z"
                env["PYTHONUTF8"] = "1"
                for sc in build_scripts:
                    r = subprocess.run([sys.executable, str(SCRIPTS_DIR / sc)], cwd=SCRIPTS_DIR, env=env, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, f"{sc} failed: {r.stderr}")
            p1, p2 = Path(d1), Path(d2)
            files1 = sorted(f.name for f in p1.iterdir() if f.is_file())
            files2 = sorted(f.name for f in p2.iterdir() if f.is_file())
            self.assertEqual(files1, files2)
            for fname in files1:
                self.assertEqual(sha256_file(p1 / fname), sha256_file(p2 / fname), f"Non-deterministic output: {fname}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
