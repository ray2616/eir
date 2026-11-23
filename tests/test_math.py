"""Phase 1 acceptance tests: core math and policy state machines.

Run inside EirLab:  python3 -m unittest discover -s tests -v
"""
import math
import random
import unittest

from eir.core import eir as E
from eir.core import valkyrie as V
from eir.core.params import EirParams, ValkyrieParams, SIM_EIR, REAL_EIR, SIM_VALKYRIE


class TestThresholdDesign(unittest.TestCase):
    """Numbers quoted in the EIR draft (§IV-B and §VI-A)."""

    def test_sim_setting(self):
        p = SIM_EIR.with_(arl0=1e6, w=0.5)
        self.assertAlmostEqual(E.theta_star(p), 0.89, delta=0.005)
        self.assertAlmostEqual(E.threshold(p), 15.6, delta=0.05)
        self.assertAlmostEqual(E.expected_labels_to_stop(p), 6.2, delta=0.1)
        self.assertAlmostEqual(E.r_star(p), 0.27, delta=0.005)

    def test_sim_setting_w1(self):
        self.assertAlmostEqual(E.r_star(SIM_EIR.with_(w=1.0)), 0.46, delta=0.005)

    def test_w1_reduces_to_page_cusum(self):
        # For w = 1, θ* = 1 and h = ln(ARL0) (classical bound)
        p = SIM_EIR.with_(w=1.0)
        self.assertAlmostEqual(E.theta_star(p), 1.0, places=6)
        self.assertAlmostEqual(E.threshold(p), math.log(1e6), places=6)

    def test_real_kernel_setting(self):
        p = REAL_EIR
        self.assertAlmostEqual(E.threshold(p), 12.3, delta=0.05)
        self.assertAlmostEqual(E.r_star(p), 0.48, delta=0.005)
        # "Max 9 labels given, corresponding to max runtime of 2.25 CPU s"
        self.assertEqual(E.labels_to_stop_always_flagged(p), 9)
        self.assertAlmostEqual(E.labels_to_stop_always_flagged(p) * p.omega, 2.25)

    def test_lower_w_lowers_r_star(self):
        rs = [E.r_star(SIM_EIR.with_(w=w)) for w in (1.0, 0.5, 0.25)]
        self.assertTrue(rs[0] > rs[1] > rs[2])

    def test_theta_star_solves_equation(self):
        for p in (SIM_EIR, REAL_EIR, SIM_EIR.with_(w=0.25), SIM_EIR.with_(p0=0.2)):
            a, b = E.llr(p)
            t = E.theta_star(p)
            self.assertAlmostEqual(p.p0 * math.exp(t * a) + (1 - p.p0) * math.exp(t * p.w * b), 1.0, places=9)

    def test_positive_benign_drift_rejected(self):
        with self.assertRaises(ValueError):
            E.theta_star(EirParams(p1=0.6, p0=0.5, w=0.1))

    def test_false_kill_bound_one_hour(self):
        # 36,000 labels/hour at 100 ms; bound = m / ARL0 = 3.6% for ARL0 = 1e6
        self.assertAlmostEqual(E.false_kill_bound(SIM_EIR, 36_000), 0.036, delta=1e-6)


class TestThrottleCurve(unittest.TestCase):
    def test_endpoints_and_monotone(self):
        h = 15.6
        self.assertAlmostEqual(E.throttle_share(0, h, 0.05, 2), 1.0)
        self.assertAlmostEqual(E.throttle_share(h, h, 0.05, 2), 0.05)
        self.assertAlmostEqual(E.throttle_share(10 * h, h, 0.05, 2), 0.05)
        vals = [E.throttle_share(s, h, 0.05, 2) for s in [0, 1, 3, 7, 12, 15.6]]
        self.assertEqual(vals, sorted(vals, reverse=True))

    def test_kappa2_drops_fast(self):
        # half-way evidence already removes ~71% of bandwidth for kappa = 2
        self.assertAlmostEqual(E.throttle_share(7.8, 15.6, 0.05, 2), 0.05 + 0.95 * 0.25)

    def test_quota(self):
        self.assertEqual(E.quota_us(0.25, 1, 100_000), 25_000)
        self.assertEqual(E.quota_us(0.123456, 2, 100_000), 24_691)


