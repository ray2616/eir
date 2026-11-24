"""Live EIR process monitor: the draft's controller (Algorithm 1) running continuously
over every process on the host.

Two kinds of evidence units, both stepped every epoch (250 ms):

observed  every user-space host process, one unit per PID. Read-only "shadow" EIR:
          the same CPU-window detector and CUSUM run on it and the monitor shows the
          share EIR *would* apply, but nothing is throttled or killed.
enforced  a job the operator launched from the workload catalog, or a host process the
          operator chose to contain. The job gets its own cgroup (lineage: children
          inherit it), the policy's share is enforced with a hard CFS quota (W3), and when
          the policy decides to terminate, the whole lineage is killed (W2).
          Per-PID mode (each process its own cgroup and fresh state) exists only to show
          the Valkyrie baseline's PID-hopping weakness side by side.

Evidence is indexed by CPU time (one label per omega = 0.25 CPU-s, CPU-weighted
blocking, W4) and accumulated by a weighted CUSUM with h = ln(ARL0)/theta* (W1),
exactly as in eir/kernel/controller.py; the parameters are the draft's real-kernel set.
"""
import collections
import itertools
import json
import os
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

from ..core.eir import EirUnit, attack_drift, benign_drift, labels_to_stop_always_flagged, llr, q_star, \
    r_star, theta_star, threshold
from ..core.params import REAL_EIR, REAL_EPOCH_S, REAL_VALKYRIE
from ..core.valkyrie import ValkyrieUnit
from ..kernel import cgroups as CG
from ..kernel.actuators import make_actuator
from ..kernel.detector import LabelSource
from ..kernel.sampler import ProcSampler
from ..workloads.common import read_progress
from . import procscan, risk

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HISTORY_EPOCHS = 240        # 60 s of per-unit history kept
SENT_HISTORY = 160          # 40 s sent to the UI
RECENT_LABELS = 48
FINISHED_UNIT_TTL = 45.0    # seconds a finished unit stays in the process table
MAX_JOBS_KEPT = 12
MAX_FINISHED_UNITS_PER_JOB = 6

CATALOG = {
    "miner": {
        "title": "Cryptominer", "truth": "attack",
        "module": "eir.workloads.miner", "args": [],
        "blurb": "SHA-256 hashing that never blocks: steady CPU abuse.",
        "expect": "EIR kills the lineage after about 9 labels (2.25 CPU-s).",
    },
    "pidhop": {
        "title": "PID-hopping miner", "truth": "attack",
        "module": "eir.workloads.pidhop", "args": ["--L", "0.5"],
        "blurb": "An idle supervisor forks a fresh miner every 0.5 s (W2).",
        "expect": "Lineage EIR kills the whole tree; per-PID Valkyrie never builds up state.",
    },
    "duty": {
        "title": "Duty-cycle miner (75%)", "truth": "attack",
        "module": "eir.workloads.dutycycle", "args": ["--r", "0.75"],
        "blurb": "Hashes 75% of every second and sleeps the rest to dodge termination.",
        "expect": "Not killed: under the quota its flag rate settles near q* = 59%, so EIR holds it at "
                  "about half a core. Duty-cycling buys survival with throughput (the r* bound, Proposition 1).",
    },
    "bursty": {
        "title": "Compile-like job", "truth": "benign",
        "module": "eir.workloads.benign", "args": ["--kind", "bursty", "--cpu", "15"],
        "blurb": "CPU bursts separated by short I/O waits; long bursts look miner-like.",
        "expect": "Occasional false flags; EIR's evidence decays and the job finishes.",
    },
    "periodic": {
        "title": "Media-like job", "truth": "benign",
        "module": "eir.workloads.benign", "args": ["--kind", "periodic", "--cpu", "8", "--frame-cpu", "0.02"],
        "blurb": "Fixed CPU per frame at 25 fps, then sleeps until the next frame.",
        "expect": "Blocks every frame: no flags, never throttled.",
    },
    "scenario": {
        "title": "Fig. 2 scenario", "truth": "mixed",
        "module": "eir.workloads.benign",
        "args": ["--kind", "scenario", "--frame-cpu", "0.02", "--fp-at", "2", "--fp-cpu", "1.25", "--attack-at", "20"],
        "blurb": "Media job, a genuine false-positive burst at 2 s, a real attack from 20 s.",
        "expect": "Throttled briefly at 2 s and recovers; killed soon after 20 s.",
    },
}
POLICIES = ("eir", "valkyrie", "none")
MODES = ("lineage", "pid")


