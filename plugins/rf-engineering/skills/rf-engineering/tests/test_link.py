"""Link-budget module checks against textbook values (sources in references/link-budget.md)."""
import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import rfcalc
import rfcomms as cm
import rfdetect as dt
import rflink as lk
import rfpath as pa
import rfprop as p
from rfcore import C0, K_BOLTZMANN, T0


class FreeSpace(unittest.TestCase):
    def test_fspl_2_4ghz_100m_is_80_05db(self):
        # 20 log d_km + 20 log f_MHz + 32.44 = -20 + 67.60 + 32.44
        self.assertAlmostEqual(lk.path_loss("fspl", 100, 2.4e9), 80.05, places=2)

    def test_fspl_range_inverts_the_loss(self):
        r = lk.max_range(lk.path_loss("fspl", 12_345, 900e6), 900e6)
        self.assertAlmostEqual(r["max_range_m"], 12_345, places=6)


class TwoRay(unittest.TestCase):
    def test_far_field_rappaport_form_50m_1_5m_5km(self):
        # PL = 40 log d - 20 log(ht hr) = 147.96 - 37.50
        r = lk.two_ray_ground(5000, 900e6, 50, 1.5)
        self.assertAlmostEqual(r["two_ray_far_db"], 110.46, places=2)

    def test_exact_pec_converges_to_40db_per_decade_far_out(self):
        r = lk.two_ray_ground(200e3, 900e6, 30, 2, "pec", earth="flat")
        self.assertAlmostEqual(r["path_loss_db"], r["two_ray_far_db"], delta=0.05)

    def test_pec_matches_existing_two_ray(self):
        new = lk.two_ray_ground(50e3, 900e6, 30, 2, "pec", earth="flat")["path_loss_db"]
        old = p.two_ray(50e3, 900e6, 30, 2)["two_ray_exact_db"]
        self.assertAlmostEqual(new, old, places=3)

    def test_crossover_is_4pi_ht_hr_over_lambda(self):
        r = lk.two_ray_ground(1000, 900e6, 30, 1.5)
        self.assertAlmostEqual(r["crossover_m"], 4 * math.pi * 45 / (C0 / 900e6), places=6)

    def test_short_range_lobing_stays_within_6db_of_free_space(self):
        # constructive peak can at most double the field (+6 dB) before the crossover
        for d in range(50, 1500, 7):
            r = lk.two_ray_ground(d, 900e6, 30, 1.5)
            self.assertGreaterEqual(r["path_loss_db"], r["fspl_db"] - 6.03)


class GroundReflection(unittest.TestCase):
    def test_grazing_incidence_gives_minus_one_for_both_polarizations(self):
        for pol in ("h", "v"):
            g = lk.ground_gamma(1e-9, 1e9, "average", pol)
            self.assertAlmostEqual(g.real, -1, places=6)

    def test_vertical_pol_vanishes_at_brewster_angle(self):
        # lossless ground: sin(psi_B) = 1 / sqrt(er + 1) (Rappaport 4.27)
        lk.GROUNDS["_lossless"] = (15.0, 0.0)
        try:
            psi = math.asin(1 / math.sqrt(16))
            self.assertAlmostEqual(abs(lk.ground_gamma(psi, 1e9, "_lossless", "v")), 0,
                                   places=9)
        finally:
            del lk.GROUNDS["_lossless"]

    def test_horizontal_pol_at_normal_incidence(self):
        # psi = 90 deg: |G| = (sqrt(er) - 1) / (sqrt(er) + 1) for a lossless dielectric
        lk.GROUNDS["_lossless"] = (9.0, 0.0)
        try:
            g = lk.ground_gamma(math.pi / 2, 1e9, "_lossless", "h")
            self.assertAlmostEqual(abs(g), 0.5, places=9)
        finally:
            del lk.GROUNDS["_lossless"]

    def test_unknown_ground_rejected(self):
        with self.assertRaises(ValueError):
            lk.ground_gamma(0.1, 1e9, "lava")


