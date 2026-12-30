#!/usr/bin/env python3
"""Validator: one input on stdin, exit 0 if it obeys the statement's constraints."""
import sys

def main():
    toks = sys.stdin.read().split()
    if len(toks) < 2:
        print("invalid: fewer than two tokens", file=sys.stderr)
        return 1
    try:
        n = int(toks[0]); k = int(toks[1])
    except ValueError:
        print("invalid: n and k must be integers", file=sys.stderr)
        return 1
    if not (1 <= n <= 1000):
        print("invalid: n=%d outside 1 <= n <= 1000" % n, file=sys.stderr)
        return 1
    if not (1 <= k <= n):
        print("invalid: k=%d outside 1 <= k <= n=%d" % (k, n), file=sys.stderr)
        return 1
    vals = toks[2:]
    if len(vals) != n:
        print("invalid: declared n=%d but %d string(s) followed" % (n, len(vals)), file=sys.stderr)
        return 1
    for i, v in enumerate(vals):
        if not (1 <= len(v) <= 5):
            print("invalid: a[%d]=%r length outside 1..5" % (i, v), file=sys.stderr)
            return 1
        if not v.isalpha() or not v.islower():
            print("invalid: a[%d]=%r is not lowercase letters" % (i, v), file=sys.stderr)
            return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
