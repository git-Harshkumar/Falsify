"""Distinct values per test case - correct: a fresh set per case."""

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
        seen = set()
        for value in data[pos:pos + n]:
            seen.add(value)
        pos += n
        out.append(str(len(seen)))
    print("\n".join(out))


main()