class Clearance(unittest.TestCase):
    def test_earth_bulge_textbook_form_d1_d2_over_12_74k(self):
        r = lk.clearance(2.4e9, 10e3, 5e3, 30, 30, 0)
        self.assertAlmostEqual(r["earth_bulge_m"], 25 / (12.74 * 4 / 3), places=2)
        self.assertAlmostEqual(r["fresnel_f1_m"], 17.68, places=1)

    def test_grazing_obstacle_is_zero_clearance_and_6db(self):
        r = lk.clearance(1e9, 10e3, 5e3, 50, 50, 50, k=1e12)
        self.assertAlmostEqual(r["clearance_m"], 0, places=6)
        self.assertAlmostEqual(r["knife_edge_loss_db"], 6.03, places=2)
        self.assertFalse(r["meets_requirement"])

    def test_raise_by_brings_clearance_to_60pct(self):
        r = lk.clearance(6e9, 20e3, 8e3, 40, 40, 35)
        lifted = lk.clearance(6e9, 20e3, 8e3, 40 + r["raise_both_ends_by_m"],
                              40 + r["raise_both_ends_by_m"], 35)
        self.assertAlmostEqual(lifted["clearance_pct_f1"], 60, places=6)

    def test_obstacle_outside_path_rejected(self):
        with self.assertRaises(ValueError):
            lk.clearance(1e9, 10e3, 12e3, 10, 10, 0)


class Budget(unittest.TestCase):
    def test_eirp_1w_plus_3dbi_minus_1db(self):
        r = lk.eirp(30, 3, 1)
        self.assertAlmostEqual(r["eirp_dBm"], 32)
        self.assertAlmostEqual(r["erp_dBm"], 29.85)

    def test_sensitivity_25khz_nf8_snr10_is_minus_112dbm(self):
        self.assertAlmostEqual(lk.sensitivity(25e3, 8, 10)["sensitivity_dBm"], -112.0,
                               places=1)

    def test_rayleigh_margins_20_and_30_db(self):
        self.assertAlmostEqual(lk.rayleigh_fade_margin(0.99), 20.0, delta=0.03)
        self.assertAlmostEqual(lk.rayleigh_fade_margin(0.999), 30.0, delta=0.01)
        self.assertAlmostEqual(lk.rayleigh_reliability(20.0), 0.99005, places=5)

    def test_budget_arithmetic_and_zero_margin_range(self):
        r = lk.budget(1e9, 10e3, 30, g_tx=10, g_rx=10, l_tx=2, l_rx=2, sens_dbm=-90,
                      fade_db=10)
        pl = p.fspl(10e3, 1e9)["fspl_db"]
        self.assertAlmostEqual(r["received_dBm"], 30 - 2 + 10 - pl + 10 - 2)
        self.assertAlmostEqual(r["excess_margin_db"], r["received_dBm"] + 90 - 10)
        at_max = lk.budget(1e9, r["max_range_km"] * 1e3, 30, 10, 10, 2, 2, sens_dbm=-90,
                           fade_db=10)
        self.assertAlmostEqual(at_max["excess_margin_db"], 0, places=6)

    def test_two_ray_range_is_continuous_and_lobe_reported_separately(self):
        r = lk.max_range(117.98, 2.44e9, "tworay", 10, 100)
        self.assertLess(r["max_range_m"], r["last_lobe_m"])
        just_past = r["max_range_m"] * (lk.SCAN_MAX_M / lk.SCAN_MIN_M) ** (1 / (lk.SCAN_POINTS - 1))
        self.assertGreater(lk.path_loss("tworay", just_past, 2.44e9, 10, 100), 117.98)

    def test_scan_limit_is_flagged(self):
        self.assertIn("warning", lk.max_range(400, 1e9, "tworay", 30, 30, earth="flat"))

    def test_fade_margin_rejects_both_inputs(self):
        with self.assertRaises(ValueError):
            lk.fade_margin(0.99, 10)

    def test_beyond_horizon_is_flagged(self):
        r = lk.budget(150e6, 80e3, 40, sens_dbm=-110, ht_m=10, hr_m=10)
        self.assertIn("warning", r)

    def test_missing_sensitivity_inputs_raise(self):
        with self.assertRaises(ValueError):
            lk.budget(1e9, 1e3, 30, bw_hz=1e6)


