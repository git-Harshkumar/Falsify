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
    # What the container holds is decided from the samples, and a problem with no samples
    # says nothing that way: kth_distinct declares a_i as 1..5 (an index range) while its
    # validator wants lowercase words. The validator is the arbiter, so when it refuses the
    # first reading, build the same shape the other way and keep it only if it is accepted.
    detected = _word_kind(problem)
    for kind in (detected, "int" if detected == "word" else "word"):
        refused = False
        for guess in (None, -1, 0, 1):
            for fill in (None, "anchor"):
                try:
                    return _build_once(problem, shape, seed, n_cap, guess, kind, fill)
                except CannotBuild as exc:
                    reasons.append(str(exc))
                    if str(exc).startswith("the validator refused"):
                        refused = True
        if not refused:
            break
    raise CannotBuild(reasons[0] if reasons else "the layout could not express %s" % shape)


def _build_once(problem, shape, seed, n_cap, row_guess, kind=None, fill=None):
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
    if kind is None:
        kind = _word_kind(problem)
    if "cases" in fmt:
        return _build_cases(problem, shape, fmt, size, lo, hi, kind)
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
        if cols is None:
            raise CannotBuild("the matrix declares neither `cols` nor `cols_token`")
        if matrix.get("rest"):
            rows = size if row_guess is None else max(1, size + row_guess)
        else:
            rows = size
        capped = False
        if rows * cols > MAX_TOKENS:
            # A declared container can be far larger than a structural probe should carry
            # (row_sums declares 200000 x 200000). Build the largest probe that fits and
            # say so, instead of refusing: the shape is still the shape.
            capped = True
            if matrix.get("cols_token") is not None:
                rows = max(1, min(rows, int(MAX_TOKENS ** 0.5)))
                cols = max(1, min(cols, MAX_TOKENS // max(1, rows)))
            else:
                rows = max(1, MAX_TOKENS // max(1, cols))
        if matrix.get("rows_token") is not None:
            if fmt.get("count_token") == matrix["rows_token"]:
                # the count token and the row count are one position: write the row count
                tokens[fmt["count_token"]] = str(rows)
            else:
                put(matrix["rows_token"], rows)
        if matrix.get("cols_token") is not None:
            put(matrix["cols_token"], cols)
        if matrix.get("rest") and fill == "anchor" and cols == 2:
            # An edge list read as a star: the first node in every edge. A generic fill
            # writes edges that are not a star at all, and the validator says so.
            cells = []
            for row in range(rows):
                cells.extend(("1", str(row + 2)))
        else:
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
    if matrix and capped:
        return text, "%dx%d, capped at %d tokens" % (rows, cols, MAX_TOKENS)
    return text, "n=%d" % size


# ---------------------------------------------------------------- declared bounds
def _build_cases(problem, shape, fmt, size, lo, hi, kind):
    """t cases, each with its own size: the multi-case layout.

    A case's position depends on the sizes of the cases before it, so this cannot be a
    static token map and is written here instead.
    """
    cases = fmt["cases"]
    t_lo, t_hi = _bounds(problem, "t", (1, 1))
    per_case = 1 + max(1, size)
    if shape == "max_n":
        room = max(1, MAX_TOKENS // per_case)
        count = min(t_hi, max(t_lo, room))
    else:
        count = max(1, t_lo)
    tokens = {cases["t_token"]: str(count)}
    pos = cases["t_token"] + 1
    values = _values(shape, size, lo, hi, kind)
    for _case in range(count):
        tokens[pos + cases["n_token"]] = str(size)
        for offset in range(size):
            tokens[pos + cases["list_start"] + offset] = str(values[offset])
        pos += cases["list_start"] + size
    total = max(tokens) + 1
    missing = [index for index in range(total) if index not in tokens]
    if missing:
        raise CannotBuild("the layout leaves token(s) %s unclaimed, so this input would "
                          "not be whole" % ", ".join(str(i) for i in missing[:4]))
    text = " ".join(str(tokens[index]) for index in range(total)) + "\n"
    ok, why = inputformat.consumes(fmt, text)
    if not ok:
        raise CannotBuild("the layout does not bind the input it built: %s" % why)
    valid, why = problem.validate(text)
    if not valid:
        raise CannotBuild("the validator refused the structural input: %s" % why)
    return text, "%d case(s) of n=%d" % (count, size)


def _fill(problem, fmt, size, key, kind, values_high=False):
    """An input with one declared dimension at `size` and the rest at their minimum.

    `values_high` writes every value at its declared maximum instead. A statement can
    forbid the minimum the limits allow - "digits does not contain any leading zeros" with
    a_i from 0 - and then the minimum is legal on paper and refused in fact.
    """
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

    a_hi = int((limits.get("a_i") or {}).get("max", 9))
    if "cases" in fmt:
        return _fill_cases(problem, fmt, size, key, kind, values_high, lo)

    values = _values("max_n", size, a_hi if values_high else lo.get("a_i", 1), a_hi, kind)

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
        if matrix.get("rest"):
            # "n nodes, then n-1 edges": the rows are the edges, one fewer than the nodes
            rows = max(1, rows - 1)
        if matrix.get("cols_token") is not None:
            put(matrix["cols_token"], cols)
        if matrix.get("rows_token") is not None:
            put(matrix["rows_token"], rows)
        if rows * cols > 400000:
            raise CannotBuild("the matrix would need %d tokens" % (rows * cols))
        if matrix.get("rest") and cols == 2:
            # an edge list read as a star: the first node in every edge, which is the only
            # reading of "n nodes, then n-1 edges" a degree-checking validator accepts
            cells = []
            for row in range(rows):
                cells.extend(("1", str(row + 2)))
        else:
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
        # The declared minimum for a scalar is legal and often trivial: with every value at
        # -2e9 and k at 200000, no pair can sum to k, the true answer is 0, and a solution
        # that always prints 0 passes the input that was meant to convict it. Where the
        # values are integers, take the scalar from two of the values actually written.
        put(index, _scalar_value(problem, values, count, size, key))
    if not tokens:
        raise CannotBuild("the layout fills no token")
    total = max(tokens) + 1
    if any(index not in tokens for index in range(total)):
        raise CannotBuild("the layout leaves a token unclaimed")
    return " ".join(tokens[index] for index in range(total)) + "\n"


def _scalar_value(problem, values, count, size, key):
    """A scalar that makes the input worth running, inside its own declared bounds."""
    fallback = size if key == "n" else 1
    limits = problem.limits or {}
    if not values or count < 2:
        return fallback
    try:
        first, second = int(values[0]), int(values[1])
    except (TypeError, ValueError):
        return fallback
    entry = limits.get("k") or {}
    try:
        lo_k = int(entry.get("min", -10 ** 18))
        hi_k = int(entry.get("max", 10 ** 18))
    except (TypeError, ValueError):
        lo_k, hi_k = -10 ** 18, 10 ** 18
    target = first + second
    return max(lo_k, min(hi_k, target))


def _fill_cases(problem, fmt, size, key, kind, values_high, lo):
    """A declared-bound input for a multi-case layout: t cases, each with its own size."""
    cases = fmt["cases"]
    count = size if key == "t" else int(lo.get("t", 1))
    per_case = size if key == "n" else int(lo.get("n", 1))
    limits = problem.limits or {}
    a_hi = int((limits.get("a_i") or {}).get("max", 9))
    values = _values("max_n", per_case,
                     a_hi if values_high else int(lo.get("a_i", 1)), a_hi, kind)
    span = cases["list_start"] + per_case
    if count * span > 400000:
        raise CannotBuild("the cases would need %d tokens" % (count * span))
    tokens = {cases["t_token"]: str(count)}
    pos = cases["t_token"] + 1
    for _case in range(count):
        tokens[pos + cases["n_token"]] = str(per_case)
        for offset in range(per_case):
            tokens[pos + cases["list_start"] + offset] = str(values[offset])
        pos += span
    total = max(tokens) + 1
    missing = [index for index in range(total) if index not in tokens]
    if missing:
        raise CannotBuild("the layout leaves token(s) %s unclaimed"
                          % ", ".join(str(i) for i in missing[:4]))
    return " ".join(str(tokens[index]) for index in range(total)) + "\n"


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
    detected = _word_kind(problem)
    # a problem with no samples says nothing about what its container holds, and the
    # validator is the arbiter: kth_distinct's a_i range reads as numbers, its validator
    # wants lowercase words
    kinds = (detected, "int" if detected == "word" else "word")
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
            label = "bounds %s=%d" % (key, size)
            # the minimum is legal on paper and sometimes refused in fact (a leading zero
            # in a number, say), so try the maximum before recording a skip
            built = None
            why = ""
            for kind in kinds:
                for values_high in (False, True):
                    try:
                        text = _fill(problem, fmt, size, key, kind, values_high)
                    except CannotBuild as exc:
                        why = str(exc)
                        continue
                    valid, why = problem.validate(text)
                    if valid:
                        built = text
                        break
                    why = "the validator refused it: %s" % why
                if built is not None:
                    break
            if built is None:
                out.append((label, None, why))
                continue
            out.append((label, built, ""))
            break
    # one just past the size the brute force is capped at: a solution tuned to the cap
    # is wrong the moment the input steps over it, and the brute can still answer there
    try:
        probe = int(problem.n_cap()) + 1
    except Exception:                                  # noqa: BLE001 - no cap, no probe
        probe = 0
    if probe > 1 and probe <= int((problem.limits or {}).get("n", {}).get("max", 0) or 0):
        label = "bounds n=%d (past the oracle cap)" % probe
        built = None
        why = ""
        for kind in kinds:
            try:
                text = _fill(problem, fmt, probe, "n", kind)
            except CannotBuild as exc:
                why = str(exc)
                continue
            valid, why = problem.validate(text)
            if valid:
                built = text
                break
            why = "the validator refused it: %s" % why
        out.append((label, built, "" if built else why))
    return out[:limit] if limit else out
