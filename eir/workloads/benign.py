"""Benign jobs with a fixed amount of CPU work (finish time grows if throttled).

bursty   (compile-like): CPU bursts with lognormal length, separated by short blocking
                         waits (I/O-like sleeps). Long bursts look miner-like.
periodic (media-like):   fixed CPU per frame, then sleep until the next frame deadline.
"""
import random
import time

from .common import Progress, base_parser, hash_until


def bursty(prog, total_cpu, seed, burst_median, burst_sigma, wait_min, wait_max):
    rng = random.Random(seed)
    start_cpu = time.process_time()
    state = None
    while (done := time.process_time() - start_cpu) < total_cpu:
        b = min(rng.lognormvariate(0, burst_sigma) * burst_median, total_cpu - done)
        t = time.process_time()
        state = hash_until(prog, cpu_until=t + b, state=state)
        prog.add(0, int((time.process_time() - t) * 1e6))
        time.sleep(rng.uniform(wait_min, wait_max))


def periodic(prog, total_cpu, frame_cpu, fps):
    period = 1.0 / fps
    start_cpu = time.process_time()
    next_frame = time.monotonic()
    state = None
    while time.process_time() - start_cpu < total_cpu:
        t = time.process_time()
        state = hash_until(prog, cpu_until=t + frame_cpu, state=state)
        prog.add(0, int((time.process_time() - t) * 1e6))
        next_frame += period
        time.sleep(max(0.0005, next_frame - time.monotonic()))


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--kind", choices=["bursty", "periodic"], required=True)
    ap.add_argument("--cpu", type=float, default=20.0, help="total CPU-seconds of work")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--burst-median", type=float, default=0.12)
    ap.add_argument("--burst-sigma", type=float, default=1.0)
    ap.add_argument("--wait-min", type=float, default=0.005)
    ap.add_argument("--wait-max", type=float, default=0.04)
    ap.add_argument("--frame-cpu", type=float, default=0.008)
    ap.add_argument("--fps", type=float, default=25.0)
    args = ap.parse_args()
    prog = Progress(args.progress)
    if args.kind == "bursty":
        bursty(prog, args.cpu, args.seed, args.burst_median, args.burst_sigma, args.wait_min, args.wait_max)
    else:
        periodic(prog, args.cpu, args.frame_cpu, args.fps)


if __name__ == "__main__":
    main()
