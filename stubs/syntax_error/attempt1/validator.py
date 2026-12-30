#!/usr/bin/env python3
"""Validator for "Pairs with sum k". Exit 0 = valid, exit 1 = invalid.

Every generated input passes through here before it is used to judge a solution,
so a broken generator can never make a correct solution look wrong.
"""

import sys

N_MIN, N_MAX = 1, 200000
A_MIN, A_MAX = -2 * 10 ** 9, 2 * 10 ** 9
K_MIN, K_MAX = -4 * 10 ** 9, 4 * 10 ** 9


def fail(message):
    print("invalid: " + message, file=sys.stderr)
    raise SystemExit(1)


def main():
    tokens = sys.stdin.read().split()
    if len(tokens) < 2:
        fail("expected at least 2 tokens (n k), got %d" % len(tokens))
    try:
        values = [int(t) for t in tokens]
    except ValueError as exc:
        fail("non-integer token (%s)" % exc)

    n, k = values[0], values[1]
    if not (N_MIN <= n <= N_MAX):
        fail("n=%d outside %d <= n <= %d" % (n, N_MIN, N_MAX))
    if not (K_MIN <= k <= K_MAX):
        fail("k=%d outside %d <= k <= %d" % (k, K_MIN, K_MAX))
    if len(values) != 2 + n:
        fail("declared n=%d but %d value(s) followed" % (n, len(values) - 2))
    for index, value in enumerate(values[2:]):
        if not (A_MIN <= value <= A_MAX):
            fail("a[%d]=%d outside %d <= a_i <= %d" % (index, value, A_MIN, A_MAX))


main()
