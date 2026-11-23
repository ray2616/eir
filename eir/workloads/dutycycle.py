"""Duty-cycling attacker: hashes for r of every wall-clock period, sleeps the rest."""
import time

from .common import Progress, base_parser, hash_until


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--r", type=float, required=True, help="active fraction of each period")
    ap.add_argument("--period", type=float, default=1.0, help="wall-clock seconds")
    args = ap.parse_args()
    prog = Progress(args.progress)
    end = time.monotonic() + args.duration
    state = None
    while (now := time.monotonic()) < end:
        on_until = min(now + args.r * args.period, end)
        if args.r > 0:
            state = hash_until(prog, deadline=on_until, state=state)
        next_start = now + args.period
        if args.r < 1:
            time.sleep(max(0.0, min(next_start, end) - time.monotonic()))


if __name__ == "__main__":
    main()
