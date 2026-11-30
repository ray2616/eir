"""Camera-ready figures for the IEEE paper, from the same results as eir/plots.py.

  python paper/make_figures.py        -> paper/figs/fig1..fig8 (PNG, 600 dpi)

Differences from eir/plots.py: IEEE column width (3.45 in), Times 8 pt, white background,
no in-figure titles (the captions live in the paper). Colour follows the entity as before
(EIR = blue, Valkyrie = orange, EIR w=1 = aqua, no response = grey) and every series also
has its own line style or marker, so the figures stay readable in greyscale print.
Fig. 8 is a cropped screenshot of the live monitor (paper/figs/monitor_raw.png).
"""
import json
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "results", "sim")
REAL = os.path.join(ROOT, "results", "real")
OUT = os.path.join(HERE, "figs")

BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, GRID = "#111111", "#4d4d4d", "#e2e2e2"
EIR_C, VALK_C, EIR1_C, NONE_C = BLUE, ORANGE, AQUA, "#7a7a7a"
COL = 3.45  # IEEE column width (in)

plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Times New Roman", "Times", "STIXGeneral"],
    "mathtext.fontset": "stix", "font.size": 8, "axes.labelsize": 8, "xtick.labelsize": 7,
    "ytick.labelsize": 7, "legend.fontsize": 6.8, "legend.frameon": False,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "xtick.major.size": 2.5, "ytick.major.size": 2.5, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.5, "axes.spines.top": False, "axes.spines.right": False,
    "lines.linewidth": 1.1, "lines.markersize": 3.5, "figure.facecolor": "white",
    "axes.facecolor": "white", "savefig.facecolor": "white",
})


def load(d, name):
    with open(os.path.join(d, name + ".json")) as f:
        return json.load(f)


def save(fig, name, **kw):
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(os.path.join(OUT, name), dpi=600, **kw)
    plt.close(fig)


# ------------------------------------------------------------------ Fig. 1: architecture

def fig1():
    fig = plt.figure(figsize=(COL, 2.25))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 66)
    ax.axis("off")
    new = "#dbe8f8"   # shaded: changed by EIR relative to Valkyrie

    def box(x, y, w, h, title, body, shaded=True):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2",
                                    fc=new if shaded else "white", ec=INK2, lw=0.7))
        ax.text(x + w / 2, y + h - 2.6, title, ha="center", va="top", fontsize=7.4, weight="bold")
        ax.text(x + w / 2, y + h - 8.2, body, ha="center", va="top", fontsize=6.6, linespacing=1.25)

    def arrow(p, q, text=None, tx=0, ty=0, rad=0.0, ha="left"):
        ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=7, lw=0.7, color=INK,
                                     connectionstyle=f"arc3,rad={rad}"))
        if text:
            ax.text((p[0] + q[0]) / 2 + tx, (p[1] + q[1]) / 2 + ty, text, fontsize=6.2, color=INK2,
                    ha=ha, va="center", linespacing=1.15)

    L0, LW, R0, RW = 9, 40, 58, 40          # left and right box columns
    box(L0, 48, LW, 16, "Process lineage (cgroup)", "root + forked children;\nchildren inherit the unit")
    box(R0, 48, RW, 16, "CPU-time windows", "one label per $\\omega$ CPU-s;\nCPU-weighted blocking")
    box(R0, 25, RW, 16, "Any per-work detector $D$", "label $d_i \\in \\{0,1\\}$\n(here: no voluntary block)",
        shaded=False)
    box(L0, 25, LW, 16, "Weighted CUSUM", "$S_i=\\max(0,S_{i-1}+\\lambda(d_i))$\n$\\lambda(1)=a,\\ \\lambda(0)=wb$")
    box(L0, 1, LW, 18, "Throttle curve", "$s(S)=r_{min}+(1-r_{min})$\n$\\times(1-\\min(1,S/h))^{\\kappa}$")
    box(R0, 1, RW, 18, "Offline design", "calibrate $p_1, p_0$;\nchoose $ARL_0, w$;\n$h=\\ln ARL_0/\\theta^*$",
        shaded=False)
    mid = (L0 + LW + R0) / 2
    arrow((L0 + LW + 0.8, 56), (R0 - 0.8, 56), "$\\Delta u, \\Delta v$", ty=-4.0, ha="center")
    arrow((R0 + RW / 2, 47.4), (R0 + RW / 2, 41.6))
    arrow((R0 - 0.8, 33), (L0 + LW + 0.8, 33), "$d_i$", ty=3.4, ha="center")
    cx = L0 + LW / 2
    arrow((cx, 24.4), (cx, 19.6), "$S_i$", tx=-1.2, ha="right")
    arrow((R0 - 0.8, 10), (L0 + LW + 0.8, 10), "$h$", ty=3.4, ha="center")
    # feedback: the quota is written back to the lineage's cgroup
    fx = 3.2
    ax.plot([L0 - 0.6, fx, fx], [10, 10, 56], color=BLUE, lw=0.8)
    ax.add_patch(FancyArrowPatch((fx, 56), (L0 - 0.6, 56), arrowstyle="-|>", mutation_scale=7, lw=0.8,
                                 color=BLUE))
    ax.text(fx - 1.0, 33, "cpu quota $\\lfloor s\\,c\\,P \\rfloor$", rotation=90, fontsize=6.2, color=BLUE,
            ha="right", va="center")
    ax.text(cx + 1.6, 22.0, "kill lineage if $S_i \\geq h$ and $n \\geq n_{min}$", fontsize=6.2,
            color=ORANGE, ha="left", va="center")
    del mid
    save(fig, "fig1_architecture.png", bbox_inches="tight", pad_inches=0.03)


