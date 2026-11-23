#!/usr/bin/env bash
# Phase 4: all real-kernel experiment groups, five in parallel on separate cores.
# Run as root inside EirLab from the repo root:  bash scripts/run_phase4.sh [--quick]
set -u
cd "$(dirname "$0")/.."
mkdir -p results/real/logs
Q="${1:-}"
run() { python3 -m eir.kernel.experiments --group "$1" --core "$2" --ctl-core "$3" $Q > "results/real/logs/$1${Q:+-quick}.log" 2>&1; }
run actuators,overhead,timeline,extras 2 3 &
run observer,calibration               4 5 &
run benign-budget                      6 7 &
run benign-cpuwin                      8 9 &
run pidhop                            10 11 &
wait
grep -h "done in" results/real/logs/*${Q:+-quick}.log
ls /sys/fs/cgroup/cpu | grep -c "^eir-run-" || true
