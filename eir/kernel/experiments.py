"""Real-kernel experiments of the EIR draft (RQ1, RQ2, RQ4 real, Table I, Table II, overhead).

Each group runs its cases sequentially on one pinned workload core; independent groups
can run in parallel on different cores (see scripts/run_phase4.sh).

  python3 -m eir.kernel.experiments --group actuators --core 2 --ctl-core 3 [--quick]

Writes results/real/<group>.json (per-epoch traces stay in results/runs/<run_id>/).
"""
import argparse
import json
import os
import time
import traceback

from . import controller as CTL

RES = os.path.join(CTL.REPO, "results", "real")


# ------------------------------------------------------------------ helpers

class Runner:
    def __init__(self, core, ctl_core, quick):
        self.core, self.ctl_core, self.quick = core, ctl_core, quick

    def run(self, tag, *args, duration):
        if self.quick:
            duration = max(4.0, duration / 4)
        argv = [*args, "--duration", str(duration), "--core", str(self.core),
                "--controller-core", str(self.ctl_core), "--tag", tag]
        try:
            s = CTL.run(argv)
            s["run_dir"] = os.path.join(CTL.RUNS, s["run_id"])
            s["argv"] = argv
            print(f"  {tag}: cpu={s['total_cpu_s']} killed={s['killed']} kill_t={s['first_kill_t']} "
                  f"flag_rate={s['flag_rate']}", flush=True)
            return s
        except Exception as e:  # keep the group going; record the failure
            traceback.print_exc()
            return {"error": repr(e), "argv": argv}


def epochs(run_dir):
    with open(os.path.join(run_dir, "epochs.jsonl")) as f:
        return [json.loads(line) for line in f]


def steady_share(run_dir, t_from=1.0):
    """CPU obtained per wall-second after t_from (from the cumulative run-cgroup CPU)."""
    tot = [r for r in epochs(run_dir) if r["unit"] == "_total"]
    tot = [r for r in tot if r["t"] >= t_from]
    if len(tot) < 2:
        return None
    return (tot[-1]["cpu_s"] - tot[0]["cpu_s"]) / (tot[-1]["t"] - tot[0]["t"])


def save(group, obj):
    os.makedirs(RES, exist_ok=True)
    with open(os.path.join(RES, group + ".json"), "w") as f:
        json.dump(obj, f, indent=1, default=str)


# ------------------------------------------------------------------ groups

def g_actuators(R):
    """Fig. 3 (RQ2/W3): CPU obtained vs requested share, idle core vs contention."""
    out = []
    for contend in (False, True):
        for act in ("quota", "weight", "signal"):
            for share in (0.1, 0.25, 0.5, 0.75, 1.0):
                extra = ["--contend"] if contend else []
                s = R.run(f"R2-{act}-{share}-{'cont' if contend else 'idle'}", "--workload", "miner",
                          "--policy", "fixed", "--fixed-share", str(share), "--actuator", act,
                          "--evidence", "raw", *extra, duration=6)
                got = steady_share(s["run_dir"]) if "run_dir" in s else None
                out.append({"actuator": act, "contend": contend, "requested": share, "obtained": got})
    return out


def g_observer(R):
    """Table II (W4): steady miner, 30 s, one core."""
    out = []
    for policy in ("eir", "valkyrie"):
        for ev in ("raw", "budget", "cpuwin"):
            s = R.run(f"R3-{policy}-{ev}", "--workload", "miner", "--policy", policy,
                      "--evidence", ev, duration=30)
            out.append({"policy": policy, "evidence": ev, "cpu_s": s.get("total_cpu_s"),
                        "hashes_M": round(s.get("hashes", 0) / 1e6, 2),
                        "terminated_at_s": s.get("first_kill_t"), "flag_rate": s.get("flag_rate")})
    return out


