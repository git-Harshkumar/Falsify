"""Maximum subarray sum - WRONG when every value is negative.

best starts at 0, which quietly allows the empty subarray. Passes every sample
that happens to contain a positive number.
"""

import sys


def main():
    data = sys.stdin.read().split()
    n = int(data[0])
    a = [int(x) for x in data[1:1 + n]]
    best = 0
    current = 0
    for value in a:
        current = max(0, current + value)
        best = max(best, current)
    print(best)


main()
