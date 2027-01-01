"""Run the code a student actually submits, without asking them to rewrite it.

LeetCode's editor takes a bare class: no `main`, no stdin, just

    class Solution {
    public:
        string kthDistinct(vector<string>& arr, int k) { ... }
    };

The tool used to need a program that reads stdin and prints the answer, so that
paste had to be wrapped by hand first - and a hand-written wrapper is where a
"wrong answer" comes from that has nothing to do with the student's logic. This
module closes that gap: it reads the file, decides whether it is already a
program or is a submission shape, and when it is a submission it generates the
wrapper that reads stdin exactly as the problem's meta.json declares and calls
the method.

Two shapes count as "already a program" and are left completely alone, exactly as
v1 ran them: a C++ file with `main`, and a Python file that does something at
module level (`main()`, an `if __name__` block, any top-level statement that is
not an import, a def or a class).

Everything else is either wrapped or refused. It refuses, by name, whenever the
signature cannot be matched to the declared input: a wrapper that reads the
input wrong would accuse a correct solution, which is the one failure this tool
exists to prevent. A refusal is a message, never a traceback.

A multi-case input - `t` cases, then for each case its own size and its values -
is bound one case at a time: the wrapper calls the method once per case with that
case's values (and its size, when the method asks for one) and prints one answer
per line, which is the order the problem's own oracle prints.
"""

from __future__ import annotations

import ast
import hashlib
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import inputformat


class SubmissionRefused(Exception):
    """The file is a submission shape this build cannot call. Printed as `error:`."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


# --------------------------------------------------------------------- result
@dataclass
class Plan:
    """What was decided about one solution file, and how to run it."""

    language: str                 # "c++" | "python"
    kind: str                     # the tag the report prints: "c++" | "python"
    entry: str = ""               # "Solution::kthDistinct" | "Solution.kthDistinct" | "solve"
    signature: str = ""           # "string kthDistinct(vector<string>&, int)"
    reads: str = ""               # "token 0 -> n; token 1 -> k; n values from token 2 -> arr"
    assumption: str = ""          # a convention used that the file did not state
    wrapper_path: str = ""        # the generated file, "" when none was needed
    params: list = field(default_factory=list)

    @property
    def wrapped(self):
        return bool(self.wrapper_path)

    def json(self):
        return {"generated": self.wrapped, "entry": self.entry,
                "signature": self.signature, "reads": self.reads,
                "assumption": self.assumption}


# ------------------------------------------------------------- the input shape
NO_FORMAT = ("meta.json declares no `format`, so nothing says how the tokens of an input "
             "map onto the method's parameters. Add `format` (count_token, list_start, "
             "scalar_tokens, a matrix, or a `cases` layout for a multi-case input) to "
             "meta.json, or give the solution a main().")


@dataclass(frozen=True)
class InputShape:
    """meta.json's `format`: where the counts, the container and the scalars sit."""

    count_token: object = None
    list_start: object = None
    scalar_tokens: tuple = ()
    matrix: object = None          # (rows_token, cols_token, cols, start) or None
    list2: object = None           # (count_token, start) for a second container, or None
    cases: object = None           # (t_token, n_token, list_start) for a multi-case input
    rest: bool = False             # the matrix rows run to the end of the input
    derived: str = ""              # where the layout came from, when not meta.json

    @classmethod
    def from_problem(cls, problem):
        if problem is None:
            raise SubmissionRefused(
                "this file has no main(), so a wrapper is needed, but there is no problem to "
                "build one from: the wrapper reads stdin the way meta.json's `format` declares.")
        if getattr(problem, "multi_test", False) and not (
                isinstance(getattr(problem, "format", None), dict)
                and "cases" in problem.format):
            raise SubmissionRefused(
                "this problem's input holds several test cases in one file (multi_test), and "
                "meta.json's `format` does not say where one case ends and the next begins. "
                "Declare `format.cases` = {t_token, n_token, list_start} so the wrapper can "
                "read the cases and call the method once per case, or submit a .py script "
                "that reads the whole input.")
        fmt = getattr(problem, "format", None) or {}
        if not fmt:
            raise SubmissionRefused(NO_FORMAT)
        try:
            fmt = inputformat.validate(fmt)
        except inputformat.FormatError as exc:
            raise SubmissionRefused("meta.json's `format` cannot be used: %s" % exc)
        return cls.from_format(fmt)

    @classmethod
    def from_format(cls, fmt, derived=""):
        """Build the shape from a layout judgekit/inputformat.py has already validated."""
        matrix = fmt.get("matrix")
        rest = bool(matrix and matrix.get("rest"))
        if matrix is not None:
            matrix = (matrix.get("rows_token"), matrix.get("cols_token"),
                      matrix.get("cols"), matrix["start"])
        second = fmt.get("list")
        if second is not None:
            second = (second["count_token"], second["start"])
        cases = fmt.get("cases")
        if cases is not None:
            cases = (cases["t_token"], cases["n_token"], cases["list_start"])
        return cls(count_token=fmt.get("count_token"), list_start=fmt.get("list_start"),
                   scalar_tokens=tuple(fmt.get("scalar_tokens") or ()), matrix=matrix,
                   list2=second, cases=cases, rest=rest, derived=derived)

    # -- description -------------------------------------------------------
    @property
    def has_list(self):
        return self.list_start is not None or self.list2 is not None

    @property
    def has_container(self):
        return self.matrix is not None or self.has_list or self.cases is not None

    def minimum_tokens(self):
        """The fewest tokens an input can have and still fill every declared slot."""
        top = 0
        for index in [i for i in (self.count_token, self.list_start) if i is not None]:
            top = max(top, index + 1)
        for index in self.scalar_tokens:
            top = max(top, index + 1)
        if self.list2 is not None:
            count_token, start = self.list2
            top = max(top, count_token + 1, start + 1)
        if self.matrix is not None:
            rows_token, cols_token, cols, start = self.matrix
            top = max(top, start + 1)
            for index in (rows_token, cols_token):
                if index is not None:
                    top = max(top, index + 1)
            if self.rest:
                top = max(top, start + (cols or 1))
        if self.cases is not None:
            # the number of cases, then one case: its size token (a case may hold no values)
            t_token, n_token, _list_start = self.cases
            top = max(top, t_token + 1, t_token + 1 + n_token + 1)
        return top


# ------------------------------------------------------- what a parameter is
# The whole supported set, in one place, so the refusal message can print it
# from here instead of a hand-copied list.
SUPPORTED_TEXT = ("int, long long, string, bool, double, vector<int>, vector<long long>, "
                  "vector<string>, vector<bool>, vector<double>, vector<vector<int>>, "
                  "vector<vector<long long>>, vector<vector<string>> - or a const reference "
                  "to any of those")

_CPP_ALIASES = {
    "int": "int",
    "long": "long long",
    "longlong": "long long",
    "longint": "long long",
    "short": "int",
    "shortint": "int",
    "unsigned": "long long",
    "unsignedint": "long long",
    "unsignedlong": "long long",
    "unsignedlonglong": "long long",
    "sizet": "long long",
    "int64t": "long long",
    "uint64t": "long long",
    "int32t": "int",
    "double": "double",
    "float": "double",
    "longdouble": "double",
    "string": "string",
    "bool": "bool",
}


@dataclass
class Param:
    name: str            # the name to use in the wrapper (sanitised at emit time)
    kind: str            # scalar | list | matrix | auto (auto = Python, no annotation)
    elem: str            # int | long long | string | bool | double | auto
    decl: str            # the C++ type to declare, without qualifiers
    raw: str             # the parameter as written, for messages
    annotation: str = ""  # Python only: the annotation as written, "" if none