# ------------------------------------------------------------------ Fig. 2: timeline (real)

def fig2():
    t = load(REAL, "timeline")
    fig, axes = plt.subplots(3, 1, figsize=(COL, 2.85), sharex=True)
    styles = [("none", "no response", NONE_C, ":"), ("valkyrie", "Valkyrie (raw)", VALK_C, "--"),
              ("eir", "EIR (CPU-window)", EIR_C, "-")]
    for key, label, c, ls in styles:
        s = t[key]["series"]
        xs = [r["t"] for r in s]
        axes[0].plot(xs, [r["hashes_per_s"] / 1e6 for r in s], color=c, ls=ls, label=label, lw=0.9)
        axes[1].plot(xs, [r["cpu_share"] for r in s], color=c, ls=ls, lw=0.9)
        if key != "none":
            axes[2].plot(xs, [r["share"] if r["share"] is not None else math.nan for r in s],
                         color=c, ls=ls, lw=0.9, drawstyle="steps-post")
        kt = t[key]["summary"]["first_kill_t"]
        if kt:
            for ax in axes:
                ax.axvline(kt, color=c, lw=0.7, ls=ls)
            axes[2].annotate(f"{label.split()[0]} kills, {kt:.1f} s", (kt, 0.55 if key == "eir" else 0.85),
                             fontsize=6.3, xytext=(3, 0), textcoords="offset points", va="center", color=INK2)
    for ax in axes:
        ax.axvspan(2.0, 3.25, color="#cfcfcf", alpha=0.6, lw=0)
        ax.axvspan(20.0, 45.0, color="#f3d9cf", alpha=0.45, lw=0)
    axes[0].text(3.5, 2.7, "false-positive burst", fontsize=6.3, color=INK2)
    axes[0].text(44.6, 2.7, "attack from 20 s", fontsize=6.3, color=INK2, ha="right")
    axes[0].set_ylabel("hashes/s (M)")
    axes[0].set_ylim(0, 3.1)
    axes[1].set_ylabel("CPU (cores)")
    axes[1].set_ylim(0, 1.05)
    axes[2].set_ylabel("allocated share")
    axes[2].set_ylim(0, 1.05)
    axes[2].set_xlabel("time (s)")
    axes[2].set_xlim(0, 45)
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=3, bbox_to_anchor=(0.55, 1.0), handlelength=2.2)
    fig.tight_layout(rect=(0, 0, 1, 0.94), h_pad=0.3)
    save(fig, "fig2_timeline.png")


# ------------------------------------------------------------------ Fig. 4: benign kills (sim)

def fig4():
    d = load(SIM, "fig4")
    fig, ax = plt.subplots(figsize=(COL, 2.1))
    names = {"valkyrie": ("Valkyrie", VALK_C), "eir_w1": ("EIR, $w$=1", EIR1_C), "eir_w0.5": ("EIR, $w$=0.5", EIR_C)}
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
    ax.annotate("EIR at 1 h, FPR 5%:\n1.3% ($w$=1), 0.55% ($w$=0.5)", (3600, 0.015), xytext=(20, 0.2),
                fontsize=6.3, color=INK2, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.5))
    ax.legend(loc="center right", bbox_to_anchor=(1.0, 0.6))
    fig.tight_layout()
    save(fig, "fig4_benign_kill.png")


