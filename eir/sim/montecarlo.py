"""Vectorised Monte-Carlo simulator for Valkyrie and EIR (one numpy lane per trial).

Label model (EIR draft §II-B threat model): every epoch a live unit receives one
detector label, flagged with probability p1 while the attack is active and with
probability f (benign FPR / p0) otherwise. Labels are independent of the
resource share (this is exactly the throttle-independence that CPU-window
evidence provides on the real kernel, Proposition 2).

Timing convention: the share computed from the labels up to epoch i is the
bandwidth the unit gets during epoch i+1 (decision -> actuation lag of one epoch).

The vectorised policies are checked against the scalar reference implementations
(eir.core.eir.EirUnit, eir.core.valkyrie.ValkyrieUnit) in tests/test_sim.py.
"""
import numpy as np

from ..core import eir as E
from ..core.params import EirParams, ValkyrieParams


# ------------------------------------------------------------------ vectorised policies

class VecEir:
    name = "eir"

    def __init__(self, p: EirParams, n: int):
        self.p = p
        self.h = E.threshold(p)
        self.a, b = E.llr(p)
        self.wb = p.w * b
        self.S = np.zeros(n)
        self.n = np.zeros(n, dtype=np.int64)
        self.share = np.ones(n)

    def reset(self, m):
        self.S[m] = 0.0
        self.n[m] = 0
        self.share[m] = 1.0

    def observe(self, d, m):
        """d: bool flags, m: bool mask of units receiving a label. Returns the kill mask."""
        p = self.p
        self.S = np.where(m, np.maximum(0.0, self.S + np.where(d, self.a, self.wb)), self.S)
        self.n += m
        kill = m & (self.S >= self.h) & (self.n >= p.n_min)
        x = 1.0 - np.minimum(1.0, self.S / self.h)
        self.share = np.where(m & ~kill, p.r_min + (1.0 - p.r_min) * x ** p.kappa, self.share)
        return kill


class VecValkyrie:
    name = "valkyrie"

    def __init__(self, p: ValkyrieParams, n: int):
        self.p = p
        self.P = np.zeros(n)
        self.C = np.zeros(n)
        self.T = np.zeros(n)
        self.n = np.zeros(n, dtype=np.int64)
        self.susp = np.zeros(n, dtype=bool)
        self.share = np.ones(n)

    def reset(self, m):
        for arr in (self.P, self.C, self.T):
            arr[m] = 0.0
        self.n[m] = 0
        self.susp[m] = False
        self.share[m] = 1.0

    def observe(self, d, m):
        p = self.p
        self.n += m
        term = self.n > p.n_star
        kill = m & term & d
        self.share = np.where(m & term & ~d, 1.0, self.share)        # A_reset
        pre = m & ~term
        mal = pre & d
        self.susp |= mal
        self.P = np.where(mal, np.minimum(100.0, self.P + p.penalty_step), self.P)
        self.T = np.where(mal, np.minimum(100.0, self.T + self.P), self.T)
        ben = pre & ~d & self.susp
        self.C = np.where(ben, np.minimum(100.0, self.C + p.compensation_step), self.C)
        self.T = np.where(ben, np.maximum(0.0, self.T - self.C), self.T)
        back = pre & self.susp & (self.T == 0)
        self.susp &= ~back
        self.P = np.where(back, 0.0, self.P)
        self.C = np.where(back, 0.0, self.C)
        self.share = np.where(pre, np.maximum(p.s_min, (1.0 - p.gamma) ** self.T), self.share)
        return kill


def make(policy_params, n):
    if isinstance(policy_params, EirParams):
        return VecEir(policy_params, n)
    if isinstance(policy_params, ValkyrieParams):
        return VecValkyrie(policy_params, n)
    raise TypeError(policy_params)


# ------------------------------------------------------------------ scenarios

def benign_kill_times(params, f, n_trials, n_epochs, rng):
    """Benign unit flagged w.p. f per epoch. Returns kill epoch per trial (np.inf = survived)."""
    pol = make(params, n_trials)
    alive = np.ones(n_trials, dtype=bool)
    kill_at = np.full(n_trials, np.inf)
    for e in range(n_epochs):
        d = rng.random(n_trials) < f
        k = pol.observe(d, alive)
        kill_at[k] = e + 1
        alive &= ~k
        if not alive.any():
            break
    return kill_at


def attack_until_kill(params, p1, n_trials, cap, rng):
    """Always-active attacker. Returns (work done before termination, kill epoch)."""
    pol = make(params, n_trials)
    alive = np.ones(n_trials, dtype=bool)
    work = np.zeros(n_trials)
    kill_at = np.full(n_trials, np.inf)
    for e in range(cap):
        work += pol.share * alive
        d = rng.random(n_trials) < p1
        k = pol.observe(d, alive)
        kill_at[k] = e + 1
        alive &= ~k
        if not alive.any():
            break
    return work, kill_at


def pid_hop(params, L, lineage, p1, n_trials, n_epochs, rng):
    """Idle supervisor spawns a fresh always-active worker every L epochs (old one exits).

    per-PID (lineage=False): every worker starts with fresh policy state.
    lineage (lineage=True): all workers share one unit; a kill ends the whole tree.
    Returns attack work as a fraction of an unthrottled attacker.
    """
    pol = make(params, n_trials)
    alive = np.ones(n_trials, dtype=bool)      # a worker is currently running
    tree_dead = np.zeros(n_trials, dtype=bool)
    work = np.zeros(n_trials)
    all_lanes = np.ones(n_trials, dtype=bool)
    for e in range(n_epochs):
        if e % L == 0 and e > 0 and not lineage:
            pol.reset(all_lanes)
            alive[:] = True
        work += pol.share * alive
        d = rng.random(n_trials) < p1
        k = pol.observe(d, alive)
        alive &= ~k
        if lineage:
            tree_dead |= k
            alive &= ~tree_dead
    return work / n_epochs


def duty_cycle(params, r, p1, p0, n_trials, n_epochs, rng):
    """Attacker active in each epoch w.p. r (labels p1 when active, p0 when idle).
    Returns (work as fraction of an always-on unthrottled attacker, fraction killed)."""
    pol = make(params, n_trials)
    alive = np.ones(n_trials, dtype=bool)
    work = np.zeros(n_trials)
    for _ in range(n_epochs):
        act = rng.random(n_trials) < r
        work += pol.share * (alive & act)
        d = rng.random(n_trials) < np.where(act, p1, p0)
        k = pol.observe(d, alive)
        alive &= ~k
    return work / n_epochs, 1.0 - alive.mean()


def benign_batch(params, fprs, work_epochs, cap_factor, rng):
    """Benign CPU-bound jobs, each needing `work_epochs` of full-speed work, with per-job FPR.
    Returns (killed mask, slowdown per job: wall epochs / work_epochs, nan if killed or unfinished)."""
    n = len(fprs)
    pol = make(params, n)
    run = np.ones(n, dtype=bool)
    killed = np.zeros(n, dtype=bool)
    work = np.zeros(n)
    t_done = np.full(n, np.nan)
    for e in range(int(work_epochs * cap_factor)):
        work += pol.share * run
        d = rng.random(n) < fprs
        k = pol.observe(d, run)
        killed |= k
        run &= ~k
        fin = run & (work >= work_epochs - 1e-9)
        t_done[fin] = e + 1
        run &= ~fin
        if not run.any():
            break
    return killed, t_done / work_epochs
