#!/usr/bin/env python3
"""Generator for "Distinct values per test case".

Multi-test format, so it has to keep the total n inside the declared bound as
well as each case's own n. The multi_case shape is the point of this fixture:
per-case state that is never reset only shows up when t > 1.
"""

import argparse
import random
import sys

VMAX = 10 ** 9


def emit(cases):
    out = [str(len(cases))]
    for case in cases:
        out.append(str(len(case)))
        out.extend(str(v) for v in case)
    print(" ".join(out))
    print("SIZE t=%d total_n=%d" % (len(cases), sum(len(c) for c in cases)), file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n-cap", type=int, default=400)
    args = ap.parse_args()

    rnd = random.Random("count_distinct|%s|%d" % (args.shape, args.seed))
    cap = max(1, args.n_cap)
    shape = args.shape

    if shape == "multi_case":
        t = min(2 + (args.seed % 2), cap)
        cases = [[rnd.randint(1, 3) for _ in range(rnd.randint(2, 4))] for _ in range(t)]
        emit(cases)

    elif shape == "random_tiny":
        n = rnd.randint(1, 4)
        emit([[rnd.randint(1, 3) for _ in range(n)]])

    elif shape == "min_n":
        emit([[1 if args.seed % 2 else VMAX]])

    elif shape == "all_negative":
        emit([[1, 1, 2]])

    elif shape == "all_equal":
        value = [1, 7, VMAX][args.seed % 3]
        emit([[value] * 3, [value] * 2])

    elif shape == "extreme_values":
        emit([[VMAX] * 2, [VMAX, VMAX - 1]])

    elif shape == "random_small":
        n = min(rnd.randint(2, 12), cap)
        emit([[rnd.randint(1, 5) for _ in range(n)]])

    elif shape in ("sorted_asc", "sorted_desc"):
        n = min(rnd.randint(3, 8), cap)
        emit([sorted((rnd.randint(1, 9) for _ in range(n)), reverse=(shape == "sorted_desc"))])

    elif shape == "random_medium":
        per_case = max(1, min(100, cap // 2))
        emit([[rnd.randint(1, 50) for _ in range(per_case)] for _ in range(2)])

    elif shape == "max_n":
        emit([[rnd.randint(1, 10 ** 6) for _ in range(cap)]])

    else:
        sys.exit("count_distinct gen: unknown shape %r" % shape)


if __name__ == "__main__":
    main()
