"""What the model is asked for, and how the answer is parsed or thrown out.

The reply is ONE JSON object. Code travels as strings inside it, because that is
what a model produces most reliably and it keeps the three programs separate in
the transport. Everything about the reply is checked before a single line of the
model's code is allowed to run against a candidate solution:

  * it must parse as JSON and be an object
  * it must carry meta, gen_py, validator_py and brute_py
  * each program must compile (compile(), never exec())
  * meta.limits must be a real constraint block with n in it
  * meta.format must be a layout that can fill a method's parameters (see
    judgekit/inputformat.py). It is required: a suite without one can judge a program
    that reads stdin, but not the class-shaped paste this tool exists for, and that
    used to be discovered only when someone pasted a solution.

Anything else is an AssetError with a message that names the field and what was
wrong with it. A malformed reply is never half-used.
"""

from __future__ import annotations

import json

from . import inputformat
from .search import SHAPES

CONTRACT_VERSION = "2"

REQUIRED_CODE = ("gen_py", "validator_py", "brute_py")
OPTIONAL_CODE = ("shrink_py", "explain_py")

# The shape table lives in judgekit/search.py, next to the code that decides
# which shapes a problem's limits imply. This module only renders it for the
# prompt, so the prompt can never ask for a shape the plan does not run.
def _shape_lines():
    return "\n".join("  %-15s support when %-26s (%s)" % (spec.name, spec.condition,
                                                          spec.summary)
                     for spec in SHAPES)


class AssetError(Exception):
    """The model's reply cannot be used. Message is meant to be shown as-is."""

    def __init__(self, message, reply_head=""):
        super().__init__(message)
        self.message = message
        self.reply_head = reply_head


def _samples_for_prompt(spec, limit=6):
    blocks = []
    for index, sample in enumerate(spec.samples[:limit], 1):
        blocks.append("--- sample %d in ---\n%s--- sample %d out ---\n%s"
                      % (index, sample["input"].rstrip("\n"), index, sample["output"]))
    if len(spec.samples) > limit:
        blocks.append("(%d more samples are on disk and will be used to check your code)"
                      % (len(spec.samples) - limit))
    return "\n".join(blocks)