def _bool_words(problem):
    """How the problem's own answers spell a boolean. Default true / false."""
    answer = getattr(problem, "answer", None) or {}
    return (str(answer.get("true_word", "true")), str(answer.get("false_word", "false")))


# ---------------------------------------------------------------- entry points
def analyse(source, problem):
    """Decide how to run `source`. Returns a Plan; raises SubmissionRefused."""
    source = Path(source)
    suffix = source.suffix.lower()
    if suffix == ".py":
        return _python(source, problem)
    if suffix in (".cpp", ".cc", ".cxx"):
        return _cpp(source, problem)
    raise SubmissionRefused(
        "%s is not a type this build can wrap: the submission adapter covers .cpp and .py. "
        "(.java is not supported yet - LeetCode's Java shape needs its own wrapper.)" % suffix)


# ============================================================== C++ ==========
def _blank_cpp(text):
    """Blank out comments and literals, keeping every index where it was."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            out[i] = out[i + 1] = " "
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] != "\n":
                    out[i] = " "
                i += 1
            if i + 1 < n:
                out[i] = out[i + 1] = " "
                i += 2
        elif ch in "\"'":
            quote = ch
            out[i] = " "
            i += 1
            while i < n:
                if text[i] == "\\":
                    out[i] = " "
                    if i + 1 < n:
                        out[i + 1] = " "
                    i += 2
                    continue
                if text[i] == quote:
                    out[i] = " "
                    i += 1
                    break
                if text[i] != "\n":
                    out[i] = " "
                i += 1
        else:
            i += 1
    return "".join(out)


def _class_body(text, name="Solution"):
    """(body, header) for `class Solution { ... }`, or (None, None)."""
    match = re.search(r"\b(?:class|struct)\s+" + name + r"\b[^;{]*\{", text)
    if not match:
        return None, None
    start = text.index("{", match.start())
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:index], text[match.start():start]
    return None, None


def _split_members(body):
    """Split a class body at top-level `;` and at the end of a member function."""
    members, buf = [], []
    paren = brace = 0
    for ch in body:
        if ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
        if ch == "{":
            brace += 1
            buf.append(ch)
            continue
        if ch == "}":
            brace -= 1
            buf.append(ch)
            if brace == 0 and paren == 0:
                members.append("".join(buf))
                buf = []
            continue
        buf.append(ch)
        if ch == ";" and brace == 0 and paren == 0:
            members.append("".join(buf))
            buf = []
        elif ch == ":" and brace == 0 and paren == 0 and "".join(buf).strip() in (
                "public:", "private:", "protected:"):
            members.append("".join(buf))
            buf = []
    tail = "".join(buf).strip()
    if tail:
        members.append(tail)
    return [m.strip() for m in members if m.strip()]


def _split_top_level(text, separator=","):
    parts, buf, depth = [], [], 0
    for ch in text:
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            depth = max(0, depth - 1)
        if ch == separator and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return [p.strip() for p in parts if p.strip()]


def _strip_qualifiers(text):
    words = text.split()
    for keyword in ("const", "constexpr", "static", "virtual", "inline", "friend", "struct",
                    "class", "volatile", "typename"):
        words = [w for w in words if w != keyword]
    return " ".join(words).replace("std::", "").strip()


def _cpp_type_info(raw):
    """(kind, elem, decl) for one written type, or None when it is not supported."""
    if "*" in raw:
        return None
    cleaned = _strip_qualifiers(raw).replace("&", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    compact = cleaned.replace(" ", "")
    if compact.startswith("vector<") and compact.endswith(">"):
        inner = compact[len("vector<"):-1]
        if inner.startswith("vector<") and inner.endswith(">"):
            element = _CPP_ALIASES.get(inner[len("vector<"):-1].replace(" ", ""))
            if element is None:
                return None
            return ("matrix", element, "vector<vector<%s>>" % element)
        element = _CPP_ALIASES.get(inner.replace(" ", ""))
        if element is None:
            return None
        return ("list", element, "vector<%s>" % element)
    element = _CPP_ALIASES.get(compact)
    if element is None:
        return None
    if element == "string":
        return ("scalar", element, "string")
    return ("scalar", element, cleaned)


def _cpp_params(raw_list):
    params = []
    for chunk in _split_top_level(raw_list):
        text = chunk.strip()
        cut, depth = None, 0
        for index, ch in enumerate(text):                 # drop a default value
            if ch in "([{<":
                depth += 1
            elif ch in ")]}>":
                depth = max(0, depth - 1)
            elif ch == "=" and depth == 0:
                cut = index
                break
        if cut is not None:
            text = text[:cut].strip()
        name = ""
        match = re.search(r"([A-Za-z_]\w*)\s*$", text)
        if match and match.group(1) not in _CPP_TYPE_WORDS:
            name = match.group(1)
            text = text[:match.start()].strip()
        info = _cpp_type_info(text)
        if info is None:
            raise SubmissionRefused(
                "parameter `%s` has a type this build cannot build from an input of tokens: "
                "%s. Supported: %s." % (chunk.strip(), _strip_qualifiers(text) or text,
                                        SUPPORTED_TEXT))
        kind, element, decl = info
        params.append(Param(name=name, kind=kind, elem=element, decl=decl, raw=chunk.strip()))
    return params


_CPP_TYPE_WORDS = {"int", "long", "short", "double", "float", "bool", "char", "string",
                   "unsigned", "signed", "void"}


def _cpp_methods(body):
    """[(access, member_text)] for every member of the class body."""
    access = "private"
    for member in _split_members(body):
        match = re.match(r"^(public|private|protected)\s*:$", member)
        if match:
            access = match.group(1)
            continue
        yield access, member


def _cpp_signature(member, class_name):
    """(name, return_text, params_text) for a method member, or None."""
    paren = member.find("(")
    if paren == -1:
        return None
    head = member[:paren]
    match = re.search(r"([A-Za-z_]\w*)\s*$", head)
    if not match:
        return None
    name = match.group(1)
    if name == class_name or head.strip().startswith("~") or "operator" in head:
        return None
    return_type = _strip_qualifiers(head[:match.start()])
    if not return_type or return_type == "void":
        return None
    depth, close = 0, None
    for index in range(paren, len(member)):
        if member[index] == "(":
            depth += 1
        elif member[index] == ")":
            depth -= 1
            if depth == 0:
                close = index
                break
    if close is None:
        return None
    return name, return_type, member[paren + 1:close]


def _cpp(source, problem):
    text = Path(source).read_text(encoding="utf-8", errors="replace")
    stripped = _blank_cpp(text)

    if re.search(r"\bmain\s*\(", stripped):
        return Plan(language="c++", kind="c++")

    body, header = _class_body(stripped)
    if body is None:
        raise SubmissionRefused(
            "%s has no main() and no `class Solution`, so there is nothing to call. Expected "
            "either a program that reads stdin and prints the answer, or the shape LeetCode "
            "gives you: a `class Solution` with one public method." % Path(source).name)
    if header and re.search(r"\btemplate\b", header):
        raise SubmissionRefused(
            "`class Solution` here is a template, and this build cannot pick the type "
            "arguments for it. Write the method for the concrete types the input uses, or add "
            "a main().")

    candidates = []
    for access, member in _cpp_methods(body):
        if access != "public":
            continue
        if re.search(r"\btemplate\b", member):
            raise SubmissionRefused(
                "the public method in `class Solution` is a template (%s), and this build "
                "cannot pick its type arguments. Write it for the concrete types the input "
                "uses, or add a main()." % " ".join(member.split())[:90])
        found = _cpp_signature(member, "Solution")
        if found:
            candidates.append(found)
    if not candidates:
        raise SubmissionRefused(
            "`class Solution` in %s has no public method returning the answer, so there is "
            "nothing to call. A constructor, a void method and a private helper are not a "
            "submission." % Path(source).name)

    parsed = _parsed(candidates, _cpp_params)
    shape = _shape_for(problem, [params for _, params, _ in parsed if params is not None])
    chosen, failures = _choose(parsed, shape, _map_params)
    name, return_type, params_text = chosen[0], chosen[1], chosen[2]
    params, mapping = chosen[3], chosen[4]

    return_info = _cpp_type_info(return_type)
    if return_info is None:
        raise SubmissionRefused(
            "the method returns `%s`, which this build cannot print. Supported: %s."
            % (_strip_qualifiers(return_type) or return_type, SUPPORTED_TEXT))

    digest = _digest(Path(source))
    wrapper = _cpp_wrapper(Path(source), name, params, mapping, return_info, shape, digest,
                           _wrapper_dir(Path(source), problem), _bool_words(problem))
    path = _write_wrapper(Path(source), problem, wrapper, ".cpp", digest)
    return Plan(language="c++", kind="c++", entry="Solution::" + name,
                signature="%s %s(%s)" % (_strip_qualifiers(return_type), name,
                                         ", ".join(p.raw for p in params)),
                reads=_describe(shape, params, mapping), assumption=shape.derived,
                wrapper_path=str(path), params=params)


def _parsed(candidates, parse_params):
    """[(candidate, params, error)] for every public method.

    Reading a signature is kept separate from fitting it to the input, because which
    input layout a signature needs can only be worked out once its parameters are known
    (see _shape_for). A signature this build cannot read is a failure to report against
    that one candidate, not an exception that hides the others.
    """
    parsed = []
    for candidate in candidates:
        try:
            parsed.append((candidate, parse_params(candidate[2]), ""))
        except SubmissionRefused as exc:
            parsed.append((candidate, None, exc.message))
    return parsed


def _choose(parsed, shape, mapper):
    """Pick the one candidate whose signature fits the input; refuse otherwise."""
    failures, chosen = [], []
    for candidate, params, error in parsed:
        name, params_text = candidate[0], candidate[2]
        if params is None:
            failures.append("%s(%s): %s" % (name, " ".join(params_text.split()), error))
            continue
        try:
            mapping, assumption = mapper(params, shape)
        except SubmissionRefused as exc:
            failures.append("%s(%s): %s" % (name, " ".join(params_text.split()), exc.message))
            continue
        chosen.append((candidate[0], candidate[1], candidate[2], params, mapping, assumption))
    if len(chosen) == 1:
        return chosen[0], failures
    if not chosen:
        if len(parsed) == 1:
            raise SubmissionRefused(failures[0])
        raise SubmissionRefused(
            "`class Solution` has %d public methods and none of them fits this problem's "
            "input: %s" % (len(parsed), "; ".join(failures)))
    raise SubmissionRefused(
        "`class Solution` has %d public methods that all fit this problem's input (%s), so "
        "this build will not guess which one answers it. Keep one public method, or add a "
        "main()." % (len(chosen), ", ".join(c[0] for c in chosen)))


def _cpp_wrapper(source, method, params, mapping, return_info, shape, digest, base,
                 words=("true", "false")):
    """The generated C++ file: include the submission, read stdin, call, print."""
    include = _reference(base, source)
    lines = [
        "// Generated by judge.py - a wrapper around the submitted class, not part of it.",
        "// source: %s" % include,
        "// (relative to this file when the source is in the run directory, so the pair",
        "// works wherever that directory is mounted; absolute when it is not)",
        "// source sha256: %s" % digest,
        "// Rewritten whenever the solution, its signature or the input format changes.",
        "// The same prelude LeetCode puts in front of your file: the standard headers and",
        "// `using namespace std;`, so a class that says `string` and `vector` compiles here.",
        "#include <algorithm>",
        "#include <array>",
        "#include <bitset>",
        "#include <climits>",
        "#include <cmath>",
        "#include <cstdio>",
        "#include <cstdlib>",
        "#include <cstring>",
        "#include <deque>",
        "#include <functional>",
        "#include <iomanip>",
        "#include <iostream>",
        "#include <iterator>",
        "#include <limits>",
        "#include <list>",
        "#include <map>",
        "#include <numeric>",
        "#include <queue>",
        "#include <set>",
        "#include <sstream>",
        "#include <stack>",
        "#include <string>",
        "#include <tuple>",
        "#include <unordered_map>",
        "#include <unordered_set>",
        "#include <utility>",
        "#include <vector>",
        "",
        "using namespace std;",
        "",
        '#include "%s"' % include,
        "",
        "static void judge_emit_double(double value) {",
        "    for (int precision = 1; precision <= 17; ++precision) {",
        "        std::ostringstream out;",
        "        out << std::setprecision(precision) << std::defaultfloat << value;",
        "        std::istringstream back(out.str());",
        "        double again = 0;",
        "        if ((back >> again) && again == value) {",
        "            std::cout << out.str();",
        "            return;",
        "        }",
        "    }",
        "    std::cout << std::setprecision(17) << value;",
        "}",
        "",
        "int main() {",
        "    std::ios::sync_with_stdio(false);",
        "    std::vector<std::string> tok;",
        "    { std::string s; while (std::cin >> s) tok.push_back(s); }",
    ]
    minimum = shape.minimum_tokens()
    lines.append("    if ((long long)tok.size() < %d) {" % minimum)
    lines.append('        std::cerr << "wrapper: this input has " << tok.size()')
    lines.append('                  << " tokens and the signature needs at least %d\\n";'
                 % minimum)
    lines.append("        return 3;")
    lines.append("    }")

    if shape.list2 is not None:
        lines.append("    long long n_list2 = std::stoll(tok[%d]);" % shape.list2[0])
        lines.append("    if ((long long)tok.size() < %d + n_list2) {" % shape.list2[1])
        lines.append('        std::cerr << "wrapper: the second count says " << n_list2')
        lines.append('                  << " values but the input is too short\\n";')
        lines.append("        return 3;")
        lines.append("    }")

    length_var = None
    if shape.count_token is not None:
        length_var = "n_tokens"
        lines.append("    long long %s = std::stoll(tok[%d]);" % (length_var, shape.count_token))
        if shape.list_start is not None:
            lines.append("    if ((long long)tok.size() < %d + %s) {"
                         % (shape.list_start, length_var))
            lines.append('        std::cerr << "wrapper: the count says " << %s' % length_var)
            lines.append('                  << " values but the input has " << tok.size()')
            lines.append('                  << " tokens in total\\n";')
            lines.append("        return 3;")
            lines.append("    }")

    if shape.cases is not None:
        # A multi-case input: read every case first, then call the method once per case and
        # print its answer on its own line, which is what the problem's oracle prints.
        list_param = next(p for p in params if p.kind == "list")
        lines.extend(_cpp_cases_read(shape, list_param))
        lines.append("    Solution solution;")
        lines.append("    for (size_t c_cases = 0; c_cases < cases_cases.size(); ++c_cases) {")
        lines.append("        auto answer = solution.%s(%s);"
                     % (method, ", ".join(_cpp_case_arg(p, i)
                                           for i, p in enumerate(params))))
        lines.extend("    " + line for line in _cpp_print(return_info, words))
        lines.append("    }")
        lines.append("    return 0;")
        lines.append("}")
        return "\n".join(lines) + "\n"

    for index, (param, slot) in enumerate(zip(params, mapping)):
        lines.extend(_cpp_declare(param, slot, shape, index))
    lines.append("    Solution solution;")
    lines.append("    auto answer = solution.%s(%s);"
                 % (method, ", ".join(_local_name(p, i) for i, p in enumerate(params))))
    lines.extend(_cpp_print(return_info, words))
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines) + "\n"


_CPP_KEYWORDS = {"int", "long", "short", "double", "float", "bool", "char", "string",
                 "unsigned", "signed", "auto", "class", "struct", "return", "new", "delete",
                 "template", "typename", "const", "static", "void", "if", "else", "for",
                 "while", "do", "switch", "case", "default", "break", "continue", "this",
                 "true", "false", "operator", "namespace", "using", "public", "private",
                 "protected", "virtual", "inline", "main", "answer", "solution", "tok",
                 "n_tokens", "rows", "cols"}


def _local_name(param, index=0):
    """The name to use in the wrapper: the parameter's own, or a numbered one."""
    name = param.name
    if not name or not re.match(r"^[A-Za-z_]\w*$", name) or name in _CPP_KEYWORDS:
        return "arg%d" % index
    return name


