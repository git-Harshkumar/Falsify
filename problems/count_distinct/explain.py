#!/usr/bin/env python3
"""Hand-written explanation for the minimal counterexample (model slot in M2)."""

import json
import sys


def parse(text):
    toks = text.split()
    pos = 0
    t = int(toks[pos])
    pos += 1
    cases = []
    for _ in range(t):
        n = int(toks[pos])
        pos += 1
        cases.append([int(x) for x in toks[pos:pos + n]])
        pos += n
    return cases


def main():
    payload = json.load(sys.stdin)
    cases = parse(payload.get("input", ""))
    expected = payload.get("expected", "").split()
    got = payload.get("got", "").split()

    lines = []
    if len(cases) > 1:
        per_case = [len(set(c)) for c in cases]
        lines.append("%d test cases in one input: %s." % (len(cases), " | ".join(
            " ".join(map(str, c)) for c in cases)))
        lines.append("Correct per-case answers: %s." % " ".join(map(str, per_case)))
        lines.append("You printed: %s." % " ".join(got))
        lines.append("Your set is created once, before the loop over test cases, so case 2 is answered "
                     "with case 1's values still inside it. The container is per run; the state has to "
                     "be per case.")
        lines.append("Fix: build the set inside the loop (or clear it at the top of each case).")
        return print_lines(lines)

    if len(cases) == 1:
        lines.append("One test case, %s: %d distinct values, so the answer is %s."
                     % (" ".join(map(str, cases[0])), len(set(cases[0])), expected))
        lines.append("You printed %s." % " ".join(got))
        return print_lines(lines)


def print_lines(lines):
    print("\n".join(lines))


main()