class TestEirUnit(unittest.TestCase):
    def test_always_flagged_stops_at_n_min_or_h_over_a(self):
        for p in (SIM_EIR, REAL_EIR, SIM_EIR.with_(n_min=1)):
            u = E.EirUnit(p)
            k = 0
            while not u.observe(1):
                k += 1
            self.assertEqual(k + 1, E.labels_to_stop_always_flagged(p))

    def test_benign_never_flagged_stays_free(self):
        u = E.EirUnit(SIM_EIR)
        for _ in range(1000):
            self.assertFalse(u.observe(0))
        self.assertEqual(u.S, 0.0)
        self.assertEqual(u.share, 1.0)

    def test_fp_burst_throttles_then_recovers(self):
        u = E.EirUnit(SIM_EIR)
        for _ in range(3):
            u.observe(1)
        self.assertLess(u.share, 0.5)
        for _ in range(30):
            u.observe(0)
        self.assertEqual(u.share, 1.0)
        self.assertFalse(u.terminated)

    def test_cpu_time_windows(self):
        # one label per omega CPU-seconds regardless of how du is split across epochs
        p = REAL_EIR.with_(omega=0.25)
        labels = []
        det = lambda v: labels.append(v) or 0
        u = E.EirUnit(p)
        for _ in range(40):          # 40 epochs * 0.05 CPU-s = 2.0 CPU-s -> 8 labels
            u.epoch(0.05, 1, det)
        self.assertEqual(len(labels), 8)
        self.assertEqual(labels, [5] * 8)  # 5 epochs per window, 1 block each

    def test_throttle_independence(self):
        # Property 2: same CPU-time trajectory, different throttling -> same labels
        def run(du_per_epoch):
            seen = []
            u = E.EirUnit(REAL_EIR.with_(arl0=1e12, n_min=10**6))
            used = 0.0
            while used < 5.0:
                u.epoch(du_per_epoch, 0, lambda v: seen.append(v) or 0)
                used += du_per_epoch
            return len(seen)
        self.assertEqual(run(0.25), run(0.0125))

    def test_monte_carlo_arl0_respects_bound(self):
        # Small ARL0 so the test is fast: empirical mean run length must be >= bound
        p = SIM_EIR.with_(arl0=200, n_min=1)
        rng = random.Random(7)
        lengths = []
        for _ in range(300):
            u = E.EirUnit(p)
            n = 0
            while not u.observe(rng.random() < p.p0):
                n += 1
            lengths.append(n + 1)
        self.assertGreaterEqual(sum(lengths) / len(lengths), math.exp(E.theta_star(p) * E.threshold(p)) * 0.9)


class TestValkyrie(unittest.TestCase):
    def test_single_malicious_after_n_star_kills(self):  # W1
        u = V.ValkyrieUnit(SIM_VALKYRIE)
        for _ in range(SIM_VALKYRIE.n_star):
            self.assertFalse(u.observe(0))
        self.assertEqual(u.state, V.TERMINABLE)
        for _ in range(50):
            self.assertFalse(u.observe(0))
        self.assertTrue(u.observe(1))
        self.assertTrue(u.terminated)

    def test_fp_before_n_star_throttles_and_recovers(self):
        u = V.ValkyrieUnit(SIM_VALKYRIE)
        u.observe(1); u.observe(1)          # T = 1 + 2 = 3
        self.assertEqual(u.state, V.SUSPICIOUS)
        self.assertAlmostEqual(u.T, 3.0)
        self.assertAlmostEqual(u.share, 0.9 ** 3)
        u.observe(0); u.observe(0)          # T = 3 - 1 - 2 = 0
        self.assertEqual(u.state, V.NORMAL)
        self.assertEqual(u.share, 1.0)

    def test_share_floor(self):
        u = V.ValkyrieUnit(SIM_VALKYRIE)
        for _ in range(15):
            u.observe(1)
        self.assertAlmostEqual(u.share, SIM_VALKYRIE.s_min)

    def test_reset_after_n_star(self):
        u = V.ValkyrieUnit(SIM_VALKYRIE)
        for _ in range(SIM_VALKYRIE.n_star):
            u.observe(1)                    # heavily throttled, but survives to N*
        self.assertFalse(u.terminated)
        self.assertLess(u.share, 0.05)
        u.observe(0)                        # A_reset
        self.assertEqual(u.share, 1.0)

    def test_benign_long_run_is_eventually_killed(self):
        # W1 in one line: with f = 1%, a 1-minute run at 100 ms almost surely dies
        rng = random.Random(3)
        kills = 0
        for _ in range(200):
            u = V.ValkyrieUnit(SIM_VALKYRIE)
            for _ in range(600):
                if u.observe(rng.random() < 0.01):
                    kills += 1
                    break
        self.assertGreater(kills / 200, 0.99)


if __name__ == "__main__":
    unittest.main()
