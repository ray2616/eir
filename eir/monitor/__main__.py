"""Run the live EIR process monitor and its dashboard.

  python3 -m eir.monitor [--port 8765] [--host 127.0.0.1] [--no-host-scan]

Must run as root on a host with the cgroup-v1 cpu, cpuacct and freezer controllers
(EirLab: wsl -d EirLab -u root). Then open http://localhost:8765 in a browser.
"""
import argparse
import signal
import sys
import threading

from .engine import Monitor
from .server import serve


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1", help="bind address (keep it on loopback)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-host-scan", action="store_true", help="only monitor launched or contained jobs")
    args = ap.parse_args(argv)

    monitor = Monitor(observe_host=not args.no_host_scan).start()
    httpd = serve(monitor, args.host, args.port)
    done = threading.Event()

    def stop(*_):
        if not done.is_set():
            done.set()
            threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)      # terminal / wsl.exe closed: still clean up cgroups
    print(f"EIR monitor on http://localhost:{args.port}  (cgroup {monitor.run_cg.rel}; Ctrl+C to stop)",
          flush=True)
    try:
        httpd.serve_forever(poll_interval=0.25)
    finally:
        monitor.shutdown()
        httpd.server_close()
        print("monitor stopped; all job cgroups removed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
