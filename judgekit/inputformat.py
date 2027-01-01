"""How the tokens of an input map onto a method's parameters, in one place.

`meta.json`'s `format` is what the wrapper in judgekit/submission.py reads to fill a
`vector` or a `vector<vector<int>>` parameter from stdin. Three parts of the pipeline
have to agree about it, so all three read this module instead of carrying their own
copy of the rules:

  * the contract    judgekit/contract.py   - a reply with no usable `format` is rejected
  * the self-check  judgekit/selfcheck.py  - a `format` that does not consume the official
                                             samples fails, and the model is asked again
  * the wrapper     judgekit/submission.py - reads the `format`; when a problem declares
                                             none, derives one from the samples

The layouts
-----------

    {"count_token": 0, "list_start": 1}
        a count, then that many values.

    {"count_token": 0, "scalar_tokens": [1], "list_start": 2}
        a count, a scalar, then the values.

    {"matrix": {"rows_token": 0, "cols_token": 1, "start": 2}}
        the row count and the column count, then the cells.

    {"matrix": {"rows_token": 0, "cols": 2, "start": 1}}
        a row count, then rows of a fixed width the input never states.

    {"matrix": {"rest": true, "cols": 2, "start": 1}}
        a count that is not the row count (n nodes and n-1 edges, say), then rows of a
        fixed width running to the end of the input.

    {"cases": {"t_token": 0, "n_token": 0, "list_start": 1}}
        t cases, and then, for each case: its own size, then that many values. `n_token`
        and `list_start` are offsets from the start of a case, because a case's position
        depends on the sizes of the cases before it.

A layout is only usable if it consumes every token of every official sample exactly
once and ends on the last one. That is what `consumes` answers, and it is the same
arithmetic the generated wrapper does at run time, which is why it is here and not
written twice.
"""

from __future__ import annotations

import json
from pathlib import Path


class FormatError(ValueError):
    """A `format` that cannot be read, or samples that do not settle one."""


LIST_KEYS = ("count_token", "list_start", "scalar_tokens")
MATRIX_KEYS = ("rows_token", "cols_token", "cols", "rest", "start")
CASES_KEYS = ("t_token", "n_token", "list_start")
KNOWN_KEYS = LIST_KEYS + ("matrix", "list", "cases")

EXAMPLES = (
    '{"count_token": 0, "list_start": 1}',
    '{"count_token": 0, "scalar_tokens": [1], "list_start": 2}',
    '{"scalar_tokens": [0, 1]}',
    '{"matrix": {"rows_token": 0, "cols_token": 1, "start": 2}}',
    '{"matrix": {"rows_token": 0, "cols": 2, "start": 1}}',
    '{"matrix": {"rest": true, "cols": 2, "start": 1}}',
    '{"cases": {"t_token": 0, "n_token": 0, "list_start": 1}}',
)


class _Short(Exception):
    """An input is shorter than the layout claims. The message is the reason."""


def _as_int(value, where):
    if isinstance(value, bool):
        raise FormatError("%s must be an integer, not a boolean" % where)
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    raise FormatError("%s must be an integer, not %r" % (where, value))


