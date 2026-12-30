"""Pairs with sum k - correct, and quadratic.

Every pair is examined exactly once, so the answer is right at every size. It is
also O(n^2): fine at n = 400 where the oracle lives, hopeless at n = 200000.
This is the shape the timing stage exists for - a solution no generated test can
convict, because the tests stop where the brute force stops.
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
            if ai + a[j] == k:
                total += 1
    print(total)


main()
