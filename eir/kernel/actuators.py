"""Actuators (RQ2 / W3): how a share s in [0, 1] is enforced on a unit's cgroup.

quota   hard CFS bandwidth limit (cpu.cfs_quota_us); works with or without contention.
weight  CFS weight (cpu.shares); proportional only under contention, no effect on an idle core.
signal  SIGSTOP/SIGCONT duty cycle in a background thread (period 100 ms).
"""
import os
import signal
import threading
import time

ACTUATORS = ("quota", "weight", "signal")


class Actuator:
    def __init__(self, cg, cores=1.0, period_us=100_000):
        self.cg = cg
        self.cores = cores
        self.period_us = period_us
        self.share = 1.0

    def apply(self, share):
        self.share = share

    def stop(self):
        pass


class QuotaActuator(Actuator):
    def apply(self, share):
        super().apply(share)
        return self.cg.set_quota(share, self.cores, self.period_us)


class WeightActuator(Actuator):
    def apply(self, share):
        super().apply(share)
        return self.cg.set_weight(share)


class SignalActuator(Actuator):
    def __init__(self, cg, cores=1.0, period_us=100_000):
        super().__init__(cg, cores, period_us)
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _signal_all(self, sig):
        for pid in self.cg.procs():
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass

    def _loop(self):
        P = self.period_us / 1e6
        while not self._stop.is_set():
            s = self.share
            if s >= 1.0:
                self._signal_all(signal.SIGCONT)
                time.sleep(P)
                continue
            self._signal_all(signal.SIGCONT)
            time.sleep(s * P)
            self._signal_all(signal.SIGSTOP)
            time.sleep((1 - s) * P)
        self._signal_all(signal.SIGCONT)

    def apply(self, share):
        super().apply(share)
        return round(share, 4)

    def stop(self):
        self._stop.set()
        self._t.join(timeout=1)


def make_actuator(kind, cg, cores=1.0, period_us=100_000):
    return {"quota": QuotaActuator, "weight": WeightActuator, "signal": SignalActuator}[kind](cg, cores, period_us)
