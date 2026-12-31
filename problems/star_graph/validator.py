#!/usr/bin/env python3
"""Validator for "Find Center of Star Graph": n, then n-1 edges that really are a star."""

import sys

N_MIN, N_MAX = 3, 100000
LABEL_MIN, LABEL_MAX = 1, 100000


def fail(message):
    print("invalid: " + message, file=sys.stderr)
    raise SystemExit(1)


def main():
    tokens = sys.stdin.read().split()
    if not tokens:
        fail("empty input")
    try:
        values = [int(token) for token in tokens]
    except ValueError as exc:
        fail("non-integer token (%s)" % exc)
    n = values[0]
    if not (N_MIN <= n <= N_MAX):
        fail("n=%d outside %d <= n <= %d" % (n, N_MIN, N_MAX))
    edges = values[1:]
    if len(edges) != 2 * (n - 1):
        fail("n=%d needs %d edge values and %d followed" % (n, 2 * (n - 1), len(edges)))
    degree = {}
    for index in range(0, len(edges), 2):
        u, v = edges[index], edges[index + 1]
        for label in (u, v):
            if not (LABEL_MIN <= label <= LABEL_MAX):
                fail("node %d outside %d <= label <= %d" % (label, LABEL_MIN, LABEL_MAX))
        if u == v:
            fail("edge %d is a self-loop on %d" % (index // 2, u))
        degree[u] = degree.get(u, 0) + 1
        degree[v] = degree.get(v, 0) + 1
    for label in range(1, n + 1):
        if label not in degree:
            fail("node %d appears in no edge" % label)
    centres = [label for label, count in degree.items() if count == n - 1]
    if len(centres) != 1:
        fail("%d node(s) have degree n-1; a star has exactly one" % len(centres))
    for label, count in degree.items():
        if count not in (1, n - 1):
            fail("node %d has degree %d; in a star every node but the centre has 1"
                 % (label, count))


main()
