"""Pairs with sum k - WRONG on duplicates.

The classic two-pointer: sort, walk from both ends, and step both pointers the
moment a pair matches. It passes every sample, because samples rarely have three
equal values that all pair with each other.
"""

import sys


def main():
    data = sys.stdin.read().split()
    n, k = int(data[0]), int(data[1])
    a = sorted(int(x) for x in data[2:2 + n])

    i, j = 0, n - 1
    count = 0
    while i < j:
        total = a[i] + a[j]
        if total == k:
            count += 1
            i += 1
            j -= 1
        elif total < k:
            i += 1
        else:
            j -= 1
    print(count)


main()