def build_prompt(spec, feedback=None):
    """The whole prompt: statement, samples, the contract, and any retry feedback."""
    parts = [
        "You are writing the test harness for one competitive-programming problem so "
        "that a stress test can hunt for counterexamples to a candidate solution.",
        "",
        "You write three small Python 3 programs and the constraint block they share. "
        "A deterministic search then generates inputs, validates them, and compares the "
        "candidate solution against your brute force. Your programs are the only part "
        "of this that a human cannot write by hand when stuck, so they have to be right.",
        "",
        "=" * 72,
        "PROBLEM STATEMENT",
        "=" * 72,
        spec.statement.strip(),
        "",
        "=" * 72,
        "OFFICIAL SAMPLES",
        "=" * 72,
        _samples_for_prompt(spec),
        "",
        "=" * 72,
        "WHAT TO RETURN",
        "=" * 72,
        "One JSON object, nothing else, with these keys:",
        "",
        '  "meta"          object, the constraints you inferred (schema below)',
        '  "gen_py"        string, source of gen.py',
        '  "validator_py"  string, source of validator.py',
        '  "brute_py"      string, source of brute.py',
        '  "shrink_py"     string, OPTIONAL: only for input formats the generic shrinker '
        "cannot cut (multi-test files, grids, graphs)",
        '  "explain_py"    string, OPTIONAL: reads the counterexample JSON on stdin and '
        "prints a short plain-English explanation",
        '  "notes"         string, OPTIONAL: one or two sentences on what you assumed',
        "",
        "meta, exactly these keys (extra keys are ignored):",
        "",
        '  "name"          "Human readable title"',
        '  "limits"        {"n": {"min": 1, "max": 200000}, "a_i": {"min": -1000000000,',
        '                   "max": 1000000000}, "k": {...}, "t": {...}}',
        '  "format"        REQUIRED. How the tokens of an input map onto the method\'s '
        "parameters (layouts below)",
        '  "oracle_max_n"  400    largest n your brute force can still finish',
        '  "answer"        {"check": "tokens"} or {"check": "float", "epsilon": 1e-6}',
        '  "multi_test"    false  true when one input file holds several test cases',
        '  "time_limit_ms" 2000',
        '  "oracle_time_limit_ms" 8000',
        "",
        "Every limit entry needs an integer min and max with min <= max. Use the keys the "
        "statement actually has: n for the array size, t for the number of test cases, "
        "a_i for the value range, and a key per extra scalar (k, m, ...).",
        "",
        "meta.format is REQUIRED, and this is why: the solution a person pastes is the shape "
        "LeetCode gives them - a class with one method and no main - so the harness writes "
        "a wrapper that reads stdin and calls that method. The wrapper can only fill the "
        "parameters if meta.format says where each value sits in the input. Declare one of "
        "these layouts:",
        "",
        '  a count, then that many values             {"count_token": 0, "list_start": 1}',
        '  a count, scalars, then the values          {"count_token": 0, '
        '"scalar_tokens": [1], "list_start": 2}',
        '  the row count and column count, then cells {"matrix": {"rows_token": 0, '
        '"cols_token": 1, "start": 2}}',
        '  a row count, then rows of a fixed width    {"matrix": {"rows_token": 0, '
        '"cols": 2, "start": 1}}',
        '  a count, then fixed-width rows to the end  {"matrix": {"rest": true, '
        '"cols": 2, "start": 1}}',
        '  no count and no list, just the parameters  {"scalar_tokens": [0, 1]}',
        '  a matrix AND a list, one of each           {"scalar_tokens": [0], '
        '"matrix": {"rows_token": 1, "cols": 2, "start": 2}, '
        '"list": {"count_token": 8, "start": 9}}',
        '  t cases, each with its size and values     {"cases": {"t_token": 0, '
        '"n_token": 0, "list_start": 1}}',
        "",
        "The layout with only `scalar_tokens` is the shape for a method that takes plain "
        "values - two strings, one "
        "string and one integer, a single number - with no array anywhere. Each position in "
        "`scalar_tokens` is one parameter, in the order the method declares them, and a "
        "string parameter is read as the token itself, not as a number.",
        "",
        "`matrix` and `list` together are for a method that takes two containers - a nested "
        "vector and a "
        "flat vector, say `int maxProfit(int n, vector<vector<int>>& edges, "
        "vector<int>& profit)`. `format.matrix` describes the first container and "
        "`format.list` describes the second, each with its own count token and its own first "
        "value; the parameters are filled in the order the method declares them. For "
        "`n, then m edges, then the profit of each of the n nodes` the input "
        "`4 3 1 2 2 3 3 4 4 10 20 30 40` reads as token 0 = n, token 1 = m, m rows of 2 from "
        "token 2, token 8 = the profit count, and that many values from token 9. There are "
        "two containers at most: two lists, or three containers, still need a main().",
        "",
        "`cases` is for an input that holds several test cases: t, then for each case its own "
        "size and that many values. `n_token` and `list_start` are offsets from the start of "
        "a case, because where a case begins depends on the sizes of the cases before it. "
        "The wrapper calls the method once per case - with that case's values, and its size "
        "when the method asks for one - and prints one answer per line, so brute.py must "
        "print one answer per line too. A `cases` layout is the whole input, so it is not "
        "declared together with any other layout.",
        "",
        "Omit a key the shape does not have. Writing -1 for `count_token`, `rows_token` or "
        "`cols_token` is read as \"this does not apply\" and accepted, but leaving the key "
        "out says it better, and the self-check message you get back names the key it could "
        "not use.",
        "",
        "Use `cols` when the input never states how wide a row is (a list of pairs, an edge "
        "list, a grid with a fixed number of columns). Use `rest: true` when the first "
        "token counts something other than the rows themselves - n nodes followed by n-1 "
        "edges, for instance - so the rows run to the end of the input.",
        "",
        "The format has to consume every token of every official sample, once, and end on "
        "the last one: no trailing tokens, and no token before the values left unexplained. "
        "The self-check runs that arithmetic on the samples below before the suite is used, "
        "and tells you the token count and line structure it found when it does not add up. "
        "A suite whose format does not bind is refused rather than kept.",
        "",
        "gen.py:",
        "  python gen.py --shape SHAPE --seed N --n-cap C   prints ONE input on stdout",
        "  optional: print \"SIZE n=<n>\" on stderr so the harness can label the run",
        "  the same (shape, seed) must always print the same input: seed a random.Random "
        "with the shape and the seed, never with time or os.urandom",
        "  --n-cap is the largest n you may emit; stay at or below it and inside your limits",
        "  support every shape below whose condition your own limits satisfy; for a shape "
        "you cannot support, exit non-zero with a message instead of printing something "
        "that breaks the constraints:",
        "",
        _shape_lines(),
        "",
        "validator.py:",
        "  reads ONE input on stdin. exit 0 = valid, exit non-zero = invalid.",
        "  print the reason on stderr. Check every constraint in meta, including the "
        "number of values matching the declared count, and reject trailing junk.",
        "",
        "brute.py:",
        "  reads ONE input on stdin, prints the answer on stdout. It is the oracle: it "
        "must be obviously correct, and slow is fine (O(n^2) at n <= oracle_max_n).",
        "",
        "Rules for all three: Python 3 standard library only. No network, no files, no "
        "input() prompts, no reading arguments other than gen.py's. Print nothing except "
        "the answer (brute) or the reason (validator stderr).",
        "",
        "Your code will be checked before it is used: the validator must accept every "
        "official sample, the brute force must reproduce every official sample answer, "
        "and the generator must produce inputs the validator accepts for every shape "
        "your limits imply. If any of that fails you will be told exactly what failed "
        "and asked again.",
    ]
    if feedback:
        parts += [
            "",
            "=" * 72,
            "YOUR PREVIOUS REPLY WAS REJECTED",
            "=" * 72,
            feedback.strip(),
            "",
            "Fix the cause. Return the whole JSON object again, not a diff.",
        ]
    return "\n".join(parts)


