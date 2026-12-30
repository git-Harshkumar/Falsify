"""Pairs with sum k - does not terminate.

Reads the input, then loops forever. Nothing here is slow; it simply never
finishes, and the timing stage has to kill it at the limit, say so, and leave no
process behind.
"""

import sys


def main():
    sys.stdin.buffer.read()
    total = 0
    while True:
        total += 1


main()
