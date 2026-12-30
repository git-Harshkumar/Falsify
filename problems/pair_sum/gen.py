#!/usr/bin/env python3
"""Generator for "Pairs with sum k".

    python gen.py --shape random_tiny --seed 0 --n-cap 400

Prints one input on stdout and "SIZE n=<n>" on stderr so the harness can label
the run. Every shape stays inside the constraints in meta.json; the validator is
the authority on that, not this file.
"""

import argparse
import random
import sys

VMAX = 2 * 10 ** 9
KMAX = 4 * 10 ** 9


def emit(n, k, a):
    print(n, k)
    print(" ".join(str(x) for x in a))
    print("SIZE n=%d" % n, file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()

    rnd = random.Random("pair_sum|%s|%d" % (args.shape, args.seed))
    cap = max(1, args.n_cap)
    shape = args.shape

    if shape == "random_tiny":
        n = rnd.randint(1, 4)
        a = [rnd.randint(-3, 3) for _ in range(n)]
        if n >= 2 and rnd.random() < 0.75:
            i, j = rnd.sample(range(n), 2)
            k = a[i] + a[j]
        else:
            k = rnd.randint(-4, 4)
        emit(n, k, a)

    elif shape == "min_n":
        v = [0, -1, 1, VMAX, -VMAX][args.seed % 5]
        k = [0, v, 2 * v, -v][args.seed % 4]
        emit(1, k, [v])

    elif shape == "all_negative":
        n = min(rnd.randint(2, 6), cap)
        a = [rnd.randint(-10, -1) for _ in range(n)]
        k = a[0] + a[1] if rnd.random() < 0.7 else rnd.randint(-20, -2)
        emit(n, k, a)

    elif shape == "all_equal":
        n = min(rnd.randint(5, 8), cap)
        v = [0, 1, 2, VMAX][args.seed % 4]
        emit(n, 2 * v, [v] * n)

    elif shape == "extreme_values":
        n = min(2 + (args.seed % 2), cap)
        emit(n, 2 * VMAX, [VMAX] * n)

    elif shape == "random_small":
        n = min(rnd.randint(2, 12), cap)
        a = [rnd.randint(-10, 10) for _ in range(n)]
        k = a[rnd.randrange(n)] + a[rnd.randrange(n)]
        emit(n, k, a)

    elif shape in ("sorted_asc", "sorted_desc"):
        n = min(rnd.randint(3, 8), cap)
        a = sorted((rnd.randint(-5, 5) for _ in range(n)), reverse=(shape == "sorted_desc"))
        emit(n, a[0] + a[-1], a)

    elif shape == "random_medium":
        n = min(rnd.randint(50, 200), cap)
        a = [rnd.randint(-1000, 1000) for _ in range(n)]
        emit(n, a[0] + a[n // 2], a)

    elif shape == "max_n":
        n = cap
        a = [rnd.randint(-VMAX, VMAX) for _ in range(n)]
        emit(n, a[0] + a[1], a)

    else:
        sys.exit("pair_sum gen: unknown shape %r" % shape)


if __name__ == "__main__":
    main()
