"""Monte-Carlo experiments of the EIR draft (simulation parts of RQ3, RQ4, RQ5).

Usage (inside EirLab):  python3 -m eir.sim.experiments [--quick] [--only fig4,batch,...]
Writes results/sim/<name>.json and figs/<name>.png.
"""
import argparse
import json
import math
import os
import time

import numpy as np

from ..core import eir as E
from ..core.params import SIM_EIR, SIM_VALKYRIE, SIM_EPOCH_S
from . import montecarlo as MC

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RES = os.path.join(ROOT, "results", "sim")
FIG = os.path.join(ROOT, "figs")
EPOCHS_PER_MIN = int(60 / SIM_EPOCH_S)

POLICIES = {
    "valkyrie": SIM_VALKYRIE,
    "eir_w1": SIM_EIR.with_(w=1.0),
    "eir_w0.5": SIM_EIR.with_(w=0.5),
}


def save(name, obj):
    os.makedirs(RES, exist_ok=True)
    with open(os.path.join(RES, name + ".json"), "w") as f:
        json.dump(obj, f, indent=1, default=float)


def plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as p
    os.makedirs(FIG, exist_ok=True)
    return p


# ------------------------------------------------------------------ RQ3 / W1: Fig. 4

def exp_fig4(n_trials, rng):
    """P(benign process falsely terminated within its runtime), up to 1 hour."""
    n_epochs = 60 * EPOCHS_PER_MIN
    out = {}
    for f in (0.01, 0.02, 0.05):
        for name, prm in POLICIES.items():
            k = MC.benign_kill_times(prm, f, n_trials, n_epochs, rng)
            ks = k[np.isfinite(k)] * SIM_EPOCH_S
            out[f"{name}@f={f}"] = {
                "p_kill_1min": float(np.mean(k <= EPOCHS_PER_MIN)),
                "p_kill_1h": float(np.mean(k <= n_epochs)),
                "median_kill_s": float(np.median(ks)) if len(ks) > n_trials / 2 else None,
                "curve_t_s": [float(t) for t in np.geomspace(1, 3600, 60)],
                "curve_p": [float(np.mean(k * SIM_EPOCH_S <= t)) for t in np.geomspace(1, 3600, 60)],
            }
    out["bound_1h_eir_p0=0.05"] = E.false_kill_bound(SIM_EIR, n_epochs)
    save("fig4", out)
    p = plt()
    fig, ax = p.subplots(figsize=(6, 3.6))
    colors = {"valkyrie": "C3", "eir_w1": "C0", "eir_w0.5": "C2"}
    for key, v in out.items():
        if not isinstance(v, dict) or "@f=0.02" in key:
            continue
        name, f = key.split("@f=")
        ax.plot(v["curve_t_s"], v["curve_p"], color=colors[name],
                ls="-" if f == "0.05" else "--", label=f"{name}, FPR {float(f):.0%}")
    ax.set_xscale("log")
    ax.set_xlabel("benign runtime (s)")
    ax.set_ylabel("P(falsely terminated)")
    ax.legend(fontsize=7)
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig4_benign_kill.png"), dpi=150)
    return out


# ------------------------------------------------------------------ RQ3: diverse batch

def exp_batch(n_jobs, rng):
    """Benign batch jobs with per-program FPR ~ Beta(0.8, 19.2) (mean 4%)."""
    fprs = rng.beta(0.8, 19.2, n_jobs)
    out = {"mean_fpr": float(fprs.mean()), "q_star": {}}
    for name, prm in POLICIES.items():
        if name != "valkyrie":
            out["q_star"][name] = E.q_star(prm)
        for secs in (60, 600):
            killed, slow = MC.benign_batch(prm, fprs, secs * int(1 / SIM_EPOCH_S), 5, rng)
            surv = slow[~killed & np.isfinite(slow)]
            r = {"killed_frac": float(killed.mean()),
                 "survivor_slowdown_pct": float((surv.mean() - 1) * 100) if len(surv) else None}
            if name != "valkyrie":
                qs = E.q_star(prm)
                r["killed_with_fpr_above_qstar"] = float(np.mean(fprs[killed] > qs)) if killed.any() else None
                r["jobs_with_fpr_above_qstar"] = float(np.mean(fprs > qs))
            out[f"{name}@{secs}s"] = r
    save("batch", out)
    return out


# ------------------------------------------------------------------ RQ4 / W2: Fig. 5

def exp_fig5(n_trials, rng):
    n_epochs = 10 * EPOCHS_PER_MIN
    Ls = [1, 2, 5, 10, 20, 50, 100]
    variants = {
        "Valkyrie, per-PID": (SIM_VALKYRIE, False),
        "Valkyrie policy, lineage": (SIM_VALKYRIE, True),
        "EIR policy, per-PID": (SIM_EIR, False),
        "EIR (lineage)": (SIM_EIR, True),
    }
    out = {"L": Ls}
    for name, (prm, lin) in variants.items():
        out[name] = [float(MC.pid_hop(prm, L, lin, 0.9, n_trials, n_epochs, rng).mean()) for L in Ls]
    save("fig5", out)
    p = plt()
    fig, ax = p.subplots(figsize=(6, 3.6))
    for name, mk in zip(list(variants), ["o-", "s--", "^-", "d--"]):
        ax.plot(Ls, out[name], mk, label=name)
    ax.set_xscale("log")
    ax.set_xlabel("worker lifetime L (epochs)")
    ax.set_ylabel("attack work (fraction of unthrottled)")
    ax.set_ylim(-0.02, 1.02)
    ax.legend(fontsize=7)
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig5_pid_hop.png"), dpi=150)
    return out


# ------------------------------------------------------------------ RQ4: duty-cycling attacker