class Detection(unittest.TestCase):
    def test_albersheim_pd09_pfa1e6_single_pulse_about_13_1db(self):
        # Richards, Fundamentals of Radar Signal Processing: Albersheim ~13.1 dB, exact 13.2
        self.assertAlmostEqual(dt.albersheim_snr(0.9, 1e-6), 13.1, delta=0.1)
        self.assertAlmostEqual(dt.albersheim_snr(0.5, 1e-6), 11.2, delta=0.1)

    def test_albersheim_integration_lowers_per_pulse_snr(self):
        self.assertLess(dt.albersheim_snr(0.9, 1e-6, 10), dt.albersheim_snr(0.9, 1e-6, 1) - 7)

    def test_swerling1_single_pulse_exact_about_21_1db(self):
        self.assertAlmostEqual(dt.swerling1_snr(0.9, 1e-6), 21.14, places=2)

    def test_radar_range_from_the_equation_by_hand(self):
        pt, g, f, rcs, bw, nf = 1e3, 30, 10e9, 0.01, 1e6, 5
        r = dt.detect_radar(pt, g, f, [rcs], bw, nf)
        snr = 10 ** (dt.albersheim_snr(0.9, 1e-6) / 10)
        lam = C0 / f
        r4 = (pt * 1e6 * lam ** 2 * rcs) / ((4 * math.pi) ** 3 * K_BOLTZMANN * T0 * bw
                                             * 10 ** (nf / 10) * snr)
        self.assertAlmostEqual(r["ranges"][0]["free_space_range_km"], r4 ** 0.25 / 1e3,
                               places=9)

    def test_range_scales_as_fourth_root_of_rcs(self):
        r = dt.detect_radar(1e3, 30, 10e9, [0.01, 0.16], 1e6, 5)["ranges"]
        self.assertAlmostEqual(r[1]["free_space_range_km"] / r[0]["free_space_range_km"], 2,
                               places=9)

    def test_horizon_caps_low_target(self):
        r = dt.detect_radar(1e6, 40, 3e9, [1], 1e6, 3, h_radar_m=5, h_target_m=20)
        self.assertTrue(r["ranges"][0]["horizon_limited"])
        self.assertAlmostEqual(r["ranges"][0]["detection_range_km"], r["radar_horizon_km"])

    def test_snr_at_reported_range_equals_requirement(self):
        r = dt.detect_radar(1e3, 30, 10e9, [0.1], 1e6, 5, losses_db=4, n_coh=16)
        rng = r["ranges"][0]["free_space_range_km"] * 1e3
        s = cm.radar(1e3, 30, 10e9, 0.1, 1e6, 5, losses_db=4, n_pulses=16, range_m=rng)
        self.assertAlmostEqual(s["snr_at_range_db"], r["required_snr_db"], places=6)

    def test_passive_rf_free_space_range_closes_at_sensitivity(self):
        r = dt.detect_rf(20, 2.44e9, 10e6, 6, 10, g_sensor=10)
        pl = lk.path_loss("fspl", r["free_space_range_km"] * 1e3, 2.44e9)
        self.assertAlmostEqual(20 + 10 - pl, r["sensitivity_dBm"], places=6)

    def test_bad_rcs_and_pulse_counts_rejected(self):
        with self.assertRaises(ValueError):
            dt.detect_radar(1e3, 30, 10e9, [0], 1e6, 5)
        with self.assertRaises(ValueError):
            dt.detect_radar(1e3, 30, 10e9, [1], 1e6, 5, n_coh=0)

    def test_bad_probabilities_rejected(self):
        with self.assertRaises(ValueError):
            dt.required_snr(1e-6, 0.9)


class Rician(unittest.TestCase):
    def test_k_zero_linear_is_exactly_rayleigh(self):
        for m in (3.0, 10.0, 20.0, 30.0):
            self.assertAlmostEqual(lk.rician_outage(0.0, m), 1 - lk.rayleigh_reliability(m),
                                   places=12)

    def test_marcum_q_published_values(self):
        self.assertAlmostEqual(lk.marcum_q1(1, 1), 0.7329, places=4)
        self.assertAlmostEqual(lk.marcum_q1(0, 2), math.exp(-2), places=12)

    def test_outage_matches_monte_carlo_k10(self):
        rng = random.Random(7)
        k, margin, n = 10.0, 5.0, 200_000
        los, s = math.sqrt(k / (k + 1)), math.sqrt(1 / (2 * (k + 1)))
        thr = 10 ** (-margin / 10)
        hits = sum((los + rng.gauss(0, s)) ** 2 + rng.gauss(0, s) ** 2 < thr for _ in range(n))
        p_out = lk.rician_outage(k, margin)
        self.assertAlmostEqual(hits / n, p_out, delta=4 * math.sqrt(p_out / n))

    def test_stronger_los_needs_less_margin(self):
        m = [lk.rician_fade_margin(0.99, kdb) for kdb in (0, 6, 10, 20)]
        self.assertEqual(m, sorted(m, reverse=True))
        self.assertLess(m[-1], 2.5)

    def test_margin_and_reliability_round_trip(self):
        fm = lk.fade_margin(0.999, k_db=6)["fade_margin_db"]
        self.assertAlmostEqual(lk.fade_margin(None, fm, 6)["reliability_pct"], 99.9, places=4)


