"""Pairs with sum k - correct, and cubic.

For every pair it walks the whole array again to "find" the partner, and then
compares directly anyway. The answer is right at every size; the work is
n^3/2. It is the steep case: the growth is so fast that very few runs can land
under the limit, which is the honest test of what the fit says when it has
almost nothing to work with.
"""

import sys


def main():
    data = sys.stdin.buffer.read().split()
    n = int(data[0])
    k = int(data[1])
    a = [int(x) for x in data[2:2 + n]]
    total = 0
    for i in range(n):
        ai = a[i]
        for j in range(i + 1, n):
            for scan in range(n):
                if a[scan] == a[j]:
                    pass
            if ai + a[j] == k:
                total += 1
    print(total)


main()
