# Session Log

Update this file at the end of every working step. The newest entry goes at the top of the **Log** section.

---

## Current state (as of 2026-11-24)

- **Phase 6 (live monitor + dashboard): built and verified, not yet committed.** The user asked for the real
  project implementation with a process-monitoring UI (colour indicators, clear benign vs malicious distinction),
  styled after `Reference/` (Ref1–Ref4 style guides), aligned with the final paper.
- **Created in Phase 6:**
  - `eir/monitor/engine.py`: `Monitor`, the draft's Algorithm 1 run continuously. Observed units = every host
    process (shadow EIR, never throttled). Enforced units = catalog workloads or contained host processes
    (lineage cgroup, hard quota, lineage kill; per-PID mode only for the Valkyrie W2 contrast). Event log with
    hysteresis, job ground truth, snapshot JSON per epoch.
  - `eir/monitor/risk.py`: verdict tiers on S/h (benign < 1/3 ≤ suspicious < 2/3 ≤ likely malicious; terminated).
    Display only; enforcement stays the continuous throttle curve and h.
  - `eir/monitor/procscan.py`: procfs process table (kernel threads skipped).
  - `eir/monitor/server.py`, `__main__.py`: stdlib HTTP + SSE on 127.0.0.1:8765; POST guards (X-EIR-Request
    header, JSON, loopback Host/Origin), CSP; SIGINT/SIGTERM/SIGHUP clean up all cgroups.
  - `eir/monitor/static/` (`index.html`, `app.css`, `app.js`): dashboard. Flat hairline style from the
    references, mono for technical values, light and dark themes, status colours from the data-viz status
    palette with distinct icon shapes + text.
  - `tests/test_monitor.py`: 11 tests (tiers, procfs, HTTP guards, real-kernel end-to-end). **47/47 pass.**
  - README §8 documents the monitor and its live results.
- **Run the monitor:** `wsl -d EirLab -u root -- bash -c "cd /mnt/c/Users/rugve/PBL && python3 -m eir.monitor"`,
  then open http://localhost:8765 on Windows.
- **Live results (match the paper):** miner killed at 2.51 CPU-s; EIR lineage kills the PID hopper (2.76 CPU-s)
  while per-PID Valkyrie lets 53 PIDs run to the end; Valkyrie falsely kills the compile-like job (6.3 CPU-s),
  EIR lets it finish; Fig. 2 scenario throttles at the FP burst and recovers, then is killed after 20 s;
  overhead 0.4–1.1% of a core.
