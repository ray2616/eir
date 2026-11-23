"""Shared helpers for workloads.

Progress is a uint64 counter in a shared mmap'd file, so updating it needs no system
call (no voluntary context switch that would disturb the blocking-based detector) and
the controller can read it at any time, even after the workload is SIGKILLed.
"""
import argparse
import hashlib
import mmap
import os
import struct
import time

CHUNK = 2000  # hashes between progress updates


class Progress:
    """slot 0: hashes done, slot 1: CPU-microseconds of work done (benign jobs)."""

    def __init__(self, path, create=True):
        if create:
            with open(path, "wb") as f:
                f.write(b"\0" * 16)
        self._f = open(path, "r+b")
        self._mm = mmap.mmap(self._f.fileno(), 16)
        self._mv = memoryview(self._mm).cast("Q")

    def add(self, hashes, cpu_us=0):
        self._mv[0] += hashes
        if cpu_us:
            self._mv[1] += cpu_us


def read_progress(path):
    try:
        with open(path, "rb") as f:
            return struct.unpack("QQ", f.read(16))
    except (OSError, struct.error):
        return (0, 0)


def hash_until(prog, deadline=None, cpu_until=None, state=None):
    """SHA-256 chain (cryptominer CPU profile). Stops at a wall-clock deadline
    (time.monotonic, vDSO: no syscall) or when process CPU time reaches cpu_until."""
    h = hashlib.sha256
    x = state if state is not None else b"eir-progress"
    while True:
        for _ in range(CHUNK):
            x = h(x).digest()
        prog.add(CHUNK)
        if deadline is not None and time.monotonic() >= deadline:
            return x
        if cpu_until is not None and time.process_time() >= cpu_until:
            return x


def base_parser(desc):
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument("--progress", required=True, help="path of the shared progress file")
    ap.add_argument("--duration", type=float, default=30.0, help="wall-clock seconds")
    return ap


def pin_note():
    return f"pid={os.getpid()}"
