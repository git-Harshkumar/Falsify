"""Generic shrinker for the most common competitive-programming input shape:

    <count> [scalar ...] v1 v2 ... vn [trailing tokens]

meta.json describes it:

    "format": {"count_token": 0, "list_start": 2, "scalar_tokens": [1]}

Problems whose input does not fit that shape (multi-test-case files, grids,
graphs) ship their own shrink.py next to gen.py and this file is not used.
Every candidate is still checked by the validator before it is trusted, so a
bad candidate costs one rejected run, not a wrong answer.
"""

from __future__ import annotations


def _chunk_sizes(n):
    sizes = []
    size = max(1, n // 2)
    while size >= 1:
        if size not in sizes:
            sizes.append(size)
        if size == 1:
            break
        size //= 2
    return sizes


def _smaller(v):
    out = []
    for cand in (0, 1, -1, v // 2):
        if cand != v and abs(cand) < abs(v) and cand not in out:
            out.append(cand)
    return out


def _render(head, values, tail, count_token, list_start):
    h = list(head)
    h[count_token] = str(len(values))
    return " ".join(h + list(values) + list(tail))


def candidates(text, count_token=0, list_start=None, scalar_tokens=()):
    toks = text.split()
    if count_token >= len(toks):
        return
    try:
        n = int(toks[count_token])
    except ValueError:
        return
    start = (count_token + 1) if list_start is None else int(list_start)
    head = toks[:start]
    values = toks[start:start + n]
    tail = toks[start + n:]
    if n <= 0 or len(values) != n:
        return

    # 1. delete a contiguous chunk of values
    for size in _chunk_sizes(n):
        for i in range(0, n, size):
            nv = values[:i] + values[i + size:]
            if nv:
                yield _render(head, nv, tail, count_token, list_start)

    # 2. keep only a prefix
    for size in _chunk_sizes(n):
        if size < n:
            yield _render(head, values[:size], tail, count_token, list_start)

    # 3. push individual values towards 0 / +-1
    for idx in range(len(values)):
        try:
            v = int(values[idx])
        except ValueError:
            continue
        for newv in _smaller(v):
            nv = list(values)
            nv[idx] = str(newv)
            yield _render(head, nv, tail, count_token, list_start)

    # 4. same for declared scalars such as k
    for idx in scalar_tokens:
        if idx >= len(head):
            continue
        try:
            v = int(head[idx])
        except ValueError:
            continue
        for newv in _smaller(v):
            nh = list(head)
            nh[idx] = str(newv)
            yield _render(nh, values, tail, count_token, list_start)
