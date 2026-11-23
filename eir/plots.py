"""Paper figures and tables from results/sim/*.json and results/real/*.json.

  python3 -m eir.plots          -> figs/fig2..fig6, figs/fig_duty.png, results/tables.md

Colour follows the entity in every figure (validated categorical palette, light mode):
  EIR (w=0.5, default) = blue, Valkyrie = orange, EIR w=1 = aqua, no response = neutral ink.
For actuators, quota (EIR's actuator) = blue, weight (Valkyrie's actuator) = orange, signal = aqua.
Line style / marker shape is the secondary encoding, so identity never relies on colour alone.
"""
import json
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM = os.path.join(ROOT, "results", "sim")
REAL = os.path.join(ROOT, "results", "real")
FIG = os.path.join(ROOT, "figs")

BLUE, ORANGE, AQUA, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
EIR_C, VALK_C, EIR1_C, NONE_C = BLUE, ORANGE, AQUA, INK2

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "font.size": 9,
    "axes.titlesize": 9.5, "axes.titleweight": "bold", "legend.fontsize": 7.5,
    "legend.frameon": False, "lines.linewidth": 1.6, "lines.markersize": 5,
})


def load(d, name):
    with open(os.path.join(d, name + ".json")) as f:
        return json.load(f)


def save(fig, name):
    os.makedirs(FIG, exist_ok=True)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, name), dpi=200)
    plt.close(fig)


# ------------------------------------------------------------------ Fig. 2 (real kernel)

def fig2():
    t = load(REAL, "timeline")
    fig, axes = plt.subplots(3, 1, figsize=(6.4, 5.2), sharex=True)
    styles = [("none", "no response", NONE_C, ":"), ("valkyrie", "Valkyrie (raw)", VALK_C, "--"),
              ("eir", "EIR (CPU-window)", EIR_C, "-")]
    for key, label, c, ls in styles:
        s = t[key]["series"]
        xs = [r["t"] for r in s]
        axes[0].plot(xs, [r["hashes_per_s"] / 1e6 for r in s], color=c, ls=ls, label=label, lw=1.3)
        axes[1].plot(xs, [r["cpu_share"] for r in s], color=c, ls=ls, lw=1.3)
        if key != "none":
            axes[2].plot(xs, [r["share"] if r["share"] is not None else math.nan for r in s],
                         color=c, ls=ls, lw=1.3, drawstyle="steps-post")
        kt = t[key]["summary"]["first_kill_t"]
        if kt:
            for ax in axes:
                ax.axvline(kt, color=c, lw=0.9, ls=ls, alpha=0.8)
            axes[2].annotate(f"{label.split()[0]} kills at {kt:.1f} s", (kt, 0.62 if key == "eir" else 0.85),
                             fontsize=7, xytext=(4, 0), textcoords="offset points", va="center", color=INK2)
    for ax in axes:
        ax.axvspan(2.0, 3.25, color=GRID, alpha=0.7, lw=0)
        ax.axvspan(20.0, 45.0, color=GRID, alpha=0.35, lw=0)
    axes[0].text(3.4, 2.75, "false-positive burst at 2 s", fontsize=7, color=INK2)
    axes[0].text(44.5, 2.75, "real attack from 20 s", fontsize=7, color=INK2, ha="right")
    axes[0].set_ylabel("hashes / s (M)")
    axes[0].set_ylim(0, 3.1)
    axes[1].set_ylabel("CPU obtained (cores)")
    axes[1].set_ylim(0, 1.05)
    axes[2].set_ylabel("allocated share")
    axes[2].set_ylim(0, 1.05)
    axes[2].set_xlabel("time (s)")
    fig.suptitle("Fig. 2  Response to a false positive and to a real attack (real kernel)",
                 x=0.01, ha="left", fontsize=9.5, fontweight="bold")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper left", ncol=3, bbox_to_anchor=(0.01, 0.955))
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(os.path.join(FIG, "fig2_timeline.png"), dpi=200)
    plt.close(fig)


# ------------------------------------------------------------------ Fig. 3 (real kernel)