def _cpp_declare(param, slot, shape, index=0):
    """Declarations that fill one parameter from the tokens."""
    name = _local_name(param, index)
    kind, elem, decl = param.kind, param.elem, param.decl
    elem_type = "std::string" if elem == "string" else elem

    if kind == "scalar":
        index = slot[1]
        if elem in ("int", "long long"):
            return ["    %s %s = static_cast<%s>(std::stoll(tok[%d]));"
                    % (decl, name, decl, index)]
        if elem == "double":
            return ["    %s %s = static_cast<%s>(std::stod(tok[%d]));"
                    % (decl, name, decl, index)]
        if elem == "bool":
            return ['    %s %s = (tok[%d] == "1" || tok[%d] == "true" || tok[%d] == "True");'
                    % (decl, name, index, index, index)]
        return ["    %s %s = tok[%d];" % (decl, name, index)]

    if kind == "list":
        start, count = slot[1], slot[2]
        lines = ["    std::vector<%s> %s;" % (elem_type, name),
                 "    %s.reserve((size_t)%s);" % (name, count),
                 "    for (long long i = 0; i < %s; ++i) {" % count]
        token = "tok[%d + i]" % start
        if elem in ("int", "long long"):
            lines.append("        %s.push_back(static_cast<%s>(std::stoll(%s)));"
                         % (name, elem_type, token))
        elif elem == "double":
            lines.append("        %s.push_back(std::stod(%s));" % (name, token))
        elif elem == "bool":
            lines.append('        %s.push_back(%s == "1" || %s == "true" || %s == "True");'
                         % (name, token, token, token))
        else:
            lines.append("        %s.push_back(%s);" % (name, token))
        lines.append("    }")
        return lines

    rows_token, cols_token, cols, start = shape.matrix
    lines = []
    if rows_token is not None:
        lines.append("    long long rows_%s = std::stoll(tok[%d]);" % (name, rows_token))
    if cols_token is not None:
        lines.append("    long long cols_%s = std::stoll(tok[%d]);" % (name, cols_token))
    elif shape.rest:
        lines.append("    if (((long long)tok.size() - %d) %% %d != 0) {" % (start, cols))
        lines.append('        std::cerr << "wrapper: " << (tok.size() - %d)' % start)
        lines.append('                  << " value(s) from token %d is not a whole number "'
                     % start)
        lines.append('                  << "of rows of %d\\n";' % cols)
        lines.append("        return 3;")
        lines.append("    }")
        lines.append("    long long rows_%s = ((long long)tok.size() - %d) / %d;"
                     % (name, start, cols))
        lines.append("    long long cols_%s = %d;" % (name, cols))
    else:
        lines.append("    long long cols_%s = %d;" % (name, cols))
    lines.extend([
             "    if ((long long)tok.size() < %d + rows_%s * cols_%s) {"
             % (start, name, name),
             '        std::cerr << "wrapper: the matrix says " << rows_%s << " by " << cols_%s'
             % (name, name),
             '                  << " but the input is too short\\n";',
             "        return 3;",
             "    }",
             "    std::vector<std::vector<%s>> %s;" % (elem_type, name),
             "    for (long long r = 0; r < rows_%s; ++r) {" % name,
             "        std::vector<%s> row;" % elem_type,
             "        row.reserve((size_t)cols_%s);" % name,
             "        for (long long c = 0; c < cols_%s; ++c) {" % name,
             "            const std::string& cell = tok[%d + r * cols_%s + c];"
             % (start, name)])
    if elem in ("int", "long long"):
        lines.append("            row.push_back(static_cast<%s>(std::stoll(cell)));" % elem_type)
    elif elem == "double":
        lines.append("            row.push_back(std::stod(cell));")
    else:
        lines.append("            row.push_back(cell);")
    lines.extend(["        }", "        %s.push_back(row);" % name, "    }"])
    return lines


