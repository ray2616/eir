"""Evidence modes of the real-kernel detector (no root needed)."""
import unittest

from eir.kernel.detector import LabelSource


class TestEvidenceModes(unittest.TestCase):
    def test_raw_observer_effect(self):
        ls = LabelSource("raw", 0.25)
        self.assertEqual(ls.labels(0.25, 0, 1.0), [1])     # full speed: flagged
        self.assertEqual(ls.labels(0.05, 0, 0.2), [0])     # throttled miner looks benign (W4)

    def test_budget_normalised(self):
        ls = LabelSource("budget", 0.25)
        self.assertEqual(ls.labels(0.05, 0, 0.2), [1])     # saturating its budget: flagged
        self.assertEqual(ls.labels(0.02, 0, 0.2), [0])

    def test_cpuwin_unit_is_per_cpu_time(self):
        fast, slow = LabelSource("cpuwin-unit", 0.25), LabelSource("cpuwin-unit", 0.25)
        a = sum((fast.labels(0.25, 0, 1.0) for _ in range(4)), [])
        b = sum((slow.labels(0.0125, 0, 0.05) for _ in range(80)), [])
        self.assertEqual(a, b)                             # Property 2: same labels under throttling
        self.assertEqual(a, [1, 1, 1, 1])

    def test_sleeper_sibling_evades_unit_V(self):
        ls = LabelSource("cpuwin-unit", 0.25)
        # miner pid 10 uses all CPU, sleeper pid 11 blocks once per epoch with ~0 CPU
        out = ls.labels(0.25, 1, 1.0, {10: (0.25, 0), 11: (0.0, 1)})
        self.assertEqual(out, [0])                         # masked

    def test_cpu_weighted_resists_sleeper_sibling(self):
        ls = LabelSource("cpuwin", 0.25)
        out = ls.labels(0.25, 1, 1.0, {10: (0.25, 0), 11: (0.0001, 1)})
        self.assertEqual(out, [1])

    def test_cpu_weighted_single_process_equals_unit_V(self):
        for blocks in (0, 1, 3):
            u, w = LabelSource("cpuwin-unit", 0.25), LabelSource("cpuwin", 0.25)
            self.assertEqual(u.labels(0.3, blocks, 1.0, {5: (0.3, blocks)}),
                             w.labels(0.3, blocks, 1.0, {5: (0.3, blocks)}))

    def test_benign_blocking_majority_not_flagged(self):
        ls = LabelSource("cpuwin", 0.25)
        out = ls.labels(0.25, 4, 1.0, {1: (0.2, 4), 2: (0.05, 0)})
        self.assertEqual(out, [0])


if __name__ == "__main__":
    unittest.main()
