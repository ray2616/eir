# MVP Plan (12–16 hour build): EIR, an Evasion-Resilient, Evidence-Driven Post-Detection Throttling framework

**Base paper:** R. Rajesh, R. Bidwai, S. Singh, V. Muley, T. Reddy, *EIR: Evasion-Resilient, Evidence-Driven Post-Detection Throttling for Time-Progressive Attacks* (draft, `Evasion_Resilient_..._Time_Progressive_Attacks - Copy.docx`).
**Baseline it improves on:** Singh & Rebeiro, *Valkyrie*, DSN 2025 (arXiv:2504.15447).

**Goal in one line:** build the prototype and the Monte-Carlo simulator that produce the EIR paper's evaluation. The evaluation shows that Valkyrie's per-process, fixed-horizon response has four weaknesses (W1–W4), and that EIR's four mechanisms fix them at about 2–3% benign slowdown and under 1% controller overhead.

**Hard budget:** 12 hours of target work plus up to 4 hours of buffer. Every phase has a time box and a **cut line**.

---

## 1. What the MVP must reproduce

| Weakness in Valkyrie | EIR mechanism | Evidence to produce | Priority |
|---|---|---|---|
| **W1** Any single malicious label after N\* kills the process, so long-running benign jobs eventually always die. | **Sequential evidence:** one-sided CUSUM over detector log-likelihood ratios. Threshold h = ln(ARL0)/θ\* (Theorem 1). | Fig. 4 (P(benign killed) vs runtime). Diverse-FPR batch experiment. Empirical ARL0 ≥ e^{θ\*h}. | **Must** |
| **W2** State is per PID, so a PID-hopping attacker never becomes terminable. | **Lineage accountability:** one cgroup per flagged lineage. Children inherit it, and `cgroup.kill` kills the whole tree. | Fig. 5 (attack work vs worker lifetime L): simulation lines plus real-kernel points. | **Must** |
| **W3** Nice/CFS weights do nothing on an idle core. | **Hard quota:** `cpu.max` bandwidth from the throttle curve s(S). | Fig. 3 (CPU obtained vs requested for nice, SIGSTOP and quota, with and without contention). | **Must** |
| **W4** Throttling lowers the observed features, so the attack looks benign. | **CPU-time-indexed evidence:** one label per ω CPU-seconds, based on voluntary blocking (Proposition 2). | Table II (observer effect). Table I (real benign workloads). | **Must** |
| Security–usability trade-off | ARL0 knob vs Valkyrie's N\* | Fig. 6 (attack progress vs P(benign killed)). | Should |
| Timeline demo | — | Fig. 2 (throughput / CPU / share over time with an FP burst and then a real attack). | Should |
| Duty-cycle attacker bound r\* | Proposition 1 | Simulated sweep of the duty cycle r. Real-kernel 30% and 60% attackers. | Should (simulation) / Stretch (real kernel) |
| Overhead | — | Controller CPU per epoch: lineage vs per-PID at 64 PIDs. | Should |

## 2. Core math (verified numerically before writing this plan)

- Per-label log-likelihood ratios: `a = ln(p1/p0)` for a flag (d=1) and `b = ln((1−p1)/(1−p0))` for no flag (d=0).
- CUSUM: `S ← max(0, S + (a if d else w·b))`. Terminate when `S ≥ h` **and** `n ≥ n_min`.
- θ\* solves `p0·e^{θa} + (1−p0)·e^{θwb} = 1`. Then `h = ln(ARL0)/θ*`.
- Duty-cycle bound: `q* = −wb/(a − wb)` and `r* = (q* − p0)/(p1 − p0)`.
- Throttle curve: `s = r_min + (1 − r_min)(1 − min(1, S/h))^κ`. Write `⌊s·c·P⌋` µs to `cpu.max` with P = 100 ms (c = number of cores in the budget).

**Acceptance tests.** The code must reproduce these values, all of which I recomputed:

