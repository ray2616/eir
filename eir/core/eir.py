"""EIR core: sequential evidence (one-sided weighted CUSUM), threshold design,
throttle curve, and the per-unit epoch handler (Algorithm 1 of the EIR draft).

Pure Python, no I/O: the simulator and the real-kernel controller both use this.
"""
import math
from dataclasses import dataclass, field

from .params import EirParams


# ---------------------------------------------------------------- threshold design

def llr(p: EirParams):
    """Per-label log-likelihood ratios: a for a flag (d=1), b for no flag (d=0)."""
    if not 0 < p.p0 < p.p1 < 1:
        raise ValueError("need 0 < p0 < p1 < 1")
    return math.log(p.p1 / p.p0), math.log((1 - p.p1) / (1 - p.p0))


def benign_drift(p: EirParams):
    a, b = llr(p)
    return p.p0 * a + (1 - p.p0) * p.w * b


def attack_drift(p: EirParams):
    a, b = llr(p)
    return p.p1 * a + (1 - p.p1) * p.w * b


def theta_star(p: EirParams, tol=1e-12):
    """Positive root of p0*e^(θa) + (1-p0)*e^(θwb) = 1 (Theorem 1)."""
    a, b = llr(p)
    if benign_drift(p) >= 0:
        raise ValueError("benign drift must be negative (lower w or improve the detector)")
    f = lambda t: p.p0 * math.exp(t * a) + (1 - p.p0) * math.exp(t * p.w * b) - 1
    lo, hi = 1e-9, 1.0
    while f(hi) <= 0:
        hi *= 2
    while hi - lo > tol:
        mid = (lo + hi) / 2
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def threshold(p: EirParams):
    """h = ln(ARL0) / θ*."""
    return math.log(p.arl0) / theta_star(p)


def q_star(p: EirParams):
    """Flag rate above which the CUSUM drift is positive."""
    a, b = llr(p)
    return -p.w * b / (a - p.w * b)


def r_star(p: EirParams):
    """Maximum duty cycle of an adversary that is never terminated (Proposition 1)."""
    return (q_star(p) - p.p0) / (p.p1 - p.p0)


def labels_to_stop_always_flagged(p: EirParams):
    """An attacker flagged on every label is stopped after max(ceil(h/a), n_min) labels."""
    a, _ = llr(p)
    return max(math.ceil(threshold(p) / a - 1e-12), p.n_min)


def expected_labels_to_stop(p: EirParams):
    """Wald approximation h / µ1 for an always-active attacker."""
    return threshold(p) / attack_drift(p)


def false_kill_bound(p: EirParams, m_labels: int):
    """Pr[benign unit terminated within m labels] <= m * e^(-θ* h)  (= m / ARL0)."""
    return min(1.0, m_labels * math.exp(-theta_star(p) * threshold(p)))


# ---------------------------------------------------------------- actuation

def throttle_share(S: float, h: float, r_min: float, kappa: float) -> float:
    """s(S) = r_min + (1 - r_min) * (1 - min(1, S/h))^kappa."""
    x = 1.0 - min(1.0, max(0.0, S) / h)
    return r_min + (1.0 - r_min) * x ** kappa


def quota_us(share: float, cores: float, period_us: int) -> int:
    """CPU quota to write for one period: floor(s * c * P)."""
    return int(math.floor(share * cores * period_us))


# ---------------------------------------------------------------- per-unit state

@dataclass
class EirUnit:
    """Evidence state for one unit (a process lineage, or a single PID in per-PID mode)."""
    params: EirParams
    S: float = 0.0          # CUSUM statistic
    n: int = 0              # labels seen
    U: float = 0.0          # CPU-seconds accumulated towards the next label
    V: int = 0              # voluntary blocks accumulated in the current window
    share: float = 1.0
    terminated: bool = False
    h: float = field(init=False)
    a: float = field(init=False)
    wb: float = field(init=False)

    def __post_init__(self):
        self.h = threshold(self.params)
        self.a, b = llr(self.params)
        self.wb = self.params.w * b

    def observe(self, d: int) -> bool:
        """Feed one detector label (1 = flagged). Returns True if the unit must be terminated."""
        if self.terminated:
            return True
        self.S = max(0.0, self.S + (self.a if d else self.wb))
        self.n += 1
        if self.S >= self.h and self.n >= self.params.n_min:
            self.terminated = True
            return True
        self.share = throttle_share(self.S, self.h, self.params.r_min, self.params.kappa)
        return False

    def epoch(self, du: float, dv: int, detector) -> bool:
        """Algorithm 1: one controller epoch. du = CPU-seconds used, dv = voluntary blocks.

        `detector(V)` maps the voluntary-block count of a completed ω-CPU-second window
        to a label in {0, 1}. Labels are emitted per CPU-time window, so throttling
        changes when labels arrive (wall clock) but not which labels arrive.
        Returns True if the unit must be terminated.
        """
        if self.terminated:
            return True
        self.U += du
        self.V += dv
        while self.U >= self.params.omega:
            d = detector(self.V)
            self.U -= self.params.omega
            self.V = 0
            if self.observe(d):
                return True
        return False

    def quota_us(self) -> int:
        return quota_us(self.share, self.params.cores, self.params.period_us)
