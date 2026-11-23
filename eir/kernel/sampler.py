"""Per-process CPU time and voluntary-block sampling from procfs.

CPU time comes from /proc/<pid>/task/*/schedstat (ns on-CPU, exact) and blocks from
voluntary_ctxt_switches. A voluntary context switch means the task gave up the CPU on
its own (sleep, I/O wait, lock). CFS bandwidth throttling (cpu quota) is involuntary,
so it creates no blocks; SIGSTOP / freezer stops *do* count as voluntary on Linux,
which is one reason the signal actuator distorts blocking-based evidence.
"""
import os


def _task_dirs(pid):
    try:
        return os.listdir(f"/proc/{pid}/task")
    except OSError:
        return None


def proc_stats(pid):
    """(cpu_seconds, voluntary_switches) summed over all threads, or None if gone."""
    tasks = _task_dirs(pid)
    if tasks is None:
        return None
    cpu_ns = 0
    vol = 0
    for tid in tasks:
        base = f"/proc/{pid}/task/{tid}"
        try:
            with open(base + "/schedstat") as f:
                cpu_ns += int(f.read().split()[0])
            with open(base + "/status") as f:
                for line in f:
                    if line.startswith("voluntary_ctxt_switches"):
                        vol += int(line.split()[1])
                        break
        except (OSError, ValueError, IndexError):
            continue
    return cpu_ns / 1e9, vol


def voluntary_switches(pid):
    s = proc_stats(pid)
    return None if s is None else s[1]


class ProcSampler:
    """Global per-pid baseline; delta(pids) -> {pid: (cpu_s, blocks)} since the last call.
    A pid seen for the first time is counted from its birth (all workload pids are born
    inside the run)."""

    def __init__(self):
        self.last = {}

    def delta(self, pids):
        out = {}
        for pid in pids:
            s = proc_stats(pid)
            if s is None:
                continue
            c0, v0 = self.last.get(pid, (0.0, 0))
            out[pid] = (max(0.0, s[0] - c0), max(0, s[1] - v0))
            self.last[pid] = s
        return out

    def forget_missing(self, alive_pids):
        alive = set(alive_pids)
        for pid in list(self.last):
            if pid not in alive:
                del self.last[pid]