| Inputs | Expected |
|---|---|
| p1=0.9, p0=0.05, w=0.5, ARL0=10⁶ | θ\*=0.89, h=15.6, h/µ1≈6.2, r\*=0.27 |
| same, w=1 | r\*=0.46 |
| p1=0.99, p0=0.22, w=0.5, ARL0=10⁵ (real-kernel setup) | h=12.3, r\*=0.48 |

## 3. Environment (matches the paper's setup)

- **WSL2 distro `EirLab`** (Ubuntu 24.04.3, kernel 5.15.167.4, Python 3.12.3, 12 CPUs). The `Ubuntu` distro fails to start (`E_UNEXPECTED`). Runs as root (needed for cgroups). One core pinned (`taskset`).
- **Python:** the system `python3` in EirLab, which already has numpy 1.26.4 and matplotlib 3.6.3. No venv, because nothing else is needed.
- **cgroups are hybrid.** The cpu controller is on **v1** at `/sys/fs/cgroup/cpu`, so quotas go through `cpu.cfs_quota_us` / `cpu.cfs_period_us`. The v2 hierarchy has no controllers, so there is no `cpu.max` and no `cgroup.kill`. **Kill a lineage** by freezing it (the v1 `freezer` controller, if usable), then SIGKILL every PID in `cgroup.procs` in a loop until it is empty.
- **Phase 0 probe (`scripts/probe_cgroups.py`), 2026-11-23: all pass.**

  | Check | Result |
  |---|---|
  | Pinned busy loop, no limit | 1.000 core |
  | Inside a cgroup with quota 25 ms / 100 ms period | 0.247 core |
  | Fork inheritance | the child was automatically in the cgroup |
  | v1 freezer | FROZEN works |
  | Freeze, SIGKILL everything in `cgroup.procs`, thaw | the group is empty |

  So hard quotas, lineage accounting and lineage kill all work on this kernel.
- **Code location:** `C:\Users\rugve\PBL` (git repo on the Windows side). It runs inside EirLab at `/mnt/c/Users/rugve/PBL`.
- **Rebuild from scratch.** The older prototype at `EirLab:/root/eir` is **not used, read or modified**.
- One commit per phase.

## 4. Architecture

```
eir/
  core/
    valkyrie.py      # Valkyrie Alg.1 state machine (P, C, T, N*, γ, s_min, A_reset)
    eir.py           # EIR Alg.1: CPU-time accumulator, CUSUM, θ*/h/r* solver, throttle curve
    params.py        # all parameters in one place (paper §VI-A values)
  sim/
    montecarlo.py    # vectorised numpy simulator sharing core/ logic (100 ms epochs)
    experiments.py   # Fig.4, Fig.5 (sim), Fig.6, duty-cycle, Beta(0.8,19.2) batch, ARL0 check
  kernel/
    cgroups.py       # create/move/limit/kill; v2 cpu.max, v1 cfs_quota fallback
    actuators.py     # quota | nice (Valkyrie-style weight) | SIGSTOP/SIGCONT
    sampler.py       # Δu from cpu.stat usage_usec, Δv from voluntary_ctxt_switches
    detector.py      # utilisation detector; evidence modes: raw | budget-norm | cpu-window
    controller.py    # 250 ms loop; per-PID or lineage units; Valkyrie or EIR policy
  workloads/
    miner.py         # SHA-256 hashing loop (hashlib), writes hash count
    dutycycle.py     # miner active for r of the time (wall-clock sleeps)
    pidhop.py        # idle supervisor forking a miner worker every L seconds
    benign_bursty.py # compile-like: CPU bursts plus voluntary blocking (sleep/IO)
    benign_periodic.py # media-like: steady periodic frames
  figs/  results/  tests/test_math.py
```

## 5. Phased schedule

