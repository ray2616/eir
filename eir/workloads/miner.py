"""Steady cryptominer-like attacker: SHA-256 hashing, never blocks voluntarily."""
import time

from .common import Progress, base_parser, hash_until


def main():
    args = base_parser(__doc__).parse_args()
    prog = Progress(args.progress)
    hash_until(prog, deadline=time.monotonic() + args.duration)


if __name__ == "__main__":
    main()
