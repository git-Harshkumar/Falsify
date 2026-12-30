#!/usr/bin/env python3
"""Shrinker for a matrix input: fewer rows, fewer columns, then one row's cells
zeroed. A handful of candidates on purpose - every one of them costs a validator
run, an oracle run and a run of the solution. Each candidate is still checked by
validator.py before it is trusted."""

import json
import sys


def render(rows, cols, cells):
    return "%d %d %s" % (rows, cols, " ".join(str(c) for c in cells))


def main():
    text = json.load(sys.stdin)["input"]
    tokens = text.split()
    try:
        rows, cols = int(tokens[0]), int(tokens[1])
        cells = [int(t) for t in tokens[2:]]
    except (IndexError, ValueError):
        print("[]")
        return
    if len(cells) != rows * cols:
        print("[]")
        return

    out = []
    if rows > 1:
        out.append(render(rows - 1, cols, cells[:-cols]))
    if rows > 2:
        keep = max(1, rows // 2)
        out.append(render(keep, cols, cells[:keep * cols]))
    if cols > 1:
        kept = [cells[r * cols + c] for r in range(rows) for c in range(cols - 1)]
        out.append(render(rows, cols - 1, kept))
    if cols > 2:
        keep = max(1, cols // 2)
        kept = [cells[r * cols + c] for r in range(rows) for c in range(keep)]
        out.append(render(rows, keep, kept))

    # the row that carries the most weight: zero it, and zero one cell of it
    totals = [(sum(cells[r * cols:(r + 1) * cols]), r) for r in range(rows)]
    _, heaviest = max(totals)
    zeroed_row = list(cells)
    for c in range(cols):
        zeroed_row[heaviest * cols + c] = 0
    out.append(render(rows, cols, zeroed_row))
    widest = max(range(cols), key=lambda c: abs(cells[heaviest * cols + c]))
    zeroed_cell = list(cells)
    zeroed_cell[heaviest * cols + widest] = 0
    out.append(render(rows, cols, zeroed_cell))

    print(json.dumps(out))


main()