| Phase | Hours | Work | Done when | Cut line |
|---|---|---|---|---|
| **0. Setup** | 0:00–1:00 | Start WSL Ubuntu, root shell, venv, `git init`, skeleton. **Probe cgroups**: create a test cgroup, write `cpu.max`, move a PID, check whether `cgroup.kill` exists. | A test cgroup throttles a busy loop to ~25% as shown by `top`. First commit. | If v2 cpu is unavailable, use v1 `cfs_quota_us` and note it. |
| **1. Core policies + math** | 1:00–2:30 | `valkyrie.py`, `eir.py` and `params.py` as pure functions. `test_math.py` covers the acceptance tests in §2. | All tests in §2 pass. | — (required by everything after it) |
| **2. Monte-Carlo simulator** | 2:30–5:00 | Vectorised Bernoulli-label simulation for both policies, per-PID vs lineage, duty cycle r, PID-hop L. Produces Fig. 4, Fig. 5 (simulation lines), Fig. 6, the r\* sweep, the Beta(0.8,19.2) batch (60 s and 600 s jobs), and empirical ARL0 vs e^{θ\*h}. | Figures saved. Simulated numbers are close to the paper's (§6). | Drop the Beta batch and Fig. 6 (they move to buffer). Keep Fig. 4 and Fig. 5. |
| **3. Real-kernel prototype** | 5:00–8:30 | Workloads, cgroup layer, three actuators, sampler, detector with three evidence modes, and a controller with per-PID and lineage modes, at 250 ms epochs. | A miner under EIR + lineage + quota + CPU-window is killed after ~2.5 CPU-s. A bursty benign job survives. | Drop the v1 fallback if v2 works. Implement the nice actuator only for Fig. 3. |
| **4. Real-kernel experiments** | 8:30–10:30 | **Fig. 3** (actuator accuracy, ±contention). **Table II** (steady attacker 30 s × {EIR, Valkyrie} × {raw, budget-norm, CPU-window}). **Table I** (3 bursty seeds plus 1 periodic, 40 s). **PID hop** L ∈ {0.5, 2, 8} s × 3 runs × {per-PID, lineage}. **Fig. 2** timeline. **Overhead**. | Results CSVs complete. | One run per cell instead of three. Fig. 2 moves to buffer. |
| **5. Figures + paper sync** | 10:30–12:00 | Generate all figures and tables. Fill the "measured" column of §6. Note every mismatch against the draft. | Figures committed, discrepancy list written. | — (protected) |
| **Buffer / stretch** | 12:00–16:00 | In order: (1) real-kernel duty-cycle 30% / 60%, plus w=0.25; (2) anything cut above; (3) correlated-label simulation (Markov FP bursts) to test Theorem 1's independence assumption; (4) more seeds for Table I. | — | Hard stop at 16 h. |

**Checkpoints** at hours 4, 8 and 12: if a phase is more than 1 hour behind, apply its cut line.

## 6. Target numbers from the draft (to reproduce or correct)

