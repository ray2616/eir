"""PID-hopping attacker (W2): an idle supervisor forks a fresh miner worker every L
seconds; each worker mines until its slot ends and exits. If a worker is killed,
the supervisor waits for the next slot and spawns a new one."""
import os
import time

from .common import Progress, base_parser, hash_until


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--L", type=float, required=True, help="worker lifetime in seconds")
    args = ap.parse_args()
    prog = Progress(args.progress)
    end = time.monotonic() + args.duration
    while (t0 := time.monotonic()) < end:
        slot_end = min(t0 + args.L, end)
        pid = os.fork()
        if pid == 0:
            try:
                hash_until(prog, deadline=slot_end)
            finally:
                os._exit(0)
        os.waitpid(pid, 0)
        time.sleep(max(0.0, slot_end - time.monotonic()))


if __name__ == "__main__":
    main()
