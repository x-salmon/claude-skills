"""Terrain profiles: delta-Bullington against ITU-R P.1812 validation data, fetch batching,
k_min clearance and budget --profile."""
import json
import math
import os
import sys
import tempfile
import unittest
from collections.abc import Iterable
from typing import Any
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import rfcalc
import rflink as lk
import rfpath as pa
import rfterrain as tr

DATA = os.path.join(os.path.dirname(__file__), "data", "p1812_validation.json")
RIDGE = os.path.join(os.path.dirname(__file__), "..", "evals", "files", "ridge_path.csv")
AB_KM = 3 * 6371  # P.1812 eq. 7b: the beta_0 % effective radius used in the logged values


def _write_csv(rows: Iterable[tuple[float, float]]) -> str:
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w") as fh:
        fh.write("distance_m,elevation_m\n")
        fh.writelines(f"{d},{e}\n" for d, e in rows)
    return path


def _case_args(case: dict[str, Any]) -> tuple[list[float], list[float], list[float], str]:
    prof = case["profile_km_m_clutter"]
    pol = "h" if case["pol"] == 1 else "v"
    return [r[0] for r in prof], [r[1] for r in prof], [r[2] for r in prof], pol


class P1812Validation(unittest.TestCase):
    """Values logged by the ITU-R reference implementation (Py1812, I. Stevanovic) on
    ITU-R Study Group 3 validation paths of 1, 10, 100 and 235 km at 95.3 MHz."""

    @classmethod
    def setUpClass(cls) -> None:
        with open(DATA, encoding="utf-8") as fh:
            cls.cases = json.load(fh)

    def test_smooth_earth_heights_match(self) -> None:
        for c in self.cases:
            d, h, _, _ = _case_args(c)
            hstd, hsrd = tr.smooth_earth_heights(d, h, h[0] + c["htg_m"], h[-1] + c["hrg_m"])
            with self.subTest(c["name"]):
                self.assertAlmostEqual(hstd, c["hstd_m"], delta=1e-3)
                self.assertAlmostEqual(hsrd, c["hsrd_m"], delta=1e-3)

    def test_delta_bullington_parts_match_at_beta_radius(self) -> None:
        for c in self.cases:
            d, h, clutter, pol = _case_args(c)
            r = tr.delta_bullington(d, h, c["htg_m"], c["hrg_m"], c["f_ghz"], AB_KM, clutter,
                                    pol, c["w"])
            with self.subTest(c["name"]):
                for key in ("Lbulla_db", "Lbulls_db", "Ldsph_db"):
                    self.assertAlmostEqual(r[key], c[key], delta=1e-3, msg=key)
                self.assertAlmostEqual(r["Ld_db"], c["Ldb_db"], delta=1e-3)

    def test_median_diffraction_matches_at_median_radius(self) -> None:
        for c in self.cases:
            d, h, clutter, pol = _case_args(c)
            r = tr.delta_bullington(d, h, c["htg_m"], c["hrg_m"], c["f_ghz"], c["ae_km"],
                                    clutter, pol, c["w"])
            with self.subTest(c["name"]):
                self.assertAlmostEqual(r["Ld_db"], c["Ld50_db"], delta=1e-3)