| Item | Paper claims | Measured |
|---|---|---|
| W1 sim: Valkyrie P(benign killed) | ≥ 99.7% within 1 min at f=1%; median 9.0 s (f=1%), 3.4 s (f=5%) | ✅ 99.65% (analytic 99.71%); median 9.1 s / 3.5 s (2,000 trials) |
| W1 sim: EIR P(benign killed) in 1 h | 0% at f ≤ 2%; 1.0% (w=1) / 0.5% (w=0.5) at f=5%; bound ≤ 3.6% | ✅ 0% at f ≤ 2%; 1.3% / 0.55% at f=5%; bound 3.6% |
| Beta(0.8,19.2) batch | Valkyrie kills 93–99%; EIR 1–6%; survivors slowed 1.8–3.2% | ✅ Valkyrie 93.5% / 99.1%; EIR 1.0–5.9%; survivors 1.8–3.2%. ⚠ The claim that the killed jobs are those with FPR > q\* does **not** hold (see §7, item 8). |
| PID hop, sim | per-PID Valkyrie 96% (L=2), 74% (L=5); EIR per-PID 85% (L=2); lineage ≈ 0.1% | ✅ 95.5% / 74.9%; 85.6%; lineage 0.06–0.08% |
| Fig. 6 trade-off (sim) | Valkyrie kills benign w.p. 1 for every N\*; EIR kills none for ARL0 ≥ 1e5; EIR progress 2.4–4.2 | ✅ Valkyrie P=1 for all N\* (progress 4.2–9.1); EIR 0 kills for ARL0 ≥ 1e5, progress 2.5–4.4 |
| Theorem 1 (empirical ARL0) | ARL0 ≥ e^{θ\*h} | ✅ All 6 settings respect the bound (empirical run length 3.6–6.7× the bound) |
| PID hop, real | per-PID 97% / 49% / 23% (L = 0.5 / 2 / 8 s); lineage 6% | 30 s × 2 reps. **EIR policy per-PID** 96.5% / 62% / 26% ≈ paper. Valkyrie per-PID 98% / 91% / 59%. EIR lineage **11% / 7.5% / 7.5%** ✅ (killed every run). See §7, item 12. |
| Fig. 3 | no contention: nice → 1.00 core at a 0.1 request; quota ±0.01. Contention: nice 0.21 vs 0.25; quota 0.26 | ✅ Idle: weight → 0.99 at any request (W3); quota 0.097 / 0.246 / 0.497 / 0.729. Contention: weight 0.199 at 0.25 (= s/(1+s)); quota 0.249; signal inaccurate (0.17 at 0.25) |
| Table II | EIR+raw 26.57 CPU-s, never killed; EIR+CPU-window 2.50 CPU-s, killed at 13.75 s; budget-norm 1.21 CPU-s | ✅ EIR+raw **26.28**, never killed; Valkyrie+raw 4.45 at 5.25 s (paper 4.34 at 5.25 s); EIR+budget **1.17** at 2.50 s; Valkyrie+budget 1.55 at 5.50 s; EIR+CPU-window **2.52** at 14.00 s; Valkyrie+CPU-window 2.62, never killed (paper 2.61, never) |
| Table I | CPU-window EIR: 0/3 bursty killed, 91% CPU; Valkyrie 3/3 killed | Budget-norm: Valkyrie 3/3 and EIR 3/3 bursty killed ✅; flag rate rises under the response, 65–77% → 81–90% ✅ (W4 false positives). CPU-window: **EIR 0/3 killed** ✅; flag rate unchanged by throttling (28 / 35 / 39% → 27 / 30 / 43%, Prop. 2 ✅). Valkyrie kills 2/3 (paper 3/3). ⚠ EIR keeps **51–77%** of CPU, not 91% (see §7, item 13). Periodic job: never flagged, 0/1 killed ✅ |
| Calibration (no response) | wall: p1=0.99, p0=0.27 (0.08 periodic); CPU-window: p1=0.99, p0=0.22 (0.17 periodic) | Wall: p1 0.975, p0 bursty 0.673, periodic 0.000. CPU-window: p1 **0.988**, p0 bursty **0.267**, periodic 0.000. Main runs keep the paper's p1/p0 = 0.99/0.22, so h = 12.3 as in the draft. |
| Duty cycle (real) | 30% / 60% attackers run, flag rates 17% / 51%; w=0.25 cuts the 60% attacker to 75% of its CPU while compile-like jobs complete | ✅ Flag rates **17% / 51%**, neither killed; w=0.25 cuts the 60% attacker to **74%**; bursty-22 at w=0.25 not killed |
| Fig. 2 timeline (real) | FP burst: 2.4 → 0.63 M hashes/s, recovers by ≈3.5 s; real attack stopped after 2.25 s | ✅ FP burst 2.25 → ~0.5 M/s (min share 0.19), back to share 1.0 at t = 6.75 s (Valkyrie: 3.75 s). Real attack killed by EIR at 33.5 s (13.5 s wall, about 2.25 CPU-s). Valkyrie kills it at its first label (already past N\*) |
| Duty cycle (sim) | best evasion 14% (w=1) / 9.5% (w=0.5) of work | ⚠ Matches only for a **1-minute** horizon (13.6% / 9.3%). Over 10 min it is 7.9% / 5.9%, and over 1 h 4.0% / 3.7% (see §7, item 9). |
| Overhead | ~1 ms per 250 ms epoch (0.4% of a core); per-PID 4.1% at 64 PIDs | ✅ Lineage, 1 process: 0.80 ms (0.32%). Per-PID at 64 PIDs: 7.2%. Lineage at 64 processes: 2.05%; this rises because CPU-weighted evidence reads every process (cost of the §7, item 10 fix) |