def _cpp_cases_read(shape, list_param):
    """Read a multi-case input: t, then for each case its own size and its values.

    Every case is kept, because the method is called once per case: the rows in
    `cases_cases` are its values, and `sizes_cases` keeps each case's own size for a
    signature that asks for it. The checks mirror what inputformat.consumes does, so an
    input this wrapper cannot read whole is refused with the token arithmetic instead of
    being read wrongly and used to accuse a correct solution.
    """
    t_token, n_token, list_start = shape.cases
    elem = list_param.elem
    elem_type = "std::string" if elem == "string" else elem
    lines = [
        "    long long t_cases = std::stoll(tok[%d]);" % t_token,
        "    if (t_cases < 1) {",
        '        std::cerr << "wrapper: the number of cases is " << t_cases',
        '                  << ", and it must be at least 1\\n";',
        "        return 3;",
        "    }",
        "    std::vector<long long> sizes_cases;",
        "    std::vector<std::vector<%s>> cases_cases;" % elem_type,
        "    long long pos_cases = %d;" % (t_token + 1),
        "    for (long long c_cases = 0; c_cases < t_cases; ++c_cases) {",
        "        long long at_cases = pos_cases + %d;" % n_token,
        "        if (at_cases >= (long long)tok.size()) {",
        '            std::cerr << "wrapper: case " << (c_cases + 1) << " of " << t_cases',
        '                      << " has no size token at token " << at_cases << "\\n";',
        "            return 3;",
        "        }",
        "        long long size_cases = std::stoll(tok[at_cases]);",
        "        long long first_cases = pos_cases + %d;" % list_start,
        "        if (size_cases < 0 || first_cases + size_cases > (long long)tok.size()) {",
        '            std::cerr << "wrapper: case " << (c_cases + 1) << " says " << size_cases',
        '                      << " value(s) from token " << first_cases',
        '                      << ", and the input has " << tok.size() << "\\n";',
        "            return 3;",
        "        }",
        "        std::vector<%s> row_cases;" % elem_type,
        "        row_cases.reserve((size_t)size_cases);",
        "        for (long long i = 0; i < size_cases; ++i) {",
    ]
    cell = "tok[first_cases + i]"
    if elem in ("int", "long long"):
        lines.append("            row_cases.push_back(static_cast<%s>(std::stoll(%s)));"
                     % (elem_type, cell))
    elif elem == "double":
        lines.append("            row_cases.push_back(std::stod(%s));" % cell)
    elif elem == "bool":
        lines.append('            row_cases.push_back(%s == "1" || %s == "true" || '
                     '%s == "True");' % (cell, cell, cell))
    else:
        lines.append("            row_cases.push_back(%s);" % cell)
    lines.extend([
        "        }",
        "        sizes_cases.push_back(size_cases);",
        "        cases_cases.push_back(row_cases);",
        "        pos_cases = first_cases + size_cases;",
        "    }",
        "    if (pos_cases != (long long)tok.size()) {",
        '        std::cerr << "wrapper: " << ((long long)tok.size() - pos_cases)',
        '                  << " token(s) after the last of the " << t_cases << " case(s)\\n";',
        "        return 3;",
        "    }",
    ])
    return lines