def _reply_head(text, limit=400):
    text = " ".join(text.split())
    return text[:limit] + ("..." if len(text) > limit else "")


def _json_candidates(text):
    """The forms a reply may arrive in, most likely first."""
    stripped = text.strip()
    yield stripped
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            yield "\n".join(lines[1:-1])
    brace = stripped.find("{")
    if brace > 0:
        yield stripped[brace:]


def parse_reply(text):
    """Turn the model's reply into assets, or raise AssetError. Never executes code."""
    if not isinstance(text, str):
        raise AssetError("the provider returned %r, not text" % type(text).__name__)
    if not text.strip():
        raise AssetError("the model returned an empty reply")

    data = None
    first_error = None
    for candidate in _json_candidates(text):
        try:
            parsed = json.loads(candidate)
        except ValueError as exc:
            if first_error is None:
                first_error = str(exc)
            # a model often appends "let me know if..." after the object; parse the
            # first JSON value and ignore what follows. A truncated object still fails.
            try:
                parsed, _ = json.JSONDecoder().raw_decode(candidate.lstrip())
            except ValueError:
                continue
        data = parsed
        break

    if data is None:
        raise AssetError(
            "the reply is not JSON (%s). A reply must be one JSON object with meta, "
            "gen_py, validator_py and brute_py." % first_error, _reply_head(text))
    if not isinstance(data, dict):
        raise AssetError("the reply is a JSON %s, not an object"
                         % type(data).__name__, _reply_head(text))

    missing = [key for key in ("meta",) + REQUIRED_CODE if key not in data]
    if missing:
        raise AssetError("the reply is missing %s" % ", ".join(missing))

    for key in REQUIRED_CODE + OPTIONAL_CODE:
        if key not in data or data[key] is None:
            continue
        if not isinstance(data[key], str):
            raise AssetError("%s must be a string of Python source, got %s"
                             % (key, type(data[key]).__name__))
        if not data[key].strip():
            raise AssetError("%s is empty" % key)
        _must_compile(key, data[key])

    meta = data["meta"]
    if not isinstance(meta, dict):
        raise AssetError("meta must be an object, got %s" % type(meta).__name__)
    meta = _check_meta(meta)

    notes = data.get("notes") or ""
    if not isinstance(notes, str):
        notes = str(notes)

    return {
        "meta": meta,
        "gen_py": data["gen_py"],
        "validator_py": data["validator_py"],
        "brute_py": data["brute_py"],
        "shrink_py": data.get("shrink_py") or "",
        "explain_py": data.get("explain_py") or "",
        "notes": notes.strip(),
    }