# ------------------------------------------------------------------ the schema
def validate(fmt):
    """Return the layout with every value as an int, or raise FormatError.

    Strict about unknown keys: `{"countToken": 0}` and `{"scalar_token": [1]}` are
    the kind of misspelling that otherwise produces a format which parses, says
    nothing, and is only discovered when a solution is pasted.
    """
    if not isinstance(fmt, dict):
        raise FormatError("meta.format must be an object, not %s" % type(fmt).__name__)
    unknown = sorted(set(fmt) - set(KNOWN_KEYS))
    if unknown:
        raise FormatError("meta.format has %s; the keys it reads are %s"
                          % (", ".join(unknown), ", ".join(KNOWN_KEYS)))
    out = {}
    for key in ("count_token", "list_start"):
        if key in fmt:
            value = _as_int(fmt[key], "meta.format.%s" % key)
            if value < 0:
                # A shape with no count token is a real shape - two strings, one scalar -
                # and writing -1 for the slot it does not have is how a model says so.
                # Read it as "not applicable" instead of refusing the whole reply.
                continue
            out[key] = value
    if "scalar_tokens" in fmt:
        raw = fmt["scalar_tokens"]
        if not isinstance(raw, list):
            raise FormatError("meta.format.scalar_tokens must be a list of token positions")
        out["scalar_tokens"] = [value for value in
                                (_as_int(item, "meta.format.scalar_tokens[]")
                                 for item in raw) if value >= 0]
        if not out["scalar_tokens"]:
            raise FormatError("meta.format.scalar_tokens has no usable position: %s"
                              % (raw,))
        if len(set(out["scalar_tokens"])) != len(out["scalar_tokens"]):
            raise FormatError("meta.format.scalar_tokens repeats a position: %s"
                              % out["scalar_tokens"])
    if "matrix" in fmt:
        out["matrix"] = _matrix(fmt["matrix"])
    if "cases" in fmt:
        out["cases"] = _cases(fmt["cases"])
    if "list" in fmt:
        # a second container, for a signature that takes two: a matrix and a flat list,
        # say. Without it the two could not both be filled and the reply was refused.
        out["list"] = _list_slot(fmt["list"])
        if "list_start" in out:
            raise FormatError("meta.format declares `list_start` and `list` at once; use "
                              "`list` for the second container and `list_start` for the only "
                              "one")
    if not out:
        raise FormatError("meta.format is empty, so nothing says where the tokens go")
    if "list_start" in out and "count_token" not in out:
        raise FormatError("meta.format has `list_start` but no `count_token`, so nothing "
                          "says how long the list is")
    if "list_start" in out and "matrix" in out:
        raise FormatError("meta.format declares a flat list (`list_start`) and a `matrix` "
                          "at once; one parameter is filled from one of them")
    if "cases" in out:
        clash = [key for key in ("count_token", "list_start", "scalar_tokens", "matrix",
                                 "list") if key in out]
        if clash:
            raise FormatError("meta.format declares `cases` and %s at once; a multi-case "
                              "layout describes the whole input, not one container in it"
                              % ", ".join(clash))
    return out


def _cases(raw):
    """The multi-case layout: t, then each case's own size and values."""
    if not isinstance(raw, dict):
        raise FormatError("meta.format.cases must be an object with %s"
                          % ", ".join(CASES_KEYS))
    unknown = sorted(set(raw) - set(CASES_KEYS))
    if unknown:
        raise FormatError("meta.format.cases has %s; the keys it reads are %s"
                          % (", ".join(unknown), ", ".join(CASES_KEYS)))
    missing = [key for key in CASES_KEYS if key not in raw]
    if missing:
        raise FormatError("meta.format.cases is missing %s" % ", ".join(missing))
    out = {}
    for key in CASES_KEYS:
        value = _as_int(raw[key], "meta.format.cases.%s" % key)
        if value < 0:
            raise FormatError("meta.format.cases.%s is %d; positions start at 0"
                              % (key, value))
        out[key] = value
    if out["list_start"] <= out["n_token"]:
        raise FormatError("meta.format.cases.list_start (%d) must come after n_token (%d), "
                          "so a case reads its size before its values"
                          % (out["list_start"], out["n_token"]))
    return out


def _list_slot(raw):
    """The second container: a count token and where its values begin."""
    if not isinstance(raw, dict):
        raise FormatError('meta.format.list must be an object, e.g. '
                          '{"count_token": 3, "start": 4}')
    unknown = sorted(set(raw) - {"count_token", "start"})
    if unknown:
        raise FormatError("meta.format.list has %s; the keys it reads are count_token, start"
                          % ", ".join(unknown))
    for key in ("count_token", "start"):
        if key not in raw:
            raise FormatError("meta.format.list needs `%s`: where the count sits and where "
                              "the values begin" % key)
    out = {}
    for key in ("count_token", "start"):
        out[key] = _as_int(raw[key], "meta.format.list.%s" % key)
        if out[key] < 0:
            raise FormatError("meta.format.list.%s is negative (%d)" % (key, out[key]))
    return out