def _cpp_case_arg(param, index=0):
    """The argument for one call, when the input is read one case at a time."""
    if param.kind == "list":
        return "cases_cases[c_cases]"
    if param.elem == "string":
        return "std::to_string(sizes_cases[c_cases])"
    if param.elem == "bool":
        return "sizes_cases[c_cases] != 0"
    return "static_cast<%s>(sizes_cases[c_cases])" % param.decl


def _cpp_print(return_info, words=("true", "false")):
    kind, elem, _ = return_info
    if kind == "scalar":
        if elem == "bool":
            return ['    std::cout << (answer ? "' + words[0] + '" : "' + words[1]
                    + '") << "\\n";']
        if elem == "double":
            return ["    judge_emit_double(answer);", '    std::cout << "\\n";']
        return ['    std::cout << answer << "\\n";']
    if kind == "list":
        lines = ["    for (size_t i = 0; i < answer.size(); ++i) {",
                 '        if (i) std::cout << " ";']
        if elem == "bool":
            lines.append('        std::cout << (answer[i] ? "' + words[0] + '" : "'
                         + words[1] + '");')
        elif elem == "double":
            lines.append("        judge_emit_double(answer[i]);")
        else:
            lines.append("        std::cout << answer[i];")
        lines.extend(["    }", '    std::cout << "\\n";'])
        return lines
    lines = ["    for (size_t r = 0; r < answer.size(); ++r) {",
             "        for (size_t c = 0; c < answer[r].size(); ++c) {",
             '            if (c) std::cout << " ";']
    if elem == "bool":
        lines.append('            std::cout << (answer[r][c] ? "' + words[0] + '" : "'
                     + words[1] + '");')
    elif elem == "double":
        lines.append("            judge_emit_double(answer[r][c]);")
    else:
        lines.append("            std::cout << answer[r][c];")
    lines.extend(["        }", '        std::cout << "\\n";', "    }"])
    return lines


# =========================================================== Python ==========
_PY_LIST_NAMES = ("List", "list", "Sequence", "MutableSequence", "Iterable")


def _annotation_text(node):
    try:
        return ast.unparse(node)
    except Exception:                                    # pragma: no cover - very old Python
        return getattr(node, "id", "") or ""


def _python_annotation(node):
    """(kind, elem) from an annotation, or None when it is not a type we read."""
    if node is None:
        return None
    text = _annotation_text(node).replace("typing.", "").replace(" ", "")
    for name in _PY_LIST_NAMES:
        if text.startswith(name + "[") and text.endswith("]"):
            inner = text[len(name) + 1:-1]
            if any(inner.startswith(n + "[") for n in _PY_LIST_NAMES):
                innermost = inner[inner.index("[") + 1:-1]
                elem = {"int": "int", "str": "string", "float": "double",
                        "bool": "bool"}.get(innermost)
                return ("matrix", elem) if elem else None
            elem = {"int": "int", "str": "string", "float": "double",
                    "bool": "bool"}.get(inner)
            return ("list", elem) if elem else None
    scalar = {"int": "int", "str": "string", "float": "double", "bool": "bool"}.get(text)
    return ("scalar", scalar) if scalar else None


def _python_has_entry(tree):
    """True when the module does something at import time, i.e. it is a program."""
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef,
                             ast.AsyncFunctionDef, ast.ClassDef, ast.Pass)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue                                     # a docstring
        if isinstance(node, ast.Assign) and not any(
                isinstance(child, ast.Call) for child in ast.walk(node.value)):
            continue                                     # a constant, not work
        return True
    return False


def _python_candidates(tree, source):
    """[(callable_node, is_method, entry_name)] - one candidate, or none."""
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Solution"]
    if classes:
        methods = [n for n in classes[0].body
                   if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
        if not methods:
            raise SubmissionRefused(
                "`class Solution` in %s has no public method, so there is nothing to call."
                % Path(source).name)
        return [(m, True, "Solution.%s" % m.name) for m in methods]

    functions = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if len(functions) == 1:
        only = functions[0]
        if only.name == "main" and not only.args.args:
            raise SubmissionRefused(
                "%s defines main() but never calls it, so running it would do nothing. Add "
                "`main()` at the end of the file, or delete the def and let this tool wrap the "
                "function that solves the problem." % Path(source).name)
        return [(only, False, only.name)]
    if not functions:
        raise SubmissionRefused(
            "%s has no `class Solution` and no function to call, and nothing runs at the top "
            "level either. Nothing here can be run." % Path(source).name)
    raise SubmissionRefused(
        "%s defines %d functions (%s) and this build will not guess which one answers the "
        "problem. Keep one, or add a main()."
        % (Path(source).name, len(functions), ", ".join(f.name for f in functions)))


def _python_params(node, is_method):
    args = list(node.args.args)
    if is_method and args and args[0].arg in ("self", "cls"):
        args = args[1:]
    if node.args.vararg or node.args.kwarg or node.args.kwonlyargs:
        raise SubmissionRefused(
            "%s takes *args / **kwargs / keyword-only parameters, and this build fills a fixed "
            "list of positional parameters. Use a plain signature." % node.name)
    params = []
    for argument in args:
        info = _python_annotation(argument.annotation)
        if info is None and argument.annotation is not None:
            text_of = _annotation_text(argument.annotation)
            if any(name in text_of for name in _PY_LIST_NAMES):
                raise SubmissionRefused(
                    "parameter `%s` is annotated `%s`, and this build cannot read that as a "
                    "list of a type it knows. Annotate it List[int], List[str], "
                    "List[List[int]] or List[List[str]], or add a main()."
                    % (argument.arg, text_of))
            info = ("scalar", "auto")
        kind, elem = info if info else ("auto", "auto")
        params.append(Param(name=argument.arg, kind=kind, elem=elem, decl="", raw=argument.arg,
                            annotation=_annotation_text(argument.annotation)
                            if argument.annotation is not None else ""))
    return params


def _python(source, problem):
    text = Path(source).read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text, filename=str(source))
    except SyntaxError as exc:
        raise SubmissionRefused("%s does not parse: SyntaxError at line %s: %s"
                                % (Path(source).name, exc.lineno, exc.msg))

    if _python_has_entry(tree):
        return Plan(language="python", kind="python")

    candidates = _python_candidates(tree, source)
    parsed = []
    for node, is_method, name in candidates:
        try:
            parsed.append((node, is_method, name, _python_params(node, is_method), ""))
        except SubmissionRefused as exc:
            parsed.append((node, is_method, name, None, exc.message))
    shape = _shape_for(problem, [entry[3] for entry in parsed if entry[3] is not None])
    chosen, failures = _choose_python(parsed, shape)
    node, is_method, entry_name, params, mapping, assumption = chosen
    if shape.derived:
        assumption = ("%s %s" % (assumption, shape.derived)).strip()

    digest = _digest(Path(source))
    wrapper = _python_wrapper(Path(source), entry_name, is_method, params, mapping, shape, digest,
                              _wrapper_dir(Path(source), problem), _bool_words(problem))
    path = _write_wrapper(Path(source), problem, wrapper, ".py", digest)
    return Plan(language="python", kind="python", entry=entry_name,
                signature="%s(%s)" % (entry_name.split(".")[-1],
                                      ", ".join(p.raw for p in params)),
                reads=_describe(shape, params, mapping), assumption=assumption,
                wrapper_path=str(path), params=params)