def g_calibration(R):
    """Detector flag rates with no response: p1 (miner) and p0 (bursty, periodic)."""
    out = {}
    for ev in ("raw", "cpuwin"):
        rows = []
        cases = [("miner", "", 20)] + [("bursty", f"--cpu 1000 --seed {sd}", 40) for sd in (0, 1, 2)] + \
                [("periodic", "--cpu 1000 --frame-cpu 0.02", 20)]
        for wl, wargs, dur in cases:
            s = R.run(f"CAL-{ev}-{wl}{wargs.split()[-1] if 'seed' in wargs else ''}", "--workload", wl,
                      f"--wargs={wargs}", "--policy", "none", "--evidence", ev, duration=dur)
            rows.append({"workload": wl, "wargs": wargs, "labels": s.get("labels"), "flags": s.get("flags"),
                         "flag_rate": s.get("flag_rate")})
        out[ev] = rows
        b = [r for r in rows if r["workload"] == "bursty" and r["labels"]]
        out[ev + "_summary"] = {
            "p1_miner": next((r["flag_rate"] for r in rows if r["workload"] == "miner"), None),
            "p0_bursty": sum(r["flags"] for r in b) / max(1, sum(r["labels"] for r in b)),
            "p0_periodic": next((r["flag_rate"] for r in rows if r["workload"] == "periodic"), None),
        }
    return out


def g_benign(R, evidence):
    """Table I: real benign workloads, 40 s fixed window; CPU obtained relative to no response."""
    jobs = [("bursty", 22), ("bursty", 23), ("bursty", 24), ("periodic", 0)]
    out = []
    for wl, seed in jobs:
        wargs = f"--cpu 1000 --seed {seed}" + (" --frame-cpu 0.02" if wl == "periodic" else "")
        base = None
        for policy in ("none", "valkyrie", "eir"):
            s = R.run(f"R5-{evidence}-{wl}-{seed}-{policy}", "--workload", wl, f"--wargs={wargs}",
                      "--policy", policy, "--evidence", evidence, duration=40)
            if policy == "none":
                base = s
            out.append({"evidence": evidence, "job": f"{wl}-{seed}", "policy": policy,
                        "flag_rate": s.get("flag_rate"), "flag_rate_no_response": base.get("flag_rate"),
                        "cpu_s": s.get("total_cpu_s"),
                        "cpu_rel": (s.get("total_cpu_s") or 0) / max(1e-9, base.get("total_cpu_s") or 0),
                        "killed": s.get("killed"), "killed_at_s": s.get("first_kill_t")})
    return out


def g_pidhop(R, reps=2):
    """Fig. 5 real-kernel markers (W2): PID hopping, 30 s, attacker CPU relative to no response."""
    variants = [("none", "lineage", "cpuwin"), ("valkyrie", "pid", "raw"),
                ("eir", "pid", "cpuwin"), ("eir", "lineage", "cpuwin")]
    out = []
    for L in (0.5, 2.0, 8.0):
        base_cpu = None
        for policy, mode, ev in variants:
            cpus, kills = [], []
            for r in range(reps):
                s = R.run(f"R4-L{L}-{policy}-{mode}-r{r}", "--workload", "pidhop", f"--wargs=--L {L}",
                          "--policy", policy, "--mode", mode, "--evidence", ev, duration=30)
                cpus.append(s.get("total_cpu_s") or 0.0)
                kills.append(s.get("n_killed_units"))
            mean = sum(cpus) / len(cpus)
            if policy == "none":
                base_cpu = mean
            out.append({"L_s": L, "policy": policy, "mode": mode, "evidence": ev, "cpu_s": cpus,
                        "rel_to_no_response": mean / max(1e-9, base_cpu), "killed_units": kills})
    return out


