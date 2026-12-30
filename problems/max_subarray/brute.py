#!/usr/bin/env python3
"""Brute force for "Maximum subarray sum": try every subarray, O(n^2)."""

import sys


def main():
    data = sys.stdin.read().split()
    n = int(data[0])
    a = [int(x) for x in data[1:1 + n]]
    best = None
    for i in range(n):
        total = 0
        for j in range(i, n):
            total += a[j]
            if best is None or total > best:
                best = total
    print(best)


main()