def _matrix(raw):
    if not isinstance(raw, dict):
        raise FormatError('meta.format.matrix must be an object, e.g. '
                          '{"rows_token": 0, "cols_token": 1, "start": 2}')
    unknown = sorted(set(raw) - set(MATRIX_KEYS))
    if unknown:
        raise FormatError("meta.format.matrix has %s; the keys it reads are %s"
                          % (", ".join(unknown), ", ".join(MATRIX_KEYS)))
    if "start" not in raw:
        raise FormatError("meta.format.matrix needs `start`: the token the first row "
                          "begins at")
    out = {"start": _as_int(raw["start"], "meta.format.matrix.start")}
    if out["start"] < 0:
        raise FormatError("meta.format.matrix.start is negative (%d)" % out["start"])
    for key in ("rows_token", "cols_token", "cols"):
        if key in raw:
            value = _as_int(raw[key], "meta.format.matrix.%s" % key)
            if value < 0:
                # the same convention as count_token: a negative slot does not apply
                continue
            out[key] = value
    if "cols" in out and out["cols"] < 1:
        raise FormatError("meta.format.matrix.cols must be at least 1")
    if raw.get("rest"):
        if "cols" not in out:
            raise FormatError("meta.format.matrix has `rest: true` but no `cols`, so the "
                              "width of a row is unknown")
        if "rows_token" in out or "cols_token" in out:
            raise FormatError("meta.format.matrix has `rest: true` and a count token: the "
                              "rows run to the end of the input, so that token has nothing "
                              "to say")
        out["rest"] = True
        return out
    if "cols_token" in out and "cols" in out:
        raise FormatError("meta.format.matrix has both `cols_token` and `cols`; use one")
    if "cols_token" in out and "rows_token" not in out:
        raise FormatError("meta.format.matrix has `cols_token` but no `rows_token`")
    if "rows_token" not in out:
        raise FormatError("meta.format.matrix says nothing about how many rows there are: "
                          "give `rows_token`, or `rest: true` with `cols`. (A negative "
                          "`rows_token` means the input has no such token, which is fine "
                          "- then `rest: true` is what says where the rows end.)")
    return out


# ------------------------------------------------------- does it bind the input
def consumes(fmt, text):
    """Does this layout read every token of one input, once, and stop at the last one?

    Returns (True, "") or (False, reason). The reason is written for the model that
    has to fix the format, so it names the positions and the arithmetic rather than
    saying "invalid".
    """
    fmt = validate(fmt)
    tokens = text.split()
    if not tokens:
        return False, "the input is empty"
    total = len(tokens)
    used = {}

    def number(index, role):
        if index >= total:
            raise _Short("%s is token %d, but the input has %d token(s)"
                         % (role, index, total))
        try:
            return int(tokens[index])
        except ValueError:
            raise _Short("%s is token %d (%r), which is not an integer"
                         % (role, index, tokens[index]))

    def grab(index, role):
        if index >= total:
            raise _Short("%s is token %d, but the input has %d token(s)"
                         % (role, index, total))
        used.setdefault(index, role)

    start = None
    end = None
    try:
        count = None
        if "count_token" in fmt:
            count = number(fmt["count_token"], "the count")
            grab(fmt["count_token"], "the count")
        if "list_start" in fmt:
            start = fmt["list_start"]
            if count < 0:
                raise _Short("the count at token %d is %d" % (fmt["count_token"], count))
            end = start + count - 1
            if end >= total:
                raise _Short("the count at token %d says %d value(s) from token %d, so the "
                             "input needs %d token(s) and has %d"
                             % (fmt["count_token"], count, start, end + 1, total))
            for index in range(start, end + 1):
                used.setdefault(index, "a value")
        if "matrix" in fmt:
            matrix = fmt["matrix"]
            start = matrix["start"]
            if matrix.get("rest"):
                span = total - start
                if span <= 0:
                    raise _Short("`rest` starts at token %d, past the end of a %d token input"
                                 % (start, total))
                cols = matrix["cols"]
                if span % cols:
                    raise _Short("tokens %d..%d are %d value(s), which is not a whole number "
                                 "of rows of %d" % (start, total - 1, span, cols))
                end = total - 1
            else:
                rows = number(matrix["rows_token"], "the row count")
                grab(matrix["rows_token"], "the row count")
                if "cols_token" in matrix:
                    cols = number(matrix["cols_token"], "the column count")
                    grab(matrix["cols_token"], "the column count")
                else:
                    cols = matrix["cols"]
                if rows < 0 or cols < 1:
                    raise _Short("the matrix reads %d row(s) of %d value(s)" % (rows, cols))
                end = start + rows * cols - 1
                if end >= total:
                    raise _Short("%d row(s) of %d from token %d needs %d token(s), and the "
                                 "input has %d"
                                 % (rows, cols, start, end + 1, total))
                for index in range(start, end + 1):
                    used.setdefault(index, "a value")
        if "cases" in fmt:
            cases = fmt["cases"]
            count = number(cases["t_token"], "the number of cases")
            grab(cases["t_token"], "the number of cases")
            if count < 1:
                raise _Short("the number of cases at token %d is %d"
                             % (cases["t_token"], count))
            pos = cases["t_token"] + 1
            for case in range(1, count + 1):
                size_at = pos + cases["n_token"]
                size = number(size_at, "the size of case %d" % case)
                grab(size_at, "the size of case %d" % case)
                if size < 0:
                    raise _Short("case %d says %d value(s)" % (case, size))
                first = pos + cases["list_start"]
                if first + size > total:
                    raise _Short("case %d says %d value(s) from token %d, so the input needs "
                                 "%d token(s) and has %d"
                                 % (case, size, first, first + size, total))
                for index in range(first, first + size):
                    used.setdefault(index, "a value")
                pos = first + size
            if pos != total:
                raise _Short("%d token(s) after the last of the %d case(s): %s"
                             % (total - pos, count, " ".join(tokens[pos:pos + 4])))
            start = 0 if start is None else min(start, 0)
            end = total - 1 if end is None else max(end, total - 1)
        if "list" in fmt:
            second = fmt["list"]
            second_count = number(second["count_token"], "the second count")
            grab(second["count_token"], "the second count")
            second_start = second["start"]
            if second_count < 0:
                raise _Short("the count at token %d is %d"
                             % (second["count_token"], second_count))
            second_end = second_start + second_count - 1
            if second_end >= total:
                raise _Short("the count at token %d says %d value(s) from token %d, so the "
                             "input needs %d token(s) and has %d"
                             % (second["count_token"], second_count, second_start,
                                second_end + 1, total))
            for index in range(second_start, second_end + 1):
                used.setdefault(index, "a value")
            start = second_start if start is None else min(start, second_start)
            end = second_end if end is None else max(end, second_end)
        for index in fmt.get("scalar_tokens", ()):
            grab(index, "a scalar")
    except _Short as exc:
        return False, str(exc)

    if end is not None and end != total - 1:
        return False, ("%d token(s) after the last one the format uses (token %d): %s"
                       % (total - 1 - end, end, " ".join(tokens[end + 1:end + 5])))
    limit = start if start is not None else total
    missing = [index for index in range(limit) if index not in used]
    if missing:
        return False, ("token(s) %s come before the values and the format does not use "
                       "them; declare them with `count_token`, a matrix count, or "
                       "`scalar_tokens`" % ", ".join(str(index) for index in missing))
    return True, ""


