#!/usr/bin/env bash
# Phase 3 smoke tests on the real kernel (run as root inside EirLab, from the repo root).
set -u
cd "$(dirname "$0")/.."
run() { python3 -m eir.kernel.controller "$@" | python3 -c '
import json,sys; s=json.load(sys.stdin)
keys=["workload","policy","mode","evidence","actuator","total_cpu_s","hashes","completed","runtime_s","killed","first_kill_t","cpu_at_first_kill","labels","flag_rate","n_units","controller_cpu_ms_per_epoch"]
print(" ".join(f"{k}={s[k]}" for k in keys))'; }
run --workload miner  --policy eir --evidence cpuwin --duration 20 --tag smoke-miner-eir-cpuwin
run --workload bursty --wargs "--cpu 8 --seed 21" --policy eir      --evidence cpuwin --duration 60 --tag smoke-bursty-eir-cpuwin
run --workload bursty --wargs "--cpu 8 --seed 21" --policy valkyrie --evidence raw    --duration 60 --tag smoke-bursty-valk-raw
run --workload miner  --policy eir --evidence raw --duration 15 --tag smoke-miner-eir-raw
run --workload pidhop --wargs "--L 0.5" --policy valkyrie --mode pid     --evidence raw --duration 15 --tag smoke-pidhop-valk-pid
run --workload pidhop --wargs "--L 0.5" --policy eir      --mode lineage --evidence cpuwin      --duration 15 --tag smoke-pidhop-eir-lineage
run --workload pidhop --wargs "--L 0.5" --policy eir      --mode lineage --evidence cpuwin-unit --duration 15 --tag smoke-pidhop-eir-lineage-unitV
run --workload periodic --wargs "--cpu 2" --policy eir --evidence cpuwin --duration 30 --tag smoke-periodic-eir
ls /sys/fs/cgroup/cpu/eir 2>/dev/null | grep -c run- || true
