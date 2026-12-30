#!/usr/bin/env python3
"""Hand-written explanation for the minimal counterexample (model slot in M2)."""

import json
import sys


def main():
    payload = json.load(sys.stdin)
    tokens = payload.get("input", "").split()
    n = int(tokens[0])
    a = [int(x) for x in tokens[1:1 + n]]
    expected = " ".join(payload.get("expected", "").split())
    got = " ".join(payload.get("got", "").split())

    lines = []
    if n == 1:
        lines.append("n = 1: the only subarray is the single element %d, so the answer is %s."
                     % (a[0], expected))
        if a[0] < 0:
            lines.append("You printed %s: your accumulator starts at 0, which quietly allows the "
                         "empty subarray, and 0 beats any negative answer." % got)
        else:
            lines.append("You printed %s." % got)
        return print_lines(lines)

    if all(x < 0 for x in a):
        lines.append("Every value here is negative: %s." % " ".join(map(str, a)))
        lines.append("The best subarray is the single least-negative element, %d, so the answer is %s."
                     % (max(a), expected))
        lines.append("Your accumulator starts at 0 and takes max(0, running + x). That silently allows "
                     "the empty subarray, and the empty subarray sums to 0, so it beats every negative "
                     "answer. You printed %s." % got)
        lines.append("Fix: start the answer at the first element (or -infinity), not at 0.")
        return print_lines(lines)

    best = None
    for i in range(n):
        total = 0
        for j in range(i, n):
            total += a[j]
            if best is None or total > best:
                best = total
    lines.append("Input %s: the best contiguous run sums to %s." % (" ".join(map(str, a)), expected))
    lines.append("You printed %s. Best sum this code should have found: %s." % (got, best))
    return print_lines(lines)


def print_lines(lines):
    print("\n".join(lines))


main()
