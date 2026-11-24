"""HTTP front end for the monitor (standard library only, no build step).

GET  /                 dashboard (static/index.html)
GET  /api/state        current snapshot (JSON)
GET  /api/stream       server-sent events, one snapshot per epoch
POST /api/launch       {"workload", "policy", "mode", "duration"}
POST /api/adopt        {"pid", "policy"}            contain a host process
POST /api/stop         {"job"}                      kill a job's lineage
POST /api/release      {"job"}                      un-contain an adopted process
POST /api/dismiss      {"job"}                      remove a finished job card

The server binds to 127.0.0.1 by default. It can start and kill processes as root, so
state-changing requests must be same-origin JSON with an X-EIR-Request header (a
cross-site page cannot send that without a CORS preflight, which is never granted),
and the Host header must be a loopback name (DNS-rebinding guard).
"""
import json
import mimetypes
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .engine import MonitorError

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
LOOPBACK = {"localhost", "127.0.0.1", "[::1]"}
MAX_BODY = 4096


def make_handler(monitor, port):
    allowed_hosts = {f"{h}:{port}" for h in LOOPBACK} | LOOPBACK

    class Handler(BaseHTTPRequestHandler):
        server_version = "EIRMonitor/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet: the dashboard polls constantly
            pass

        # ------------------------------------------------------------ helpers
        def _send(self, code, body, ctype="application/json", extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; "
                             "connect-src 'self'; frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self):
            return (self.headers.get("Host") or "").lower() in allowed_hosts

        def _origin_ok(self):
            origin = self.headers.get("Origin")
            if origin is None:
                return True
            return urlparse(origin).netloc.lower() in allowed_hosts

        # ------------------------------------------------------------ GET
        def do_GET(self):
            if not self._host_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "bad host"})
            path = urlparse(self.path).path
            if path == "/api/state":
                return self._send(HTTPStatus.OK, monitor.snapshot_bytes)
            if path == "/api/stream":
                return self._stream()
            if path == "/":
                path = "/index.html"
            name = os.path.normpath(path.lstrip("/"))
            full = os.path.join(STATIC, name)
            if name.startswith("..") or not os.path.isfile(full):
                return self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})
            with open(full, "rb") as f:
                body = f.read()
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            return self._send(HTTPStatus.OK, body, ctype)

        def _stream(self):
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            seen = -1
            try:
                while True:
                    with monitor.snapshot_cond:
                        monitor.snapshot_cond.wait_for(lambda: monitor.snapshot_version != seen, timeout=5)
                        seen, data = monitor.snapshot_version, monitor.snapshot_bytes
                    self.wfile.write(b"data: " + data + b"\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        # ------------------------------------------------------------ POST
        def do_POST(self):
            if not (self._host_ok() and self._origin_ok()):
                return self._send(HTTPStatus.FORBIDDEN, {"error": "cross-origin request refused"})
            if self.headers.get("X-EIR-Request") != "1" or \
                    not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._send(HTTPStatus.FORBIDDEN, {"error": "missing X-EIR-Request header or JSON body"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 <= n <= MAX_BODY:
                return self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._send(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
            path = urlparse(self.path).path
            try:
                if path == "/api/launch":
                    jid = monitor.launch(str(body.get("workload", "")), str(body.get("policy", "eir")),
                                         str(body.get("mode", "lineage")), body.get("duration", 60))
                    return self._send(HTTPStatus.OK, {"ok": True, "job": jid})
                if path == "/api/adopt":
                    jid = monitor.adopt(int(body.get("pid", -1)), str(body.get("policy", "eir")))
                    return self._send(HTTPStatus.OK, {"ok": True, "job": jid})
                actions = {"/api/stop": monitor.stop, "/api/release": monitor.release,
                           "/api/dismiss": monitor.dismiss}
                if path in actions:
                    actions[path](str(body.get("job", "")))
                    return self._send(HTTPStatus.OK, {"ok": True})
            except (MonitorError, ValueError, TypeError) as e:
                return self._send(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(monitor, host="127.0.0.1", port=8765):
    httpd = Server((host, port), make_handler(monitor, port))
    return httpd
