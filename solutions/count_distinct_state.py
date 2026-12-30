"""Distinct values per test case - WRONG across test cases.

The set is created once, before the loop, so every case after the first is
answered with the earlier cases' values still inside it. Passes t = 1 every time,
which is what most hand-made samples use.
"""

import sys


def main():
    data = sys.stdin.read().split()
    pos = 0
    t = int(data[pos])
    pos += 1
    seen = set()
    out = []
    for _ in range(t):
        n = int(data[pos])
        pos += 1
        for value in data[pos:pos + n]:
            seen.add(value)
        pos += n
        out.append(str(len(seen)))
    print("\n".join(out))


main()