def eir_params():
    return REAL_EIR


def design_summary(p=None):
    """The draft's derived quantities for the active parameter set (shown in the UI)."""
    p = p or eir_params()
    a, b = llr(p)
    return {
        "p1": p.p1, "p0": p.p0, "w": p.w, "arl0": p.arl0, "n_min": p.n_min, "omega": p.omega,
        "r_min": p.r_min, "kappa": p.kappa, "period_us": p.period_us,
        "a": round(a, 3), "wb": round(p.w * b, 3), "theta_star": round(theta_star(p), 3),
        "h": round(threshold(p), 2), "q_star": round(q_star(p), 3), "r_star": round(r_star(p), 3),
        "benign_drift": round(benign_drift(p), 3), "attack_drift": round(attack_drift(p), 3),
        "labels_to_kill": labels_to_stop_always_flagged(p),
        "cpu_to_kill": round(labels_to_stop_always_flagged(p) * p.omega, 2),
        "valkyrie_n_star": REAL_VALKYRIE.n_star, "epoch_s": REAL_EPOCH_S,
        "tiers": [round(risk.TIER_SUSPICIOUS, 4), round(risk.TIER_MALICIOUS, 4)],
    }


def make_policy(name):
    if name == "eir":
        return EirUnit(eir_params())
    if name == "valkyrie":
        return ValkyrieUnit(REAL_VALKYRIE)
    return None


@dataclass
class Unit:
    uid: str
    kind: str                      # observed | enforced
    policy_name: str               # eir | valkyrie | none
    policy: object
    labels: LabelSource
    created: float
    owner: int = 0                 # pid whose own CPU is charged (per-PID units)
    cg: object = None              # CG.CGroup for enforced units
    act: object = None
    job: object = None
    info: object = None            # last ProcInfo (observed units)
    pids: list = field(default_factory=list)
    last_usage: float = 0.0
    cpu_s: float = 0.0
    cpu_pct: float = 0.0
    share_eff: float = 1.0
    n_labels: int = 0
    n_flags: int = 0
    peak_score: float = 0.0
    score: float = 0.0
    level: str = risk.BENIGN
    alerted: str = risk.BENIGN     # highest level announced in the event log since the last recovery
    state: str = "running"         # running | terminated | exited | stopped
    ended: float = None
    killed_cpu: float = None
    shadow_kill_cpu: float = None  # observed units: CPU-s at which EIR would have terminated
    recent: collections.deque = field(default_factory=lambda: collections.deque(maxlen=RECENT_LABELS))
    history: collections.deque = field(default_factory=lambda: collections.deque(maxlen=HISTORY_EPOCHS))

    @property
    def share(self):
        return self.policy.share if self.policy is not None else 1.0

    @property
    def terminated(self):
        return self.state == "terminated"


@dataclass
class Job:
    jid: str
    workload: str
    title: str
    truth: str
    policy: str
    mode: str
    started: float
    cg: object
    proc: object = None
    adopted_pid: int = None
    progress_path: str = None
    core: int = None
    units: list = field(default_factory=list)
    status: str = "running"        # running | terminated | completed | stopped | released
    ended: float = None
    outcome: str = ""
    killed_at: float = None
    killed_cpu: float = None
    cpu_s: float = 0.0
    hashes: int = 0


class MonitorError(Exception):
    pass