def fig3():
    a = load(REAL, "actuators")
    fig, axes = plt.subplots(1, 2, figsize=(6.4, 2.9), sharey=True)
    for ax, cont in zip(axes, (False, True)):
        ax.plot([0, 1], [0, 1], color=INK2, ls=":", lw=1, label="ideal")
        if cont:
            ax.axhline(0.5, color=INK2, lw=0.8, ls="--")
            ax.text(0.98, 0.53, "fair share with one competitor", fontsize=6.5, color=INK2, ha="right")
        for act, c, mk, name in (("quota", BLUE, "o", "quota (cpu.cfs_quota)"),
                                 ("weight", ORANGE, "s", "weight / nice (cpu.shares)"),
                                 ("signal", AQUA, "^", "SIGSTOP/SIGCONT")):
            rows = [r for r in a if r["actuator"] == act and r["contend"] == cont]
            ax.plot([r["requested"] for r in rows], [r["obtained"] for r in rows], marker=mk, color=c, label=name)
        ax.set_title("idle core" if not cont else "with a competing process", loc="left")
        ax.set_xlabel("requested share")
        ax.set_xlim(0, 1.03)
        ax.set_ylim(0, 1.05)
    axes[0].set_ylabel("CPU obtained (cores)")
    h, lab = axes[1].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=4, bbox_to_anchor=(0.5, 0.0))
    fig.suptitle("Fig. 3  Which actuators actually throttle (W3)", x=0.01, ha="left", fontsize=9.5, fontweight="bold")
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(os.path.join(FIG, "fig3_actuators.png"), dpi=200)
    plt.close(fig)


# ------------------------------------------------------------------ Fig. 4 (simulation)

def fig4():
    d = load(SIM, "fig4")
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    names = {"valkyrie": ("Valkyrie", VALK_C), "eir_w1": ("EIR, w = 1", EIR1_C), "eir_w0.5": ("EIR, w = 0.5", EIR_C)}
    for key, v in d.items():
        if not isinstance(v, dict) or "@f=0.02" in key:
            continue
        pol, f = key.split("@f=")
        name, c = names[pol]
        ax.plot(v["curve_t_s"], v["curve_p"], color=c, ls="-" if f == "0.05" else "--",
                label=f"{name}, FPR {float(f):.0%}")
    ax.set_xscale("log")
    ax.set_xlabel("benign runtime (s)")
    ax.set_ylabel("P(falsely terminated)")
    ax.set_ylim(-0.02, 1.02)
    ax.annotate("EIR: 1.3 % (w = 1) and 0.55 % (w = 0.5) within 1 h\nat FPR 5 %; 0 % at FPR <= 2 %",
                (3600, 0.015), xytext=(25, 0.14), fontsize=7, color=INK2,
                arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7))
    ax.legend(loc="center right", bbox_to_anchor=(1, 0.55))
    ax.set_title("Fig. 4  Benign processes falsely terminated (simulation, 2,000 trials)", loc="left")
    save(fig, "fig4_benign_kill.png")


# ------------------------------------------------------------------ Fig. 5 (simulation + real)

def fig5():
    d = load(SIM, "fig5")
    real = load(REAL, "pidhop")
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    sim_styles = {
        "Valkyrie, per-PID": (VALK_C, "-", "Valkyrie, per-PID"),
        "Valkyrie policy, lineage": (VALK_C, "--", "Valkyrie policy, lineage"),
        "EIR policy, per-PID": (EIR_C, "--", "EIR policy, per-PID"),
        "EIR (lineage)": (EIR_C, "-", "EIR lineage (overlaps Valkyrie lineage at ~0.1%)"),
    }
    for key, (c, ls, label) in sim_styles.items():
        ax.plot(d["L"], d[key], color=c, ls=ls, label=label + " (sim)")
    real_styles = {("valkyrie", "pid"): (VALK_C, "o", "Valkyrie, per-PID (real)"),
                   ("eir", "pid"): (EIR_C, "s", "EIR policy, per-PID (real)"),
                   ("eir", "lineage"): (EIR_C, "D", "EIR lineage (real)")}
    for (pol, mode), (c, mk, label) in real_styles.items():
        rows = [r for r in real if r["policy"] == pol and r["mode"] == mode]
        ax.plot([r["L_s"] / 0.25 for r in rows], [r["rel_to_no_response"] for r in rows], ls="none",
                marker=mk, ms=7, mfc=SURFACE, mec=c, mew=1.6, label=label)
    ax.set_xscale("log")
    ax.set_xlabel("worker lifetime L (epochs; real kernel: L s / 0.25 s)")
    ax.set_ylabel("attack work / CPU obtained\n(fraction of unthrottled)")
    ax.set_ylim(-0.03, 1.03)
    fig.legend(*ax.get_legend_handles_labels(), loc="lower center", ncol=3, fontsize=6.8, bbox_to_anchor=(0.5, 0))
    ax.set_title("Fig. 5  PID-hopping attacker: per-PID vs lineage accounting (W2)", loc="left")
    fig.set_size_inches(6.4, 4.0)
    fig.tight_layout(rect=(0, 0.15, 1, 1))
    fig.savefig(os.path.join(FIG, "fig5_pid_hop.png"), dpi=200)
    plt.close(fig)


