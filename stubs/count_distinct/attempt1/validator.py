#!/usr/bin/env python3
"""Validator for "Distinct values per test case"."""

import sys

T_MIN, T_MAX = 1, 10000
N_MIN, N_MAX = 1, 200000
A_MIN, A_MAX = 1, 10 ** 9
TOTAL_N_MAX = 200000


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

    t = values[0]
    if not (T_MIN <= t <= T_MAX):
        fail("t=%d outside %d <= t <= %d" % (t, T_MIN, T_MAX))

    pos = 1
    total = 0
    for case in range(t):
        if pos >= len(values):
            fail("input ended before test case %d of %d" % (case + 1, t))
        n = values[pos]
        pos += 1
        if not (N_MIN <= n <= N_MAX):
            fail("case %d: n=%d outside %d <= n <= %d" % (case + 1, n, N_MIN, N_MAX))
        if pos + n > len(values):
            fail("case %d: declared n=%d but only %d value(s) remain"
                 % (case + 1, n, len(values) - pos))
        for index in range(n):
            value = values[pos + index]
            if not (A_MIN <= value <= A_MAX):
                fail("case %d a[%d]=%d outside %d <= a_i <= %d"
                     % (case + 1, index, value, A_MIN, A_MAX))
        pos += n
        total += n
        if total > TOTAL_N_MAX:
            fail("sum of n over test cases = %d > %d" % (total, TOTAL_N_MAX))

    if pos != len(values):
        fail("%d trailing token(s) after the last test case" % (len(values) - pos))


main()
