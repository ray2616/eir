"""cgroup layer for this host: hybrid hierarchy, cpu/cpuacct/freezer on cgroup v1.

One logical cgroup = the same relative path in the cpu, cpuacct and freezer
hierarchies. Forked children inherit all three automatically (lineage accounting).
Killing: freeze, SIGKILL everything in cgroup.procs, thaw, repeat until empty
(cgroup.kill does not exist on v1).
"""
import errno
import math
import os
import signal
import time

ROOTS = {
    "cpu": "/sys/fs/cgroup/cpu",
    "cpuacct": "/sys/fs/cgroup/cpuacct",
    "freezer": "/sys/fs/cgroup/freezer",
}
# Run cgroups live directly under the hierarchy root (eir-run-<controller pid>-<time>), so a
# unit's cpu.shares competes with other root-level tasks (needed for the weight actuator: a
# weight only means something relative to siblings).
RUN_PREFIX = "eir-run-"
MIN_QUOTA_US = 1000


def _write(path, value):
    with open(path, "w") as f:
        f.write(str(value))


def _read(path):
    with open(path) as f:
        return f.read().strip()


class CGroup:
    def __init__(self, rel):
        self.rel = rel
        self.path = {k: os.path.join(root, rel) for k, root in ROOTS.items()}
        # last values written: writing cpu.cfs_period_us / cpu.cfs_quota_us refills the
        # CFS bandwidth budget, so rewriting them every epoch would leak extra CPU.
        self._period = None
        self._quota = None
        self._shares = None

    # -------------------------------------------------- lifecycle
    def create(self):
        for p in self.path.values():
            os.makedirs(p, exist_ok=True)
        return self

    def attach(self, pid):
        """Move pid into this cgroup in every hierarchy. Returns False if pid is gone."""
        try:
            for p in self.path.values():
                _write(os.path.join(p, "cgroup.procs"), pid)
            return True
        except OSError as e:
            if e.errno in (errno.ESRCH, errno.ENOENT, errno.EINVAL):
                return False
            raise

    def procs(self):
        try:
            return [int(x) for x in _read(os.path.join(self.path["cpu"], "cgroup.procs")).split()]
        except OSError:
            return []

    def destroy(self):
        """Remove the directories (must be empty and have no child cgroups)."""
        for p in self.path.values():
            try:
                os.rmdir(p)
            except OSError:
                pass

    # -------------------------------------------------- accounting
    def usage_s(self):
        """CPU-seconds used by everything that ever ran in this cgroup (incl. exited children)."""
        try:
            return int(_read(os.path.join(self.path["cpuacct"], "cpuacct.usage"))) / 1e9
        except OSError:
            return 0.0

    # -------------------------------------------------- actuation
    def set_quota(self, share, cores=1.0, period_us=100_000):
        """Hard bandwidth limit floor(share * cores * P); share >= 1 removes the limit.
        Only writes when the value changes (each write refills the bandwidth budget)."""
        cpu = self.path["cpu"]
        if self._period != period_us:
            _write(os.path.join(cpu, "cpu.cfs_period_us"), period_us)
            self._period = period_us
            self._quota = None
        q = -1 if share >= 1.0 else max(MIN_QUOTA_US, int(math.floor(share * cores * period_us)))
        if q != self._quota:
            _write(os.path.join(cpu, "cpu.cfs_quota_us"), q)
            self._quota = q
        return q

    def set_weight(self, share):
        """CFS weight (Valkyrie-style actuator): only matters under contention (W3)."""
        w = max(2, int(round(1024 * min(1.0, share))))
        if w != self._shares:
            _write(os.path.join(self.path["cpu"], "cpu.shares"), w)
            self._shares = w
        return w

    def clear_limits(self):
        try:
            _write(os.path.join(self.path["cpu"], "cpu.cfs_quota_us"), -1)
            _write(os.path.join(self.path["cpu"], "cpu.shares"), 1024)
        except OSError:
            pass

    def freeze(self, frozen=True):
        _write(os.path.join(self.path["freezer"], "freezer.state"), "FROZEN" if frozen else "THAWED")

    def kill(self, timeout=5.0):
        """Kill every process in the cgroup (whole lineage). Returns number of signals sent."""
        sent = 0
        t_end = time.monotonic() + timeout
        try:
            self.freeze(True)
        except OSError:
            pass
        while (pids := self.procs()) and time.monotonic() < t_end:
            for pid in pids:
                try:
                    os.kill(pid, signal.SIGKILL)
                    sent += 1
                except ProcessLookupError:
                    pass
            try:
                self.freeze(False)   # SIGKILL is delivered once thawed
            except OSError:
                pass
            time.sleep(0.01)
        return sent


def child_dirs(cg: CGroup):
    try:
        return [d for d in os.listdir(cg.path["cpu"]) if os.path.isdir(os.path.join(cg.path["cpu"], d))]
    except OSError:
        return []


def destroy_tree(rel):
    """Kill and remove a cgroup and all its sub-cgroups (deepest first)."""
    cg = CGroup(rel)
    for d in child_dirs(cg):
        destroy_tree(os.path.join(rel, d))
    cg.kill()
    cg.destroy()


def run_name(controller_pid):
    return f"{RUN_PREFIX}{controller_pid}-{int(time.time())}"


def cleanup_stale():
    """Remove leftovers of crashed runs (eir-run-<controller pid>-<time> at the root).
    Groups whose controller is still alive belong to a parallel run and are left alone."""
    for d in child_dirs(CGroup("")):
        if not d.startswith(RUN_PREFIX):
            continue
        pid = d[len(RUN_PREFIX):].split("-")[0]
        if pid.isdigit() and os.path.exists(f"/proc/{pid}"):
            continue
        destroy_tree(d)
    # legacy layout from earlier versions: /sys/fs/cgroup/*/eir/run-*
    for d in child_dirs(CGroup("eir")):
        destroy_tree(os.path.join("eir", d))


def check_available():
    missing = [k for k, r in ROOTS.items() if not os.path.isdir(r)]
    if missing:
        raise RuntimeError(f"cgroup v1 controllers not mounted: {missing}")
    if os.geteuid() != 0:
        raise RuntimeError("must run as root to manage cgroups")
