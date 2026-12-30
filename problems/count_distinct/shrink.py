#!/usr/bin/env python3
"""Custom shrinker for the multi-test format.

The generic shrinker in judgekit/shrink.py assumes a single count followed by
that many values, which is not this format, so this problem ships its own.
Reads {"input": text} on stdin, prints a JSON array of candidate inputs.
"""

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


def render(cases):
    out = [str(len(cases))]
    for case in cases:
        out.append(str(len(case)))
        out.extend(str(v) for v in case)
    return " ".join(out)


def main():
    payload = json.load(sys.stdin)
    cases = parse(payload["input"])
    candidates = []

    if len(cases) > 1:
        for i in range(len(cases)):
            candidates.append(render(cases[:i] + cases[i + 1:]))
        candidates.append(render([cases[-1]]))
        candidates.append(render([cases[0]]))

    for i, case in enumerate(cases):
        if len(case) > 1:
            for size in (max(1, len(case) // 2), 1):
                for start in range(0, len(case), size):
                    kept = case[:start] + case[start + size:]
                    if kept:
                        copy = [list(c) for c in cases]
                        copy[i] = kept
                        candidates.append(render(copy))
        for j, value in enumerate(case):
            for new_value in (1, value // 2):
                if new_value != value and new_value >= 1:
                    copy = [list(c) for c in cases]
                    copy[i][j] = new_value
                    candidates.append(render(copy))

    seen = set()
    unique = []
    for cand in candidates:
        if cand not in seen:
            seen.add(cand)
            unique.append(cand)
    print(json.dumps(unique))


main()