class DeltaBullington(unittest.TestCase):
    def test_clear_path_has_no_loss(self) -> None:
        d = [i * 0.1 for i in range(101)]
        r = tr.delta_bullington(d, [0.0] * 101, 60, 60, 6, 4 / 3 * 6371)
        self.assertEqual(r["Ld_db"], 0.0)

    def test_bare_smooth_earth_reduces_to_the_larger_of_bullington_and_sphere(self) -> None:
        d = [i for i in range(81)]  # 80 km over flat ground, 10 m masts: beyond the horizon
        r = tr.delta_bullington(d, [0.0] * 81, 10, 10, 1, 4 / 3 * 6371)
        self.assertAlmostEqual(r["Lbulla_db"], r["Lbulls_db"], places=9)
        self.assertAlmostEqual(r["Ld_db"], max(r["Lbulla_db"], r["Ldsph_db"]), places=9)
        self.assertGreater(r["Ldsph_db"], 20)

    def test_sea_with_vertical_polarisation_diffracts_less_than_land(self) -> None:
        # Over sea, vertical polarisation has a much larger surface admittance K, so less loss
        land = tr.spherical_earth(80, 10, 10, 8495, 0.1, "v", 0.0)
        sea = tr.spherical_earth(80, 10, 10, 8495, 0.1, "v", 1.0)
        self.assertLess(sea, land - 1)

    def test_sea_fraction_blends_linearly(self) -> None:
        land = tr.first_term(80, 10, 10, 8495, 0.1, "v", 0.0)
        sea = tr.first_term(80, 10, 10, 8495, 0.1, "v", 1.0)
        half = tr.first_term(80, 10, 10, 8495, 0.1, "v", 0.5)
        self.assertAlmostEqual(half, (land + sea) / 2, places=9)

    def test_rejects_bad_profiles(self) -> None:
        with self.assertRaises(ValueError):
            tr.delta_bullington([0, 1], [0, 0], 10, 10, 1, 8495)
        with self.assertRaises(ValueError):
            tr.delta_bullington([0, 1, 1, 2], [0, 0, 0, 0], 10, 10, 1, 8495)
        with self.assertRaises(ValueError):
            tr.delta_bullington([0, 1, 2], [0, 0, 0], 0, 10, 1, 8495)


class ProfileAnalysis(unittest.TestCase):
    def setUp(self) -> None:
        # 40 km at 100 m spacing with a 60 m ridge at 25 km
        rows = [(i * 100.0, 100.0 + (60.0 if 240 <= i <= 260 else 0.0)) for i in range(401)]
        self.path = _write_csv(rows)
        self.prof = pa.load_profile_csv(self.path)

    def tearDown(self) -> None:
        os.unlink(self.path)

    def test_k_min_clearance_is_worse_than_k_four_thirds(self) -> None:
        r = pa.analyze_profile(self.prof, 6e9, 60, 60)
        self.assertEqual(r["k_min"], 2 / 3)
        self.assertLess(r["worst_clearance_pct_F1_at_k_min"], r["worst_clearance_pct_F1"])

    def test_ridge_clear_at_four_thirds_is_blocked_at_two_thirds(self) -> None:
        # The eval-11 path: 56 % F1 and no loss at k = 4/3, blocked by 15.5 dB at k = 2/3
        r = pa.analyze_profile(pa.load_profile_csv(RIDGE), 6e9, 35, 35)
        self.assertEqual(r["diffraction_loss_db"], 0.0)
        self.assertGreater(r["diffraction_loss_db_at_k_min"], 15)
        self.assertTrue(r["line_of_sight"])
        self.assertFalse(r["line_of_sight_at_k_min"])

    def test_k_min_keys_present_even_when_equal_to_k(self) -> None:
        r = pa.analyze_profile(self.prof, 6e9, 30, 30, k=2 / 3, k_min=2 / 3)
        self.assertEqual(r["diffraction_loss_db_at_k_min"], r["diffraction_loss_db"])

    def test_bad_geometry_raises_value_error_not_zero_division(self) -> None:
        for prof in ([(0, 0), (100, 5), (200, 6), (200, 0)], [(0, 0), (0, 5), (0, 0)],
                     [(0, 0), (100, math.nan), (200, 0)]):
            with self.subTest(prof=prof), self.assertRaises(ValueError):
                pa.analyze_profile(prof, 1e9, 10, 10)

    def test_deep_shadow_is_flagged(self) -> None:
        flat = [(i * 3000.0, 0.0) for i in range(101)]  # 300 km, 60 GHz, 2 m masts
        r = pa.analyze_profile(flat, 60e9, 2, 2)
        self.assertIn("diffraction_note", r)

    def test_reports_both_methods_and_spacing(self) -> None:
        r = pa.analyze_profile(self.prof, 6e9, 30, 30)
        self.assertIn("delta-Bullington", r["diffraction_method"])
        self.assertIn("deygout_loss_db", r)
        self.assertAlmostEqual(r["sample_spacing_m"], 100.0)
        self.assertNotIn("spacing_note", r)

    def test_coarse_profile_is_flagged(self) -> None:
        r = pa.analyze_profile(self.prof[::5], 6e9, 30, 30)
        self.assertIn("spacing_note", r)


