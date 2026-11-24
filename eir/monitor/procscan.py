"""Host process table from procfs (read-only).

scan() returns {pid: ProcInfo} for every user-space process. Kernel threads (no
cmdline, child of kthreadd) are skipped. CPU time and voluntary blocks come from
eir.kernel.sampler (per-thread schedstat, exact), so observed host processes use the
same evidence source as enforced units.
"""
import os
import pwd
from dataclasses import dataclass

from ..kernel.sampler import proc_stats

CLK_TCK = os.sysconf("SC_CLK_TCK")
PAGE_KB = os.sysconf("SC_PAGE_SIZE") // 1024
STATE_NAMES = {"R": "running", "S": "sleeping", "D": "disk wait", "Z": "zombie",
               "T": "stopped", "t": "traced", "I": "idle", "X": "dead"}


@dataclass
class ProcInfo:
    pid: int
    ppid: int
    comm: str
    cmdline: str
    state: str
    user: str
    threads: int
    rss_kb: int
    start_ticks: int


_users = {}


def _user(uid):
    if uid not in _users:
        try:
            _users[uid] = pwd.getpwuid(uid).pw_name
        except KeyError:
            _users[uid] = str(uid)
    return _users[uid]


def read_proc(pid):
    """ProcInfo for one pid, or None if it is gone or is a kernel thread."""
    base = f"/proc/{pid}"
    try:
        with open(base + "/stat") as f:
            stat = f.read()
        with open(base + "/cmdline", "rb") as f:
            raw = f.read()
        uid = os.stat(base).st_uid
    except OSError:
        return None
    # comm may contain spaces/parens: it is everything between the first '(' and the last ')'
    lp, rp = stat.find("("), stat.rfind(")")
    comm = stat[lp + 1:rp]
    rest = stat[rp + 2:].split()
    state, ppid = rest[0], int(rest[1])
    threads, start_ticks, rss_pages = int(rest[17]), int(rest[19]), int(rest[21])
    if pid == 2 or ppid == 2 or (not raw and state != "Z"):
        return None  # kernel thread
    cmd = raw.replace(b"\0", b" ").decode(errors="replace").strip() or f"[{comm}]"
    return ProcInfo(pid=pid, ppid=ppid, comm=comm, cmdline=cmd, state=state, user=_user(uid),
                    threads=threads, rss_kb=rss_pages * PAGE_KB, start_ticks=start_ticks)


def scan():
    out = {}
    for name in os.listdir("/proc"):
        if name.isdigit():
            info = read_proc(int(name))
            if info is not None:
                out[info.pid] = info
    return out


def ancestors(pid):
    """Set of ancestor pids of `pid` (including pid itself), via /proc/<pid>/stat."""
    seen = set()
    while pid > 0 and pid not in seen:
        seen.add(pid)
        info = read_proc(pid)
        if info is None:
            break
        pid = info.ppid
    return seen


def descendants(pid, table=None):
    """pid plus all its live descendants (from one scan)."""
    table = table if table is not None else scan()
    children = {}
    for p in table.values():
        children.setdefault(p.ppid, []).append(p.pid)
    out, stack = [], [pid]
    while stack:
        p = stack.pop()
        out.append(p)
        stack.extend(children.get(p, []))
    return out


__all__ = ["ProcInfo", "scan", "read_proc", "ancestors", "descendants", "proc_stats", "STATE_NAMES", "CLK_TCK"]
