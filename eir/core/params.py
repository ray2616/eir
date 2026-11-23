"""All tunable parameters in one place (values from the EIR draft, Section VI-A)."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class EirParams:
    p1: float = 0.9          # Pr[flag | attack label]
    p0: float = 0.05         # Pr[flag | benign label]  (per-label FPR)
    w: float = 0.5           # weight on benign (no-flag) evidence, 0 < w <= 1
    arl0: float = 1e6        # target mean labels before a benign unit is falsely terminated
    r_min: float = 0.05      # bandwidth floor at the threshold
    kappa: float = 2.0       # throttle-curve exponent
    n_min: int = 20          # minimum labels before termination is allowed
    omega: float = 0.25      # CPU-seconds per label (real kernel only)
    period_us: int = 100_000 # cfs period P
    cores: float = 1.0       # c: cores in the unit's budget

    def with_(self, **kw):
        return replace(self, **kw)


@dataclass(frozen=True)
class ValkyrieParams:
    n_star: int = 20         # N*: measurements before the unit becomes terminable
    gamma: float = 0.1       # actuator: share shrinks by factor (1-gamma) per unit of threat index
    s_min: float = 0.01      # minimum share
    penalty_step: float = 1.0       # incremental Fp: P <- P + step
    compensation_step: float = 1.0  # incremental Fc: C <- C + step

    def with_(self, **kw):
        return replace(self, **kw)


# --- Named parameter sets used in the draft ------------------------------------------

# Monte-Carlo simulations: 100 ms epochs, p1=0.9, p0=0.05, N*=20, EIR ARL0=1e6, n_min=N*
SIM_EIR = EirParams(p1=0.9, p0=0.05, w=0.5, arl0=1e6, r_min=0.05, kappa=2.0, n_min=20)
SIM_VALKYRIE = ValkyrieParams(n_star=20, gamma=0.1, s_min=0.01)
SIM_EPOCH_S = 0.1

# Real kernel: 250 ms epochs, CPU-window evidence (omega = 0.25 CPU-s)
REAL_EIR = EirParams(p1=0.99, p0=0.22, w=0.5, arl0=1e5, r_min=0.05, kappa=2.0, n_min=4, omega=0.25)
REAL_VALKYRIE = ValkyrieParams(n_star=20, gamma=0.1, s_min=0.01)
REAL_EPOCH_S = 0.25
