"""Real-kernel EIR / Valkyrie controller.

Launches a workload inside its own cgroup, samples it every epoch, turns the samples
into detector labels (raw | budget | cpuwin evidence), feeds a policy (none | valkyrie |
eir), and actuates the resulting share (quota | weight | signal). Units are either the
whole process lineage (one cgroup, children inherit it) or one cgroup per PID.

Usage (root, inside EirLab, from the repo root):
  python3 -m eir.kernel.controller --workload miner --policy eir --mode lineage \
      --evidence cpuwin --actuator quota --duration 30 --tag demo
Writes results/runs/<timestamp>-<tag>/{manifest.json, epochs.jsonl, summary.json}.
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field

from ..core.eir import EirUnit
from ..core.valkyrie import ValkyrieUnit
from ..core.params import REAL_EIR, REAL_VALKYRIE, REAL_EPOCH_S
from ..workloads.common import read_progress
from . import cgroups as CG
from .actuators import ACTUATORS, make_actuator
from .detector import EVIDENCE_MODES, LabelSource
from .sampler import ProcSampler

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUNS = os.path.join(REPO, "results", "runs")
WORKLOADS = {
    "miner": "eir.workloads.miner",
    "duty": "eir.workloads.dutycycle",
    "pidhop": "eir.workloads.pidhop",
    "bursty": "eir.workloads.benign --kind bursty",
    "periodic": "eir.workloads.benign --kind periodic",
    "scenario": "eir.workloads.benign --kind scenario",
    "fanout": "eir.workloads.fanout",
}


class NoPolicy:
    share = 1.0
    terminated = False

    def observe(self, d):
        return False


class FixedPolicy(NoPolicy):
    """Constant requested share, never kills (actuator-accuracy experiments, Fig. 3)."""

    def __init__(self, share):
        self.share = share


def make_policy(cfg):
    if cfg.policy == "none":
        return NoPolicy()
    if cfg.policy == "fixed":
        return FixedPolicy(cfg.fixed_share)
    if cfg.policy == "valkyrie":
        return ValkyrieUnit(REAL_VALKYRIE.with_(n_star=cfg.n_star))
    p = REAL_EIR.with_(arl0=cfg.arl0, w=cfg.w, p1=cfg.p1, p0=cfg.p0, omega=cfg.omega,
                       n_min=cfg.n_min, r_min=cfg.r_min, kappa=cfg.kappa)
    return EirUnit(p)


def policy_state(pol):
    if isinstance(pol, EirUnit):
        return {"S": round(pol.S, 3), "n": pol.n}
    if isinstance(pol, ValkyrieUnit):
        return {"T": pol.T, "n": pol.n, "state": pol.state}
    return {}


@dataclass
class Unit:
    name: str
    cg: CG.CGroup
    policy: object
    labels: LabelSource
    act: object
    owner: int = 0
    last_usage: float = 0.0
    share_eff: float = 1.0
    n_labels: int = 0
    n_flags: int = 0
    killed_at: float = None
    killed_cpu: float = None
    exited: bool = False
    cpu_s: float = 0.0
    extra: dict = field(default_factory=dict)


class Controller:
    def __init__(self, cfg):
        self.cfg = cfg
        self.epoch = cfg.epoch
        stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
        self.run_id = f"{stamp}-{cfg.tag}" if cfg.tag else stamp
        self.out = os.path.join(RUNS, self.run_id)
        os.makedirs(self.out, exist_ok=True)
        # live progress counter must be on a Linux filesystem: mmap writes to files on the
        # Windows mount (/mnt/c, 9p) are not visible to readers until the writer exits
        self.progress_path = f"/dev/shm/eir-progress-{self.run_id}.bin"
        self.run_cg = CG.CGroup(CG.run_name(os.getpid())).create()
        self.units = []
        self.finished_units = []
        self.sampler = ProcSampler()
        self.proc = None
        self.contender = None
        self.log = open(os.path.join(self.out, "epochs.jsonl"), "w")

    # ---------------------------------------------------------------- units
    def new_unit(self, name, cg, owner=0):
        cfg = self.cfg
        u = Unit(name=name, cg=cg, policy=make_policy(cfg),
                 labels=LabelSource(cfg.evidence, self.epoch, cfg.omega, cfg.cores, cfg.util_threshold),
                 act=make_actuator(cfg.actuator, cg, cfg.cores), owner=owner)
        u.last_usage = cg.usage_s()
        u.act.apply(1.0)
        self.units.append(u)
        return u

    def discover(self):
        """Per-PID mode: every process gets its own cgroup and fresh policy state."""
        if self.cfg.mode != "pid":
            return
        for pid in self.run_cg.procs():
            cg = CG.CGroup(os.path.join(self.run_cg.rel, f"pid-{pid}")).create()
            if cg.attach(pid):
                self.new_unit(f"pid-{pid}", cg, owner=pid)
        for u in list(self.units):
            for pid in u.cg.procs():
                if pid != u.owner:
                    cg = CG.CGroup(os.path.join(self.run_cg.rel, f"pid-{pid}")).create()
                    if cg.attach(pid):
                        self.new_unit(f"pid-{pid}", cg, owner=pid)

    # ---------------------------------------------------------------- launch
    def launch(self):
        cfg = self.cfg
        mod = WORKLOADS[cfg.workload].split()
        cmd = (["taskset", "-c", str(cfg.core), sys.executable, "-m"] + mod +
               ["--progress", self.progress_path, "--duration", str(cfg.duration)] + shlex.split(cfg.wargs))
        run_cg = self.run_cg

        def enter_cgroup():
            run_cg.attach(os.getpid())

        if cfg.contend:
            self.contender = subprocess.Popen(["taskset", "-c", str(cfg.core), sys.executable, "-c",
                                               "while True: pass"])
        env = dict(os.environ, PYTHONPATH=REPO)
        self.proc = subprocess.Popen(cmd, cwd=REPO, env=env, preexec_fn=enter_cgroup)
        if cfg.mode == "lineage":
            self.new_unit("lineage", self.run_cg)
        return cmd

    # ---------------------------------------------------------------- one epoch
    def step(self, t):
        self.discover()
        for u in list(self.units):
            pids = u.cg.procs()
            usage = u.cg.usage_s()
            u.cpu_s = usage
            if self.cfg.mode == "pid":
                # per-process accounting: only the owner's own CPU and blocks (a freshly
                # forked child briefly sits in its parent's cgroup before it is moved)
                per = self.sampler.delta([u.owner])
                du = per.get(u.owner, (0.0, 0))[0]
            else:
                per = self.sampler.delta(pids)
                du = max(0.0, usage - u.last_usage)
            u.last_usage = usage
            dv = sum(v for _, v in per.values())
            labels = u.labels.labels(du, dv, u.share_eff, per)
            killed = False
            for d in labels:
                u.n_labels += 1
                u.n_flags += d
                if u.policy.observe(d):
                    killed = True
                    break
            rec = {"t": round(t, 3), "unit": u.name, "du": round(du, 4), "dv": dv, "labels": labels,
                   "share_eff": round(u.share_eff, 4), **policy_state(u.policy)}
            if killed:
                u.cg.kill()
                u.killed_at = t
                u.killed_cpu = u.cg.usage_s()
                u.act.stop()
                rec["killed"] = True
                self.retire(u)
            elif not pids and (self.cfg.mode == "pid" or self.proc.poll() is not None):
                u.exited = True
                u.act.stop()
                self.retire(u)
            else:
                u.share_eff = u.policy.share
                rec["share_next"] = round(u.share_eff, 4)
                rec["actuated"] = u.act.apply(u.share_eff)
            self.log.write(json.dumps(rec) + "\n")
        self.sampler.forget_missing(self.run_cg.procs() + [p for u in self.units for p in u.cg.procs()])
        hashes, work_us = read_progress(self.progress_path)
        self.log.write(json.dumps({"t": round(t, 3), "unit": "_total", "cpu_s": round(self.run_cg.usage_s(), 4),
                                   "hashes": hashes, "work_cpu_s": work_us / 1e6}) + "\n")

    def retire(self, u):
        self.units.remove(u)
        self.finished_units.append(u)

    # ---------------------------------------------------------------- main loop
    def run(self):
        cfg = self.cfg
        os.sched_setaffinity(0, {cfg.controller_core})
        cmd = self.launch()
        manifest = {"run_id": self.run_id, "cmd": cmd, **vars(cfg)}
        with open(os.path.join(self.out, "manifest.json"), "w") as f:
            json.dump(manifest, f, indent=1)
        t0 = time.monotonic()
        ctl_cpu0 = time.process_time()
        n_epochs = 0
        finished_at = None
        next_t = t0 + self.epoch
        try:
            while True:
                time.sleep(max(0.0, next_t - time.monotonic()))
                t = time.monotonic() - t0
                self.step(t)
                n_epochs += 1
                next_t += self.epoch
                if self.proc.poll() is not None and finished_at is None:
                    finished_at = t
                if finished_at is not None and not self.run_cg.procs() and not self.units:
                    break
                if t >= cfg.duration + 1.0:
                    break
        finally:
            ctl_cpu = time.process_time() - ctl_cpu0
            summary = self.summarize(t0, finished_at, n_epochs, ctl_cpu)
            self.cleanup()
        return summary

    def summarize(self, t0, finished_at, n_epochs, ctl_cpu):
        cfg = self.cfg
        hashes, work_us = read_progress(self.progress_path)
        all_units = self.finished_units + self.units
        killed = [u for u in all_units if u.killed_at is not None]
        rc = self.proc.poll()
        lineage_killed = cfg.mode == "lineage" and bool(killed)
        s = {
            "run_id": self.run_id, "workload": cfg.workload, "policy": cfg.policy, "mode": cfg.mode,
            "evidence": cfg.evidence, "actuator": cfg.actuator, "contend": cfg.contend,
            "duration": cfg.duration, "wall_s": round(time.monotonic() - t0, 3),
            "total_cpu_s": round(self.run_cg.usage_s(), 4), "hashes": hashes,
            "work_cpu_s": round(work_us / 1e6, 4),
            "completed": rc == 0 and not lineage_killed and finished_at is not None,
            "runtime_s": round(finished_at, 3) if (rc == 0 and finished_at is not None) else None,
            "killed": bool(killed), "n_units": len(all_units), "n_killed_units": len(killed),
            "first_kill_t": round(min(u.killed_at for u in killed), 3) if killed else None,
            "cpu_at_first_kill": round(min(killed, key=lambda u: u.killed_at).killed_cpu, 4) if killed else None,
            "labels": sum(u.n_labels for u in all_units), "flags": sum(u.n_flags for u in all_units),
            "controller_cpu_ms_per_epoch": round(1000 * ctl_cpu / max(1, n_epochs), 3),
            "n_epochs": n_epochs,
        }
        s["flag_rate"] = round(s["flags"] / s["labels"], 4) if s["labels"] else None
        with open(os.path.join(self.out, "summary.json"), "w") as f:
            json.dump(s, f, indent=1)
        return s

    def cleanup(self):
        self.log.close()
        for u in self.units:
            u.act.stop()
        if self.contender:
            self.contender.kill()
            self.contender.wait()
        CG.destroy_tree(self.run_cg.rel)
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        if self.proc:
            self.proc.wait()
        try:
            os.remove(self.progress_path)
        except OSError:
            pass


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workload", choices=list(WORKLOADS), required=True)
    ap.add_argument("--wargs", default="", help="extra workload arguments, e.g. \"--L 2\"")
    ap.add_argument("--policy", choices=["none", "fixed", "valkyrie", "eir"], default="eir")
    ap.add_argument("--fixed-share", type=float, default=1.0, help="share for --policy fixed")
    ap.add_argument("--mode", choices=["lineage", "pid"], default="lineage")
    ap.add_argument("--evidence", choices=EVIDENCE_MODES, default="cpuwin")
    ap.add_argument("--actuator", choices=ACTUATORS, default="quota")
    ap.add_argument("--duration", type=float, default=30.0)
    ap.add_argument("--epoch", type=float, default=REAL_EPOCH_S)
    ap.add_argument("--contend", action="store_true", help="run a competing busy loop on the same core")
    ap.add_argument("--core", type=int, default=2)
    ap.add_argument("--controller-core", type=int, default=0)
    ap.add_argument("--cores", type=float, default=1.0)
    ap.add_argument("--util-threshold", type=float, default=0.85)
    ap.add_argument("--tag", default="")
    # policy parameters (defaults: draft §VI-A real-kernel settings)
    ap.add_argument("--n-star", type=int, default=REAL_VALKYRIE.n_star)
    ap.add_argument("--arl0", type=float, default=REAL_EIR.arl0)
    ap.add_argument("--w", type=float, default=REAL_EIR.w)
    ap.add_argument("--p1", type=float, default=REAL_EIR.p1)
    ap.add_argument("--p0", type=float, default=REAL_EIR.p0)
    ap.add_argument("--omega", type=float, default=REAL_EIR.omega)
    ap.add_argument("--n-min", type=int, default=REAL_EIR.n_min)
    ap.add_argument("--r-min", type=float, default=REAL_EIR.r_min)
    ap.add_argument("--kappa", type=float, default=REAL_EIR.kappa)
    return ap


def run(argv=None):
    cfg = parser().parse_args(argv)
    CG.check_available()
    CG.cleanup_stale()
    return Controller(cfg).run()


def main():
    s = run()
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