def _choose_python(parsed, shape):
    failures, chosen = [], []
    for node, is_method, name, params, error in parsed:
        if params is None:
            failures.append("%s: %s" % (name, error))
            continue
        try:
            mapping, assumption = _map_params(params, shape, python=True)
        except SubmissionRefused as exc:
            failures.append("%s: %s" % (name, exc.message))
            continue
        chosen.append((node, is_method, name, params, mapping, assumption))
    if len(chosen) == 1:
        return chosen[0], failures
    if not chosen:
        if len(parsed) == 1:
            raise SubmissionRefused(failures[0])
        raise SubmissionRefused(
            "`class Solution` has %d public methods and none of them fits this problem's "
            "input: %s" % (len(parsed), "; ".join(failures)))
    raise SubmissionRefused(
        "`class Solution` has %d public methods that all fit this problem's input (%s), so "
        "this build will not guess which one answers it. Keep one public method, or add a "
        "main()." % (len(chosen), ", ".join(c[2] for c in chosen)))


def _python_wrapper(source, entry_name, is_method, params, mapping, shape, digest, base,
                    words=("true", "false")):
    target = _reference(base, source)
    minimum = shape.minimum_tokens()
    lines = [
        "# Generated by judge.py - a wrapper around the submitted code, not part of it.",
        "# source: %s" % target,
        "# (relative to this file when the source is in the run directory, so the pair",
        "# works wherever that directory is mounted; absolute when it is not)",
        "# source sha256: %s" % digest,
        "import importlib.util as _importlib_util",
        "import os as _os",
        "import re as _re",
        "import sys as _sys",
        "",
        "_HERE = _os.path.dirname(_os.path.abspath(__file__))",
        "_SOURCE = _os.path.normpath(_os.path.join(_HERE, %r))" % target,
        "_INT = _re.compile(r'^[+-]?[0-9]+$')",
        "",
        "",
        "def _load():",
        "    spec = _importlib_util.spec_from_file_location('submitted_solution', _SOURCE)",
        "    module = _importlib_util.module_from_spec(spec)",
        "    _sys.modules['submitted_solution'] = module",
        "    spec.loader.exec_module(module)",
        "    return module",
        "",
        "",
        "def _auto(tokens):",
        "    if tokens and all(_INT.match(t) for t in tokens):",
        "        return [int(t) for t in tokens]",
        "    return list(tokens)",
        "",
        "",
        "def _flat(value):",
        "    if isinstance(value, (list, tuple)):",
        "        return ' '.join(_flat(item) for item in value)",
        "    if isinstance(value, bool):",
        "        return '" + words[0] + "' if value else '" + words[1] + "'",
        "    return str(value)",
        "",
        "",
        "def _emit(value):",
        "    if (isinstance(value, (list, tuple)) and value",
        "            and isinstance(value[0], (list, tuple))):",
        "        return '\\n'.join(_flat(row) for row in value)",
        "    return _flat(value)",
        "",
        "",
        "def main():",
        "    tok = _sys.stdin.read().split()",
        "    if len(tok) < %d:" % minimum,
        "        _sys.stderr.write('wrapper: this input has %%d tokens and the signature "
        "needs at least %d\\n' %% len(tok))" % minimum,
        "        return 3",
    ]
    if shape.list2 is not None:
        lines.append("    n_list2 = int(tok[%d])" % shape.list2[0])
        lines.append("    if len(tok) < %d + n_list2:" % shape.list2[1])
        lines.append("        _sys.stderr.write('wrapper: the second count says %d values "
                     "but the input is too short\\n' % n_list2)")
        lines.append("        return 3")
    if shape.count_token is not None:
        lines.append("    n_tokens = int(tok[%d])" % shape.count_token)
        if shape.list_start is not None:
            lines.append("    if len(tok) < %d + n_tokens:" % shape.list_start)
            lines.append("        _sys.stderr.write('wrapper: the count says %d values but "
                         "the input has %d tokens\\n' % (n_tokens, len(tok)))")
            lines.append("        return 3")
    if shape.cases is not None:
        # One case at a time, like the C++ wrapper: read them all, call the method once per
        # case, print one answer per line.
        list_param = next(p for p in params if p.kind == "list")
        lines.extend(_python_cases_read(shape, list_param))
        lines.append("    module = _load()")
        if is_method:
            class_name, method = entry_name.split(".")
            lines.append("    solution = module.%s()" % class_name)
            target = "solution.%s" % method
        else:
            target = "module.%s" % entry_name
        args = ", ".join("_cases[_case]" if p.kind == "list" else "_sizes[_case]"
                         for p in params)
        lines.append("    for _case in range(len(_cases)):")
        lines.append("        answer = %s(%s)" % (target, args))
        lines.append("        _sys.stdout.write(_emit(answer) + '\\n')")
        lines.append("    return 0")
        lines.extend(["", "", "_sys.exit(main())"])
        return "\n".join(lines) + "\n"

    for param, slot in zip(params, mapping):
        lines.extend(_python_declare(param, slot, shape))
    lines.append("    module = _load()")
    if is_method:
        class_name, method = entry_name.split(".")
        lines.append("    solution = module.%s()" % class_name)
        call = "solution.%s(%s)" % (method, ", ".join(p.name for p in params))
    else:
        call = "module.%s(%s)" % (entry_name, ", ".join(p.name for p in params))
    lines.append("    answer = %s" % call)
    lines.append("    _sys.stdout.write(_emit(answer) + '\\n')")
    lines.append("    return 0")
    lines.extend(["", "", "_sys.exit(main())"])
    return "\n".join(lines) + "\n"


def _python_cases_read(shape, list_param):
    """Read a multi-case input: t, then for each case its own size and its values."""
    t_token, n_token, list_start = shape.cases
    elem = list_param.elem
    lines = [
        "    _t = int(tok[" + str(t_token) + "])",
        "    if _t < 1:",
        "        _sys.stderr.write('wrapper: the number of cases is %d, and it must be at "
        "least 1\\n' % _t)",
        "        return 3",
        "    _sizes = []",
        "    _cases = []",
        "    _pos = " + str(t_token + 1),
        "    for _case in range(_t):",
        "        _at = _pos + " + str(n_token),
        "        if _at >= len(tok):",
        "            _sys.stderr.write('wrapper: case %d of %d has no size token at token "
        "%d\\n' % (_case + 1, _t, _at))",
        "            return 3",
        "        _size = int(tok[_at])",
        "        _first = _pos + " + str(list_start),
        "        if _size < 0 or _first + _size > len(tok):",
        "            _sys.stderr.write('wrapper: case %d says %d value(s) from token %d, and "
        "the input has %d\\n' % (_case + 1, _size, _first, len(tok)))",
        "            return 3",
        "        _sizes.append(_size)",
    ]
    values = "tok[_first:_first + _size]"
    if elem == "int":
        lines.append("        _cases.append([int(t) for t in %s])" % values)
    elif elem == "double":
        lines.append("        _cases.append([float(t) for t in %s])" % values)
    elif elem == "bool":
        lines.append("        _cases.append([t in ('1', 'true', 'True') for t in %s])"
                     % values)
    elif elem == "string":
        lines.append("        _cases.append(list(%s))" % values)
    else:
        lines.append("        _cases.append(_auto(%s))" % values)
    lines.extend([
        "        _pos = _first + _size",
        "    if _pos != len(tok):",
        "        _sys.stderr.write('wrapper: %d token(s) after the last of the %d case(s)\\n'",
        "                         % (len(tok) - _pos, _t))",
        "        return 3",
    ])
    return lines


