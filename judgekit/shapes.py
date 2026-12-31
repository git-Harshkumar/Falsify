"""Edge shapes built from `format`, so the suite does not depend on the model's memory.

`gen.py` is good at valid random inputs and bad at remembering which edges matter: a
model that covers `all_equal` on one attempt drops `min_n` on the next. The harness
knows the layout - `meta.json`'s `format` says where every token goes - so it can build
the structural shapes itself: the smallest legal input, the largest, all-equal values,
ascending, descending.

A shape is only built when the declared layout can express it. When it cannot - a
format that describes no container, a validator that refuses the result, a bound that
leaves no room - this raises `CannotBuild` with the reason, and the caller records a
skip. Nothing is invented.
"""

from __future__ import annotations

from pathlib import Path

from . import inputformat

STRUCTURAL = ("min_n", "max_n", "all_equal", "sorted_asc", "sorted_desc")

# a structural input is a probe, not a stress test: past this it is the wrong tool
MAX_TOKENS = 20000


class CannotBuild(Exception):
    """The declared layout cannot express this shape, and the reason why."""


def _bounds(problem, key, default=(1, 9)):
    entry = (problem.limits or {}).get(key) or {}
    lo = entry.get("min")
    hi = entry.get("max")
    try:
        lo = int(lo)
    except (TypeError, ValueError):
        lo = default[0]
    try:
        hi = int(hi)
    except (TypeError, ValueError):
        hi = default[1]
    return lo, max(lo, hi)


def _word_kind(problem):
    """Are the values numbers or words? The official samples say, and nothing else has to.

    A layout says where the tokens go, not what they mean. The samples are the only
    evidence in the folder: if a token in them is not an integer, the container holds
    words, and a structural input has to be made of words too.
    """
    samples = getattr(problem, "samples", None)
    if not samples:
        try:
            samples = inputformat.read_samples(problem.dir)
        except Exception:                              # noqa: BLE001 - no samples, no claim
            samples = []
    if not samples:
        import json
        path = Path(problem.dir) / "samples.json"
        if path.is_file():
            try:
                samples = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                samples = []
    for sample in samples or []:
        text = sample if isinstance(sample, str) else sample.get("input", "")
        for token in str(text).split():
            if not token.lstrip("-").isdigit():
                return "word"
    return "int"


def _word(index, size):
    """Deterministic lowercase words, one to five letters, so a validator that checks
    letters and lengths is satisfied."""
    letters = "abcdefghijklmnopqrstuvwxyz"
    return letters[index % 26] * (1 + (index % 5))


def _values(shape, size, lo, hi, kind="int"):
    """`size` values for one container, in the order the shape asks for."""
    if kind == "word":
        if shape == "all_equal":
            return ["a"] * size
        if shape == "sorted_desc":
            return [_word(size - index, size) for index in range(size)]
        return [_word(index, size) for index in range(size)]
    if shape == "all_equal":
        return [lo] * size
    if shape == "sorted_asc":
        return [min(hi, lo + index) for index in range(size)]
    if shape == "sorted_desc":
        return [max(lo, hi - index) for index in range(size)]
    # min_n and max_n: spread, so the values are legal but not all the same
    span = max(1, hi - lo + 1)
    return [lo + (index % span) for index in range(size)]


def build(problem, shape, seed=0, n_cap=None):
    """One input for `shape`, built from the declared layout. Returns (text, label).

    A `rest` matrix does not say how many rows there are - "n nodes, then n-1 edges" is
    the usual reading - so the candidates a real statement uses are tried in turn and the
    first one this problem's own validator accepts is kept. A candidate it refuses is
    dropped, never patched up.
    """
    if shape not in STRUCTURAL:
        raise CannotBuild("%s is not a structural shape" % shape)
    reasons = []
    for guess in (None, -1, 0, 1):
        try:
            return _build_once(problem, shape, seed, n_cap, guess)
        except CannotBuild as exc:
            reasons.append(str(exc))
    raise CannotBuild(reasons[0] if reasons else "the layout could not express %s" % shape)