def describe(fmt):
    """One line saying what a layout claims, for a message."""
    try:
        fmt = validate(fmt)
    except FormatError as exc:
        return str(exc)
    parts = []
    if "cases" in fmt:
        cases = fmt["cases"]
        return ("token %d = the number of cases; each case: its size, then that many values"
                % cases["t_token"])
    if "count_token" in fmt:
        parts.append("token %d = the count" % fmt["count_token"])
    for index in fmt.get("scalar_tokens", ()):
        parts.append("token %d = a scalar" % index)
    if "list_start" in fmt:
        parts.append("the values from token %d" % fmt["list_start"])
    if "list" in fmt:
        parts.append("%d values from token %d (the second container)"
                     % (fmt["list"]["count_token"], fmt["list"]["start"]))
    matrix = fmt.get("matrix")
    if matrix:
        if matrix.get("rest"):
            parts.append("rows of %d from token %d to the end" % (matrix["cols"],
                                                                  matrix["start"]))
        elif "cols_token" in matrix:
            parts.append("rows from token %d and columns from token %d, cells from token %d"
                         % (matrix["rows_token"], matrix["cols_token"], matrix["start"]))
        else:
            parts.append("%d values per row from token %d, rows counted at token %d"
                         % (matrix["cols"], matrix["start"], matrix["rows_token"]))
    return ", ".join(parts)


def shape_of(text):
    """(tokens, line widths) for one input."""
    tokens = text.split()
    widths = [len(line.split()) for line in text.splitlines() if line.split()]
    return tokens, widths


def shape_text(text):
    """The line structure of one input, for a message the model can act on."""
    tokens, widths = shape_of(text)
    shown = ", ".join(str(width) for width in widths[:8])
    if len(widths) > 8:
        shown += ", ..."
    return "%d token(s) in %d line(s) (%s)" % (len(tokens), len(widths), shown)


# ------------------------------------------------- derived from the samples only
def _pattern(samples):
    """(header width, row width) when every sample has the same line pattern."""
    shapes = [shape_of(sample) for sample in samples]
    patterns = {(widths[0], tuple(sorted(set(widths[1:]))))
                for _, widths in shapes if widths}
    if len(patterns) != 1:
        return None
    head, body = patterns.pop()
    if len(body) != 1 or body[0] < 1:
        return None
    return head, body[0]


