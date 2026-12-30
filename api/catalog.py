"""What this deployment will judge: the problems bundled next to judge.py.

Nothing here comes from the client. A run names a problem id, the server looks
it up in this catalog, and the path it executes is the one in this file. There
is no endpoint anywhere that takes a filesystem path.
"""

from __future__ import annotations

import json
from pathlib import Path


def _read(path, limit=200_000):
    try:
        return path.read_text(encoding="utf-8")[:limit]
    except OSError:
        return ""


def _samples(spec_dir, cap=12):
    """Sample pairs, in the order the spec folder lists them."""
    out = []
    samples = spec_dir / "samples"
    if not samples.is_dir():
        return out
    for in_path in sorted(samples.glob("*.in")):
        out_path = in_path.with_suffix(".out")
        out.append({"input": _read(in_path, 20_000).rstrip("\n"),
                    "output": _read(out_path, 20_000).rstrip("\n")})
        if len(out) >= cap:
            break
    return out


def load(root):
    """Every bundled problem, as the API and the site describe it."""
    root = Path(root)
    problems = []
    base = root / "problems"
    if not base.is_dir():
        return problems
    for folder in sorted(base.iterdir()):
        meta_path = folder / "meta.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        spec = root / "specs" / folder.name
        statement = _read(spec / "statement.md") or _read(folder / "statement.md")
        limits = []
        for key in ("t", "n", "m", "k", "a_i"):
            entry = meta.get("limits", {}).get(key)
            if entry:
                limits.append("%s <= %s <= %s" % (entry.get("min"), key, entry.get("max")))
        problems.append({
            "id": folder.name,
            "name": meta.get("name", folder.name),
            "limits": ", ".join(limits),
            "time_limit_ms": int(meta.get("time_limit_ms", 2000)),
            "oracle_max_n": int(meta.get("oracle_max_n", 200)),
            "multi_test": bool(meta.get("multi_test", False)),
            "statement": statement,
            "samples": _samples(spec),
            "source": "bundled",
        })
    return problems


def index(problems):
    return {p["id"]: p for p in problems}


# The solutions bundled next to judge.py, as examples the site can load into the
# editor. A name from this table and nothing else: the client never sends a path.
EXAMPLES = {
    "kth_distinct": [("wrong (yours)", "kth_distinct_class_only.cpp"),
                     ("correct", "kth_distinct_fixed_class_only.cpp")],
    "pair_sum": [("wrong (duplicates)", "pair_sum_dups.py"),
                 ("correct", "pair_sum_correct.py")],
    "max_subarray": [("wrong (seeded at 0)", "max_subarray_neg.py"),
                     ("correct", "max_subarray_correct.py")],
    "count_distinct": [("wrong (state not reset)", "count_distinct_state.py"),
                       ("correct", "count_distinct_correct.py")],
    "row_sums": [("wrong (int accumulator)", "row_sums_class_only_overflow.cpp"),
                 ("correct", "row_sums_class_only.cpp")],
    "tiny_pairs": [("wrong (quadratic)", "pair_sum_quadratic.py")],
}


def examples(root, problem_id):
    """Bundled example solutions for one problem, read from solutions/."""
    root = Path(root)
    out = []
    for label, name in EXAMPLES.get(problem_id, []):
        path = root / "solutions" / name
        if not path.is_file():
            continue
        out.append({"label": label,
                    "language": "python" if path.suffix == ".py" else "cpp",
                    "file": name,
                    "code": _read(path, 200_000)})
    return out