def _build_once(problem, shape, seed, n_cap, row_guess):
    try:
        fmt = inputformat.validate(problem.format or {})
    except inputformat.FormatError as exc:
        raise CannotBuild("meta.json's format cannot be used: %s" % exc)

    n_lo, n_hi = _bounds(problem, "n", (1, 9))
    # the same ceiling gen.py is given: the declared maximum, capped by what the brute
    # force can still answer. Without it `max_n` would try to write the whole range.
    try:
        ceiling = int(n_cap) if n_cap else int(problem.n_cap())
    except Exception:                                  # noqa: BLE001 - no cap, use the bound
        ceiling = n_hi
    cap = min(n_hi, ceiling)
    if shape == "min_n":
        size = n_lo
    elif shape == "max_n":
        size = min(n_hi, cap)
    else:
        size = min(n_hi, max(n_lo, 8))
    if size < 1:
        raise CannotBuild("the declared minimum is %d, so there is no input to build" % size)

    lo, hi = _bounds(problem, "a_i", (1, 9))
    kind = _word_kind(problem)
    tokens = {}

    def put(index, value):
        if index in tokens:
            # `row_sums` is one layout where the count token and the row token are the
            # same position: the same token saying the same thing twice is not a clash
            if tokens[index] != str(value):
                raise CannotBuild("token %d is claimed twice by the layout" % index)
            return
        tokens[index] = str(value)

    count = None
    if "count_token" in fmt:
        count = size
        put(fmt["count_token"], count)
    if "list_start" in fmt:
        for offset, value in enumerate(_values(shape, count, lo, hi, kind)):
            put(fmt["list_start"] + offset, value)
    matrix = fmt.get("matrix")
    if matrix:
        cols = matrix.get("cols")
        if matrix.get("cols_token") is not None:
            cols = _bounds(problem, "m", (2, 2))[1]
            put(matrix["cols_token"], cols)
        if cols is None:
            raise CannotBuild("the matrix declares neither `cols` nor `cols_token`")
        if matrix.get("rest"):
            rows = size if row_guess is None else max(1, size + row_guess)
        else:
            rows = size
            if matrix.get("rows_token") is not None:
                put(matrix["rows_token"], rows)
        if rows * cols > MAX_TOKENS:
            raise CannotBuild("the matrix would need %d tokens, more than a structural "
                              "input should carry" % (rows * cols))
        cells = _values(shape, rows * cols, lo, hi, kind)
        for offset, value in enumerate(cells):
            put(matrix["start"] + offset, value)
    second = fmt.get("list")
    if second:
        put(second["count_token"], size)
        for offset, value in enumerate(_values(shape, size, lo, hi, kind)):
            put(second["start"] + offset, value)
    for index in fmt.get("scalar_tokens", ()):
        # the first scalar is the size in every layout this build generates; the rest
        # take the smallest legal value
        put(index, size if not any(v == size for v in tokens.values()) else lo)

    if not tokens:
        raise CannotBuild("the layout fills no token, so there is nothing to build")
    total = max(tokens) + 1
    missing = [index for index in range(total) if index not in tokens]
    if missing:
        raise CannotBuild("the layout leaves token(s) %s unclaimed, so this input would "
                          "not be whole" % ", ".join(str(i) for i in missing[:4]))
    text = " ".join(tokens[index] for index in range(total)) + "\n"

    ok, why = inputformat.consumes(fmt, text)
    if not ok:
        raise CannotBuild("the layout does not bind the input it built: %s" % why)
    valid, why = problem.validate(text)
    if not valid:
        raise CannotBuild("the validator refused the structural input: %s" % why)
    return text, "n=%d" % size


