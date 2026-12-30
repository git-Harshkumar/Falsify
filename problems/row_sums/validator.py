#!/usr/bin/env python3
"""Validator for "Row sums of a matrix"."""

import sys

ROWS_MIN, ROWS_MAX = 1, 200000
COLS_MIN, COLS_MAX = 1, 200000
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
    if len(values) < 2:
        fail("expected at least the row count and the column count")
    rows, cols = values[0], values[1]
    if not (ROWS_MIN <= rows <= ROWS_MAX):
        fail("rows=%d outside %d <= rows <= %d" % (rows, ROWS_MIN, ROWS_MAX))
    if not (COLS_MIN <= cols <= COLS_MAX):
        fail("cols=%d outside %d <= cols <= %d" % (cols, COLS_MIN, COLS_MAX))
    cells = values[2:]
    if len(cells) != rows * cols:
        fail("declared %d x %d = %d cells but %d followed" % (rows, cols, rows * cols,
                                                              len(cells)))
    for index, value in enumerate(cells):
        if not (A_MIN <= value <= A_MAX):
            fail("cell %d = %d outside %d <= cell <= %d" % (index, value, A_MIN, A_MAX))


main()