# ------------------------------------------------------------------ Fig. 5: PID hopping

def fig5():
    d = load(SIM, "fig5")
    real = load(REAL, "pidhop")
    fig, ax = plt.subplots(figsize=(COL, 2.5))
    sim_styles = {
        "Valkyrie, per-PID": (VALK_C, "-", "Valkyrie, per-PID"),
        "Valkyrie policy, lineage": (VALK_C, "--", "Valkyrie, lineage"),
        "EIR policy, per-PID": (EIR_C, "--", "EIR policy, per-PID"),
        "EIR (lineage)": (EIR_C, "-", "EIR, lineage"),
    }
    for key, (c, ls, label) in sim_styles.items():
        ax.plot(d["L"], d[key], color=c, ls=ls, label=label + " (sim)")
    real_styles = {("valkyrie", "pid"): (VALK_C, "o", "Valkyrie, per-PID (real)"),
                   ("eir", "pid"): (EIR_C, "s", "EIR policy, per-PID (real)"),
                   ("eir", "lineage"): (EIR_C, "D", "EIR, lineage (real)")}
    for (pol, mode), (c, mk, label) in real_styles.items():
        rows = [r for r in real if r["policy"] == pol and r["mode"] == mode]
        ax.plot([r["L_s"] / 0.25 for r in rows], [r["rel_to_no_response"] for r in rows], ls="none",
                marker=mk, ms=4.5, mfc="white", mec=c, mew=1.0, label=label)
    ax.set_xscale("log")
    ax.set_xlabel("worker lifetime $L$ (epochs)")
    ax.set_ylabel("attacker progress\n(fraction of unthrottled)")
    ax.set_ylim(-0.03, 1.03)
    fig.legend(*ax.get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.5, 0.0),
               columnspacing=0.8, handlelength=2.0)
    fig.tight_layout(rect=(0, 0.25, 1, 1))
    save(fig, "fig5_pid_hop.png")


# ------------------------------------------------------------------ Fig. 6: trade-off (sim)

def fig6():
    d = load(SIM, "fig6")
    fig, ax = plt.subplots(figsize=(COL, 2.1))
    v, e = d["valkyrie"], d["eir"]
    ax.plot([r["attack_progress"] for r in v], [r["p_benign_kill_10min"] for r in v], "o-", color=VALK_C,
            label="Valkyrie (vary $N^*$)")
    ax.plot([r["attack_progress"] for r in e], [r["p_benign_kill_10min"] for r in e], "s--", color=EIR_C,
            label="EIR (vary $ARL_0$)")
    for r in v:
        if r["N*"] in (5, 400):
            ax.annotate(f"$N^*$={r['N*']}", (r["attack_progress"], 1.0), xytext=(0, 5),
                        textcoords="offset points", ha="center", fontsize=6.2, color=INK2)
    for r in e:
        k = int(round(math.log10(r["ARL0"])))
        if k in (2, 3, 5, 10):
            ax.annotate(f"$10^{{{k}}}$", (r["attack_progress"], r["p_benign_kill_10min"]), xytext=(3, 5),
                        textcoords="offset points", fontsize=6.2, color=INK2)
    ax.set_xscale("log", base=2)
    ax.set_xlabel("attack progress before termination (epoch-equivalents)")
    ax.set_ylabel("P(benign killed in 10 min)")
    ax.set_ylim(-0.05, 1.15)
    ax.legend(loc="center right")
    fig.tight_layout()
    save(fig, "fig6_tradeoff.png")


# ------------------------------------------------------------------ Fig. 8: live monitor

def fig8():
    from PIL import Image
    src = os.path.join(OUT, "monitor_raw.png")
    if not os.path.exists(src):
        print("skip fig8: no monitor_raw.png")
        return
    im = Image.open(src).convert("RGB")
    w, h = im.size
    im.crop((0, 0, w, min(h, int(h * 0.975)))).save(os.path.join(OUT, "fig8_monitor.png"), dpi=(400, 400))


def main():
    for fn in (fig1, fig2, fig4, fig5, fig6, fig8):
        fn()
        print("ok", fn.__name__)


if __name__ == "__main__":
    main()