# ---------------------------------------------------------------- declared bounds
def _fill(problem, fmt, size, key, kind):
    """An input with one declared dimension at `size` and the rest at their minimum."""
    limits = problem.limits or {}
    lo = {}
    for name, entry in limits.items():
        try:
            lo[name] = int(entry.get("min", 1))
        except (TypeError, ValueError):
            lo[name] = 1
    tokens = {}

    def put(index, value):
        if index in tokens and tokens[index] != str(value):
            raise CannotBuild("token %d is claimed twice" % index)
        tokens[index] = str(value)

    values = _values("max_n", size, lo.get("a_i", 1),
                     int((limits.get("a_i") or {}).get("max", 9)), kind)

    count = size if key in ("t", "n") else lo.get("n", 1)
    if "count_token" in fmt:
        put(fmt["count_token"], count)
    if "list_start" in fmt:
        if len(values) < count:
            values = (values * ((count // max(1, len(values))) + 1))[:count]
        for offset in range(count):
            put(fmt["list_start"] + offset, values[offset])
    matrix = fmt.get("matrix")
    if matrix:
        cols = size if key == "m" else (matrix.get("cols") or lo.get("m", 2))
        rows = size if key == "n" else lo.get("n", 1)
        if matrix.get("cols_token") is not None:
            put(matrix["cols_token"], cols)
        if matrix.get("rows_token") is not None:
            put(matrix["rows_token"], rows)
        if rows * cols > 400000:
            raise CannotBuild("the matrix would need %d tokens" % (rows * cols))
        cells = _values("max_n", rows * cols, lo.get("a_i", 1),
                        int((limits.get("a_i") or {}).get("max", 9)), kind)
        for offset, value in enumerate(cells):
            put(matrix["start"] + offset, value)
    second = fmt.get("list")
    if second:
        put(second["count_token"], count)
        for offset in range(count):
            put(second["start"] + offset, values[offset])
    for index in fmt.get("scalar_tokens", ()):
        put(index, size if key == "n" else lo.get("n", 1))
    if not tokens:
        raise CannotBuild("the layout fills no token")
    total = max(tokens) + 1
    if any(index not in tokens for index in range(total)):
        raise CannotBuild("the layout leaves a token unclaimed")
    return " ".join(tokens[index] for index in range(total)) + "\n"


def bounds_inputs(problem, limit=None):
    """[(label, text)] - one input per declared dimension, at its maximum and just under.

    The generator samples sizes it chose; the statement declares a maximum. A solution
    that is wrong only above the sizes the generator happened to try passes a suite that
    never went there, and that is a false pass however many tests ran.
    """
    try:
        fmt = inputformat.validate(problem.format or {})
    except inputformat.FormatError:
        return []
    kind = _word_kind(problem)
    out = []
    for key in ("t", "n", "m"):
        entry = (problem.limits or {}).get(key) or {}
        try:
            high = int(entry.get("max"))
        except (TypeError, ValueError):
            continue
        if high <= 1:
            continue
        for size in (high, high - 1):
            if size < 1:
                continue
            try:
                text = _fill(problem, fmt, size, key, kind)
            except CannotBuild as exc:
                out.append(("bounds %s=%d" % (key, size), None, str(exc)))
                continue
            valid, why = problem.validate(text)
            if not valid:
                out.append(("bounds %s=%d" % (key, size), None,
                            "the validator refused it: %s" % why))
                continue
            out.append(("bounds %s=%d" % (key, size), text, ""))
            break
    # one just past the size the brute force is capped at: a solution tuned to the cap
    # is wrong the moment the input steps over it, and the brute can still answer there
    try:
        probe = int(problem.n_cap()) + 1
    except Exception:                                  # noqa: BLE001 - no cap, no probe
        probe = 0
    if probe > 1 and probe <= int((problem.limits or {}).get("n", {}).get("max", 0) or 0):
        try:
            text = _fill(problem, fmt, probe, "n", kind)
        except CannotBuild as exc:
            out.append(("bounds n=%d (past the oracle cap)" % probe, None, str(exc)))
        else:
            valid, why = problem.validate(text)
            out.append(("bounds n=%d (past the oracle cap)" % probe,
                        text if valid else None,
                        "" if valid else "the validator refused it: %s" % why))
    return out[:limit] if limit else out
