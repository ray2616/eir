# EIR: Evasion-Resilient, Evidence-Driven Post-Detection Throttling

A research prototype and simulator for the EIR paper (*EIR: Evasion-Resilient,
Evidence-Driven Post-Detection Throttling for Time-Progressive Attacks*). It reproduces the draft's
evaluation against the Valkyrie baseline (Singh & Rebeiro, DSN 2025).

- **Simulator:** vectorised Monte-Carlo of Valkyrie and EIR. Reproduces Fig. 4, Fig. 5 (lines),
  Fig. 6, the diverse-batch experiment, the duty-cycle bound, and an empirical check of Theorem 1.
- **Real-kernel prototype:** a Python controller using cgroup-v1 quotas, lineage cgroups and per-process
  sampling on Linux 5.15 (WSL2). Reproduces Fig. 2, Fig. 3, Table I, Table II, the PID-hopping
  markers of Fig. 5, the duty-cycle attackers and the controller overhead.
- **Live process monitor:** a dashboard that runs the same EIR controller continuously over every
  process on the host, colour-codes each one as benign / suspicious / likely malicious / terminated,
  and lets you launch attack and benign workloads or contain a running process (§8).
- **47 unit tests:** the math acceptance values from the draft, simulator ≡ reference state
  machines, the detector evidence modes, and the monitor (verdicts, HTTP guards, a real-kernel run).

> **Status: research prototype.** It runs on Linux (or WSL2 on Windows) as root and needs the
> **cgroup v1** `cpu`, `cpuacct` and `freezer` controllers. It is not end-user security software: the
> detector is a simple CPU-utilisation/blocking detector and the attacks are SHA-256 stand-ins, not real malware.

## Quick start

**Requirements**

| Part | Platform | Needs |
|---|---|---|
| Maths core, simulator, and their tests (`test_math`, `test_sim`, `test_detector`) | any OS, Python 3.10+ | `pip install -r requirements.txt` |
| Real-kernel prototype and live monitor (`eir/kernel`, `eir/monitor`) | Linux or WSL2, **root** | cgroup v1 `cpu`, `cpuacct`, `freezer` mounted under `/sys/fs/cgroup` (standard library only) |

Most distributions booted natively now use cgroup v2 only; the prototype was developed and measured on
WSL2 (Ubuntu 24.04, kernel 5.15), whose hybrid hierarchy keeps the cgroup v1 CPU controller. Check a
machine with `sudo python3 scripts/probe_cgroups.py`.

**Run it** (from the repository root, on Linux or inside WSL2):

```bash
pip install -r requirements.txt
python3 -m unittest tests.test_math tests.test_sim tests.test_detector   # any OS
sudo python3 -m unittest discover -s tests -t .   # all 47 tests (Linux/WSL2, root)
sudo python3 -m eir.monitor                       # live dashboard on http://localhost:8765
```

On Windows, run the same commands inside a WSL2 distro, for example
`wsl -d <distro> -u root -- bash -c "cd /mnt/c/path/to/repo && python3 -m eir.monitor"`,
then open http://localhost:8765 in a Windows browser.

---

## 1. What EIR changes, and why

| Valkyrie weakness | EIR mechanism | Where in the code |
|---|---|---|
| **W1:** after N\* measurements, a *single* malicious label kills, so long-running benign jobs eventually die | One-sided weighted **CUSUM** over detector log-likelihood ratios. Threshold `h = ln(ARL0)/θ*` gives `ARL0 ≥ e^{θ*h}` (Theorem 1) | `eir/core/eir.py` |
| **W2:** state is per PID, so a PID-hopping attacker is never terminable | **Lineage accountability:** one cgroup per flagged lineage. Children inherit it, and the whole tree is killed | `eir/kernel/cgroups.py`, `controller.py` |
| **W3:** weights/nice do nothing on an idle core | **Hard quota** (`cpu.cfs_quota_us`) from the throttle curve `s = r_min + (1−r_min)(1−min(1,S/h))^κ` | `eir/kernel/actuators.py` |
| **W4:** throttling lowers the observed features, so the attack looks benign | **CPU-time-indexed evidence:** one label per ω CPU-seconds (Proposition 2). Blocking is **attributed per process, weighted by CPU** (see §4, finding 10) | `eir/kernel/detector.py` |

