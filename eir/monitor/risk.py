"""Risk verdicts shown in the monitor.

Enforcement never uses these tiers: EIR throttles continuously with
s(S) = r_min + (1 - r_min)(1 - min(1, S/h))^kappa and terminates the lineage when
S >= h and n >= n_min (draft Algorithm 1). The tiers only turn the paper's own
statistic into a readable verdict:

  EIR       score = S / h   (fraction of the termination threshold reached)
  Valkyrie  score = 1 - share = 1 - (1 - gamma)^T  (depth of throttling)

  benign      score <  1/3   (for EIR: fewer than ~3 net flags of evidence)
  suspicious  1/3 <= score < 2/3
  malicious   score >= 2/3   ("likely malicious": EIR's throttle is below ~16% of a core)
  terminated  the unit was killed by its policy (or stopped by the operator)
"""
from ..core.eir import EirUnit
from ..core.valkyrie import ValkyrieUnit

BENIGN, SUSPICIOUS, MALICIOUS, TERMINATED = "benign", "suspicious", "malicious", "terminated"
LEVELS = (BENIGN, SUSPICIOUS, MALICIOUS, TERMINATED)
LEVEL_RANK = {BENIGN: 0, SUSPICIOUS: 1, MALICIOUS: 2, TERMINATED: 3}
TIER_SUSPICIOUS = 1.0 / 3.0
TIER_MALICIOUS = 2.0 / 3.0


def score_of(policy):
    """Evidence score in [0, 1] for any policy object (0 for 'none')."""
    if isinstance(policy, EirUnit):
        return min(1.0, max(0.0, policy.S / policy.h))
    if isinstance(policy, ValkyrieUnit):
        return min(1.0, max(0.0, 1.0 - policy.share))
    return 0.0


def level_of(score, terminated=False):
    if terminated:
        return TERMINATED
    if score >= TIER_MALICIOUS:
        return MALICIOUS
    if score >= TIER_SUSPICIOUS:
        return SUSPICIOUS
    return BENIGN


def explain(policy, n_labels, n_flags, q_star, level):
    """One sentence that says why the unit has its verdict."""
    if level == TERMINATED:
        return "Terminated: the evidence crossed the termination threshold, so the whole lineage was killed."
    if n_labels == 0:
        return "No evidence yet: a label is produced only after the unit uses 0.25 CPU-seconds."
    rate = n_flags / n_labels
    if isinstance(policy, EirUnit):
        trend = "rising" if rate > q_star else "falling"
        return (f"{n_flags} of {n_labels} CPU windows ran without blocking (flag rate {rate:.0%}, "
                f"break-even q* {q_star:.0%}): evidence is {trend}, S = {policy.S:.1f} of h = {policy.h:.1f}.")
    if isinstance(policy, ValkyrieUnit):
        return (f"Valkyrie state '{policy.state}', threat index T = {policy.T:.0f} after {policy.n} labels "
                f"({n_flags} flagged). After N* labels a single flag kills.")
    return f"{n_flags} of {n_labels} CPU windows flagged; no policy attached."
