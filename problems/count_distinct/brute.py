#!/usr/bin/env python3
"""Brute force for "Distinct values per test case"."""

import sys


def main():
    data = sys.stdin.read().split()
    pos = 0
    t = int(data[pos])
    pos += 1
    out = []
    for _ in range(t):
        n = int(data[pos])
        pos += 1
        out.append(str(len(set(data[pos:pos + n]))))
        pos += n
    print("\n".join(out))


main()
