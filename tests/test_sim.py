"""Consistency: the vectorised simulator must reproduce the scalar reference state machines."""
import unittest

import numpy as np

from eir.core.eir import EirUnit
from eir.core.valkyrie import ValkyrieUnit
from eir.core.params import SIM_EIR, SIM_VALKYRIE, REAL_EIR
from eir.sim import montecarlo as MC


def run_scalar(make_unit, labels):
    n_trials, n_epochs = labels.shape
    shares = np.ones((n_trials, n_epochs))
    kills = np.full(n_trials, -1)
    for i in range(n_trials):
        u = make_unit()
        for e in range(n_epochs):
            if u.observe(int(labels[i, e])):
                kills[i] = e
                shares[i, e:] = np.nan
                break
            shares[i, e] = u.share
    return shares, kills


def run_vector(pol, labels):
    n_trials, n_epochs = labels.shape
    shares = np.ones((n_trials, n_epochs))
    kills = np.full(n_trials, -1)
    alive = np.ones(n_trials, dtype=bool)
    for e in range(n_epochs):
        k = pol.observe(labels[:, e], alive)
        kills[k] = e
        alive &= ~k
        shares[:, e] = np.where(alive, pol.share, np.nan)
    return shares, kills


class TestVectorMatchesScalar(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(11)
        # mix of benign-ish, attack-ish and bursty label streams
        probs = np.repeat([0.02, 0.1, 0.3, 0.6, 0.9], 40)[:, None]
        self.labels = rng.random((len(probs), 120)) < probs

    def check(self, make_unit, pol):
        s1, k1 = run_scalar(make_unit, self.labels)
        s2, k2 = run_vector(pol, self.labels)
        np.testing.assert_array_equal(k1, k2)
        np.testing.assert_allclose(s1, s2, equal_nan=True)

    def test_eir_sim_params(self):
        self.check(lambda: EirUnit(SIM_EIR), MC.VecEir(SIM_EIR, len(self.labels)))

    def test_eir_low_nmin(self):
        p = SIM_EIR.with_(n_min=1, w=1.0, arl0=1e3)
        self.check(lambda: EirUnit(p), MC.VecEir(p, len(self.labels)))

    def test_eir_real_params(self):
        self.check(lambda: EirUnit(REAL_EIR), MC.VecEir(REAL_EIR, len(self.labels)))

    def test_valkyrie(self):
        self.check(lambda: ValkyrieUnit(SIM_VALKYRIE), MC.VecValkyrie(SIM_VALKYRIE, len(self.labels)))

    def test_valkyrie_small_nstar(self):
        p = SIM_VALKYRIE.with_(n_star=5)
        self.check(lambda: ValkyrieUnit(p), MC.VecValkyrie(p, len(self.labels)))


class TestScenarios(unittest.TestCase):
    def test_lineage_beats_per_pid(self):
        rng = np.random.default_rng(1)
        per_pid = MC.pid_hop(SIM_EIR, 2, False, 0.9, 200, 600, rng).mean()
        lineage = MC.pid_hop(SIM_EIR, 2, True, 0.9, 200, 600, rng).mean()
        self.assertGreater(per_pid, 0.7)
        self.assertLess(lineage, 0.02)

    def test_always_on_attacker_killed_at_n_min(self):
        rng = np.random.default_rng(2)
        _, kill_at = MC.attack_until_kill(SIM_EIR, 1.0, 50, 1000, rng)
        self.assertTrue(np.all(kill_at == SIM_EIR.n_min))


if __name__ == "__main__":
    unittest.main()