Core math (checked by `tests/test_math.py`): `a = ln(p1/p0)`, `b = ln((1−p1)/(1−p0))`,
`S ← max(0, S + (d ? a : w·b))`. θ\* solves `p0·e^{θa} + (1−p0)·e^{θwb} = 1`.
`q* = −wb/(a − wb)` and `r* = (q* − p0)/(p1 − p0)`.

## 2. Reproduce

Everything runs as root inside a WSL2 Ubuntu distro (ours is named `EirLab`: Ubuntu 24.04, kernel 5.15, Python 3.12,
numpy, matplotlib; hybrid cgroups with the cpu controller on v1). From PowerShell:

```powershell
wsl -d EirLab -u root -- bash -c "cd /mnt/c/path/to/repo && python3 -m unittest discover -s tests -t ."
```

```powershell
wsl -d EirLab -u root -- bash -c "cd /mnt/c/path/to/repo && python3 -m eir.sim.experiments"
```

```powershell
wsl -d EirLab -u root -- bash -c "cd /mnt/c/path/to/repo && bash scripts/run_phase4.sh"
```

```powershell
wsl -d EirLab -u root -- bash -c "cd /mnt/c/path/to/repo && python3 -m eir.plots && python3 scripts/summarize_real.py"
```

| Step | Time | Output |
|---|---|---|
| Unit tests | ~20 s (the monitor's real-kernel test runs ~15 s) | 47 tests |
| Simulation experiments | ~70 s | `results/sim/*.json` |
| Real-kernel experiments (5 groups in parallel on cores 2–11) | ~11 min | `results/real/*.json` |
| Figures and tables | a few s | `figs/*.png`, `results/tables.md` |

A single controller run, for example a miner under EIR with CPU-window evidence:

```powershell
wsl -d EirLab -u root -- bash -c "cd /mnt/c/path/to/repo && python3 -m eir.kernel.controller --workload miner --policy eir --evidence cpuwin --duration 20"
```

Other quick checks: `scripts/probe_cgroups.py` (is cgroup throttling available?) and `scripts/smoke_kernel.sh`
(8 end-to-end cases).

## 3. Results vs the draft

All measured tables are in [`results/tables.md`](results/tables.md), and the raw data in `results/`. Highlights:

| Experiment | Draft | Measured | |
|---|---|---|---|
| θ\*, h, r\* (sim setting); h, r\*, labels to kill (real setting) | 0.89, 15.6, 0.27; 12.3, 0.48, 9 = 2.25 CPU-s | identical | ✅ |
| W1 sim: Valkyrie kills a benign job within 1 min at FPR 1% | ≥ 99.7%, median 9.0 s | 99.65%, median 9.1 s | ✅ |
| W1 sim: EIR kills a benign job within 1 h at FPR 5% (w = 1 / 0.5) | 1.0% / 0.5% | 1.3% / 0.55% | ✅ |
| Diverse batch: Valkyrie kills / EIR kills / survivor slowdown | 93–99% / 1–6% / 1.8–3.2% | 93.5–99.1% / 1.0–5.9% / 1.8–3.2% | ✅ |
| PID hop sim: Valkyrie per-PID (L = 2) / lineage | 96% / ≈ 0.1% | 95.5% / 0.06–0.08% | ✅ |
| Fig. 6: benign kills for ARL0 ≥ 1e5 | none | none | ✅ |
| Fig. 3: weight on an idle core / quota accuracy | 1.00 core / ±0.01 | 0.99 / ±0.02 | ✅ |
| Fig. 3: weight under contention at 0.25 | 0.21 | 0.20 | ✅ |
| Table II: EIR + raw / Valkyrie + raw / EIR + budget / EIR + CPU-window | 26.57 never / 4.34 at 5.25 s / 1.21 at 2.50 s / 2.50 at 13.75 s | 26.28 never / 4.45 at 5.25 s / 1.17 at 2.50 s / 2.52 at 14.0 s | ✅ |
| Table I: EIR + CPU-window on compile-like jobs | 0/3 killed, 91% CPU | 0/3 killed, **51–77%** CPU | ⚠ (finding 13) |
| Real PID hop: lineage | 6% | 7.5–11% (killed in every run) | ✅ |
| Real duty-cycle attackers 30% / 60% (flag rates); w = 0.25 | 17% / 51%; 75% | 17% / 51%; 74% | ✅ |
| Controller overhead (lineage) | 0.4% of a core | 0.32% | ✅ |

| | |
|---|---|
| ![Fig. 2](figs/fig2_timeline.png) | ![Fig. 3](figs/fig3_actuators.png) |
| ![Fig. 4](figs/fig4_benign_kill.png) | ![Fig. 5](figs/fig5_pid_hop.png) |
| ![Fig. 6](figs/fig6_tradeoff.png) | ![Duty cycle](figs/fig_duty.png) |

## 4. Findings for the paper

Findings from building and measuring the prototype that change the paper's content:

- **10. Sleeper-sibling evasion (a design gap).**
  - **The problem:** Algorithm 1's single block counter V for the whole unit lets any blocking process in a lineage (for example, the PID-hopping supervisor sitting in `waitpid`) make every window look benign. On the real kernel, a PID hopper under EIR + lineage + unit-level V was **never killed** and kept 93% of a core.
  - **The fix (implemented as the default):** CPU-weighted attribution. A window is flagged when at least half of its CPU came from processes that did not block in it. For a single process this is identical to V = 0, and it still respects Proposition 2. The same attacker is then killed after 2.52 CPU-s.
- **8.** In the diverse batch, EIR's kills are **not** jobs with FPR > q\* (only 0.07% of jobs exceed q\*). They are finite-horizon excursions by jobs with a high but sub-q\* FPR.
- **9.** The duty-cycle numbers (14% / 9.5%) hold for a **1-minute** horizon. Over 10 minutes they are 7.9% / 5.9%.
- **12.** The real-kernel "PID-based policy" markers (97 / 49 / 23%) match **EIR's policy per PID** (96.5 / 62 / 26%), not Valkyrie per-PID (98 / 91 / 59%).
- **13.** The CPU EIR retains on compile-like jobs depends strongly on each job's flag rate relative to p0. Report it alongside the flag rate.
- **14. Implementation lessons:**
  - Write the CFS quota only when it changes. Each write refills the budget, and rewriting every epoch leaked 60–100% extra CPU.
  - A weight actuator only works between sibling cgroups.
  - On WSL2, keep shared progress counters on a Linux filesystem.

## 5. Limitations

- CPU actuator only; memory, I/O and network controllers are not built.
- The detector is a utilisation/blocking detector, not HPC-based, because HPCs are not available in WSL2. The workloads are SHA-256 proxies, not real malware.
- Benign labels are assumed independent in the simulator (Theorem 1's assumption). Correlated labels were not tested.
- A wall-clock-sleeping attacker can impersonate blocking. It is bounded by r\* but not eliminated, as the draft notes.
- Results come from one WSL2 machine (i5-12450H, Linux 5.15.167). Hash rates vary with P/E-core migration, so the real-kernel metrics are reported in CPU-seconds.

## 6. Final abstract (updated to the measured results)

> Runtime detectors for time-progressive attacks, such as cryptojacking, ransomware, rowhammer and
> micro-architectural channels, need a response once an attack is flagged. Valkyrie (DSN 2025) throttles a flagged process while it
> gathers evidence and terminates it after a fixed number of measurements. We show that this per-process,
> fixed-horizon design can be exploited: (W1) after the horizon a single false positive terminates the
> process, so long-running benign programs are almost surely killed; (W2) state is bound to a PID, so an
> attacker that forks short-lived workers never becomes terminable; (W3) scheduler weights do not throttle
> on an idle core; and (W4) throttling depresses the features the detector observes, so a throttled attack
> looks benign. We propose EIR, which (I) replaces the threat index with a one-sided CUSUM over the
> detector's log-likelihood ratios whose threshold is set from a false-termination budget, guaranteeing
> ARL0 ≥ e^{θ\*h} and confining duty-cycling adversaries to a fraction r\* of a core; (II) holds whole process
> lineages accountable through control groups; (III) actuates with a hard CPU-bandwidth quota; and
> (IV) indexes evidence by CPU time and attributes blocking per process, so that neither throttling nor an idle
> sibling process can mask an attacker. In Monte-Carlo simulation at a 5% per-epoch false-positive rate,
> EIR falsely terminates at most 1.3% of benign processes within an hour (Valkyrie: all of them within a
> minute), adds 1.8–3.2% runtime to falsely flagged batch jobs, and reduces a PID-hopping attacker from 96%
> to under 0.1% of its unthrottled progress. On a Linux prototype, the quota delivers the requested CPU
> share to within 0.02 where weights deliver no throttling on an idle core. CPU-time-indexed evidence
> terminates a steady SHA-256 miner after 2.5 CPU-seconds, where utilisation-based evidence lets it keep 89%
> of a core. Compile-like benign jobs flagged in up to 39% of windows are never terminated, and lineage
> accounting limits a real PID-hopping attacker to 7.5–11% of its CPU. The controller uses 0.3% of a core.

## 7. Layout

```
eir/core/        params, EIR (CUSUM, threshold design, throttle curve), Valkyrie baseline
eir/sim/         vectorised Monte-Carlo + experiments
eir/kernel/      cgroups, sampler, detector, actuators, controller, real-kernel experiments
eir/monitor/     live monitor: engine (observe + enforce), procfs scan, verdict tiers, HTTP server, static UI
eir/workloads/   miner, duty-cycle, PID hopper, benign (bursty / periodic / scenario), fanout
eir/plots.py     figures + results/tables.md
tests/           math, simulator consistency, detector, monitor
scripts/         cgroup probe, smoke tests, phase-4 runner, results summary
results/         sim/*.json, real/*.json, tables.md   (per-run traces in results/runs/, gitignored)
figs/            Fig. 2–6 and the duty-cycle figure
paper/           IEEE paper: make_figures.py, build_paper.py -> EIR_IEEE_paper.docx (+ .pdf), figs/
```

## 8. Live process monitor (dashboard)

`eir/monitor/` turns the prototype into a working process-monitoring system. It runs the real-kernel EIR
loop (same `EirUnit`, CPU-window detector, quota actuator and lineage kill as `eir/kernel/controller.py`,
same draft §VI-A parameters) every 250 ms, and serves a dashboard on `http://localhost:8765`.

Start it (PowerShell), then open http://localhost:8765 in a browser on Windows:

```powershell
wsl -d EirLab -u root -- bash -c "cd /mnt/c/path/to/repo && python3 -m eir.monitor"
```

Stop it with Ctrl+C. On exit it stops every launched job, releases contained processes and removes its cgroups.
Standard library only; nothing to install.

**Two kinds of units**

| Kind | What it is | What EIR does |
|---|---|---|
| Observed | every user-space process on the host, one unit per PID | *Shadow* evaluation: labels, CUSUM and the share EIR would apply are shown; nothing is throttled or killed. If the evidence crosses h, the event log says "EIR would kill it now". |
| Enforced | a workload launched from the catalog, or a host process you **contain** | Own lineage cgroup (children inherit it), hard CFS quota from s(S), and the whole lineage is killed at S ≥ h, n ≥ n_min. Evidence gathered while observed carries over on containment. |

**Verdict colours.** Every row carries a coloured pill with its own icon shape and text, so the verdict is never colour-only:

| Verdict | Rule (display only) | Look |
|---|---|---|
| Benign | S/h < 1/3 | green circle-check |
| Suspicious | 1/3 ≤ S/h < 2/3 (EIR quota ≈ 16–47%) | amber triangle, amber row accent |
| Likely malicious | S/h ≥ 2/3 (quota under ≈ 16%) | red octagon, red-tinted row |
| Terminated | the policy killed the unit (S ≥ h, n ≥ n_min) | dark square-X, struck-through row |

The tiers only label the paper's statistic; enforcement is the continuous throttle curve and the h threshold.
For Valkyrie units the score is the throttle depth 1 − (1 − γ)^T.

**Dashboard parts:** verdict summary tiles (click to filter), the process table (verdict, PID, command,
unit, CPU, S/h meter with tier ticks, CPU allowed, last detector labels, 40 s trend), an inspector for the
selected unit (why sentence, S/h vs h, flag rate vs q\*, evidence and CPU charts with hover read-outs,
label strip, lineage PIDs, Contain / Kill lineage / Release), a launch form (workload, EIR / Valkyrie /
observe-only, lineage / per-PID, duration), job cards that compare the outcome with the workload's ground
truth, an event log, and the live parameter set (θ\*, h, q\*, r\*, …).

**What it shows live (measured in EirLab, 2026-11-24):**

| Launch | Result |
|---|---|
| Cryptominer, EIR, lineage | killed after 2.51–2.52 CPU-s (draft: 2.25 CPU-s for 9 flagged labels; the first label carries Python start-up I/O) |
| PID-hopping miner, EIR, lineage | whole tree killed after 2.76 CPU-s |
| PID-hopping miner, Valkyrie, per-PID | 53 fresh PIDs, none killed, the attack runs to the end (W2) |
| Compile-like job, EIR | briefly suspicious, recovers, completes |
| Compile-like job, Valkyrie | falsely terminated after 6.3 CPU-s (W1) |
| Media-like job, EIR | never flagged, completes |
| Fig. 2 scenario, EIR | throttled at the 2 s false-positive burst (peak 49% of h), recovers, killed after the attack starts at 20 s |
| Duty-cycle miner 75%, EIR | not killed: under the quota its flag rate settles at q\* ≈ 59% and it is held to about half a core (Proposition 1) |
| Stray `python3 -c 'while 1: pass'` on the host | observed as likely malicious within 2 s; once contained, killed on its next label |
| Controller cost | 0.4–1.1% of one core (1–2.7 ms per 250 ms epoch, all host processes plus jobs) |

**URL options:** `#unit=J1` preselects a unit in the inspector, `?theme=light|dark` forces a theme, and
`?snapshot` renders the current state once without the live stream (for printing or headless capture; Fig. 2 of
the paper was captured this way).

**Safety.** The server binds to 127.0.0.1 only. Workloads come from a fixed catalog (no arbitrary commands).
State-changing requests must be same-origin JSON with an `X-EIR-Request` header and a loopback `Host`,
which blocks cross-site requests and DNS rebinding. PID 1 and the monitor's own ancestors cannot be contained.

## 9. IEEE paper

`paper/build_paper.py` generates the 7-page IEEE conference paper, references included (two-column,
Times New Roman 10 pt, US Letter), as `paper/EIR_IEEE_paper.docx`. The built paper is not committed.
Author names and e-mails are read from `paper/authors.json`, which is git-ignored; without it the
script builds an anonymous copy for double-blind review. Regenerate (Python with matplotlib, which brings Pillow):

```powershell
python paper/make_figures.py; python paper/build_paper.py
```

- `make_figures.py` re-renders the paper's six figures at IEEE column width (3.45 in, Times 8 pt, 600 dpi) from
  `results/*.json`; Fig. 1 is the architecture, Fig. 2 the live monitor (`paper/figs/monitor_raw.png`).
- `build_paper.py` writes the .docx directly as WordprocessingML: equations are native Word equations, every
  table is filled from `results/*.json`, and θ\*, h, q\*, r\* and the labels-to-kill are computed with
  `eir.core`, so the paper cannot drift from the code.
- Content beyond the draft: the sleeper-sibling evasion and CPU-weighted attribution, the implementation
  lessons, the live process monitor (§V-B, Fig. 2, Table IV), the measured detector calibration, and corrected
  numbers wherever the measurements differ from the draft (Table II CPU retained, PID-hop policy, duty-cycle
  horizon, batch kills below q\*).
- Kept to 7 pages: the actuator and duty-cycle results and the real-kernel PID-hop and overhead numbers are
  given in the text rather than as Fig./Table (their data stay in `results/`).

## License

MIT. See [LICENSE](LICENSE).
