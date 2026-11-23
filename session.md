# Session Log

Update this file at the end of every working step. The newest entry goes at the top of the **Log** section.

---

## Current state (as of 2026-11-23)

- **Phase:** **Phase 1 complete.** Phase 2 (Monte-Carlo simulator) is next.
- **Created in Phase 1:**
  - `eir/core/params.py`: `EirParams` and `ValkyrieParams`, with the named sets `SIM_EIR`, `SIM_VALKYRIE` (100 ms) and `REAL_EIR`, `REAL_VALKYRIE` (250 ms, ω = 0.25 CPU-s).
  - `eir/core/eir.py`:
    - LLRs a and b, and the θ\* solver
    - h, q\*, r\*, the Wald stopping estimate and the false-kill bound
    - the throttle curve and `quota_us`
    - `EirUnit`, with `observe(d)` (one label) and `epoch(du, dv, detector)` (Algorithm 1, labels per ω CPU-s)
  - `eir/core/valkyrie.py`: `ValkyrieUnit` (Valkyrie Alg. 1). **Interpretation choices**, all configurable:
    - incremental Fp and Fc (+1 per step)
    - P and C reset when T returns to 0
    - actuator `share = max(s_min, (1−γ)^T)`
  - `tests/test_math.py`: **22 tests, all passing** in EirLab (0.54 s). They cover:
    - every acceptance value: θ\*=0.89, h=15.6, h/µ1=6.2, r\*=0.27 / 0.46, and the real-kernel h=12.3, r\*=0.48, 9 labels = 2.25 CPU-s
    - w=1 reducing to Page's CUSUM
    - the throttle curve
    - the CPU-time windows and Property 2
    - an empirical ARL0 check against the bound
    - Valkyrie W1 behaviour
- **Run tests:** `wsl -d EirLab -u root -- bash -c "cd /mnt/c/Users/rugve/PBL && python3 -m unittest discover -s tests -t . -v"`
- **Phase 0 result:** completed earlier, after the user chose to **rebuild from scratch**.
- **Created in Phase 0:**
  - git repo in `C:\Users\rugve\PBL`, with `.gitattributes` (LF endings) and `.gitignore`
  - the `eir/` skeleton (`core/`, `sim/`, `kernel/`, `workloads/`), plus `tests/`, `figs/`, `results/` and `scripts/`
  - `scripts/probe_cgroups.py`: **all 5 checks pass** in EirLab (baseline 1.000 core; 25% quota gives 0.247 core; fork inheritance; freezer; lineage kill)
