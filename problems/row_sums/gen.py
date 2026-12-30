#!/usr/bin/env python3
"""Generator for "Row sums of a matrix": `<rows> <cols>` then every cell."""

import argparse
import random
import sys

VMAX = 10 ** 9


def emit(rows):
    cols = len(rows[0]) if rows else 0
    print(len(rows), cols)
    print(" ".join(str(cell) for row in rows for cell in row))
    print("SIZE rows=%d cols=%d" % (len(rows), cols), file=sys.stderr)


def block(rnd, rows, cols, low, high):
    return [[rnd.randint(low, high) for _ in range(cols)] for _ in range(rows)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()

    rnd = random.Random("row_sums|%s|%d" % (args.shape, args.seed))
    cap = max(1, args.n_cap)
    shape = args.shape

    if shape == "random_tiny":
        emit(block(rnd, rnd.randint(1, 2), rnd.randint(1, 2), -5, 5))

    elif shape == "min_n":
        emit([[[0], [-1], [VMAX], [-VMAX], [1]][args.seed % 5]])

    elif shape == "all_negative":
        emit(block(rnd, min(rnd.randint(2, 4), cap), rnd.randint(1, 3), -10, -1))

    elif shape == "all_equal":
        value = [0, 1, -3, VMAX][args.seed % 4]
        rows = min(rnd.randint(2, 4), cap)
        cols = rnd.randint(1, 3)
        emit([[value] * cols for _ in range(rows)])

    elif shape == "extreme_values":
        rows = min(2 + (args.seed % 2), cap)
        cols = 2 + (args.seed % 2)
        emit(block(rnd, rows, cols, VMAX - 1000, VMAX))

    elif shape == "random_small":
        emit(block(rnd, min(rnd.randint(1, 4), cap), rnd.randint(1, 4), -10, 10))

    elif shape in ("sorted_asc", "sorted_desc"):
        rows = min(rnd.randint(2, 4), cap)
        cols = rnd.randint(1, 3)
        grid = block(rnd, rows, cols, -5, 5)
        grid.sort(key=lambda row: row[0], reverse=(shape == "sorted_desc"))
        emit(grid)

    elif shape == "random_medium":
        emit(block(rnd, min(rnd.randint(20, 200), cap), rnd.randint(1, 5), -1000, 1000))

    elif shape == "max_n":
        rows = cap
        cols = max(1, min(10, 4000 // max(1, rows)))
        emit(block(rnd, rows, cols, -VMAX, VMAX))

    else:
        sys.exit("row_sums gen: unknown shape %r" % shape)


if __name__ == "__main__":
    main()
