"""Valkyrie baseline (Singh & Rebeiro, DSN 2025, Algorithm 1), as described in the EIR draft §II-A.

Per unit: penalty P, compensation C, threat index T in [0, 100].
  - before N* measurements:
      malicious -> state = suspicious, P = clamp(Fp(P)), T += P
      benign    -> if suspicious: C = clamp(Fc(C)), T -= C
      T = clamp(T); if T == 0: state = normal
      share = A(T)
  - after N* measurements (terminable), every further measurement:
      benign    -> A_reset (share = 1)
      malicious -> terminate
This "any single malicious label after N* kills" rule is weakness W1.

Interpretation choices (documented, configurable via ValkyrieParams):
  - Fp / Fc are incremental: P <- P + step, C <- C + step (the paper's simplest realisation).
  - P and C reset to 0 when T returns to 0 (process back to normal).
  - Actuator A: share = max(s_min, (1 - gamma) ** T), i.e. the share shrinks by a factor
    (1 - gamma) for each unit increase of T, never below s_min.
"""
from dataclasses import dataclass

from .params import ValkyrieParams

NORMAL, SUSPICIOUS, TERMINABLE, TERMINATED = "normal", "suspicious", "terminable", "terminated"


def clamp(x: float) -> float:
    return max(0.0, min(100.0, x))


def valkyrie_share(T: float, p: ValkyrieParams) -> float:
    return max(p.s_min, (1.0 - p.gamma) ** T)


@dataclass
class ValkyrieUnit:
    params: ValkyrieParams
    P: float = 0.0
    C: float = 0.0
    T: float = 0.0
    n: int = 0
    state: str = NORMAL
    share: float = 1.0

    @property
    def terminated(self) -> bool:
        return self.state == TERMINATED

    def observe(self, d: int) -> bool:
        """Feed one detector inference (1 = malicious). Returns True if the unit must be terminated."""
        p = self.params
        if self.state == TERMINATED:
            return True
        self.n += 1

        if self.n > p.n_star:  # terminable: decide on this single inference
            self.state = TERMINABLE
            if d:
                self.state = TERMINATED
                return True
            self.share = 1.0     # A_reset: restore resources
            return False

        if d:
            self.state = SUSPICIOUS
            self.P = clamp(self.P + p.penalty_step)
            self.T = clamp(self.T + self.P)
        elif self.state == SUSPICIOUS:
            self.C = clamp(self.C + p.compensation_step)
            self.T = clamp(self.T - self.C)
        if self.T == 0 and self.state == SUSPICIOUS:
            self.state = NORMAL
            self.P = self.C = 0.0
        self.share = valkyrie_share(self.T, p)
        if self.n == p.n_star:
            self.state = TERMINABLE
        return False
