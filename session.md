# Session Log

Update this file at the end of every working step. The newest entry goes at the top of the **Log** section.

---

## Current state (as of 2026-11-23)

- **Phase:** **Phase 0 complete.** The user chose to **rebuild from scratch**. Phase 1 (core policies + math) is next.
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

- **Phase 0:** ran `git init`, created the skeleton, wrote and ran the cgroup probe (all pass), updated `mvp_plan.md` §3 for EirLab and cgroup v1, and made the first commit.

## Next step

- **Phase 1 (1:00–2:30): core policies + math.** Write `eir/core/params.py`, `eir/core/valkyrie.py` (Valkyrie Alg. 1) and `eir/core/eir.py` (CUSUM, θ\*/h/r\* solver, throttle curve, CPU-time accumulator), plus `tests/test_math.py` with the acceptance values in `mvp_plan.md` §2.
- Start when the user says to continue.

## Git status

- `C:\Users\rugve\PBL` is a git repo on branch `master`, created and committed on the Windows side with Git for Windows.
- Last commit: **"Phase 0: repo skeleton, plan, session log, cgroup probe"**. The working tree was clean after that commit.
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