- **How to run code:** `wsl -d EirLab -u root -- bash -c "cd /mnt/c/Users/rugve/PBL && python3 …"`
- **Phase 0 findings:**
  - The WSL `Ubuntu` distro **fails to start** (`Wsl/Service/E_UNEXPECTED`). The **`EirLab`** distro (default) works: Ubuntu 24.04.3, Python 3.12.3, kernel 5.15.167.4, 12 CPUs, numpy 1.26.4 and matplotlib 3.6.3 already installed. This matches the paper's setup.
  - **cgroups are hybrid.** The cpu controller is on **v1** (`/sys/fs/cgroup/cpu/…/cpu.cfs_quota_us`). The v2 hierarchy at `/sys/fs/cgroup/unified` has **no controllers**, so there is no `cpu.max` and no `cgroup.kill`. Killing must iterate over `cgroup.procs`.
  - **An existing prototype is at `EirLab:/root/eir`** (~3,360 lines of Python). It contains:
    - `eir/` package: policies, actuators, controller, detectors, sim, workload, procfs, cli, dashboard
    - `experiments/`: real_experiments, sim_experiments, make_figures, make_tables
    - `tests/test_core.py`
    - **116 run folders** in `runs/` (the paper's "110 trace runs")
    - `results/real/*.json`: r1–r8, plus calibration
    - `scripts/setup_vm.sh`, `run_all.sh`, `wsl_sync.sh`
  - Paper build folders are also in `/root` (`Eir_Paper.docx`, `paper/`, `eir_paper_build/`, …).
  - **git is not installed in EirLab**, and `/root/eir` is not under version control.
  - **Decision: rebuild from scratch.** `/root/eir` is not used, read or modified.
- **Base paper is now EIR** (the team's own draft): `C:\Users\rugve\Downloads\Evasion_Resilient_Evidence_Driven_Post_Detection_Throttling_for_Time_Progressive_Attacks - Copy.docx`. Valkyrie (DSN 2025, `C:\Users\rugve\Downloads\2504.15447v1.pdf`) is the baseline it improves on.
- **Files in the project folder:**
  - `mvp_plan.md`: 12–16 hour plan to build the EIR prototype and simulator and reproduce the paper's Fig. 2–6 and Tables I–II.
  - `session.md`: this log.
- **Code written so far:** none.
- **Verified so far:** the EIR math. Recomputed θ\*=0.888, h=15.57, h/µ1=6.25 and r\*=0.271 (w=0.5), r\*=0.456 (w=1), plus the setup values h=12.31 and r\*=0.483. All match the paper and are now acceptance tests (`mvp_plan.md` §2).
- **Found:** 7 inconsistencies or typos in the EIR draft (`mvp_plan.md` §7).
- **Environment:** Windows 11. WSL2 distros: `Ubuntu` (target), `EirLab`, `docker-desktop`. All are stopped.

## Previous step

- **Phase 1:** wrote the core params, EIR and Valkyrie state machines, and 22 acceptance tests (all pass), then committed.

## Next step

- **Phase 2 (2:30–5:00): Monte-Carlo simulator** (`eir/sim/montecarlo.py`, `eir/sim/experiments.py`). Use vectorised numpy Bernoulli labels at 100 ms epochs for Valkyrie and EIR, in per-PID and lineage modes. It produces:
  - Fig. 4 (P(benign killed) vs runtime, f = 1% and 5%)
  - Fig. 5 (PID hop vs L, simulation lines)
  - Fig. 6 (trade-off: N\* vs ARL0)
  - the duty-cycle r\* sweep
  - the Beta(0.8, 19.2) batch (60 s and 600 s jobs)
  - the empirical ARL0 check

  It must also include a consistency test showing the vectorised sim matches `EirUnit` and `ValkyrieUnit`.
- Start when the user says to continue.

## Git status

- `C:\Users\rugve\PBL` is a git repo on branch `master`, created and committed on the Windows side with Git for Windows.
- Commits:
  - `91aa6a0` "Phase 0: repo skeleton, plan, session log, cgroup probe"
  - "Phase 1: core EIR/Valkyrie policies and math acceptance tests"

  The working tree was clean after the Phase 1 commit.
- git is not installed in EirLab, so all git commands run from Windows.

## Key guidelines set by the user

1. **Do not build or create anything unless explicitly asked.** When asked only to analyze or plan, do that and nothing more.
2. **Remove unrequested files.** The earlier unrequested simulator (`valkyrie_sim.py`) was deleted at the user's request.
3. **Base paper = EIR draft** (docx above). Valkyrie is the baseline or reference only.
4. **Hard deadline: 12–16 hours maximum** for the MVP. Respect the time boxes and cut lines in `mvp_plan.md`.
5. **Keep `session.md` updated** with: current state, previous step, next step, git status, and these guidelines.

## Project goal (short form)

EIR wraps any binary runtime detector and fixes four weaknesses of Valkyrie's per-process, fixed-horizon throttling:

- **W1** (single-label kill after N\*): fixed by a CUSUM over log-likelihood ratios, with threshold h = ln(ARL0)/θ\*.
- **W2** (PID hopping): fixed by lineage cgroups and `cgroup.kill`.
- **W3** (idle cores defeat weights): fixed by a hard `cpu.max` quota.
- **W4** (throttling hides features): fixed by evidence indexed by CPU time.

The draft claims: benign terminations in 1 h cut from 100% to ≤1% at 5% per-epoch FPR, PID-hopping progress cut from 96% to ~0%, 2–3% benign slowdown, and <1% of a core of controller overhead.

---

## Log

### 2026-11-23: Session 1
- Analyzed the original abstract, listed 11 gaps with fixes, and drafted a final abstract (in chat).
- Created and then deleted an unrequested simulator, `valkyrie_sim.py`, at the user's request.
- Read the Valkyrie paper and wrote the first `mvp_plan.md` (6-week version).
- The user set a 12–16 hour deadline, so `mvp_plan.md` was rewritten as a time-boxed plan and `session.md` was created.
- The user supplied the updated base paper (the EIR draft). Read it, verified its math numerically, and rewrote `mvp_plan.md` around EIR (W1–W4, target numbers, draft inconsistencies). Updated `session.md`.
- The user said "Start Phase 0". The `Ubuntu` distro failed with E_UNEXPECTED, so `EirLab` was used. Probed the environment and cgroups (v1 cpu controller, no `cpu.max` or `cgroup.kill`). Discovered the existing prototype at `/root/eir` with 116 runs and results, and paused to ask whether to reuse or rebuild.
- The user chose **rebuild from scratch**. Completed Phase 0: git repo, skeleton, `scripts/probe_cgroups.py` (5/5 pass), `mvp_plan.md` §3 updated, first commit.
- The user said "Start Phase 1". Completed Phase 1: `params.py`, `eir.py`, `valkyrie.py` and `tests/test_math.py` (22/22 pass on the first run, after adding `tests/__init__.py` for discovery). Committed.