def _python_declare(param, slot, shape):
    name = param.name
    kind, elem = param.kind, param.elem
    if kind == "scalar":
        index = slot[1]
        if elem == "int":
            return ["    %s = int(tok[%d])" % (name, index)]
        if elem == "double":
            return ["    %s = float(tok[%d])" % (name, index)]
        if elem == "bool":
            return ["    %s = tok[%d] in ('1', 'true', 'True')" % (name, index)]
        if elem == "string":
            return ["    %s = tok[%d]" % (name, index)]
        return ["    %s = int(tok[%d]) if _INT.match(tok[%d]) else tok[%d]"
                % (name, index, index, index)]
    if kind == "list":
        start, count = slot[1], slot[2]
        if elem == "int":
            return ["    %s = [int(t) for t in tok[%d:%d + %s]]" % (name, start, start, count)]
        if elem == "double":
            return ["    %s = [float(t) for t in tok[%d:%d + %s]]"
                    % (name, start, start, count)]
        if elem == "bool":
            return ["    %s = [t in ('1', 'true', 'True') for t in tok[%d:%d + %s]]"
                    % (name, start, start, count)]
        if elem == "string":
            return ["    %s = list(tok[%d:%d + %s])" % (name, start, start, count)]
        return ["    %s = _auto(tok[%d:%d + %s])" % (name, start, start, count)]
    rows_token, cols_token, cols, start = shape.matrix
    lines = []
    if rows_token is not None:
        lines.append("    rows = int(tok[%d])" % rows_token)
    if cols_token is not None:
        lines.append("    cols = int(tok[%d])" % cols_token)
    elif shape.rest:
        lines.append("    if (len(tok) - %d) %% %d:" % (start, cols))
        lines.append("        _sys.stderr.write('wrapper: %d value(s) from token %d is not a "
                     "whole number of rows of %d\\n')" % (start, start, cols))
        lines.append("        return 3")
        lines.append("    rows = (len(tok) - %d) // %d" % (start, cols))
        lines.append("    cols = %d" % cols)
    else:
        lines.append("    cols = %d" % cols)
    lines.extend(["    if len(tok) < %d + rows * cols:" % start,
                  "        _sys.stderr.write('wrapper: the matrix says %dx%d but the input is "
                  "too short\\n' % (rows, cols))",
                  "        return 3",
                  "    cells = tok[%d:%d + rows * cols]" % (start, start)])
    if elem == "int":
        lines.append("    %s = [[int(cells[r * cols + c]) for c in range(cols)] "
                     "for r in range(rows)]" % name)
    elif elem == "double":
        lines.append("    %s = [[float(cells[r * cols + c]) for c in range(cols)] "
                     "for r in range(rows)]" % name)
    elif elem == "string":
        lines.append("    %s = [[cells[r * cols + c] for c in range(cols)] "
                     "for r in range(rows)]" % name)
    else:
        lines.append("    %s = [_auto(cells[r * cols:(r + 1) * cols]) for r in range(rows)]"
                     % name)
    return lines


# ------------------------------------------------------- params <-> the format
CONTAINER_KINDS = ("list", "matrix")


def _container_need(params):
    """(container, scalars) the signature needs, or (None, scalars) when it cannot.

    "auto" is a Python parameter with no annotation: which container it is has not been
    decided yet, so a derivation may try both and keep the one the samples settle.
    """
    matrices = [p for p in params if p.kind == "matrix"]
    lists = [p for p in params if p.kind == "list"]
    scalars = len([p for p in params if p.kind == "scalar"])
    if len(matrices) > 1 or (matrices and lists):
        return (None, scalars)
    if matrices:
        return ("matrix", scalars)
    if lists:
        return ("list", scalars)
    if any(p.kind == "auto" for p in params):
        return ("auto", scalars)
    return (None, scalars)


def _shape_for(problem, param_lists):
    """The input layout for these signatures: meta.json's `format`, or a derived one.

    A problem that declares no `format` at all still has the official samples, and those
    settle a layout when they show one: every sample line, every count, every row width.
    Deriving is not guessing - judgekit/inputformat.py returns a layout only when the
    samples support exactly one reading of them, and this asks for exactly one of them
    per signature.

    A format that IS declared and does not fit the signature is still refused by name:
    the problem's author said something, and a disagreement with it is worth reporting
    rather than papering over with a layout they did not write.
    """
    try:
        return InputShape.from_problem(problem)
    except SubmissionRefused as exc:
        if problem is None or getattr(problem, "format", None):
            raise
        needs = {_container_need(params) for params in param_lists}
        if len(needs) != 1:
            raise
        container, scalars = needs.pop()
        if container is None:
            raise
        samples = inputformat.read_samples(problem.dir)
        if not samples:
            raise SubmissionRefused(
                "%s There are no official samples in %s to derive it from either."
                % (exc.message, problem.dir))
        kinds = list(CONTAINER_KINDS) if container == "auto" else [container]
        found, reasons = [], []
        for kind in kinds:
            try:
                fmt, why = inputformat.derive(samples, kind, scalars)
            except inputformat.FormatError as error:
                reasons.append(str(error))
                continue
            found.append((fmt, why))
        if len(found) == 1:
            fmt, why = found[0]
            return InputShape.from_format(fmt, derived=(
                "meta.json declares no `format`, so this layout was derived from the %d "
                "official sample(s): %s." % (len(samples), why)))
        if not found:
            raise SubmissionRefused(
                "%s The %d official sample input(s) do not settle one either: %s"
                % (exc.message, len(samples), "; ".join(reasons)))
        raise SubmissionRefused(
            "%s The %d official sample input(s) read as either a list or a matrix, and "
            "choosing between them would be a guess." % (exc.message, len(samples)))


def _map_params(params, shape, python=False):
    """Pair every parameter with a slot in the input, or refuse by name.

    Each mapping entry is ("scalar", index, None) | ("list", start, count) |
    ("matrix", start, None), in the same order as `params`. A multi-case input has one
    entry per parameter as well: the case's values for the container, and the case's own
    size for a scalar, both read once per case.
    """
    assumption = ""
    unannotated = [p for p in params if p.kind == "auto"]
    if unannotated:
        # Python without annotations: the documented convention, and the report
        # prints it, so it is never a silent guess.
        taken = any(p.kind in ("list", "matrix") for p in params)
        for param in unannotated:
            if not taken and shape.has_container:
                param.kind = "matrix" if shape.matrix is not None else "list"
                taken = True
            else:
                param.kind = "scalar"
        container = next((p for p in params if p.kind in ("list", "matrix")), None)
        names = ", ".join("`%s`" % p.name for p in unannotated)
        described = ("each case's values" if shape.cases is not None else
                     ("matrix" if container is not None and container.kind == "matrix"
                      else "list"))
        if container is None:
            assumption = ("no type annotation on %s, so every parameter is read as a scalar in "
                          "input order; annotate them (int, str, List[int]) to remove the "
                          "guess" % names)
        elif len(params) == 1:
            assumption = ("no type annotation on `%s`, so it is read as %s; annotate it "
                          "(List[int], List[str]) to remove the guess"
                          % (container.name,
                             described if shape.cases is not None
                             else "the %s the input format declares" % described))
        else:
            assumption = ("no type annotation on %s, so `%s` is read as %s and the rest as "
                          "scalars in input order; annotate them to remove the guess"
                          % (names, container.name,
                             described if shape.cases is not None
                             else "the %s the input format declares" % described))

    lists = [p for p in params if p.kind == "list"]
    matrices = [p for p in params if p.kind == "matrix"]
    scalars = [p for p in params if p.kind == "scalar"]

    if shape.cases is not None:
        return _map_cases(params, shape, lists, matrices, scalars), assumption

    if len(lists) > 1:
        raise SubmissionRefused(
            "the method takes %d list parameters (%s) and an input holds one list. A flat "
            "token stream cannot say where one list ends and the next begins; add a main()."
            % (len(lists), ", ".join(p.name or "?" for p in lists)))
    if matrices and lists and shape.list2 is None:
        raise SubmissionRefused(
            "the method takes a nested vector and a vector (%s, %s), and meta.json's `format` "
            "describes one container. Add `format.list` = {count_token, start} for the second "
            "one - the matrix keeps `format.matrix` - or give the solution a main()."
            % (matrices[0].name, lists[0].name))
    if len(matrices) > 1:
        raise SubmissionRefused(
            "the method takes %d nested vectors (%s) and the input format declares one matrix."
            % (len(matrices), ", ".join(p.name for p in matrices)))

    mapping = []
    if matrices:
        if shape.matrix is None:
            raise SubmissionRefused(
                "parameter `%s` is a vector<vector<...>> but meta.json's `format` describes a "
                "flat list (count_token / list_start). Add `format.matrix` = {rows_token, "
                "cols_token, start}, or give the solution a main()." % matrices[0].name)
        mapping.append(("matrix", shape.matrix[3], None))
    if lists:
        if shape.list2 is not None:
            # the second container: its own count, its own values
            mapping.append(("list", shape.list2[1], "n_list2"))
        elif not shape.has_list:
            raise SubmissionRefused(
                "parameter `%s` is a vector but meta.json's `format` declares no list (no "
                "list_start). Declare one, or give the solution a main()." % lists[0].name)
        elif shape.count_token is None:
            raise SubmissionRefused(
                "meta.json's `format` has a list_start but no count_token, so the wrapper "
                "cannot tell how long the list is. Declare count_token, or give the solution a "
                "main().")
        else:
            mapping.append(("list", shape.list_start, "n_tokens"))

    slots = sorted(shape.scalar_tokens)
    if len(scalars) != len(slots):
        raise SubmissionRefused(
            "the method takes %d scalar parameter(s) (%s) but meta.json's `format` declares %d "
            "scalar token(s) %s. One of the two is wrong: fix meta.json or the signature."
            % (len(scalars), ", ".join("%s %s" % (p.raw, p.name) for p in scalars) or "none",
               len(slots), list(slots)))
    for slot in slots:
        mapping.append(("scalar", slot, None))

    # mapping was built containers-first; put it back in parameter order
    order = {}
    index = 0
    for param in params:
        order[id(param)] = index
        index += 1
    by_kind = {}
    for entry in mapping:
        by_kind.setdefault(entry[0], []).append(entry)
    ordered = []
    for param in params:
        ordered.append(by_kind[param.kind].pop(0))
    return ordered, assumption


