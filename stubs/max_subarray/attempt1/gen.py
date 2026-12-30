#!/usr/bin/env python3
"""Generator for "Maximum subarray sum".

    python gen.py --shape all_negative --seed 0 --n-cap 400

Prints one input on stdout, and "SIZE n=<n>" on stderr for the run label.
"""

import argparse
import random
import sys

VMAX = 10 ** 9


def emit(values):
    print(len(values))
    print(" ".join(str(v) for v in values))
    print("SIZE n=%d" % len(values), file=sys.stderr)


def build(shape, seed, cap):
    rnd = random.Random("maxsub|%s|%d" % (shape, seed))

    if shape == "random_tiny":
        n = min(rnd.randint(1, 4), cap)
        return [rnd.randint(-5, 5) for _ in range(n)]

    if shape == "min_n":
        return [[-1], [0], [-VMAX]][seed % 3]

    if shape == "all_negative":
        n = min(rnd.randint(2, 6), cap)
        return [rnd.randint(-VMAX, -1) for _ in range(n)]

    if shape == "all_equal":
        n = min(rnd.randint(2, 6), cap)
        return [rnd.choice([0, -1, 7, VMAX])] * n

    if shape == "random_small":
        n = min(rnd.randint(2, 12), cap)
        return [rnd.randint(-10, 10) for _ in range(n)]

    if shape in ("sorted_asc", "sorted_desc"):
        n = min(rnd.randint(3, 9), cap)
        values = sorted(rnd.randint(-6, 6) for _ in range(n))
        return values if shape == "sorted_asc" else values[::-1]

    if shape == "random_medium":
        n = min(rnd.randint(50, 200), cap)
        return [rnd.randint(-1000, 1000) for _ in range(n)]

    if shape == "max_n":
        return [rnd.randint(-VMAX, VMAX) for _ in range(cap)]

    sys.exit("max_subarray gen: unknown shape %r" % shape)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()
    values = build(args.shape, args.seed, max(1, args.n_cap))
    if len(values) > max(1, args.n_cap):
        sys.exit("max_subarray gen: %r produced %d values, above the cap"
                 % (args.shape, len(values)))
    emit(values)


if __name__ == "__main__":
    main()
