#!/usr/bin/env python3
"""Hand-written explanation for the minimal counterexample.

This is the slot a model fills in: judgekit/providers.py asks for it, and
judgekit/assets.py writes it into a generated problem folder. It reads the JSON
payload the harness sends and prints prose.
"""

import json
import sys
from collections import Counter


def main():
    payload = json.load(sys.stdin)
    tokens = payload.get("input", "").split()
    n, k = int(tokens[0]), int(tokens[1])
    a = [int(x) for x in tokens[2:2 + n]]
    expected = " ".join(payload.get("expected", "").split())
    got = " ".join(payload.get("got", "").split())

    lines = []
    counts = Counter(a)
    biggest = max((abs(x) for x in a), default=0)

    if n == 1:
        lines.append("n = 1: a pair needs two indices, so the only correct answer is 0.")
        if got not in ("0", ""):
            lines.append("Your code printed %s, so it is reading something that is not a pair." % got)
        return print_lines(lines)

    repeated = [(v, c) for v, c in counts.items() if c >= 3]
    if repeated and biggest * 2 <= 2 ** 31 - 1:
        value, count = repeated[0]
        pairs = count * (count - 1) // 2
        lines.append("%d of the %d values are %d, and k = %d = %d + %d."
                     % (count, n, value, k, value, value))
        lines.append("So the same value pair is satisfied by %d different (i, j) pairs: %s."
                     % (pairs, ", ".join("(%d,%d)" % (i, j)
                                         for i in range(n) for j in range(i + 1, n)
                                         if a[i] + a[j] == k)))
        lines.append("A two-pointer that moves both pointers the moment a pair matches can use each "
                     "position once, so it reports %s where the answer is %s." % (got, expected))
        lines.append("Correct handling: count the equal-value case separately, or count multiplicities "
                     "on each side instead of stepping both pointers.")
        return print_lines(lines)

    if biggest * 2 > 2 ** 31 - 1:
        lines.append("a_i reaches %d, so a_i + a_j reaches %d." % (biggest, 2 * biggest))
        lines.append("The signed 32-bit limit is 2147483647, so a sum computed in an int wraps to a "
                     "negative number. The equality test then fails and the pair is never counted.")
        lines.append("You printed %s; the answer is %s. Use long long / int64 for the sum (and for k)."
                     % (got, expected))
        return print_lines(lines)

    if k not in [a[i] + a[j] for i in range(n) for j in range(i + 1, n)]:
        lines.append("No pair in this input sums to %d, so the answer is 0." % k)
        lines.append("You printed %s: something in the search is matching values that do not pair up."
                     % got)
        return print_lines(lines)

    lines.append("Input: %s with k = %d." % (" ".join(map(str, a)), k))
    lines.append("Pairs that sum to k: %s."
                 % ", ".join("(%d,%d)" % (i, j) for i in range(n) for j in range(i + 1, n)
                             if a[i] + a[j] == k))
    lines.append("Answer %s, your code printed %s." % (expected, got))
    return print_lines(lines)


def print_lines(lines):
    print("\n".join(lines))


main()