- **Finding:** a wall-clock duty-cycle attacker (75%) is not killed. Under the quota it gets fewer CPU-s per
  period, so its flag rate settles near q* (~58–60%) and EIR holds it at ~half a core (consistent with the
  paper's duty-cycle results and Proposition 1). Catalog text says so.

- **Phases 0–5:** complete (below). Phase 6 above was requested afterwards.
- **Created in Phase 5:**
  - `eir/plots.py` → `figs/fig2_timeline.png`, `fig3_actuators.png`, `fig4_benign_kill.png`, `fig5_pid_hop.png` (sim lines plus real-kernel markers), `fig6_tradeoff.png`, `fig_duty.png`, plus `results/tables.md` (Tables I and II, PID hop, Fig. 3 data, overhead, duty, calibration).
  - The figures use the validated categorical palette, with colour following the entity: EIR = blue, Valkyrie = orange, EIR w=1 = aqua, no response = neutral. Every figure was rendered and visually checked, and the layout collisions were fixed.
  - `README.md`: method, reproduce commands, results-vs-draft table, findings for the paper, limitations, the **final abstract updated to the measured numbers**, and the layout.
- **Regenerate everything:**
  - `python3 -m eir.sim.experiments`
  - `bash scripts/run_phase4.sh`
  - `python3 -m eir.plots` (all inside EirLab as root, from the repo)
- **Phase 4 status:** complete, see below.
- **Created or changed in Phase 4:**
  - `eir/kernel/experiments.py`: 9 groups (actuators, observer, calibration, benign-budget, benign-cpuwin, pidhop, timeline, overhead, extras). It writes `results/real/<group>.json`, with logs in `results/real/logs/`.
  - `scripts/run_phase4.sh` runs 5 groups in parallel on cores 2/4/6/8/10, with controllers on the odd cores. Full run about 11 min; add `--quick` for a short check.
  - `scripts/summarize_real.py` prints all the real-kernel tables.
  - New workloads: `scenario` (Fig. 2) and `fanout` (overhead). New policy `fixed` (Fig. 3).
- **Three implementation bugs fixed in Phase 4** (all found in the dry run; the first full run was stopped and redone):
  1. Rewriting quota/period every epoch refilled the CFS budget (a 0.1 share got 0.16–0.20). Now written only on change.
  2. The progress mmap on `/mnt/c` was invisible to readers until exit. It now lives in `/dev/shm`.
  3. Run cgroups nested under `eir/` made the weight actuator a no-op. Run cgroups now sit at the root (`eir-run-<pid>-<ts>`), and the stale cleanup spares live parallel runs.
- **Phase 4 results** (full table in `mvp_plan.md` §6):
  - **Fig. 3:** matches the paper.
  - **Table II:** all six cells match within about 0.3 CPU-s; EIR + CPU-window gives 2.52 CPU-s, killed at 14.0 s.
  - **Duty cycle:** flag rates 17% / 51%; w=0.25 → 74%. All match.
  - **Overhead:** lineage 0.32% of a core.
  - **PID hop:** lineage 7.5–11%; per-PID matches the paper only for EIR's policy (§7, item 12).
  - **Table I:** kill counts as in the paper, but EIR keeps 51–77% of CPU, not 91% (§7, item 13).
  - **Fig. 2:** FP recovered by 6.75 s; the attack is killed after 2.25 CPU-s.
- **Draft issues** are now 14 items (§7). Item 4 is resolved: Table II is correct.
- **Phase 3 status:** complete, see below.
- **Created in Phase 3:**
  - `eir/workloads/`:
    - `common.py`: mmap progress counter, so updating it needs no syscalls
    - `miner.py`: SHA-256 miner
    - `dutycycle.py`
    - `pidhop.py`: supervisor plus a fork every L seconds
    - `benign.py`: bursty (compile-like) and periodic (media-like) jobs with a fixed CPU workload
  - `eir/kernel/`:
    - `cgroups.py`: v1 cpu/cpuacct/freezer, quota, weight, freezer-based lineage kill, stale cleanup
    - `sampler.py`: per-pid CPU from schedstat and voluntary switches
    - `detector.py`: evidence modes `raw`, `budget`, `cpuwin` (CPU-weighted, default) and `cpuwin-unit` (the draft's V = 0)
    - `actuators.py`: quota, weight and signal (SIGSTOP/SIGCONT)
    - `controller.py`: 250 ms loop, lineage or per-PID units, policy none / valkyrie / eir, CLI, logs in `results/runs/<id>/` (gitignored)
  - `scripts/smoke_kernel.sh`: 8 real-kernel smoke cases
  - `tests/test_detector.py`: **36/36 unit tests pass in total**
- **Phase 3 smoke results** (all as expected; no stray cgroups left behind):

  | Case | Result |
  |---|---|
  | Miner, EIR + CPU-window | killed at **2.51 CPU-s** (paper 2.50) |
  | Bursty benign, EIR + CPU-window | survives, flag rate 31–37% (paper 31%) |
  | Bursty benign, Valkyrie + raw | killed at 5.25 s |
  | Miner, EIR + raw | never killed, 89% CPU (paper 89%) |
  | PID hop L = 0.5 s, Valkyrie per-PID | 97% (paper 97%) |
  | PID hop, EIR lineage + CPU-weighted window | killed at 2.52 CPU-s |
  | PID hop, EIR lineage + the draft's `cpuwin-unit` | **never killed (93% CPU), sleeper-sibling evasion** |
  | Periodic benign | 0 flags |
  | Controller overhead | about 0.85–1.5 ms per epoch |
- **Two fixes made during Phase 3, both logged as draft issues** (`mvp_plan.md` §7, items 10 and 11):
  - The draft's unit-level V lets a blocking sibling hide a miner. Fixed with CPU-weighted windows.
  - Per-PID accounting must use per-process CPU, or the supervisor gets charged with a new child's CPU.
- **Run a single controller case:** `wsl -d EirLab -u root -- bash -c "cd /mnt/c/Users/rugve/PBL && python3 -m eir.kernel.controller --workload miner --policy eir --evidence cpuwin --duration 20"`
- **Run the smoke suite:** `wsl -d EirLab -u root -- bash scripts/smoke_kernel.sh` (run from the repo folder)
- **Phase 2 status:** complete, see below.
- **Created in Phase 2:**
  - `eir/sim/montecarlo.py`: vectorised `VecEir` / `VecValkyrie`, plus scenarios: benign kill times, attack until kill, PID hop (per-PID or lineage), duty cycle, benign batch.
  - `eir/sim/experiments.py`: experiments fig4, batch, fig5, duty, fig6 and arl. It writes `results/sim/*.json` and `figs/*.png`.
  - `tests/test_sim.py`: the vectorised sim matches the scalar units exactly. **29/29 tests pass.**
- **Phase 2 results** (full run, about 70 s total; details in `mvp_plan.md` §6):
  - **Matches the draft:** Fig. 4, the batch kill rates and slowdowns, Fig. 5, Fig. 6, and Theorem 1.
  - **Two new draft issues found** (`mvp_plan.md` §7, items 8 and 9):
    - The batch kills are **not** "FPR > q\*" jobs.
    - The duty-cycle numbers hold only for a **1-minute** horizon.
- **Run the sim:** `wsl -d EirLab -u root -- bash -c "cd /mnt/c/Users/rugve/PBL && python3 -m eir.sim.experiments"` (add `--quick` for a smoke run, or `--only fig4,duty` for a subset).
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
- **Verified so far:** the EIR math. Recomputed θ\*=0.888, h=15.57, h/µ1=6.25 and r\*=0.271 (w=0.5), r\*=0.456 (w=1), plus the setup values h=12.31 and r\*=0.483. All match the paper and are now acceptance tests (`mvp_plan.md` §2).
- **Found:** 7 inconsistencies or typos in the EIR draft (`mvp_plan.md` §7).
- **Environment:** Windows 11. WSL2 distros: `Ubuntu` (target), `EirLab`, `docker-desktop`. All are stopped.

## Previous step

- **Phase 6:** read the four Reference style guides and the kernel code; built the monitor engine (reusing
  EirUnit, LabelSource cpuwin, quota actuator, lineage kill), server and dashboard; verified in the browser
  (launch, inspector, containment, dark mode, layout) and fixed: shadow units now report "would kill",
  event hysteresis, duty-cycle catalog claim corrected, table width. 47/47 tests pass.

- **Phase 3:** built the workloads and the kernel layer (cgroups, sampler, detector, actuators, controller). The smoke tests exposed two attribution bugs: the supervisor being charged with a child's CPU, and sleeper-sibling masking. Fixed both, reran all 8 smoke cases (pass), added detector unit tests (36/36), logged draft issues 10 and 11, and committed.

- **Phase 4:** wrote the experiment runner, then ran a quick dry run, which found three bugs (quota refill, `/mnt/c` mmap, weight nesting). Stopped the first full run, fixed the bugs and verified Fig. 3. Reran the full matrix (about 11 min, no errors) and reran the timeline at 45 s. Recorded results and draft issues 12–14, then committed.

- **Phase 5:** wrote `eir/plots.py` (6 figures plus a tables file), reviewed every figure visually and fixed the layout, wrote the README with the final abstract, ran the full test suite (36/36), and committed.

## Next step

- Commit Phase 6 (only when the user asks).
- Optional: README screenshot of the dashboard, stretch items from `mvp_plan.md` §5, apply the draft issues to the docx.
- Wait for the user's instruction.

## Git status

- `C:\Users\rugve\PBL` is a git repo on branch `master`, created and committed on the Windows side with Git for Windows.
- Commits:
  - `91aa6a0` "Phase 0: repo skeleton, plan, session log, cgroup probe"
  - `4405823` "Phase 1: core EIR/Valkyrie policies and math acceptance tests"
  - `0933cbb` "Phase 2: Monte-Carlo simulator, experiments, figures"
  - `204e8ba` "Phase 3: real-kernel prototype (cgroups, detector, actuators, controller, workloads)"
  - `d9d3a09` "Phase 4: real-kernel experiments, actuator/accounting fixes, results"
  - `beeaac0` "Phase 5: figures, tables, README with final abstract"

  Phase 6 is uncommitted: new `eir/monitor/`, `tests/test_monitor.py`; modified `README.md`, `session.md`. `Reference/` (the user's style guides) is untracked. `results/runs/` (per-run traces) is gitignored. `results/real/*.json` and the logs are committed.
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
- The user said "Start Phase 2". Completed Phase 2: vectorised simulator, consistency tests (29/29), and six experiments with four figures. The quick run showed a duty-cycle mismatch, so I refined the r grid and ran a horizon check. The paper's 14% / 9.5% match a 1-minute horizon. Batch kills were found not to be FPR > q\* jobs. The full run results are in `mvp_plan.md` §6, and the draft issues in §7 (items 8 and 9). Committed.

### 2026-11-24
- The user asked to start the actual implementation with a process-monitoring UI (colour indicators, clear benign vs malicious distinction), using `Reference/` for the UI style and aligned with the final paper. Built Phase 6 (`eir/monitor/`): engine, procfs scan, verdict tiers, HTTP/SSE server, dashboard, 11 new tests (47/47 pass). Verified live in the browser pane; results in README §8.
- The user said "Start Phase 3". Built the workloads and the kernel layer. The first smoke run showed two problems: the supervisor was charged with a child's CPU in per-PID mode, and a sleeping supervisor masked the miner in lineage + V = 0 mode. Fixed both: per-pid schedstat accounting, and the CPU-weighted `cpuwin` (keeping `cpuwin-unit` to demonstrate the evasion). Reran: 8/8 smoke cases as expected, 36/36 unit tests. Logged draft issues 10 and 11. Committed.
- The user said "Start Phase 4". Wrote the experiment runner and parallel script. The quick dry run showed Fig. 3 was wrong; traced it to three bugs (quota rewrite refill, `/mnt/c` mmap visibility, nested-cgroup weight), stopped the first full run, and fixed them. Fig. 3 then matched the paper. Reran the full matrix (11 min, 0 errors) and the 45 s timeline. Nearly all numbers match the draft. New draft issues 12 (which per-PID policy) and 13 (Table I CPU retained is workload-sensitive), plus implementation lessons (14). Committed.
- The user said "Start Phase 5". Loaded the data-viz guidance and validated the palette (pass; aqua and yellow need relief, so legends, markers and tables are provided). Wrote `eir/plots.py`, then generated, reviewed and fixed the figures (Fig. 2 title/legend, Fig. 3 legend, Fig. 4 title/annotation, Fig. 5 legend). Wrote the README with the final abstract, corrected the test count to 36 (36/36 pass), and committed. All phases are done.