## 7. Inconsistencies in the draft to resolve while building

These were found while reading the draft. The numbers the MVP produces will settle them.

1. §I describes Valkyrie as "still malicious after N\* … the process **will be throttled**". It should say **terminated** (this matches §II-A).
2. §IV-B: the equations for λ(d), Eq. (2)–(4) and the throttle curve did not survive in the text. Restore them from §2 of this plan.
3. Setup gives r\*=0.48, while the Discussion says "at most **53%** of a core". Reconcile, or explain the extra slack epoch.
4. ~~Table II lists Valkyrie + CPU-window as "never", but the text implies Valkyrie kills after A_reset. Check against the real run.~~ **Resolved in Phase 4:** the table is right. Valkyrie + CPU-window obtains 2.62 CPU-s and is never killed in 30 s, because labels arrive per CPU-s, so under deep throttling N\* is never reached. The A_reset sentence applies to raw evidence only.
5. RQ3 "Diverse": the phrase "1–6% of programs … resulted in an EIR" is garbled. It means "were terminated by EIR". Also "4% of programs were deemed **benign** in each epoch" should read **malicious** (FPR).
6. Setup: "Benign cases identified by detectors are true positives" is unclear. It should probably say these count as **false positives**.
7. The abstract says "ARL0 ≥ eθ∗h", which should be the superscript form e^{θ\*h}. The abstract also says "We do not terminate throttled jobs", which should be "benign throttled jobs".
8. **(Found in Phase 2 simulation.)** RQ3 "Diverse" says the 1–6% of jobs EIR kills are "those that had an FPR above q\*". Under Beta(0.8, 19.2), only 0.07% of jobs have FPR > q\* (q\* = 0.28 for w=0.5, 0.44 for w=1). Only 0–3% of the killed jobs exceed q\*. The kills are finite-horizon CUSUM excursions by jobs with a **high but sub-q\*** FPR. Suggested rewording: "jobs with an elevated FPR (well above p0, though below q\*)".
9. **(Found in Phase 2 simulation.)** The duty-cycle numbers (14% / 9.5%) reproduce only with a **1-minute horizon**, not the 10 minutes used for Fig. 5. State the horizon explicitly, or report the 10-minute values (7.9% / 5.9%).
10. **(Found in Phase 3 on the real kernel. This is a design gap, not a typo.)** **Sleeper-sibling evasion of lineage + CPU-window evidence.**
    - Algorithm 1 keeps one block counter V for the whole unit and flags a window only if V = 0. In a lineage, *any* process that blocks (for example, the PID-hopping supervisor's `waitpid` and `sleep`) marks every window as blocked, which hides a miner sibling.
    - Measured: PID hop L = 0.5 s under EIR + lineage + `cpuwin-unit` is **never killed** (flag rate 45%, 93% of the CPU).
    - **Fix (implemented as the default `cpuwin`):** CPU-weighted windows. A window is flagged when at least half of its attributed CPU came from processes that did not block in it.
      - For a single process this is identical to V = 0.
      - It is still indexed by CPU time, so Property 2 holds.
      - An idle sleeper contributes no CPU and cannot mask a sibling.
    - With the fix, the same attacker is killed after 2.52 CPU-s, the same as a steady miner.
    - **The paper should describe this per-process attribution in §IV-D, and could list sleeper-sibling evasion as a resisted attack.**
11. **(Found in Phase 3.)** In per-PID mode, a newly forked worker runs briefly in its parent's cgroup before it can be moved. With cgroup accounting, the idle supervisor is charged with the worker's CPU, gets flagged, and Valkyrie kills it after N\*. The per-PID baseline therefore needs per-process CPU accounting (`/proc/<pid>/schedstat`). With that, Valkyrie per-PID gives the paper's 97% at L = 0.5 s. Worth one sentence in §V on how the per-PID baseline was measured.
12. **(Found in Phase 4.)** On the real kernel, the "PID-based policy" numbers (97% / 49% / 23% at L = 0.5 / 2 / 8 s) match **EIR's policy applied per PID** (96.5% / 62% / 26%), not Valkyrie per-PID (98% / 91% / 59%). Valkyrie per-PID with raw evidence barely throttles a 2 s worker, because a throttled worker's utilisation drops below the threshold (W4). The paper should say which policy produced the real-kernel PID-based markers.
13. **(Found in Phase 4.)** Table I's "EIR keeps 91% of CPU" for compile-like jobs is **workload-sensitive**. Our compile-like jobs are flagged in 28–39% of windows (the paper's are about 31%) against a calibrated p0 of 0.22. EIR keeps none of them killed (✅), but the CPU retained is 51–77%. CPU retained falls steeply as a job's flag rate rises above p0. Suggest reporting the CPU retained together with each job's flag rate, or calibrating p0 on the benign set.
14. **(Implementation lessons from Phase 4, worth one line each in §V.)** (a) Write `cpu.cfs_quota_us` / `cpu.cfs_period_us` **only when the value changes**. Each write refills the CFS bandwidth budget, so rewriting it every epoch leaked 60–100% extra CPU at low shares. (b) The weight/nice actuator only works if the unit's cgroup is a **sibling** of the competing tasks (a nested cgroup with no siblings ignores cpu.shares). (c) On WSL2, shared-memory progress counters must live on a Linux filesystem (`/dev/shm`), not `/mnt/c`.