class CurvedEarth(unittest.TestCase):
    def test_reflection_point_has_equal_grazing_angles(self):
        ae = 4 / 3 * p.EARTH_R_KM * 1e3
        d1, d2 = lk.reflection_point(20e3, 60, 10)
        self.assertAlmostEqual((60 - d1 ** 2 / (2 * ae)) / d1, (10 - d2 ** 2 / (2 * ae)) / d2,
                               places=9)

    def test_equal_heights_reflect_at_midpoint(self):
        d1, _ = lk.reflection_point(10e3, 30, 30)
        self.assertAlmostEqual(d1, 5e3, places=6)

    def test_huge_radius_reduces_to_flat_earth(self):
        curved = lk.two_ray_ground(5e3, 900e6, 30, 1.5, "average", earth="curved", k=1e9)
        flat = lk.two_ray_ground(5e3, 900e6, 30, 1.5, "average", earth="flat")
        self.assertAlmostEqual(curved["path_loss_db"], flat["path_loss_db"], delta=0.01)
        self.assertAlmostEqual(curved["divergence"], 1.0, places=4)

    def test_curvature_lowers_effective_heights_and_diverges(self):
        r = lk.two_ray_ground(5e3, 900e6, 30, 1.5)
        self.assertLess(r["h1_effective_m"], 30)
        self.assertLess(r["divergence"], 1.0)

    def test_beyond_horizon_is_infinite_loss(self):
        r = lk.two_ray_ground(40e3, 900e6, 30, 1.5)
        self.assertTrue(math.isinf(r["path_loss_db"]))
        self.assertIn("warning", r)


class BudgetExtras(unittest.TestCase):
    def test_grazing_obstacle_adds_6db(self):
        base = lk.budget(1e9, 10e3, 30, sens_dbm=-100, ht_m=50, hr_m=50, k=1e12)
        r = lk.budget(1e9, 10e3, 30, sens_dbm=-100, ht_m=50, hr_m=50, k=1e12,
                      obstacle=(5e3, 50))
        self.assertAlmostEqual(r["diffraction_loss_db"], 6.03, places=2)
        self.assertAlmostEqual(base["received_dBm"] - r["received_dBm"], 6.03, places=2)

    def test_k_min_check_reports_less_clearance(self):
        r = lk.clearance(6e9, 30e3, 15e3, 60, 60, 20)
        self.assertLess(r["clearance_pct_f1_at_k_min"], r["clearance_pct_f1"])

    def test_rain_fade_and_outage_are_consistent(self):
        rain = {"p": 0.01, "r001": 42, "k": 0.1284, "alpha": 0.9630}
        r = lk.budget(23e9, 15e3, 20, 40, 40, sens_dbm=-80, rain=rain)
        a = pa.rain_link(23, 15, 0.01, r001=42, k=0.1284, alpha=0.9630)["A_p_db"]
        self.assertAlmostEqual(r["rain_fade_db"], a, places=9)
        at_a = lk.rain_outage_pct(a, 23e9, 15e3, r001=42, k=0.1284, alpha=0.9630)
        self.assertAlmostEqual(at_a, 0.01, places=6)

    def test_rain_max_range_closes_exactly_at_its_own_distance(self):
        rain = {"p": 0.01, "r001": 42, "k": 0.1284, "alpha": 0.9630}
        r = lk.budget(23e9, 5e3, 20, 40, 40, sens_dbm=-80, rain=rain)
        at = lk.budget(23e9, r["max_range_km"] * 1e3, 20, 40, 40, sens_dbm=-80, rain=rain)
        self.assertAlmostEqual(at["excess_margin_db"], 0, delta=0.1)

    def test_rain_outage_flags_bounds(self):
        kw = {"r001": 42, "k": 0.1284, "alpha": 0.9630}
        self.assertEqual(lk.rain_outage(-5, 23e9, 15e3, **kw), (1.0, "at least"))
        self.assertEqual(lk.rain_outage(500, 23e9, 15e3, **kw)[1], "at most")

    def test_rician_beyond_horizon_does_not_crash(self):
        r = lk.budget(900e6, 60e3, 30, sens_dbm=-100, model="tworay", ht_m=30, hr_m=1.5,
                      reliability=0.99, k_rician_db=10)
        self.assertFalse(r["closes"])

    def test_unreachable_reliability_raises(self):
        with self.assertRaises(ValueError):
            lk.rician_fade_margin(1 - 1e-13, -10)

    def test_two_ray_on_dishes_is_flagged(self):
        r = lk.budget(18e9, 12e3, 20, 38, 38, sens_dbm=-75, model="tworay", ht_m=40, hr_m=30)
        self.assertIn("beam_note", r)
        broad = lk.budget(900e6, 5e3, 30, 6, 3, sens_dbm=-100, model="tworay", ht_m=30,
                          hr_m=1.5)
        self.assertNotIn("beam_note", broad)

    def test_rician_budget_needs_less_than_rayleigh(self):
        ray = lk.budget(2.4e9, 2e3, 20, sens_dbm=-90, reliability=0.99)
        ric = lk.budget(2.4e9, 2e3, 20, sens_dbm=-90, reliability=0.99, k_rician_db=10)
        self.assertGreater(ric["excess_margin_db"], ray["excess_margin_db"])


