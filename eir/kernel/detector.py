"""Utilisation/blocking detector for miner-like behaviour, with four evidence modes (W4).

raw          one label per wall-clock epoch; flag if CPU utilisation >= threshold.
             Throttling lowers utilisation, so a throttled attacker looks benign (observer effect).
budget       one label per wall-clock epoch; flag if utilisation / allocated share >= threshold.
             Fixes the attacker case, but a throttled benign job builds a backlog, saturates its
             budget and gets flagged (false positives under throttling).
cpuwin-unit  the draft's Algorithm 1: one label per omega CPU-seconds of the unit; flag if the
             unit (any process in it) never blocked voluntarily inside that window.
             Weakness: in a lineage, one idle "sleeper" process that blocks often makes every
             window look blocked, hiding a miner sibling (sleeper-sibling evasion).
cpuwin       (default) CPU-weighted variant: one label per omega CPU-seconds of the unit; flag if
             at least half of the window's attributed CPU was consumed by processes that did not
             block in that window. For a single process this is identical to cpuwin-unit; an idle
             sleeper contributes ~no CPU and cannot mask a sibling. Still indexed by CPU time, so
             labels do not depend on throttling (Proposition 2).
"""
EVIDENCE_MODES = ("raw", "budget", "cpuwin", "cpuwin-unit")


class LabelSource:
    def __init__(self, mode, epoch_s, omega=0.25, cores=1.0, util_threshold=0.85, nonblock_frac=0.5):
        if mode not in EVIDENCE_MODES:
            raise ValueError(mode)
        self.mode = mode
        self.epoch_s = epoch_s
        self.omega = omega
        self.cores = cores
        self.thr = util_threshold
        self.nonblock_frac = nonblock_frac
        self.U = 0.0
        self.V = 0
        self.win = {}          # pid -> [cpu_s, blocks] within the current CPU window

    def labels(self, du, dv, share_in_effect, per_pid=None):
        """du: CPU-s used by the unit this epoch, dv: voluntary blocks this epoch,
        share_in_effect: bandwidth share during this epoch,
        per_pid: {pid: (cpu_s, blocks)} for the unit's processes this epoch (cpuwin)."""
        if self.mode == "raw":
            return [int(du / (self.epoch_s * self.cores) >= self.thr)]
        if self.mode == "budget":
            return [int(du / (self.epoch_s * self.cores * max(share_in_effect, 1e-6)) >= self.thr)]
        if self.mode == "cpuwin-unit":
            self.U += du
            self.V += dv
            out = []
            while self.U >= self.omega:
                out.append(int(self.V == 0))
                self.U -= self.omega
                self.V = 0
            return out
        # cpuwin (CPU-weighted)
        self.U += du
        for pid, (c, v) in (per_pid or {}).items():
            acc = self.win.setdefault(pid, [0.0, 0])
            acc[0] += c
            acc[1] += v
        out = []
        while self.U >= self.omega:
            attributed = sum(c for c, _ in self.win.values())
            nonblocking = sum(c for c, v in self.win.values() if v == 0)
            out.append(int(attributed > 0 and nonblocking >= self.nonblock_frac * attributed))
            self.U -= self.omega
            self.win = {}
        return out
