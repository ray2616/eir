"""Live monitor: verdict tiers, procfs parsing, HTTP guards, and an end-to-end run on the
real kernel (skipped unless root with cgroup-v1 cpu/cpuacct/freezer, i.e. inside EirLab)."""
import http.client
import json
import os
import threading
import time
import unittest

from eir.core.eir import EirUnit
from eir.core.params import REAL_EIR, REAL_VALKYRIE
from eir.core.valkyrie import ValkyrieUnit
from eir.monitor import risk

ON_LINUX = os.path.isdir("/proc/self")


def kernel_ready():
    try:
        from eir.kernel import cgroups as CG
        CG.check_available()
        return True
    except Exception:
        return False


class TestRisk(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(risk.level_of(0.0), risk.BENIGN)
        self.assertEqual(risk.level_of(0.333), risk.BENIGN)
        self.assertEqual(risk.level_of(1 / 3), risk.SUSPICIOUS)
        self.assertEqual(risk.level_of(0.66), risk.SUSPICIOUS)
        self.assertEqual(risk.level_of(2 / 3), risk.MALICIOUS)
        self.assertEqual(risk.level_of(1.0), risk.MALICIOUS)
        self.assertEqual(risk.level_of(0.0, terminated=True), risk.TERMINATED)

    def test_eir_score_is_fraction_of_threshold(self):
        u = EirUnit(REAL_EIR)
        self.assertEqual(risk.score_of(u), 0.0)
        u.observe(1)
        self.assertAlmostEqual(risk.score_of(u), u.a / u.h)
        # a steady attacker crosses each tier and is stopped after 9 labels (draft: 2.25 CPU-s)
        levels = [risk.level_of(risk.score_of(u))]
        for _ in range(7):
            u.observe(1)
            levels.append(risk.level_of(risk.score_of(u)))
        self.assertEqual(levels[0], risk.BENIGN)
        self.assertIn(risk.SUSPICIOUS, levels)
        self.assertEqual(levels[-1], risk.MALICIOUS)
        self.assertTrue(u.observe(1))

    def test_benign_rate_stays_benign_on_average(self):
        # one false flag is not enough to leave the benign tier, and the evidence decays
        u = EirUnit(REAL_EIR)
        u.observe(1)
        self.assertEqual(risk.level_of(risk.score_of(u)), risk.BENIGN)
        u.observe(0)
        self.assertEqual(u.S, 0.0)

    def test_valkyrie_score_is_throttle_depth(self):
        v = ValkyrieUnit(REAL_VALKYRIE)
        v.observe(1)
        self.assertAlmostEqual(risk.score_of(v), 1 - v.share)
        self.assertEqual(risk.score_of(None), 0.0)

    def test_explain(self):
        u = EirUnit(REAL_EIR)
        self.assertIn("No evidence yet", risk.explain(u, 0, 0, 0.59, risk.BENIGN))
        u.observe(1)
        self.assertIn("rising", risk.explain(u, 1, 1, 0.59, risk.BENIGN))


@unittest.skipUnless(ON_LINUX, "needs procfs")
class TestProcScan(unittest.TestCase):
    def test_self(self):
        from eir.monitor import procscan
        me = procscan.read_proc(os.getpid())
        self.assertIsNotNone(me)
        self.assertEqual(me.pid, os.getpid())
        self.assertEqual(me.ppid, os.getppid())
        self.assertIn("python", me.cmdline)
        self.assertGreater(me.rss_kb, 0)
        table = procscan.scan()
        self.assertIn(os.getpid(), table)
        self.assertIn(os.getpid(), procscan.ancestors(os.getpid()))
        self.assertIn(os.getppid(), procscan.ancestors(os.getpid()))
        self.assertEqual(procscan.descendants(os.getpid(), table)[0], os.getpid())


class FakeMonitor:
    """Just enough of Monitor for the HTTP layer."""

    def __init__(self):
        self.snapshot_bytes = b'{"ok": true}'
        self.snapshot_version = 1
        self.snapshot_cond = threading.Condition()
        self.launched = []

    def launch(self, workload, policy, mode, duration):
        self.launched.append((workload, policy, mode, duration))
        return "J1"


class TestServerGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from eir.monitor.server import serve
        cls.mon = FakeMonitor()
        cls.httpd = serve(cls.mon, "127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        # the Host allow-list is built from the requested port; rebuild it for the real one
        from eir.monitor.server import make_handler
        cls.httpd.RequestHandlerClass = make_handler(cls.mon, cls.port)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": f"localhost:{self.port}"}
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_state_and_static(self):
        st, data = self.req("GET", "/api/state")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(data), {"ok": True})
        st, data = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b"EIR Process Monitor", data)

    def test_path_traversal_blocked(self):
        st, _ = self.req("GET", "/../engine.py")
        self.assertEqual(st, 404)

    def test_bad_host_rejected(self):
        st, _ = self.req("GET", "/api/state", headers={"Host": "evil.example:80"})
        self.assertEqual(st, 403)

    def test_post_needs_header_and_same_origin(self):
        body = {"workload": "miner"}
        st, _ = self.req("POST", "/api/launch", body, {"Content-Type": "application/json"})
        self.assertEqual(st, 403)
        st, _ = self.req("POST", "/api/launch", body, {"Content-Type": "text/plain", "X-EIR-Request": "1"})
        self.assertEqual(st, 403)
        st, _ = self.req("POST", "/api/launch", body, {"Content-Type": "application/json", "X-EIR-Request": "1",
                                                       "Origin": "http://evil.example"})
        self.assertEqual(st, 403)
        self.assertEqual(self.mon.launched, [])
        st, data = self.req("POST", "/api/launch", body, {"Content-Type": "application/json", "X-EIR-Request": "1",
                                                          "Origin": f"http://localhost:{self.port}"})
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(data)["job"], "J1")