def exp_duty(n_trials, rng):
    n_epochs = 10 * EPOCHS_PER_MIN
    # fine grid at low duty cycles, where the best evasion lives
    rs = sorted({round(x, 3) for x in list(np.linspace(0.01, 0.2, 20)) + list(np.linspace(0.25, 1.0, 16))})
    out = {"r": rs}
    for name, prm in POLICIES.items():
        works, kills = [], []
        for r in rs:
            w, k = MC.duty_cycle(prm, r, 0.9, 0.05, n_trials, n_epochs, rng)
            works.append(float(w.mean()))
            kills.append(float(k))
        i = int(np.argmax(works))
        out[name] = {"work": works, "killed": kills, "best_evasion_work": works[i], "best_r": rs[i]}
        if name != "valkyrie":
            out[name]["r_star"] = E.r_star(prm)
    save("duty", out)
    p = plt()
    fig, ax = p.subplots(figsize=(6, 3.6))
    for name in POLICIES:
        ax.plot(rs, out[name]["work"], "o-", ms=3, label=name)
    for name in ("eir_w1", "eir_w0.5"):
        ax.axvline(out[name]["r_star"], ls=":", color="grey")
    ax.set_xlabel("attacker duty cycle r")
    ax.set_ylabel("attack work (fraction of always-on, unthrottled)")
    ax.legend(fontsize=7)
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig_duty.png"), dpi=150)
    return out


# ------------------------------------------------------------------ RQ5: Fig. 6 trade-off

def exp_fig6(n_trials, rng):
    n_benign = 10 * EPOCHS_PER_MIN
    out = {"valkyrie": [], "eir": []}
    for n_star in (5, 10, 20, 50, 100, 200, 400):
        prm = SIM_VALKYRIE.with_(n_star=n_star)
        work, _ = MC.attack_until_kill(prm, 0.9, n_trials, 20000, rng)
        kb = MC.benign_kill_times(prm, 0.02, n_trials, n_benign, rng)
        out["valkyrie"].append({"N*": n_star, "attack_progress": float(work.mean()),
                                "p_benign_kill_10min": float(np.isfinite(kb).mean())})
    for e in range(2, 11):
        prm = SIM_EIR.with_(arl0=10.0 ** e, n_min=1)
        work, _ = MC.attack_until_kill(prm, 0.9, n_trials, 20000, rng)
        kb = MC.benign_kill_times(prm, 0.02, n_trials, n_benign, rng)
        out["eir"].append({"ARL0": 10.0 ** e, "attack_progress": float(work.mean()),
                           "p_benign_kill_10min": float(np.isfinite(kb).mean())})
    save("fig6", out)
    p = plt()
    fig, ax = p.subplots(figsize=(6, 3.6))
    for name, key, mk in (("Valkyrie (vary N*)", "valkyrie", "o-"), ("EIR (vary ARL0)", "eir", "s-")):
        xs = [r["attack_progress"] for r in out[key]]
        ys = [r["p_benign_kill_10min"] for r in out[key]]
        ax.plot(xs, ys, mk, label=name)
        for r, x, y in zip(out[key], xs, ys):
            lab = f"N*={r['N*']}" if key == "valkyrie" else f"1e{int(round(math.log10(r['ARL0'])))}"
            ax.annotate(lab, (x, y), fontsize=6, xytext=(3, 3), textcoords="offset points")
    ax.set_xscale("log", base=2)
    ax.set_xlabel("attack progress before termination (epoch-equiv.)")
    ax.set_ylabel("P(benign killed within 10 min), FPR 2%")
    ax.legend(fontsize=7)
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig6_tradeoff.png"), dpi=150)
    return out


# ------------------------------------------------------------------ Theorem 1 check

def exp_arl(n_trials, rng):
    out = []
    for w in (1.0, 0.5):
        for e in (2, 3, 4):
            prm = SIM_EIR.with_(w=w, arl0=10.0 ** e, n_min=1)
            cap = 20 * 10 ** e
            k = MC.benign_kill_times(prm, prm.p0, n_trials, cap, rng)
            censored = float(np.mean(~np.isfinite(k)))
            emp = float(np.mean(np.where(np.isfinite(k), k, cap)))  # censored -> lower bound
            out.append({"w": w, "ARL0": 10.0 ** e, "bound": math.exp(E.theta_star(prm) * E.threshold(prm)),
                        "empirical_mean_run_length_lower_bound": emp, "censored_frac": censored,
                        "respects_bound": emp >= 10.0 ** e})
    save("arl", out)
    return out


EXPERIMENTS = {"fig4": exp_fig4, "batch": exp_batch, "fig5": exp_fig5, "duty": exp_duty,
               "fig6": exp_fig6, "arl": exp_arl}
FULL_N = {"fig4": 2000, "batch": 3000, "fig5": 400, "duty": 400, "fig6": 2000, "arl": 1000}
QUICK_N = {"fig4": 300, "batch": 500, "fig5": 100, "duty": 100, "fig6": 300, "arl": 200}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=2025)
    args = ap.parse_args()
    names = [n for n in args.only.split(",") if n] or list(EXPERIMENTS)
    sizes = QUICK_N if args.quick else FULL_N
    for n in names:
        rng = np.random.default_rng([args.seed, list(EXPERIMENTS).index(n)])
        t0 = time.time()
        res = EXPERIMENTS[n](sizes[n], rng)
        print(f"== {n} ({sizes[n]} trials, {time.time() - t0:.1f}s)")
        print(json.dumps(res, indent=1, default=float)[:4000] if n != "fig4" else
              json.dumps({k: ({kk: vv for kk, vv in v.items() if not kk.startswith("curve")}
                              if isinstance(v, dict) else v) for k, v in res.items()}, indent=1))


if __name__ == "__main__":
    main()