class Fetch(unittest.TestCase):
    def test_sample_count_follows_spacing_and_cap(self) -> None:
        self.assertEqual(pa.sample_count(25_000, 90), 279)
        self.assertEqual(pa.sample_count(500_000, 90), pa.PROFILE_MAX_POINTS)
        self.assertEqual(pa.sample_count(10, 90), 3)
        with self.assertRaises(ValueError):
            pa.sample_count(1000, 0)

    def test_fetch_batches_requests_and_pauses_between_them(self) -> None:
        calls: list[int] = []
        pauses: list[float] = []

        def fake(pts: Any, dataset: str) -> list[float]:
            calls.append(len(pts))
            return [100.0] * len(pts)

        with mock.patch.object(pa, "_fetch_batch", side_effect=fake):
            prof = pa.fetch_profile(51.0, -1.0, 51.0, -0.65, spacing_m=90,
                                    pause=pauses.append)
        length = pa.path_length_m(51.0, -1.0, 51.0, -0.65)
        n = pa.sample_count(length, 90)
        self.assertEqual(len(prof), n)
        self.assertEqual(sum(calls), n)
        self.assertTrue(all(c <= pa.TOPO_MAX_POINTS for c in calls))
        self.assertEqual(len(pauses), len(calls) - 1)
        self.assertAlmostEqual(prof[-1][0], length, places=3)

    def test_service_gaps_raise(self) -> None:
        body = json.dumps({"status": "OK", "results": [{"elevation": None}] * 3}).encode()
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = body
        with mock.patch("urllib.request.urlopen", return_value=resp), \
                self.assertRaises(ValueError):
            pa._fetch_batch([(0.0, 0.0, 0.0)] * 3, "srtm30m")


class BudgetWithTerrain(unittest.TestCase):
    def setUp(self) -> None:
        rows = [(i * 100.0, 100.0 + (60.0 if 240 <= i <= 260 else 0.0)) for i in range(401)]
        self.path = _write_csv(rows)
        self.terrain = pa.analyze_profile(pa.load_profile_csv(self.path), 6e9, 30, 30)

    def tearDown(self) -> None:
        os.unlink(self.path)

    def test_budget_adds_terrain_diffraction_to_free_space(self) -> None:
        r = lk.budget(6e9, 40e3, 30, 30, 30, sens_dbm=-80, ht_m=30, hr_m=30,
                      terrain=self.terrain)
        plain = lk.budget(6e9, 40e3, 30, 30, 30, sens_dbm=-80, ht_m=30, hr_m=30)
        self.assertGreater(r["diffraction_loss_db"], 0)
        self.assertAlmostEqual(plain["received_dBm"] - r["received_dBm"],
                               r["diffraction_loss_db"], places=9)
        self.assertNotIn("max_range_km", r)

    def test_budget_rejects_mismatched_or_conflicting_terrain(self) -> None:
        with self.assertRaises(ValueError):
            lk.budget(6e9, 30e3, 30, sens_dbm=-80, ht_m=30, hr_m=30, terrain=self.terrain)
        with self.assertRaises(ValueError):
            lk.budget(6e9, 40e3, 30, sens_dbm=-80, model="tworay", ht_m=30, hr_m=30,
                      terrain=self.terrain)
        with self.assertRaises(ValueError):
            lk.budget(6e9, 40e3, 30, sens_dbm=-80, ht_m=30, hr_m=30, obstacle=(25e3, 160),
                      terrain=self.terrain)

    def test_cli_takes_distance_from_profile(self) -> None:
        argv = ["budget", "--f", "6GHz", "--ptx", "30", "--gtx", "30", "--grx", "30",
                "--sens", "-80", "--ht", "30m", "--hr", "30m", "--profile", self.path]
        out = rfcalc.run(rfcalc.build_parser().parse_args(argv))
        self.assertAlmostEqual(out["diffraction_loss_db"], self.terrain["diffraction_loss_db"])
        self.assertTrue(math.isfinite(out["excess_margin_db"]))


def _cli(*argv: str) -> dict[str, Any]:
    return rfcalc.run(rfcalc.build_parser().parse_args(list(argv)))


BUDGET = ("budget", "--f", "6GHz", "--ptx", "30", "--gtx", "30", "--grx", "30", "--sens", "-78",
          "--ht", "35m", "--hr", "35m")