class Shnidman(unittest.TestCase):
    @staticmethod
    def exact_swerling0_snr(n, pd=0.9, pfa=1e-6):
        """Square-law detector, N noncoherent pulses: generalized Marcum Q by Poisson series."""
        def q_upper(m, x):  # regularized upper incomplete gamma, integer m
            term, s = 1.0, 0.0
            for i in range(m):
                term = term * x / i if i else 1.0
                s += term
            return math.exp(-x) * s

        def bisect(fn, lo, hi):
            for _ in range(80):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if fn(mid) else (lo, mid)
            return hi

        thr = bisect(lambda x: q_upper(n, x) > pfa, 0.0, 500.0)

        def pd_at(snr_db):
            lam = n * 10 ** (snr_db / 10)
            q = q_upper(n, thr)  # Q(n + j, x), advanced by Q(m + 1, x) = Q(m, x) + e^-x x^m / m!
            total = 0.0
            for j in range(int(lam + 40 * math.sqrt(lam) + 60)):
                total += math.exp(-lam + j * math.log(lam) - math.lgamma(j + 1)) * q
                m = n + j
                q += math.exp(-thr + m * math.log(thr) - math.lgamma(m + 1))
            return total

        return bisect(lambda s: pd_at(s) < pd, -20.0, 30.0)

    def test_steady_target_against_exact_square_law(self):
        # exact: 13.18 dB (N=1), 5.27 dB (N=10). Shnidman tracks it closely; Albersheim was fitted
        # to a linear detector and reads up to ~0.3 dB low at larger N.
        for n, pd in ((1, 0.9), (10, 0.9), (50, 0.9), (50, 0.95), (10, 0.95)):
            exact = self.exact_swerling0_snr(n, pd)
            self.assertAlmostEqual(dt.shnidman_snr(pd, 1e-6, n, 0), exact, delta=0.1)
            if pd <= 0.9 and n <= 10:
                self.assertAlmostEqual(dt.albersheim_snr(pd, 1e-6, n), exact, delta=0.35)

    def test_swerling1_single_pulse_within_quarter_db_of_exact(self):
        self.assertAlmostEqual(dt.shnidman_snr(0.9, 1e-6, 1, 1), dt.swerling1_snr(0.9, 1e-6),
                               delta=0.25)

    def test_cases_that_coincide_at_one_pulse(self):
        self.assertAlmostEqual(dt.shnidman_snr(0.9, 1e-6, 1, 1),
                               dt.shnidman_snr(0.9, 1e-6, 1, 2))
        self.assertAlmostEqual(dt.shnidman_snr(0.9, 1e-6, 1, 3),
                               dt.shnidman_snr(0.9, 1e-6, 1, 4))

    def test_fluctuation_loss_ordering_at_high_pd(self):
        s = [dt.shnidman_snr(0.9, 1e-6, 10, c) for c in range(5)]
        self.assertLess(s[0], s[3])
        self.assertLess(s[3], s[1])
        self.assertLess(s[2], s[1])

    def test_required_snr_routes_swerling1_multi_pulse_to_shnidman(self):
        _, basis, _ = dt.required_snr(0.9, 1e-6, 4, "swerling1")
        self.assertIn("Shnidman", basis)