def g_timeline(R):
    """Fig. 2 (RQ1): FP burst at 2 s, real attack from 20 s."""
    out = {}
    for policy, ev in (("none", "cpuwin"), ("valkyrie", "raw"), ("eir", "cpuwin")):
        s = R.run(f"R1-{policy}", "--workload", "scenario",
                  "--wargs=--frame-cpu 0.02 --fp-at 2 --fp-cpu 1.25 --attack-at 20",
                  "--policy", policy, "--evidence", ev, duration=45)
        if "run_dir" not in s:
            continue
        recs = epochs(s["run_dir"])
        tot = [r for r in recs if r["unit"] == "_total"]
        units = {r["t"]: r for r in recs if r["unit"] != "_total"}
        series = []
        for a, b in zip(tot, tot[1:]):
            dt = b["t"] - a["t"]
            u = units.get(b["t"], {})
            series.append({"t": b["t"], "hashes_per_s": (b["hashes"] - a["hashes"]) / dt,
                           "cpu_share": (b["cpu_s"] - a["cpu_s"]) / dt,
                           "share": u.get("share_next", u.get("share_eff")),
                           "S": u.get("S"), "T": u.get("T"), "labels": u.get("labels"),
                           "killed": u.get("killed", False)})
        out[policy] = {"summary": {k: s.get(k) for k in ("total_cpu_s", "hashes", "killed", "first_kill_t",
                                                          "cpu_at_first_kill")}, "series": series}
    return out


def g_overhead(R):
    """Controller CPU per epoch: one lineage unit vs one unit per PID."""
    out = []
    for n in (1, 16, 64):
        for mode in ("lineage", "pid"):
            s = R.run(f"R7-overhead-n{n}-{mode}", "--workload", "fanout", f"--wargs=--n {n}",
                      "--policy", "eir", "--mode", mode, "--evidence", "cpuwin", duration=10)
            ms = s.get("controller_cpu_ms_per_epoch")
            out.append({"n_procs": n, "mode": mode, "ms_per_epoch": ms,
                        "pct_of_core": None if ms is None else round(100 * ms / 250, 2)})
    return out


def g_extras(R):
    """Duty-cycling attackers on the real kernel and the w = 0.25 setting."""
    out = []
    for r in (0.3, 0.6):
        base = R.run(f"R6-duty{r}-none", "--workload", "duty", f"--wargs=--r {r}", "--policy", "none",
                     "--evidence", "cpuwin", duration=30)
        for w in (0.5, 0.25):
            s = R.run(f"R6-duty{r}-eir-w{w}", "--workload", "duty", f"--wargs=--r {r}", "--policy", "eir",
                      "--w", str(w), "--evidence", "cpuwin", duration=30)
            out.append({"r": r, "w": w, "flag_rate": s.get("flag_rate"),
                        "flag_rate_no_response": base.get("flag_rate"), "killed": s.get("killed"),
                        "killed_at_s": s.get("first_kill_t"),
                        "cpu_rel": (s.get("total_cpu_s") or 0) / max(1e-9, base.get("total_cpu_s") or 0)})
    s = R.run("R8-bursty22-eir-w0.25", "--workload", "bursty", "--wargs=--cpu 1000 --seed 22",
              "--policy", "eir", "--w", "0.25", "--evidence", "cpuwin", duration=40)
    out.append({"job": "bursty-22", "w": 0.25, "killed": s.get("killed"), "flag_rate": s.get("flag_rate"),
                "cpu_s": s.get("total_cpu_s")})
    return out


GROUPS = {
    "actuators": g_actuators, "observer": g_observer, "calibration": g_calibration,
    "benign-budget": lambda R: g_benign(R, "budget"), "benign-cpuwin": lambda R: g_benign(R, "cpuwin"),
    "pidhop": g_pidhop, "timeline": g_timeline, "overhead": g_overhead, "extras": g_extras,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", required=True, help="comma-separated: " + ",".join(GROUPS))
    ap.add_argument("--core", type=int, default=2)
    ap.add_argument("--ctl-core", type=int, default=3)
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    R = Runner(args.core, args.ctl_core, args.quick)
    for g in args.group.split(","):
        t0 = time.time()
        print(f"== {g} (core {args.core})", flush=True)
        res = GROUPS[g](R)
        save(g + ("-quick" if args.quick else ""), res)
        print(f"== {g} done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
