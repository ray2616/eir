#!/usr/bin/env python3
"""Print compact tables of the real-kernel results.  Usage: python3 scripts/summarize_real.py [--quick]"""
import json
import os
import sys

RES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "real")
SFX = "-quick" if "--quick" in sys.argv else ""


def load(name):
    p = os.path.join(RES, name + SFX + ".json")
    if not os.path.exists(p):
        print(f"[missing {name}{SFX}]")
        return None
    with open(p) as f:
        return json.load(f)


def f(x, nd=3):
    return "-" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


if (a := load("actuators")):
    print("\n## Fig. 3 actuator accuracy (CPU obtained / requested share)")
    print("actuator  cond   " + "  ".join(f"{s:>5}" for s in (0.1, 0.25, 0.5, 0.75, 1.0)))
    for act in ("quota", "weight", "signal"):
        for cont in (False, True):
            row = [r for r in a if r["actuator"] == act and r["contend"] == cont]
            print(f"{act:8}  {'cont' if cont else 'idle':5}  " + "  ".join(f"{f(r['obtained']):>5}" for r in row))

if (o := load("observer")):
    print("\n## Table II observer effect (steady miner, 30 s)")
    for r in o:
        print(f"{r['policy']:9} {r['evidence']:7} cpu={f(r['cpu_s'],2):>6}s hashes={r['hashes_M']:>6}M "
              f"terminated={f(r['terminated_at_s'],2)} flag_rate={f(r['flag_rate'],2)}")

if (c := load("calibration")):
    print("\n## Calibration (no response)")
    for ev in ("raw", "cpuwin"):
        print(ev, {k: f(v, 3) for k, v in c[ev + "_summary"].items()})

for ev in ("budget", "cpuwin"):
    if (b := load(f"benign-{ev}")):
        print(f"\n## Table I benign jobs, evidence={ev} (40 s)")
        for r in b:
            print(f"{r['job']:12} {r['policy']:9} flagged={f(r['flag_rate'],2)} (no resp {f(r['flag_rate_no_response'],2)}) "
                  f"cpu_rel={f(r['cpu_rel'],2)} killed={r['killed']} at={f(r['killed_at_s'],2)}")

if (p := load("pidhop")):
    print("\n## PID hopping (30 s), attacker CPU relative to no response")
    for r in p:
        print(f"L={r['L_s']:<4} {r['policy']:9} {r['mode']:8} {r['evidence']:7} rel={f(r['rel_to_no_response'],3)} "
              f"cpu={[round(x, 2) for x in r['cpu_s']]} killed_units={r['killed_units']}")

if (t := load("timeline")):
    print("\n## Fig. 2 timeline")
    for pol, v in t.items():
        print(pol, v["summary"])
        s = v["series"]
        fp = [r for r in s if 2.0 <= r["t"] < 19.5]
        if fp and pol != "none":
            low = min(fp, key=lambda r: r["share"] if r["share"] is not None else 1)
            back = next((r["t"] for r in fp if r["t"] > low["t"] and r["share"] == 1.0), None)
            pre = [r["hashes_per_s"] for r in s if 1.0 <= r["t"] < 2.0]
            dip = min(r["hashes_per_s"] for r in fp if r["t"] <= low["t"] + 1.0)
            print(f"   FP burst: min share {low['share']} at t={low['t']}, share back to 1.0 at t={back}, "
                  f"hash rate {max(r['hashes_per_s'] for r in fp) / 1e6:.2f}M/s peak -> {dip / 1e6:.2f}M/s "
                  f"(benign baseline {sum(pre) / max(1, len(pre)) / 1e6:.2f}M/s)")

if (ov := load("overhead")):
    print("\n## Controller overhead")
    for r in ov:
        print(f"n={r['n_procs']:<3} {r['mode']:8} {f(r['ms_per_epoch'],3)} ms/epoch = {f(r['pct_of_core'],2)}% of a core")

if (x := load("extras")):
    print("\n## Duty cycle + w=0.25")
    for r in x:
        print(r)