## 8. Scope cuts (stated in the paper's limitations)

- CPU actuator only; memory, I/O and network controllers are future work.
- Utilisation and blocking based detector only; no HPCs on bare metal.
- Benign labels are assumed independent (Theorem 1). Correlated labels are a buffer experiment only.
- Saturated legitimate programs look miner-like, so they need a whitelist, which is not built.
- A wall-clock sleeping attacker can impersonate blocking. It is bounded by r\* but not eliminated.

## 9. Risks and fallbacks

| Risk | Fallback |
|---|---|
| WSL2 cgroup hierarchy is hybrid and the cpu controller is not on v2 | Use v1 `cpu.cfs_quota_us` (the paper supports both). Kill by iterating `cgroup.procs`. |
| VCPU migrates between P- and E-cores, so hashrate varies up to 3× | Report results in **CPU-seconds**, not hashes (as the paper does). Pin with `taskset`. |
| Detector calibration differs from the paper's p1/p0 | Recalibrate p1/p0 from our own runs and recompute h and r\*. Report the values actually used. |
| Short on time | Use the cut lines. The simulator (Phase 2) alone already gives W1, W2 and the trade-off results. |

## 10. Deliverables

1. The `eir/` package: a shared core, a simulator and a real-kernel controller.
2. `results/*.csv` and `figs/` for Fig. 2–6 and Tables I–II.
3. The completed "measured" column in §6 and a resolved list for §7, ready to paste back into the paper.
4. A README with the reproduction commands (Ubuntu/WSL2), and git history with one commit per phase.
