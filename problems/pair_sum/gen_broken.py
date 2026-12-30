#!/usr/bin/env python3
"""A DELIBERATELY BROKEN generator. Not used by any real run.

It exists to show the validator earning its keep: point --gen at this file and
the harness must reject the malformed inputs instead of using them to fail a
correct solution. Every fifth seed emits something valid, the rest are illegal.
"""

import argparse
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()

    bad = args.seed % 5
    if bad == 0:
        print("3 4")
        print("2 2 2")
        print("SIZE n=3", file=sys.stderr)
    elif bad == 1:
        print("0 4")
        print("")
        print("SIZE n=0 (illegal)", file=sys.stderr)
    elif bad == 2:
        print("3 4")
        print("1 2")
        print("SIZE n=3 with 2 values (illegal)", file=sys.stderr)
    elif bad == 3:
        print("2 4")
        print("1 10000000000")
        print("SIZE n=2 with a_i out of range (illegal)", file=sys.stderr)
    else:
        print("2 5000000000")
        print("1 2")
        print("SIZE n=2 with k out of range (illegal)", file=sys.stderr)


main()
