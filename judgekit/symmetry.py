"""Answer-preserving transforms of a generated input, and the blind spot they close.

A suite that only samples one orientation of an input is blind to a solution that
depends on that orientation. The run that started this: every generated star graph wrote
the centre first in every edge, so `return edges[0][0];` - wrong on `2 1` - passed 19
checks and reported NO COUNTEREXAMPLE FOUND.

The transforms here change the input without changing the answer: swap the two ends of
every edge, reverse the row order, reverse a list, relabel the nodes. Which of them
really preserve the answer is not assumed - the problem's own brute force decides. A
transform whose transformed input the brute answers differently from the original is not
answer-preserving for this problem and is dropped; one it answers the same way is kept,
and the candidate is run on it.

Nothing is invented: a transformed input still has to pass the validator and the format.
"""

from __future__ import annotations

from . import inputformat


def _slots(fmt):
    """(count position, list span, matrix, second list) as the layout declares them."""
    return fmt.get("count_token"), fmt.get("list_start"), fmt.get("matrix"), fmt.get("list")


def _tokens(text):
    return text.split()


def _render(tokens, newline=" "):
    return newline.join(tokens) + "\n"


def _matrix_rows(fmt, tokens):
    """(start, rows, cols) for the matrix, or None when the layout has no matrix."""
    matrix = fmt.get("matrix")
    if not matrix:
        return None
    start = matrix["start"]
    if matrix.get("rest"):
        cols = matrix.get("cols")
        if not cols:
            return None
        span = len(tokens) - start
        if span <= 0 or span % cols:
            return None
        return start, span // cols, cols
    rows = int(tokens[matrix["rows_token"]]) if matrix.get("rows_token") is not None else None
    cols = int(tokens[matrix["cols_token"]]) if matrix.get("cols_token") is not None else matrix.get("cols")
    if not rows or not cols:
        return None
    return start, rows, cols


def transforms(problem, text):
    """[(name, transformed text)] - every transform the declared layout can express."""
    try:
        fmt = inputformat.validate(problem.format or {})
    except inputformat.FormatError:
        return []
    tokens = _tokens(text)
    out = []
    rows = _matrix_rows(fmt, tokens)

    if rows is not None:
        start, count, cols = rows
        cells = tokens[start:start + count * cols]
        if len(cells) == count * cols:
            if cols == 2:
                swapped = []
                for index in range(0, len(cells), 2):
                    swapped.extend([cells[index + 1], cells[index]])
                out.append(("swap_edge_ends",
                            _render(tokens[:start] + swapped + tokens[start + len(cells):])))
            flipped = []
            for index in range(count - 1, -1, -1):
                flipped.extend(cells[index * cols:(index + 1) * cols])
            out.append(("reverse_rows",
                        _render(tokens[:start] + flipped + tokens[start + len(cells):])))
            if cols == 2 and all(cell.lstrip("-").isdigit() for cell in cells):
                values = [int(cell) for cell in cells]
                high = max(values) if values else 0
                if high > 0:
                    relabelled = [str(high + 1 - value) for value in values]
                    out.append(("relabel_nodes",
                                _render(tokens[:start] + relabelled
                                        + tokens[start + len(cells):])))

    count_token, list_start, _matrix, second = _slots(fmt)
    if list_start is not None and count_token is not None:
        count = int(tokens[count_token])
        values = tokens[list_start:list_start + count]
        if len(values) == count and count > 1:
            out.append(("reverse_values",
                        _render(tokens[:list_start] + list(reversed(values))
                                + tokens[list_start + count:])))
    if second and second.get("count_token") is not None and second.get("start") is not None:
        count = int(tokens[second["count_token"]])
        start = second["start"]
        values = tokens[start:start + count]
        if len(values) == count and count > 1:
            out.append(("reverse_second_values",
                        _render(tokens[:start] + list(reversed(values))
                                + tokens[start + count:])))
    return out


def adversarial(problem, text, judge, limit=8):
    """Run every answer-preserving transform of `text` through `judge`.

    `judge(text)` returns {"status": ..., "expected": ..., "got": ...} the way
    judgekit.search.judge_one does. A transform the brute answers differently from the
    original is not answer-preserving for this problem, and is skipped.

    Returns (failure or None, tried, skipped) where tried counts the transforms whose
    answer the brute agreed with and that the candidate was therefore run on.
    """
    reference = problem.oracle(text)
    if reference.status != "ok":
        return (None, 0, [("all", "the brute force could not answer the original input")])
    expected = reference.stdout
    tried = 0
    skipped = []
    for name, variant in transforms(problem, text)[:limit]:
        if variant == text:
            continue
        valid, why = problem.validate(variant)
        if not valid:
            skipped.append((name, why))
            continue
        oracle = problem.oracle(variant)
        if oracle.status != "ok":
            skipped.append((name, "the brute force could not answer it"))
            continue
        from .search import check_answer
        same, _note = check_answer(problem, expected, oracle.stdout)
        if not same:
            # this transform does not preserve the answer for this problem
            skipped.append((name, "the brute force answers it differently, so it is not "
                                  "answer-preserving here"))
            continue
        tried += 1
        outcome = judge(variant, name)
        if outcome["status"] == "fail":
            return ({"name": name, "text": variant, "outcome": outcome}, tried, skipped)
    return (None, tried, skipped)
