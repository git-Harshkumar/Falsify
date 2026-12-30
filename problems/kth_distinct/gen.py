#!/usr/bin/env python3
"""Generator for "Kth Distinct String in an Array".

    python gen.py --shape random_tiny --seed 0 --n-cap 400

Prints one input on stdout and "SIZE n=<n>" on stderr.
"""
import argparse
import random
import string
import sys

NMAX = 1000


def word(rnd, lo=1, hi=5):
    return "".join(rnd.choice(string.ascii_lowercase) for _ in range(rnd.randint(lo, hi)))


def emit(arr, k):
    print(len(arr), k)
    print(" ".join(arr))
    print("SIZE n=%d" % len(arr), file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()
    rnd = random.Random("kth_distinct|%s|%d" % (args.shape, args.seed))
    cap = max(1, min(args.n_cap, NMAX))
    shape = args.shape

    if shape == "random_tiny":
        n = rnd.randint(1, 4)
        arr = [word(rnd) for _ in range(n)]
        if rnd.random() < 0.6 and n >= 2:
            arr[-1] = arr[0]
        emit(arr, rnd.randint(1, n))

    elif shape == "min_n":
        emit([word(rnd)], 1)

    elif shape == "all_equal":
        n = min(rnd.randint(5, 8), cap)
        w = word(rnd)
        emit([w] * n, rnd.randint(1, n))

    elif shape == "random_small":
        n = min(rnd.randint(2, 12), cap)
        arr = [word(rnd, 1, 2) for _ in range(n)]
        emit(arr, rnd.randint(1, n))

    elif shape in ("sorted_asc", "sorted_desc"):
        n = min(rnd.randint(2, 12), cap)
        arr = sorted(word(rnd, 1, 2) for _ in range(n))
        if shape == "sorted_desc":
            arr.reverse()
        emit(arr, rnd.randint(1, n))

    elif shape == "random_medium":
        n = min(rnd.randint(50, 200), cap)
        arr = [word(rnd, 1, 3) for _ in range(n)]
        emit(arr, rnd.randint(1, n))

    elif shape == "max_n":
        n = min(cap, NMAX)
        arr = [word(rnd, 1, 3) for _ in range(n)]
        emit(arr, rnd.randint(1, n))

    else:
        print("unknown shape: %s" % shape, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
