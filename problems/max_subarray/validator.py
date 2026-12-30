#!/usr/bin/env python3
"""Validator for "Maximum subarray sum"."""

import sys

N_MIN, N_MAX = 1, 200000
A_MIN, A_MAX = -10 ** 9, 10 ** 9


def fail(message):
    print("invalid: " + message, file=sys.stderr)
    raise SystemExit(1)


def main():
    tokens = sys.stdin.read().split()
    if not tokens:
        fail("empty input")
    try:
        values = [int(t) for t in tokens]
    except ValueError as exc:
        fail("non-integer token (%s)" % exc)
    n = values[0]
    if not (N_MIN <= n <= N_MAX):
        fail("n=%d outside %d <= n <= %d" % (n, N_MIN, N_MAX))
    if len(values) != 1 + n:
        fail("declared n=%d but %d value(s) followed" % (n, len(values) - 1))
    for index, value in enumerate(values[1:]):
        if not (A_MIN <= value <= A_MAX):
            fail("a[%d]=%d outside %d <= a_i <= %d" % (index, value, A_MIN, A_MAX))


main()
