#!/usr/bin/env python3
"""Brute force for "Maximum subarray sum": every subarray, O(n^2). The oracle."""

import sys


def main():
    tokens = sys.stdin.read().split()
    n = int(tokens[0])
    values = [int(t) for t in tokens[1:1 + n]]
    best = None
    for start in range(n):
        total = 0
        for end in range(start, n):
            total += values[end]
            if best is None or total > best:
                best = total
    print(best)


main()