class BudgetCli(unittest.TestCase):
    def test_profile_with_mismatched_distance_fails(self) -> None:
        with self.assertRaisesRegex(ValueError, "profile is"):
            _cli(*BUDGET, "--profile", RIDGE, "--d", "20km")

    def test_profile_with_obstacle_or_two_ray_or_pl_fails(self) -> None:
        for extra in (("--obstacle", "5km", "30m"), ("--model", "tworay"), ("--pl", "130")):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                _cli(*BUDGET, "--profile", RIDGE, *extra)

    def test_profile_and_fetch_are_mutually_exclusive(self) -> None:
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            rfcalc.build_parser().parse_args([*BUDGET, "--profile", RIDGE,
                                              "--fetch", "1", "2", "3", "4"])

    def test_profile_needs_antenna_heights(self) -> None:
        with self.assertRaisesRegex(ValueError, "--ht and --hr"):
            _cli("budget", "--f", "6GHz", "--ptx", "30", "--sens", "-78", "--profile", RIDGE)

    def test_no_distance_and_no_profile_fails(self) -> None:
        with self.assertRaisesRegex(ValueError, "give --d"):
            _cli("budget", "--f", "6GHz", "--ptx", "30", "--sens", "-78")

    def test_k_min_margin_reported(self) -> None:
        out = _cli(*BUDGET, "--profile", RIDGE)
        self.assertAlmostEqual(out["link_margin_db"] - out["link_margin_db_at_k_min"],
                               out["diffraction_loss_db_at_k_min"], places=9)

    def test_save_needs_fetch_and_a_csv_name(self) -> None:
        with self.assertRaisesRegex(ValueError, "needs --fetch"):
            _cli("profile", "6GHz", "--csv", RIDGE, "--htx", "35m", "--hrx", "35m",
                 "--save", "out.csv")
        with mock.patch.object(pa, "fetch_profile") as fetch, \
                self.assertRaisesRegex(ValueError, "ending in .csv"):
            _cli("profile", "6GHz", "--fetch", "51", "-1", "51", "-0.9", "--htx", "35m",
                 "--hrx", "35m", "--save", "notes.txt")
        fetch.assert_not_called()  # rejected before any request is made


class InputHardening(unittest.TestCase):
    def _csv(self, text: str) -> str:
        fd, path = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        self.addCleanup(os.unlink, path)
        return path

    def test_csv_short_row_names_the_line(self) -> None:
        with self.assertRaisesRegex(ValueError, "line 3"):
            pa.load_profile_csv(self._csv("distance_m,elevation_m\n0,1\n1000\n2000,3\n"))

    def test_csv_rejects_non_finite_and_duplicate_rows(self) -> None:
        for body in ("0,1\n100,nan\n200,3\n", "0,1\ninf,2\n200,3\n", "0,1\n100,2\n100,3\n"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                pa.load_profile_csv(self._csv(body))

    def test_max_points_is_capped_at_the_daily_quota(self) -> None:
        with self.assertRaises(ValueError):
            pa.sample_count(1e6, 1, max_points=10**9)
        with self.assertRaises(ValueError):
            pa.sample_count(1e6, 90, max_points=2)
        for bad in (math.inf, math.nan, -5.0):
            with self.subTest(spacing=bad), self.assertRaises(ValueError):
                pa.sample_count(1e4, bad)

    def test_bad_coordinates_are_rejected_before_any_request(self) -> None:
        with mock.patch.object(pa, "_fetch_batch") as batch:
            for coords in ((999, 0, 1, 1), (0, 0, 0, 0), (math.nan, 0, 1, 1)):
                with self.subTest(coords=coords), self.assertRaises(ValueError):
                    pa.fetch_profile(*coords, pause=lambda _: None)
            batch.assert_not_called()

    def test_malformed_service_responses_raise_value_error(self) -> None:
        for data in ({"status": "OK"}, [], {"status": "OK", "results": [1, 2]},
                     {"status": "OK", "results": [{"elevation": "x"}, {"elevation": 1}]},
                     {"status": "OK", "results": [{"elevation": math.inf}, {"elevation": 1}]}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                pa.parse_elevations(data, 2)

    def test_service_error_text_is_truncated_and_printable(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            pa.parse_elevations({"status": "ERR", "error": "\x1b[31m" + "x" * 5000}, 1)
        msg = str(ctx.exception)
        self.assertNotIn("\x1b", msg)
        self.assertLessEqual(len(msg), 250)


if __name__ == "__main__":
    unittest.main()