def _map_cases(params, shape, lists, matrices, scalars):
    """Pair the parameters with one case of a multi-case input, or refuse by name.

    A `cases` layout is read one case at a time, so every parameter is filled from the
    case in hand: the container from that case's values, and a scalar from that case's own
    size. Anything else - a nested vector, two containers, two scalars - has no per-case
    reading, and is refused by name rather than filled with something that is not a case.
    """
    if matrices:
        raise SubmissionRefused(
            "parameter `%s` is a vector<vector<...>> but meta.json's `format` describes a "
            "multi-case input, and a case is one flat list of values. Take vector<int>, or "
            "give the solution a main()." % matrices[0].name)
    if not lists:
        raise SubmissionRefused(
            "meta.json's `format` describes a multi-case input (t cases, each with its own "
            "size and values) and the method takes no list, so there is nothing to fill from "
            "a case. Give the solution a main().")
    if len(lists) > 1:
        raise SubmissionRefused(
            "the method takes %d list parameters (%s) and a case holds one list of values. "
            "Give the solution a main()."
            % (len(lists), ", ".join(p.name or "?" for p in lists)))
    if len(scalars) > 1:
        raise SubmissionRefused(
            "the method takes %d scalar parameters (%s) and a multi-case input gives one "
            "number per case, the case's own size. Give the solution a main()."
            % (len(scalars), ", ".join(p.name or "?" for p in scalars)))
    mapping = []
    for param in params:
        if param.kind == "list":
            mapping.append(("list", shape.cases[2], "the case's size"))
        else:
            mapping.append(("scalar", shape.cases[1], None))
    return mapping


def _describe(shape, params, mapping):
    """One line, in token order: which token feeds which parameter."""
    if shape.cases is not None:
        return _describe_cases(shape, params, mapping)
    slots = []
    counted_by_matrix = shape.matrix is not None and shape.count_token == shape.matrix[0]
    if shape.count_token is not None and not counted_by_matrix:
        slots.append((shape.count_token, "token %d = the count" % shape.count_token))
    if shape.list2 is not None:
        slots.append((shape.list2[0], "token %d = the second count" % shape.list2[0]))
    for index, (param, (kind, first, _extra)) in enumerate(zip(params, mapping)):
        name = _local_name(param, index)
        if kind == "scalar":
            slots.append((first, "token %d -> %s" % (first, name)))
        elif kind == "list":
            slots.append((first, "n values from token %d -> %s" % (first, name)))
        else:
            rows_token, cols_token, cols, start = shape.matrix
            if shape.rest:
                slots.append((start, "rows of %d value(s) from token %d to the end -> %s"
                              % (cols, start, name)))
            elif cols_token is not None:
                slots.append((min(rows_token, cols_token, start),
                              "tokens %d and %d = rows and columns, then rows*cols values "
                              "from token %d -> %s" % (rows_token, cols_token, start, name)))
            else:
                slots.append((min(rows_token, start),
                              "token %d = the row count, %d value(s) per row from token %d "
                              "-> %s" % (rows_token, cols, start, name)))
    return ", ".join(text for _, text in sorted(slots))


def _describe_cases(shape, params, mapping):
    """The same line for a multi-case input, where every offset is from a case's start."""
    t_token, n_token, list_start = shape.cases
    parts = ["token %d = the number of cases" % t_token]
    for index, (param, (kind, _first, _extra)) in enumerate(zip(params, mapping)):
        name = _local_name(param, index)
        if kind == "scalar":
            parts.append("each case's size (offset %d) -> %s" % (n_token, name))
        else:
            parts.append("that case's values from offset %d -> %s" % (list_start, name))
    parts.append("one call per case, one answer per line")
    return "; ".join(parts)


# ------------------------------------------------------------------ writing it
def _digest(source):
    return hashlib.sha256(Path(source).read_bytes()).hexdigest()


def _wrapper_dir(source, problem):
    """Where the generated file goes: a folder inside the run directory, or
    beside the source when there is no problem to run under."""
    if problem is not None:
        return Path(problem.workdir) / "wrappers"
    return Path(source).parent


def _reference(base, source):
    """How the generated wrapper names the file it wraps.

    Relative when the source is inside the directory the wrapper ships with -
    the run directory, or the source's own folder - because that whole tree can
    be mounted somewhere else: a container mounts the run directory at /work, so
    an absolute host path inside a generated file compiles on the host and fails
    in the jail (`#include "D:/Falsify/api/var/runs/r_x/solution.cpp"`). Relative
    paths are resolved against the file that contains them, so they hold in both
    places.

    Absolute when the source is outside that tree, which is the CLI's layout: a
    solution in the repo, a wrapper in a temp run directory. There the wrapper is
    the only thing that knows where the source lives, and a relative climb out of
    the run directory would not survive a jail that shadows /tmp.
    """
    root = Path(base).resolve()
    target = Path(source).resolve()
    for candidate in (root, root.parent):
        try:
            target.relative_to(candidate)
        except ValueError:
            continue
        return posixpath.relpath(target.as_posix(), root.as_posix())
    return target.as_posix()


def _write_wrapper(source, problem, text, suffix, digest):
    """Write the generated file, named after the source it wraps."""
    base = _wrapper_dir(source, problem)
    base.mkdir(parents=True, exist_ok=True)
    path = base / ("wrapper-%s-%s%s" % (Path(source).stem, digest[:12], suffix))
    path.write_text(text, encoding="utf-8")
    return path
