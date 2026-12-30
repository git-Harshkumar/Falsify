#!/usr/bin/env python3
"""A brute force that is wrong in a way the official samples can catch.

It counts pairs of DISTINCT VALUES that sum to k, so it can never count two
pairs that use the same value, and it can never count a value paired with
itself. That is a real thing people write when they read "pairs" as "pairs of
different numbers".

On the official samples: 5 5 / 1 2 3 4 5 gives 2 (right, by luck), but
4 0 / -1 1 0 0 gives 1 where the answer is 2, because 0 + 0 uses two indices.
Kept in the stub set on purpose: this is the reply the refusal path is tested on.
"""

import sys


def main():
    data = sys.stdin.read().split()
    n, k = int(data[0]), int(data[1])
    a = set(int(x) for x in data[2:2 + n])
    total = 0
    for value in a:
        if k - value in a and value < k - value:
            total += 1
    print(total)


main()
