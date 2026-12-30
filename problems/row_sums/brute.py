#!/usr/bin/env python3
"""Brute force for "Row sums of a matrix": add each row up. Python integers do
not overflow, which is the whole point of this fixture."""

import sys


def main():
    data = [int(x) for x in sys.stdin.read().split()]
    rows, cols = data[0], data[1]
    cells = data[2:]
    sums = [sum(cells[r * cols:(r + 1) * cols]) for r in range(rows)]
    print(" ".join(str(total) for total in sums))


main()