def candidates(samples):
    """Layouts the samples support, best first, each already checked against them.

    A flat list does not care how its values are spread over lines, so those two
    readings are offered for any samples and settled by the token arithmetic alone. A
    matrix does care - its rows are the lines - so one is only offered when every
    sample has the same line pattern, and the width comes from that pattern rather than
    from a guess. Nothing here reads the statement.
    """
    proposals = [
        ({"count_token": 0, "scalar_tokens": [1], "list_start": 2},
         "the first line holds the count and one scalar, then the values"),
        ({"count_token": 0, "list_start": 1},
         "the first token is the count and the rest are the values"),
    ]
    pattern = _pattern(samples)
    if pattern is not None:
        head, width = pattern
        if head == 2:
            proposals.append(
                ({"count_token": 0, "matrix": {"rows_token": 0, "cols_token": 1, "start": 2}},
                 "the first line holds two counts and every line after it holds %d value(s)"
                 % width))
            proposals.append(
                ({"count_token": 0, "matrix": {"rows_token": 0, "cols": width, "start": 2}},
                 "the first line holds the row count and every line after it holds %d "
                 "value(s)" % width))
        elif head == 1:
            proposals.append(
                ({"count_token": 0, "matrix": {"rows_token": 0, "cols": width, "start": 1}},
                 "the first line holds the row count and every line after it holds %d "
                 "value(s)" % width))
            proposals.append(
                ({"count_token": 0, "matrix": {"rest": True, "cols": width, "start": 1}},
                 "the first line holds a count, then rows of %d to the end of the input"
                 % width))
    return [(fmt, why) for fmt, why in proposals
            if all(consumes(fmt, sample)[0] for sample in samples)]


def footprint_of(fmt, text):
    """The token positions a layout actually reads on one input, as a value.

    Two layouts with the same footprint on every sample read the same values, so the
    choice between them is not a guess and does not need a human.
    """
    fmt = validate(fmt)
    tokens = text.split()
    out = ["count=%s" % fmt.get("count_token")]
    if "list_start" in fmt:
        out.append("list=%d+%d" % (fmt["list_start"], int(tokens[fmt["count_token"]])))
    matrix = fmt.get("matrix")
    if matrix:
        if matrix.get("rest"):
            out.append("matrix=%d+%d/%d" % (matrix["start"], len(tokens) - matrix["start"],
                                            matrix["cols"]))
        else:
            rows = int(tokens[matrix["rows_token"]])
            cols = int(tokens[matrix["cols_token"]]) if "cols_token" in matrix \
                else matrix["cols"]
            out.append("matrix=%d+%dx%d" % (matrix["start"], rows, cols))
    out.append("scalars=%s" % (list(fmt.get("scalar_tokens", ())),))
    return tuple(out)


def derive(samples, container, scalars=0):
    """The one layout the samples settle for a signature that needs `container`.

    `container` is "list" or "matrix"; `scalars` is how many scalar parameters the
    signature takes. Raises FormatError when nothing fits, or when two layouts that
    read different values fit: picking one of those is exactly the silent wrong
    binding the wrapper exists to refuse.
    """
    kept = []
    for fmt, why in candidates(samples):
        kind = "matrix" if "matrix" in fmt else "list"
        if kind != container:
            continue
        if len(fmt.get("scalar_tokens", ())) != scalars:
            continue
        footprint = tuple(footprint_of(fmt, sample) for sample in samples)
        if any(footprint == seen for seen, _, _ in kept):
            continue
        kept.append((footprint, fmt, why))
    if len(kept) == 1:
        return kept[0][1], kept[0][2]
    if not kept:
        raise FormatError(
            "none of the layouts the samples' own lines support fills a %s parameter%s"
            % (container, (" with %d scalar(s)" % scalars) if scalars else ""))
    raise FormatError(
        "the samples leave %d different layouts for a %s parameter (%s), and choosing "
        "between them would be a guess"
        % (len(kept), container, "; ".join(why for _, _, why in kept)))


def read_samples(problem_dir):
    """The official sample inputs of a problem folder; [] when it has none."""
    directory = Path(problem_dir)
    json_path = directory / "samples.json"
    if json_path.is_file():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except ValueError:
            return []
        if isinstance(data, dict):
            data = data.get("samples")
        if not isinstance(data, list):
            return []
        return [item["input"] for item in data
                if isinstance(item, dict) and isinstance(item.get("input"), str)]
    dir_path = directory / "samples"
    if dir_path.is_dir():
        return [path.read_text(encoding="utf-8") for path in sorted(dir_path.glob("*.in"))]
    return []
