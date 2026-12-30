"""Pairs with sum k - correct: count multiplicities instead of walking pointers."""

import sys
from collections import Counter


def main():
    data = sys.stdin.read().split()
    n, k = int(data[0]), int(data[1])
    a = [int(x) for x in data[2:2 + n]]
    counts = Counter(a)
    total = 0
    for value, count in counts.items():
        partner = k - value
        if partner not in counts:
            continue
        if partner == value:
            total += count * (count - 1) // 2
        elif partner > value:
            total += count * counts[partner]
    print(total)


main()
