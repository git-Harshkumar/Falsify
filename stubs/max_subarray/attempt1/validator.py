#!/usr/bin/env python3
"""Validator for "Maximum subarray sum". Exit 0 = valid, 1 = invalid."""

import sys

N_MAX = 200000
VMAX = 10 ** 9


def bad(message):
    print("invalid: " + message, file=sys.stderr)
    raise SystemExit(1)


def main():
    tokens = sys.stdin.read().split()
    if not tokens:
        bad("empty input")
    try:
        n = int(tokens[0])
    except ValueError:
        bad("the first token is not an integer")
    if not 1 <= n <= N_MAX:
        bad("n=%d outside 1 <= n <= %d" % (n, N_MAX))
    if len(tokens) - 1 != n:
        bad("declared n=%d but %d value(s) followed" % (n, len(tokens) - 1))
    for index, token in enumerate(tokens[1:]):
        try:
            value = int(token)
        except ValueError:
            bad("a[%d] is not an integer (%r)" % (index, token))
        if not -VMAX <= value <= VMAX:
            bad("a[%d]=%d outside -%d <= a_i <= %d" % (index, value, VMAX, VMAX))


main()
