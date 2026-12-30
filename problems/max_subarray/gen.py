#!/usr/bin/env python3
"""Generator for "Maximum subarray sum". Same shape contract as pair_sum/gen.py."""

import argparse
import random
import sys

VMAX = 10 ** 9


def emit(a):
    print(len(a))
    print(" ".join(str(x) for x in a))
    print("SIZE n=%d" % len(a), file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()

    rnd = random.Random("max_subarray|%s|%d" % (args.shape, args.seed))
    cap = max(1, args.n_cap)
    shape = args.shape

    if shape == "random_tiny":
        n = rnd.randint(1, 4)
        emit([rnd.randint(-5, 5) for _ in range(n)])

    elif shape == "min_n":
        emit([[0, -1, -5, VMAX, -VMAX][args.seed % 5]])

    elif shape == "all_negative":
        n = min(rnd.randint(2, 6), cap)
        emit([rnd.randint(-10, -1) for _ in range(n)])

    elif shape == "all_equal":
        n = min(rnd.randint(2, 5), cap)
        emit([[0, 1, -3, VMAX][args.seed % 4]] * n)

    elif shape == "extreme_values":
        n = min(2 + (args.seed % 2), cap)
        emit([VMAX] * n)

    elif shape == "random_small":
        n = min(rnd.randint(2, 12), cap)
        emit([rnd.randint(-10, 10) for _ in range(n)])

    elif shape in ("sorted_asc", "sorted_desc"):
        n = min(rnd.randint(3, 8), cap)
        emit(sorted((rnd.randint(-5, 5) for _ in range(n)), reverse=(shape == "sorted_desc")))

    elif shape == "random_medium":
        n = min(rnd.randint(50, 200), cap)
        emit([rnd.randint(-1000, 1000) for _ in range(n)])

    elif shape == "max_n":
        emit([rnd.randint(-VMAX, VMAX) for _ in range(cap)])

    else:
        sys.exit("max_subarray gen: unknown shape %r" % shape)


if __name__ == "__main__":
    main()
