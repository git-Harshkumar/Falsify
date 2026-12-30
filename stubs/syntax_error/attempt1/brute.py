#!/usr/bin/env python3
"""Brute force for "Pairs with sum k": O(n^2), obviously correct, the oracle."""

import sys


def main():
    data = sys.stdin.read().split()
    n, k = int(data[0]), int(data[1])
    a = [int(x) for x in data[2:2 + n]]
    total = 0
    for i in range(n):
        ai = a[i]
        for j in range(i + 1, n):
            if ai + a[j] == k:
                total += 1
    print(total)


main()
