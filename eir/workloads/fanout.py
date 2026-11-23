"""Many light processes (controller-overhead experiment): N processes that each do a
little hashing and then sleep, so per-PID tracking has N units to sample."""
import os
import time

from .common import Progress, base_parser, hash_until


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--n", type=int, default=16, help="total number of processes")
    args = ap.parse_args()
    prog = Progress(args.progress)
    end = time.monotonic() + args.duration
    children = []
    for _ in range(args.n - 1):
        pid = os.fork()
        if pid == 0:
            children = None
            break
        children.append(pid)
    state = None
    while time.monotonic() < end:
        state = hash_until(prog, cpu_until=time.process_time() + 0.002, state=state)
        time.sleep(0.05)
    if children is None:
        os._exit(0)
    for pid in children:
        os.waitpid(pid, 0)


if __name__ == "__main__":
    main()