@unittest.skipUnless(ON_LINUX and kernel_ready(), "needs root and cgroup-v1 cpu/cpuacct/freezer (run in EirLab)")
class TestMonitorEndToEnd(unittest.TestCase):
    def test_attack_killed_benign_survives_pidhop_contrast(self):
        from eir.monitor.engine import Monitor
        m = Monitor(observe_host=False).start()
        try:
            miner = m.launch("miner", "eir", "lineage", 60)
            media = m.launch("periodic", "eir", "lineage", 60)
            hop_eir = m.launch("pidhop", "eir", "lineage", 60)
            hop_valk = m.launch("pidhop", "valkyrie", "pid", 15)
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                with m.lock:
                    done = (m.jobs[miner].status != "running" and m.jobs[hop_eir].status != "running"
                            and m.jobs[media].status != "running" and m.jobs[hop_valk].status != "running")
                if done:
                    break
                time.sleep(0.5)
            with m.lock:
                jm, jp, je, jv = m.jobs[miner], m.jobs[media], m.jobs[hop_eir], m.jobs[hop_valk]
                # W1/W3/W4: a steady miner is stopped after ~9 labels = ~2.25-2.75 CPU-s, while throttled
                self.assertEqual(jm.status, "terminated")
                self.assertTrue(2.0 <= jm.killed_cpu <= 3.5, jm.killed_cpu)
                # a media-like benign job blocks every frame: never flagged, never killed
                self.assertEqual(jp.status, "completed")
                self.assertIsNone(jp.killed_at)
                # W2: the lineage catches the PID hopper ...
                self.assertEqual(je.status, "terminated")
                self.assertTrue(je.killed_cpu <= 3.5, je.killed_cpu)
                # ... while per-PID Valkyrie sees a stream of fresh PIDs and the attack runs to the end
                self.assertEqual(jv.status, "completed")
                self.assertGreater(len(jv.units), 10)
                self.assertGreater(jv.cpu_s, 10.0)
                snap = json.loads(m.snapshot_bytes)
                self.assertIn("rows", snap)
                self.assertGreaterEqual(snap["counts"]["terminated"], 0)
        finally:
            m.shutdown()
        from eir.kernel import cgroups as CG
        self.assertFalse(os.path.isdir(os.path.join(CG.ROOTS["cpu"], m.run_cg.rel)))


if __name__ == "__main__":
    unittest.main()
