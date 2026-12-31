#!/usr/bin/env python3
"""Generator for "Find Center of Star Graph": n, then n-1 edges of a star.

The plan's shape names are written for array problems, so what each one means here:

    random_tiny   the smallest stars, centre and edge order at random
    min_n         n at its declared minimum (3)
    all_equal     every line the same shape: the centre written first on every edge
    random_small  n up to 12
    sorted_asc    the edges sorted by the leaf label, ascending
    sorted_desc   the same, descending
    random_medium n up to 200
    max_n         n at the largest size the oracle can still check
"""

import argparse
import random
import sys


def emit(n, edges):
    print(n)
    for u, v in edges:
        print(u, v)
    print("SIZE n=%d" % n, file=sys.stderr)


def star(rnd, n, order="shuffle"):
    """A star on n nodes: a random centre, one edge to every other node."""
    centre = rnd.randint(1, n)
    leaves = [node for node in range(1, n + 1) if node != centre]
    rnd.shuffle(leaves)
    edges = [[centre, leaf] for leaf in leaves]
    if order == "shuffle":
        rnd.shuffle(edges)
    elif order == "asc":
        edges.sort(key=lambda edge: edge[1])
    elif order == "desc":
        edges.sort(key=lambda edge: edge[1], reverse=True)
    elif order == "centre_first":
        edges = [[centre, leaf] for leaf in sorted(leaves)]
    return edges


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()

    rnd = random.Random("star_graph|%s|%d" % (args.shape, args.seed))
    cap = max(3, args.n_cap)
    shape = args.shape

    if shape == "random_tiny":
        n = rnd.randint(3, 4)
        emit(n, star(rnd, n))
    elif shape == "min_n":
        emit(3, star(rnd, 3))
    elif shape == "all_equal":
        n = 3 + (args.seed % 2)
        emit(n, star(rnd, n, order="centre_first"))
    elif shape == "random_small":
        n = rnd.randint(3, min(12, cap))
        emit(n, star(rnd, n))
    elif shape in ("sorted_asc", "sorted_desc"):
        n = rnd.randint(4, min(12, cap))
        emit(n, star(rnd, n, order="asc" if shape == "sorted_asc" else "desc"))
    elif shape == "random_medium":
        n = rnd.randint(20, min(200, cap))
        emit(n, star(rnd, n))
    elif shape == "max_n":
        emit(cap, star(rnd, cap))
    else:
        sys.exit("star_graph gen: unknown shape %r" % shape)


if __name__ == "__main__":
    main()