class Monitor:
    def __init__(self, epoch=REAL_EPOCH_S, cores=None, observe_host=True):
        CG.check_available()
        CG.cleanup_stale()
        self.epoch = epoch
        self.observe_host = observe_host
        self.params = eir_params()
        self.design = design_summary(self.params)
        self.q_star = q_star(self.params)
        self.run_cg = CG.CGroup(CG.run_name(os.getpid())).create()
        self.host_sampler = ProcSampler()
        self.job_sampler = ProcSampler()
        self.host_units = {}           # pid -> Unit
        self.finished_host = []        # recently exited observed units
        self.jobs = collections.OrderedDict()
        self.events = collections.deque(maxlen=200)
        self.lock = threading.RLock()
        self.t0 = time.monotonic()
        self.n_epochs = 0
        self.ctl_ms = collections.deque(maxlen=40)
        self._ids = itertools.count(1)
        self._stop = threading.Event()
        self._thread = None
        self.snapshot_bytes = b"{}"
        self.snapshot_version = 0
        self.snapshot_cond = threading.Condition()
        ncpu = os.cpu_count() or 1
        # workloads go on cores 2..n-1 round robin; the monitor itself stays on 0-1
        self.job_cores = cores or (list(range(2, ncpu)) if ncpu > 3 else list(range(ncpu)))
        self._core_cycle = itertools.cycle(self.job_cores)
        self.protected = procscan.ancestors(os.getpid()) | {1}
        self.host = {"hostname": socket.gethostname(), "kernel": os.uname().release, "cores": ncpu,
                     "pid": os.getpid(), "cgroup": self.run_cg.rel}
        self.event("info", None, f"Monitor started: EIR h = {self.design['h']}, "
                                 f"{self.design['labels_to_kill']} flagged labels "
                                 f"({self.design['cpu_to_kill']} CPU-s) to terminate a steady attacker.")

    # ------------------------------------------------------------------ utils
    def now(self):
        return time.monotonic() - self.t0

    def event(self, level, unit_id, text):
        self.events.appendleft({"t": round(self.now(), 2), "level": level, "unit": unit_id, "text": text})

    def _new_label_source(self):
        p = self.params
        return LabelSource("cpuwin", self.epoch, p.omega, 1.0)

    # ------------------------------------------------------------------ host (observed)
    def _managed_pids(self):
        pids = set()
        for j in self.jobs.values():
            if j.status == "running":
                pids.update(j.cg.procs())
                for u in j.units:
                    if u.state == "running" and u.cg is not None:
                        pids.update(u.cg.procs())
        return pids

    def _step_host(self, t, table, managed):
        alive = set()
        for pid, info in table.items():
            if pid == os.getpid() or pid in managed or info.state == "Z":
                continue
            alive.add(pid)
            u = self.host_units.get(pid)
            if u is None:
                u = Unit(uid=f"p{pid}", kind="observed", policy_name="eir", policy=EirUnit(self.params),
                         labels=self._new_label_source(), created=t, owner=pid)
                self.host_sampler.delta([pid])      # prime: count CPU from now, not from birth
                self.host_units[pid] = u
                u.info = info
                u.pids = [pid]
                continue
            u.info = info
            u.pids = [pid]
            per = self.host_sampler.delta([pid])
            du, dv = per.get(pid, (0.0, 0))
            u.cpu_s += du
            self._evaluate(u, t, du, dv, per, enforce=False)
        for pid in list(self.host_units):
            if pid not in alive:
                u = self.host_units.pop(pid)
                if pid in managed:
                    continue                        # adopted into a job: shown there instead
                u.state, u.ended = "exited", t
                if u.n_labels:
                    self.finished_host.append(u)
        self.finished_host = [u for u in self.finished_host if t - u.ended < FINISHED_UNIT_TTL]
        self.host_sampler.forget_missing(alive)

    # ------------------------------------------------------------------ shared evaluation
    def _evaluate(self, u, t, du, dv, per, enforce):
        """Labels -> policy -> verdict. Returns True if the unit must be terminated."""
        labels = u.labels.labels(du, dv, u.share_eff, per)
        kill = False
        for d in labels:
            u.n_labels += 1
            u.n_flags += d
            u.recent.append(d)
            if u.policy is not None and u.policy.observe(d):
                kill = True
                break
        u.cpu_pct = 100.0 * du / self.epoch
        prev = u.level
        u.score = 1.0 if kill else risk.score_of(u.policy)
        u.peak_score = max(u.peak_score, u.score)
        if kill and enforce:
            u.level = risk.TERMINATED
        else:
            u.level = risk.level_of(u.score)
        if not enforce:
            if kill and u.shadow_kill_cpu is None:
                u.shadow_kill_cpu = u.cpu_s
                self.event(risk.MALICIOUS, u.uid, f"{self._describe(u)} crossed the termination threshold "
                                                  f"after {u.n_labels} labels: EIR would kill it now. "
                                                  f"Observe only, so nothing was done.")
            # what EIR would apply (shadow); 0 once it would have been terminated
            u.share_eff = 0.0 if u.shadow_kill_cpu is not None else u.share
            hist_share = u.share_eff
        else:
            hist_share = 0.0 if kill else u.share     # the share enforced from the next epoch on
        u.history.append((round(t, 2), round(u.score, 4), round(hist_share, 4), round(u.cpu_pct, 1), sum(labels)))
        # announce an escalation once (hysteresis: a dip and re-rise is not a new alert),
        # and a recovery only when the unit falls all the way back to benign
        rank = risk.LEVEL_RANK
        if u.level != risk.TERMINATED and rank[u.level] > rank[u.alerted]:
            mode = "" if enforce else " (observe only, not throttled)"
            self.event(u.level, u.uid, f"{self._describe(u)} is now {risk_label(u.level).lower()}{mode}: "
                                       f"evidence {u.score:.0%} of the threshold.")
            u.alerted = u.level
        elif u.level == risk.BENIGN and u.alerted != risk.BENIGN and prev != risk.BENIGN:
            self.event("recovered", u.uid, f"{self._describe(u)} recovered to benign: evidence decayed.")
            u.alerted = risk.BENIGN
        return kill and enforce

    def _describe(self, u):
        if u.kind == "observed" and u.info is not None:
            return f"PID {u.owner} ({u.info.comm})"
        j = u.job
        if j is None:
            return u.uid
        return f"{j.title} [{j.jid}{'' if u.owner == 0 else ' pid ' + str(u.owner)}]"

    # ------------------------------------------------------------------ jobs (enforced)
    def _new_job_unit(self, job, cg, owner, t):
        u = Unit(uid=f"{job.jid}" if owner == 0 else f"{job.jid}-{owner}", kind="enforced",
                 policy_name=job.policy, policy=make_policy(job.policy), labels=self._new_label_source(),
                 created=t, owner=owner, cg=cg, job=job)
        u.act = make_actuator("quota", cg, 1.0, self.params.period_us)
        u.last_usage = cg.usage_s()
        u.act.apply(1.0)
        job.units.append(u)
        return u

    def _discover_pid_mode(self, job, t):
        def split(pid):
            cg = CG.CGroup(os.path.join(job.cg.rel, f"pid-{pid}")).create()
            if cg.attach(pid):
                self._new_job_unit(job, cg, pid, t)
        for pid in job.cg.procs():
            split(pid)
        for u in list(job.units):
            if u.state != "running":
                continue
            for pid in u.cg.procs():
                if pid != u.owner:
                    split(pid)

    def _step_job(self, job, t, table):
        if job.mode == "pid":
            self._discover_pid_mode(job, t)
        for u in job.units:
            if u.state != "running":
                continue
            pids = u.cg.procs()
            usage = u.cg.usage_s()
            if job.mode == "pid":
                per = self.job_sampler.delta([u.owner])
                du = per.get(u.owner, (0.0, 0))[0]
            else:
                per = self.job_sampler.delta(pids)
                du = max(0.0, usage - u.last_usage)
            u.last_usage = usage
            u.cpu_s = usage
            u.pids = pids
            u.info = table.get(u.owner or (pids[0] if pids else -1))
            dv = sum(v for _, v in per.values())
            if self._evaluate(u, t, du, dv, per, enforce=True):
                n = len(pids)
                u.cg.kill()
                u.act.stop()
                u.state, u.ended = "terminated", t
                u.killed_cpu = u.cg.usage_s()
                u.share_eff = 0.0
                if job.killed_at is None:
                    job.killed_at, job.killed_cpu = t, u.killed_cpu
                scope = "lineage" if job.mode == "lineage" else "process"
                self.event("terminated", u.uid,
                           f"{self._describe(u)}: {scope} terminated ({n} process{'es' if n != 1 else ''}) "
                           f"after {u.n_labels} labels, {u.killed_cpu:.2f} CPU-s.")
                continue
            proc_done = job.proc is None or job.proc.poll() is not None
            if not pids and (job.mode == "pid" or proc_done):
                u.state, u.ended = "exited", t
                u.act.stop()
                continue
            u.share_eff = u.share
            u.act.apply(u.share_eff)
        job.cpu_s = self._job_cpu(job)
        if job.progress_path:
            job.hashes = read_progress(job.progress_path)[0]
        self._maybe_finish(job, t)

    def _job_cpu(self, job):
        if job.mode == "lineage":
            return max((u.killed_cpu or u.cpu_s) for u in job.units) if job.units else job.cg.usage_s()
        # per-PID: children are moved into sub-cgroups, so the job cgroup's cpuacct is hierarchical
        return job.cg.usage_s()

    def _maybe_finish(self, job, t):
        proc_done = job.proc is None or job.proc.poll() is not None
        live = job.cg.procs() + [p for u in job.units if u.state == "running" for p in u.cg.procs()]
        running_units = [u for u in job.units if u.state == "running"]
        if live or running_units or not proc_done:
            return
        job.ended = t
        if job.killed_at is not None and job.mode == "lineage":
            job.status = "terminated"
            since = "containment" if job.adopted_pid is not None else "launch"
            job.outcome = (f"Lineage terminated {job.killed_at - job.started:.1f} s after {since}, "
                           f"having used {job.killed_cpu:.2f} CPU-s since {since}.")
        elif job.killed_at is not None:
            k = sum(1 for u in job.units if u.state == "terminated")
            job.status = "completed"
            job.outcome = (f"Ran to the end: {k} of {len(job.units)} processes were killed, "
                           f"but the lineage kept going ({job.cpu_s:.1f} CPU-s used).")
        else:
            job.status = "completed"
            job.outcome = f"Finished normally after {t - job.started:.1f} s ({job.cpu_s:.1f} CPU-s)."
        if job.status != "terminated":   # terminations were already logged by the unit
            self.event("info", job.jid, f"{job.title} [{job.jid}] {job.status}. {job.outcome}")
        self._dispose_job(job)

    def _dispose_job(self, job):
        try:
            CG.destroy_tree(job.cg.rel)
        except OSError:
            pass
        if job.proc is not None:
            try:
                job.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        if job.progress_path:
            job.hashes = read_progress(job.progress_path)[0]
            try:
                os.remove(job.progress_path)
            except OSError:
                pass
        while len(self.jobs) > MAX_JOBS_KEPT:
            old = next((k for k, j in self.jobs.items() if j.status != "running"), None)
            if old is None:
                break
            del self.jobs[old]

    # ------------------------------------------------------------------ operator actions
    def launch(self, workload, policy="eir", mode="lineage", duration=60.0):
        if workload not in CATALOG:
            raise MonitorError(f"unknown workload '{workload}'")
        if policy not in POLICIES or mode not in MODES:
            raise MonitorError("bad policy or mode")
        duration = float(duration)
        if not 5 <= duration <= 600:
            raise MonitorError("duration must be between 5 and 600 seconds")
        spec = CATALOG[workload]
        with self.lock:
            jid = f"J{next(self._ids)}"
            cg = CG.CGroup(os.path.join(self.run_cg.rel, jid)).create()
            core = next(self._core_cycle)
            progress = f"/dev/shm/eir-monitor-{os.getpid()}-{jid}.bin"
            # enter the cgroup from a shell before exec (no preexec_fn: the monitor is threaded)
            enter = "; ".join(
                f"echo $$ > {os.path.join(p, 'cgroup.procs')}" for p in cg.path.values()) + "; exec \"$@\""
            cmd = (["sh", "-c", enter, "sh", "taskset", "-c", str(core), sys.executable, "-m", spec["module"]] +
                   spec["args"] + ["--progress", progress, "--duration", str(duration)])
            env = dict(os.environ, PYTHONPATH=REPO)
            proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            job = Job(jid=jid, workload=workload, title=spec["title"], truth=spec["truth"], policy=policy,
                      mode=mode, started=self.now(), cg=cg, proc=proc, progress_path=progress, core=core)
            self.jobs[jid] = job
            if mode == "lineage":
                self._new_job_unit(job, cg, 0, self.now())
            self.event("info", jid, f"Launched {spec['title']} [{jid}] under "
                                    f"{policy_label(policy)}, {mode} units, core {core}, {duration:.0f} s.")
            return jid

    def adopt(self, pid, policy="eir"):
        """Contain a host process: move it and its descendants into a lineage cgroup and enforce."""
        pid = int(pid)
        if policy not in ("eir", "valkyrie"):
            raise MonitorError("containment needs an enforcing policy (eir or valkyrie)")
        with self.lock:
            if pid in self.protected:
                raise MonitorError(f"PID {pid} is init or an ancestor of the monitor and cannot be contained")
            table = procscan.scan()
            if pid not in table:
                raise MonitorError(f"PID {pid} is not a live user-space process")
            if pid in self._managed_pids():
                raise MonitorError(f"PID {pid} is already contained")
            tree = [p for p in procscan.descendants(pid, table) if p not in self.protected]
            info = table[pid]
            jid = f"J{next(self._ids)}"
            cg = CG.CGroup(os.path.join(self.run_cg.rel, jid)).create()
            moved = [p for p in tree if cg.attach(p)]
            if not moved:
                cg.destroy()
                raise MonitorError(f"PID {pid} exited before it could be contained")
            job = Job(jid=jid, workload="adopted", title=f"{info.comm} (PID {pid})", truth="unknown",
                      policy=policy, mode="lineage", started=self.now(), cg=cg, adopted_pid=pid)
            self.jobs[jid] = job
            u = self._new_job_unit(job, cg, 0, self.now())
            # carry over the evidence already gathered while it was observed (same detector, same CUSUM)
            old = self.host_units.pop(pid, None)
            if old is not None and policy == "eir":
                u.policy, u.labels = old.policy, old.labels
                u.n_labels, u.n_flags, u.recent, u.history = old.n_labels, old.n_flags, old.recent, old.history
                u.peak_score, u.alerted = old.peak_score, old.alerted
            for p in moved:
                self.host_sampler.last.pop(p, None)
            self.job_sampler.delta(moved)          # prime: only CPU from now on counts
            u.last_usage = cg.usage_s()
            self.event("info", jid, f"Contained {info.comm} (PID {pid}, {len(moved)} process"
                                    f"{'es' if len(moved) != 1 else ''}) under {policy_label(policy)}: "
                                    f"hard quota and lineage kill are now active.")
            return jid

    def stop(self, jid):
        """Operator kill of a job's whole lineage."""
        with self.lock:
            job = self._job(jid)
            if job.status != "running":
                raise MonitorError(f"{jid} is not running")
            t = self.now()
            for u in job.units:
                if u.state == "running":
                    u.act.stop()
                    u.state, u.ended, u.level = "stopped", t, risk.TERMINATED
            CG.destroy_tree(job.cg.rel)
            if job.proc is not None:
                job.proc.wait(timeout=2)
            job.status, job.ended = "stopped", t
            job.outcome = f"Stopped by the operator at {t - job.started:.1f} s."
            self.event("terminated", jid, f"{job.title} [{jid}] stopped by the operator.")
            self._dispose_job(job)

    def release(self, jid):
        """Return a contained host process to normal scheduling (limits removed, back to root)."""
        with self.lock:
            job = self._job(jid)
            if job.adopted_pid is None or job.status != "running":
                raise MonitorError("only a running contained process can be released")
            root = CG.CGroup("")
            pids = job.cg.procs() + [p for u in job.units for p in (u.cg.procs() if u.cg else [])]
            for u in job.units:
                u.act.stop()
                if u.cg is not None:
                    u.cg.clear_limits()
                u.state, u.ended = "stopped", self.now()
            for p in pids:
                root.attach(p)
            job.status, job.ended = "released", self.now()
            job.outcome = "Released: limits removed, the process is observed again."
            self.event("info", jid, f"{job.title} [{jid}] released back to observe-only.")
            self._dispose_job(job)

    def dismiss(self, jid):
        with self.lock:
            job = self._job(jid)
            if job.status == "running":
                raise MonitorError("stop the job before dismissing it")
            del self.jobs[jid]

    def _job(self, jid):
        job = self.jobs.get(jid)
        if job is None:
            raise MonitorError(f"no job {jid}")
        return job

    # ------------------------------------------------------------------ loop
    def step(self):
        with self.lock:
            c0 = time.thread_time()
            t = self.now()
            table = procscan.scan()
            for job in list(self.jobs.values()):
                if job.status == "running":
                    self._step_job(job, t, table)
            managed = self._managed_pids()
            if self.observe_host:
                self._step_host(t, table, managed)
            self.job_sampler.forget_missing(managed)
            self.n_epochs += 1
            self.ctl_ms.append(1000 * (time.thread_time() - c0))
            snap = self.snapshot(t)
        data = json.dumps(snap, separators=(",", ":")).encode()
        with self.snapshot_cond:
            self.snapshot_bytes = data
            self.snapshot_version += 1
            self.snapshot_cond.notify_all()

    def run_forever(self):
        try:
            os.sched_setaffinity(0, {0, 1} & set(range(os.cpu_count() or 1)) or {0})
        except OSError:
            pass
        next_t = time.monotonic()
        while not self._stop.is_set():
            next_t += self.epoch
            try:
                self.step()
            except Exception as e:  # keep monitoring; surface the error in the event log
                self.event("error", None, f"monitor step failed: {e!r}")
            self._stop.wait(max(0.0, next_t - time.monotonic()))

    def start(self):
        self._thread = threading.Thread(target=self.run_forever, name="eir-monitor", daemon=True)
        self._thread.start()
        return self

    def shutdown(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        with self.lock:
            for job in list(self.jobs.values()):
                if job.status != "running":
                    continue
                if job.adopted_pid is not None:
                    self.release(job.jid)
                else:
                    self.stop(job.jid)
            CG.destroy_tree(self.run_cg.rel)

    # ------------------------------------------------------------------ snapshot
    def unit_row(self, u):
        info = u.info
        job = u.job
        hist = list(u.history)[-SENT_HISTORY:]
        pol = u.policy
        return {
            "id": u.uid, "kind": u.kind, "policy": u.policy_name,
            "mode": "pid" if u.kind == "observed" or (job and job.mode == "pid") else "lineage",
            "pid": u.owner or (u.pids[0] if u.pids else None), "pids": u.pids[:32], "n_pids": len(u.pids),
            "name": job.title if job else (info.comm if info else "?"),
            "comm": info.comm if info else "",
            "cmd": info.cmdline[:300] if info else "",
            "user": info.user if info else "root", "state": u.state,
            "pstate": (procscan.STATE_NAMES.get(info.state, info.state) if info else "") if u.state == "running"
            else u.state,
            "threads": info.threads if info else 0, "rss_kb": info.rss_kb if info else 0,
            "cpu_pct": round(u.cpu_pct, 1), "cpu_s": round(u.killed_cpu or u.cpu_s, 3),
            "labels": u.n_labels, "flags": u.n_flags,
            "flag_rate": round(u.n_flags / u.n_labels, 3) if u.n_labels else None,
            "score": round(u.score, 4), "peak": round(u.peak_score, 4), "level": u.level,
            "share": round(0.0 if u.state == "terminated" else u.share_eff, 4),
            "quota_us": (None if u.kind == "observed" or u.state != "running" or u.share_eff >= 1
                         else max(CG.MIN_QUOTA_US, int(u.share_eff * self.params.period_us))),
            "S": round(pol.S, 3) if isinstance(pol, EirUnit) else None,
            "h": round(pol.h, 3) if isinstance(pol, EirUnit) else None,
            "n": getattr(pol, "n", 0),
            "T": round(pol.T, 2) if isinstance(pol, ValkyrieUnit) else None,
            "vstate": pol.state if isinstance(pol, ValkyrieUnit) else None,
            "recent": "".join(str(d) for d in u.recent),
            "why": ("Stopped by the operator." if u.state == "stopped" else
                    f"EIR would have terminated this process after {u.shadow_kill_cpu:.2f} CPU-s "
                    f"(S reached h = {pol.h:.1f}). It is only observed, so nothing was done: "
                    f"contain it to enforce." if u.shadow_kill_cpu is not None else
                    risk.explain(pol, u.n_labels, u.n_flags, self.q_star, u.level)),
            "would_kill": u.shadow_kill_cpu is not None,
            "job": job.jid if job else None, "truth": job.truth if job else None,
            "since": round(u.created, 1), "ended": round(u.ended, 1) if u.ended is not None else None,
            "history": hist,
        }

    def snapshot(self, t):
        rows = []
        for job in self.jobs.values():
            units = job.units
            if job.mode == "pid":
                live = [u for u in units if u.state == "running"]
                done = [u for u in units if u.state != "running"][-MAX_FINISHED_UNITS_PER_JOB:]
                units = live + done
            for u in units:
                if u.state == "running" or t - (u.ended or t) < FINISHED_UNIT_TTL or job.status == "running":
                    rows.append(self.unit_row(u))
        rows += [self.unit_row(u) for u in self.host_units.values()]
        rows += [self.unit_row(u) for u in self.finished_host]
        counts = {k: 0 for k in risk.LEVELS}
        for r in rows:
            if r["state"] == "running" or r["level"] == risk.TERMINATED:
                counts[r["level"]] += 1
        jobs = []
        for j in reversed(self.jobs.values()):
            jobs.append({
                "id": j.jid, "workload": j.workload, "title": j.title, "truth": j.truth, "policy": j.policy,
                "mode": j.mode, "status": j.status, "outcome": j.outcome, "core": j.core,
                "started": round(j.started, 1), "ended": round(j.ended, 1) if j.ended is not None else None,
                "elapsed": round((j.ended if j.ended is not None else t) - j.started, 1),
                "cpu_s": round(j.cpu_s, 2), "hashes": j.hashes,
                "killed_at": round(j.killed_at - j.started, 2) if j.killed_at is not None else None,
                "killed_cpu": round(j.killed_cpu, 2) if j.killed_cpu is not None else None,
                "n_units": len(j.units), "n_killed": sum(1 for u in j.units if u.state == "terminated"),
                "adopted": j.adopted_pid is not None,
            })
        ms = sorted(self.ctl_ms)
        return {
            "t": round(t, 2), "epoch": self.n_epochs, "epoch_s": self.epoch, "host": self.host,
            "design": self.design, "counts": counts, "rows": rows, "jobs": jobs,
            "events": list(self.events)[:60],
            "overhead": {"ms_per_epoch": round(sum(ms) / len(ms), 3) if ms else 0.0,
                         "p95_ms": round(ms[int(0.95 * (len(ms) - 1))], 3) if ms else 0.0,
                         "core_pct": round(100 * (sum(ms) / len(ms)) / (1000 * self.epoch), 3) if ms else 0.0},
            "catalog": {k: {kk: v[kk] for kk in ("title", "truth", "blurb", "expect")} for k, v in CATALOG.items()},
        }


def risk_label(level):
    return {"benign": "Benign", "suspicious": "Suspicious", "malicious": "Likely malicious",
            "terminated": "Terminated"}[level]


def policy_label(p):
    return {"eir": "EIR", "valkyrie": "Valkyrie (baseline)", "none": "no policy"}[p]