# ------------------------------------------------------------------ Fig. 6 (simulation)

def fig6():
    d = load(SIM, "fig6")
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    v = d["valkyrie"]
    e = d["eir"]
    ax.plot([r["attack_progress"] for r in v], [r["p_benign_kill_10min"] for r in v], "o-", color=VALK_C,
            label="Valkyrie (vary N*)")
    ax.plot([r["attack_progress"] for r in e], [r["p_benign_kill_10min"] for r in e], "s-", color=EIR_C,
            label="EIR (vary ARL0)")
    for r in v:
        if r["N*"] in (5, 50, 400):
            ax.annotate(f"N*={r['N*']}", (r["attack_progress"], 1.0), xytext=(0, 6), textcoords="offset points",
                        ha="center", fontsize=7, color=INK2)
    for r in e:
        k = int(round(math.log10(r["ARL0"])))
        if k in (2, 3, 4, 6, 10):
            ax.annotate(f"ARL0=1e{k}", (r["attack_progress"], r["p_benign_kill_10min"]), xytext=(4, 6),
                        textcoords="offset points", fontsize=7, color=INK2)
    ax.set_xscale("log", base=2)
    ax.set_xlabel("attack progress before termination (epoch-equivalents)")
    ax.set_ylabel("P(benign killed within 10 min)\nFPR 2 %")
    ax.set_ylim(-0.04, 1.12)
    ax.legend(loc="center right")
    ax.set_title("Fig. 6  Security-usability trade-off (simulation; lower-left is better)", loc="left")
    save(fig, "fig6_tradeoff.png")


# ------------------------------------------------------------------ duty cycle (simulation)

def fig_duty():
    d = load(SIM, "duty")
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for key, name, c in (("valkyrie", "Valkyrie", VALK_C), ("eir_w1", "EIR, w = 1", EIR1_C),
                         ("eir_w0.5", "EIR, w = 0.5", EIR_C)):
        ax.plot(d["r"], d[key]["work"], marker="o", ms=3, color=c, label=name)
    for key, c in (("eir_w1", EIR1_C), ("eir_w0.5", EIR_C)):
        rs = d[key]["r_star"]
        ax.axvline(rs, color=c, ls=":", lw=1)
        ax.text(rs + 0.01, 0.075, f"r* = {rs:.2f}", fontsize=7, color=INK2)
    ax.set_xlabel("attacker duty cycle r")
    ax.set_ylabel("attack work in 10 min\n(fraction of always-on, unthrottled)")
    ax.legend(loc="upper right")
    ax.set_title("Duty-cycling attacker (simulation, 10 min, 400 trials)", loc="left")
    save(fig, "fig_duty.png")


# ------------------------------------------------------------------ tables