def _must_compile(key, source):
    try:
        compile(source, "<%s>" % key.replace("_py", ".py"), "exec")
    except SyntaxError as exc:
        raise AssetError("%s does not compile: SyntaxError at line %s: %s"
                         % (key, exc.lineno, exc.msg))


def _as_int(value, where):
    if isinstance(value, bool):
        raise AssetError("%s must be an integer, got a boolean" % where)
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            pass
    raise AssetError("%s must be an integer, got %r" % (where, value))


def _check_meta(meta):
    limits = meta.get("limits")
    if not isinstance(limits, dict) or not limits:
        raise AssetError('meta.limits must be a non-empty object, e.g. '
                         '{"n": {"min": 1, "max": 200000}}')
    clean = {}
    for key, entry in limits.items():
        if not isinstance(entry, dict):
            raise AssetError("meta.limits.%s must be an object with min and max" % key)
        if "min" not in entry or "max" not in entry:
            raise AssetError("meta.limits.%s needs both min and max" % key)
        lo = _as_int(entry["min"], "meta.limits.%s.min" % key)
        hi = _as_int(entry["max"], "meta.limits.%s.max" % key)
        if lo > hi:
            raise AssetError("meta.limits.%s has min %d > max %d" % (key, lo, hi))
        clean[key] = {"min": lo, "max": hi}
    if "n" not in clean:
        raise AssetError('meta.limits has no "n": the search plan needs the size bound')
    if clean["n"]["min"] < 0:
        raise AssetError("meta.limits.n.min is negative (%d)" % clean["n"]["min"])
    if clean["n"]["max"] < 1:
        raise AssetError("meta.limits.n.max must be at least 1")

    out = {"limits": clean}

    name = meta.get("name", "")
    out["name"] = name if isinstance(name, str) and name.strip() else "Untitled problem"

    answer = meta.get("answer", {"check": "tokens"})
    if not isinstance(answer, dict):
        raise AssetError('meta.answer must be {"check": "tokens"} or {"check": "float"}')
    mode = answer.get("check", "tokens")
    if mode not in ("tokens", "float"):
        raise AssetError('meta.answer.check is %r; use "tokens" or "float"' % (mode,))
    out["answer"] = {"check": mode}
    if mode == "float":
        out["answer"]["epsilon"] = float(answer.get("epsilon", 1e-6))

    for key, default in (("time_limit_ms", 2000), ("oracle_time_limit_ms", 8000),
                         ("oracle_max_n", 400)):
        value = _as_int(meta.get(key, default), "meta.%s" % key)
        if value <= 0:
            raise AssetError("meta.%s must be positive" % key)
        out[key] = value

    out["multi_test"] = bool(meta.get("multi_test", False))

    if meta.get("format") is None:
        raise AssetError(
            "meta.format is missing. Nothing says how the tokens of an input map onto the "
            "method's parameters, so a pasted `class Solution` could not be wrapped and the "
            "suite would only ever judge a program with a main(). Declare one of: %s. "
            "Use `cols` when the input never states the width of a row, and `rest: true` "
            "when the rows run to the end of the input." % " / ".join(inputformat.EXAMPLES))
    try:
        out["format"] = inputformat.validate(meta["format"])
    except inputformat.FormatError as exc:
        raise AssetError("meta.format cannot be used: %s" % exc)
    return out