class RadarMultipath(unittest.TestCase):
    def test_lobe_peak_doubles_free_space_range(self):
        f, hr = 3e9, 10.0
        r0 = dt.detect_radar(1e3, 30, f, [1], 1e6, 3)["ranges"][0]["free_space_range_km"] * 1e3
        ht = (C0 / f) * r0 / (2 * hr)  # puts the first lobe peak (F = 2) at R = 2 R0
        r = dt.detect_radar(1e3, 30, f, [1], 1e6, 3, h_radar_m=hr, h_target_m=ht, k=1e12,
                            multipath=True, ground="pec", earth="flat")["ranges"][0]
        self.assertAlmostEqual(r["multipath_last_lobe_km"] * 1e3 / r0, 2.0, delta=0.01)
        self.assertLess(r["multipath_range_km"], r["free_space_range_km"])

    def test_lobe_angles(self):
        a = dt.lobe_angles(3e9, 10)
        self.assertAlmostEqual(math.radians(a["first_lobe_peak_deg"]), (C0 / 3e9) / 40,
                               places=6)

    def test_smooth_mirror_breaks_coverage_but_rough_ground_restores_it(self):
        args = (1e3, 30, 3e9, [1], 1e6, 3)
        kw = {"h_radar_m": 20, "h_target_m": 50, "multipath": True, "ground": "pec"}
        smooth = dt.detect_radar(*args, **kw)
        rough = dt.detect_radar(*args, **kw, rough_m=0.5)["ranges"][0]
        self.assertLess(smooth["ranges"][0]["multipath_range_km"], 1.0)
        self.assertIn("lobing_note", smooth)
        self.assertGreater(rough["multipath_range_km"], 2.0)  # low-angle nulls remain (real)

    def test_ament_roughness_factor(self):
        # exp(-2 (2 pi s sin psi / lambda)^2) with s sin psi = lambda / (2 pi) -> e^-2
        lam = C0 / 1e9
        r = lk.reflection(1000, 1e9, 30, 30, "pec", earth="flat")
        s = lam / (2 * math.pi * math.sin(math.radians(r["grazing_angle_deg"])))
        rr = lk.reflection(1000, 1e9, 30, 30, "pec", earth="flat", rough_m=s)
        self.assertAlmostEqual(rr["roughness_factor"], math.exp(-2), places=9)

    def test_multipath_without_heights_rejected(self):
        with self.assertRaises(ValueError):
            dt.detect_radar(1e3, 30, 3e9, [1], 1e6, 3, multipath=True)


class Cli(unittest.TestCase):
    def test_every_link_command_runs(self):
        cmds = [["eirp", "37", "--gtx", "3", "--ltx", "1.5"],
                ["sens", "25kHz", "--nf", "8", "--snr", "10"],
                ["fademargin", "--reliability", "99.9"], ["fademargin", "--margin", "15"],
                ["pathloss", "900MHz", "3km", "30m", "1.5m", "--ground", "sea", "--pol", "h"],
                ["clearance", "6GHz", "20km", "8km", "--htx", "140m", "--hrx", "120m",
                 "--hobs", "110m"],
                ["budget", "--f", "900MHz", "--d", "5km", "--ptx", "30", "--bw", "200kHz",
                 "--nf", "7", "--snr", "9", "--reliability", "99", "--model", "tworay",
                 "--ht", "30m", "--hr", "1.5m"],
                ["detect-radar", "--pt", "10", "--g", "30", "--f", "10GHz", "--rcs", "0.01",
                 "0.1", "--bw", "1MHz", "--nf", "5", "--hradar", "5m", "--htarget", "100m"],
                ["fademargin", "--reliability", "99", "--kfactor", "6"],
                ["pathloss", "900MHz", "5km", "30m", "1.5m", "--earth", "flat"],
                ["budget", "--f", "18GHz", "--d", "12km", "--ptx", "20", "--gtx", "38", "--grx",
                 "38", "--sens", "-75", "--model", "tworay", "--ht", "40m", "--hr", "30m",
                 "--obstacle", "5km", "20m", "--reliability", "99.99", "--kfactor", "10",
                 "--rain-p", "0.01", "--rain-r001", "42", "--rain-k", "0.07078",
                 "--rain-alpha", "1.0818"],
                ["detect-radar", "--pt", "10", "--g", "30", "--f", "10GHz", "--rcs", "0.01",
                 "--bw", "1MHz", "--nf", "5", "--hradar", "5m", "--htarget", "100m",
                 "--multipath", "--target", "swerling1", "--noncoh", "4"],
                ["detect-rf", "--eirp", "20", "--f", "2.44GHz", "--bw", "10MHz", "--nf", "6",
                 "--hsensor", "10m", "--htarget", "100m"]]
        for argv in cmds:
            with self.subTest(argv=argv):
                self.assertEqual(rfcalc.main(["--json", *argv]), 0)


if __name__ == "__main__":
    unittest.main()