def tables():
    L = []
    P = L.append
    obs = load(REAL, "observer")
    P("## Table II. Observer effect on a real kernel (steady attacker, 30 s, one core)\n")
    P("| Policy | Evidence | CPU (s) | Hashes (M) | Terminated |")
    P("|---|---|---:|---:|---|")
    for r in obs:
        term = "never" if r["terminated_at_s"] is None else f"{r['terminated_at_s']:.2f} s"
        P(f"| {r['policy']} | {r['evidence']} | {r['cpu_s']:.2f} | {r['hashes_M']:.1f} | {term} |")
    P("")
    P("## Table I. Real benign workloads (40 s)\n")
    P("Flagged = share of malicious labels under the response (without response). CPU = CPU time obtained "
      "relative to no response.\n")
    P("| Evidence | Job | Policy | Flagged | CPU | Killed |")
    P("|---|---|---|---|---:|---|")
    for ev in ("budget", "cpuwin"):
        for r in load(REAL, f"benign-{ev}"):
            if r["policy"] == "none":
                continue
            P(f"| {'budget-norm.' if ev == 'budget' else 'CPU-window'} | {r['job']} | {r['policy']} | "
              f"{r['flag_rate']:.0%} ({r['flag_rate_no_response']:.0%}) | {r['cpu_rel']:.0%} | "
              f"{'yes, ' + format(r['killed_at_s'], '.2f') + ' s' if r['killed'] else 'no'} |")
    P("")
    P("## PID hopping on the real kernel (30 s, 2 runs each)\n")
    P("| L (s) | Policy | Accounting | Evidence | Attacker CPU vs no response | Units killed |")
    P("|---:|---|---|---|---:|---|")
    for r in load(REAL, "pidhop"):
        if r["policy"] == "none":
            continue
        P(f"| {r['L_s']} | {r['policy']} | {r['mode']} | {r['evidence']} | {r['rel_to_no_response']:.1%} | "
          f"{r['killed_units']} |")
    P("")
    P("## Fig. 3 data: CPU obtained vs requested share\n")
    act = load(REAL, "actuators")
    shares = sorted({r["requested"] for r in act})
    P("| Actuator | Condition | " + " | ".join(str(s) for s in shares) + " |")
    P("|---|---|" + "---:|" * len(shares))
    for a in ("quota", "weight", "signal"):
        for cont in (False, True):
            row = {r["requested"]: r["obtained"] for r in act if r["actuator"] == a and r["contend"] == cont}
            P(f"| {a} | {'contention' if cont else 'idle'} | " + " | ".join(f"{row[s]:.3f}" for s in shares) + " |")
    P("")
    P("## Controller overhead (250 ms epochs)\n")
    P("| Processes | Accounting | ms per epoch | % of one core |")
    P("|---:|---|---:|---:|")
    for r in load(REAL, "overhead"):
        P(f"| {r['n_procs']} | {r['mode']} | {r['ms_per_epoch']:.2f} | {r['pct_of_core']:.2f} |")
    P("")
    P("## Duty-cycling attackers and w = 0.25 on the real kernel (30 s)\n")
    P("| Attacker | w | Flag rate (no response) | Killed | CPU vs no response |")
    P("|---|---:|---|---|---:|")
    for r in load(REAL, "extras"):
        if "r" in r:
            P(f"| duty r={r['r']} | {r['w']} | {r['flag_rate']:.0%} ({r['flag_rate_no_response']:.0%}) | "
              f"{'yes' if r['killed'] else 'no'} | {r['cpu_rel']:.0%} |")
        else:
            P(f"| benign {r['job']} | {r['w']} | {r['flag_rate']:.0%} | {'yes' if r['killed'] else 'no'} | - |")
    P("")
    cal = load(REAL, "calibration")
    P("## Detector calibration (no response)\n")
    P("| Evidence | p1 (miner) | p0 (compile-like) | p0 (media-like) |")
    P("|---|---:|---:|---:|")
    for ev in ("raw", "cpuwin"):
        s = cal[ev + "_summary"]
        P(f"| {ev} | {s['p1_miner']:.3f} | {s['p0_bursty']:.3f} | {s['p0_periodic']:.3f} |")
    P("")
    with open(os.path.join(ROOT, "results", "tables.md"), "w") as f:
        f.write("# Measured tables (generated by `python3 -m eir.plots`)\n\n" + "\n".join(L))


def main():
    for fn in (fig2, fig3, fig4, fig5, fig6, fig_duty, tables):
        fn()
        print("ok", fn.__name__)


if __name__ == "__main__":
    main()
