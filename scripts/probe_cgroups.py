#!/usr/bin/env python3
"""Phase 0 probe: does cgroup-v1 CPU quota throttling work here?

Checks (run as root inside the WSL distro):
  1. baseline: a pinned busy loop gets ~1.0 core
  2. quota:    the same loop inside a cgroup with cfs_quota=25% gets ~0.25 core
  3. lineage:  a child forked inside the cgroup is automatically in the cgroup
  4. freezer:  the v1 freezer controller can freeze/thaw the group
  5. kill:     SIGKILL-ing everything in cgroup.procs empties the group
Cleans up all probe cgroups at the end.
"""
import os, signal, subprocess, sys, time

CPU = "/sys/fs/cgroup/cpu"
FRZ = "/sys/fs/cgroup/freezer"
NAME = "eir_probe"
CLK = os.sysconf("SC_CLK_TCK")
PERIOD_US, QUOTA_US = 100_000, 25_000


def wr(path, val):
    with open(path, "w") as f:
        f.write(str(val))


def rd(path):
    with open(path) as f:
        return f.read().strip()


def cpu_secs(pid):
    fields = rd(f"/proc/{pid}/stat").rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / CLK  # utime + stime


def busy(core="2"):
    return subprocess.Popen(["taskset", "-c", core, sys.executable, "-c", "while True: pass"])


def measure(pid, secs=3.0):
    c0, t0 = cpu_secs(pid), time.monotonic()
    time.sleep(secs)
    return (cpu_secs(pid) - c0) / (time.monotonic() - t0)


def procs(group):
    return [int(p) for p in rd(f"{group}/cgroup.procs").split()]


def check(name, ok, detail):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return ok


def main():
    if os.geteuid() != 0:
        sys.exit("run as root")
    results = []
    g = f"{CPU}/{NAME}"
    fg = f"{FRZ}/{NAME}"
    os.makedirs(g, exist_ok=True)
    try:
        # 1. baseline
        p = busy()
        time.sleep(0.5)
        base = measure(p.pid)
        results.append(check("baseline", base > 0.85, f"{base:.3f} cores"))

        # 2. quota
        wr(f"{g}/cpu.cfs_period_us", PERIOD_US)
        wr(f"{g}/cpu.cfs_quota_us", QUOTA_US)
        wr(f"{g}/cgroup.procs", p.pid)
        time.sleep(0.5)
        q = measure(p.pid)
        results.append(check("quota 25%", abs(q - 0.25) < 0.05, f"{q:.3f} cores"))
        p.kill(); p.wait()

        # 3. lineage: parent joins group, then forks a child
        code = ("import os,time\n"
                "pid=os.fork()\n"
                "if pid==0:\n    time.sleep(30)\nelse:\n    print(pid,flush=True); time.sleep(30)\n")
        parent = subprocess.Popen(["sh", "-c", f"echo $$ > {g}/cgroup.procs && exec {sys.executable} -c \"$0\"", code],
                                  stdout=subprocess.PIPE, text=True)
        child = int(parent.stdout.readline())
        members = procs(g)
        results.append(check("fork inheritance", parent.pid in members and child in members,
                             f"parent={parent.pid} child={child} members={members}"))

        # 4. freezer
        frz_ok = False
        try:
            os.makedirs(fg, exist_ok=True)
            for pid in members:
                wr(f"{fg}/cgroup.procs", pid)
            wr(f"{fg}/freezer.state", "FROZEN")
            for _ in range(20):
                if rd(f"{fg}/freezer.state") == "FROZEN":
                    frz_ok = True
                    break
                time.sleep(0.05)
            detail = rd(f"{fg}/freezer.state")
        except OSError as e:
            detail = f"error: {e}"
        results.append(check("freezer", frz_ok, detail))

        # 5. kill whole lineage (freeze -> SIGKILL all -> thaw so signals deliver)
        for _ in range(50):
            members = procs(g)
            if not members:
                break
            for pid in members:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if frz_ok:
                wr(f"{fg}/freezer.state", "THAWED")
            time.sleep(0.05)
        parent.wait(timeout=5)
        results.append(check("lineage kill", not procs(g), f"remaining={procs(g)}"))
    finally:
        for d in (g, fg):
            try:
                os.rmdir(d)
            except OSError:
                pass
    print("ALL PASS" if all(results) else "SOME CHECKS FAILED")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
