"""One pasted problem, split into the statement, its constraints and usable samples.

People paste a whole problem: the prose, "Example 1:", "Input:", "Output:",
"Explanation:", "Constraints:", sometimes a second example. This turns that blob into
the three things the suite builder needs, and refuses out loud when it cannot.

Two conversions matter, and both are the difference between a suite that works and a
refusal later:

  * **the examples** become the samples the generated oracle is checked against, so
    they have to be read exactly, and never invented. No examples means a refusal,
    not a made-up case.
  * **the display form** (`nums = [2,7,11,15], target = 9`) becomes the token stream
    the checker binds against (`4 9` then `2 7 11 15`). A count for a flat list,
    because the wrapper needs one to know how long it is; the rows of a nested list
    one line each, because that is how a matrix input is written.

What is deliberately not here: guessing. An example whose input cannot be read, an
example with an Input and no Output, two lists in one input, rows of different widths,
a paste with no examples at all - each one is a message naming what was looked for and
what was found, and nothing is written.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field


class PasteError(ValueError):
    """The paste cannot be read as a problem. The message says what was missing."""


# ------------------------------------------------------------------- the result
@dataclass
class Sample:
    input: str                     # the token form the checker binds against
    output: str                    # the printed answer, as brute.py will print it
    raw_input: str = ""            # the display form it came from
    raw_output: str = ""
    explanation: str = ""
    where: str = ""                # "example 1"


@dataclass
class Paste:
    statement: str
    constraints: list = field(default_factory=list)
    samples: list = field(default_factory=list)
    layout: list = field(default_factory=list)     # how the token form is written
    notes: list = field(default_factory=list)      # what it could not use, and why

    def text_for_model(self):
        """The statement the model reads: the prose, the layout, the constraints.

        The layout is appended because the samples are the yardstick and the model has
        to generate a generator and a validator that agree with them. It describes the
        token form this module produced, and nothing else about the problem.
        """
        parts = [self.statement.strip()]
        if self.layout:
            parts.append("Input format (the samples are written this way):\n"
                         + "\n".join("  " + line for line in self.layout))
        if self.constraints:
            parts.append("Constraints:\n"
                         + "\n".join("  " + line for line in self.constraints))
        return "\n\n".join(part for part in parts if part)

    def sample_pairs(self):
        return [{"input": s.input, "output": s.output} for s in self.samples]


# ---------------------------------------------------------------- the grammar
EXAMPLE_HEAD = re.compile(r"(?im)^[ \t]*(?:example|sample)s?\s*(\d+)?\s*[:\-\.]?[ \t]*$"
                          r"|^[ \t]*(?:example|sample)\s*(\d+)\s*[:\-\.]")
CONSTRAINTS_HEAD = re.compile(r"(?im)^[ \t]*constraints?\s*:?[ \t]*$")
STOP_HEAD = re.compile(r"(?im)^[ \t]*(?:follow[ -]?up|note|notes|hints?|tags?|"
                       r"companies|related topics|similar questions|accepted|"
                       r"submissions|example|sample|input|output)\b")
LABEL = re.compile(r"(?i)(?<![\w])(input|output|explanation)\s*:")
LABEL_ALONE = re.compile(r"(?im)^[ \t]*(input|output|explanation)[ \t]*:?[ \t]*$")
# Every label, whether its value is on the same line or on the next one, and whether or
# not a blank line sits between them. LeetCode's copy has a blank line after every label,
# and mixing the two label styles in one example - "Input: ..." inline, "Explanation:"
# alone - used to hide the inline ones completely.
LABEL_ANY = re.compile(r"(?im)^[ \t]*(input|output|explanation)[ \t]*(?::|$)")
ASSIGNMENT = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", re.S)


_NO_EXAMPLES = (
    "no examples found. Looked for \"Example 1:\", \"Example:\", \"Sample 1:\", a bare "
    "\"Input\"/\"Output\" line, and a LeetCode-style \"Input: ... Output: ...\", and found "
    "none of them. A paste whose examples are headed \"Sample Input 1\" / \"Sample "
    "Output 1\" is not in a form this reads. Without the examples there is nothing to "
    "check a generated suite against, and a suite that is not checked would accuse "
    "correct solutions, so nothing was built.")


def parse(raw):
    """Read one paste. Returns a Paste, or raises PasteError with what was missing."""
    if not isinstance(raw, str) or not raw.strip():
        raise PasteError("the paste is empty. Paste the problem: the description, the "
                         "examples, and the constraints if it has them.")
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))

    statement, rest = _split_statement(text)
    constraints, rest = _take_constraints(rest)
    blocks = _example_blocks(rest)
    if not blocks:
        raise PasteError(_NO_EXAMPLES)

    samples, layout = [], []
    for index, block in enumerate(blocks, 1):
        sample, lines = _sample(block, index)
        samples.append(sample)
        layout = layout or lines
    notes = []
    if len(samples) > 1:
        notes.append("%d examples read; all of them are checked" % len(samples))
    return Paste(statement=statement, constraints=constraints, samples=samples,
                 layout=layout, notes=notes)


# ------------------------------------------------------- statement, constraints
def _split_statement(text):
    """The prose before the first example, and everything from there on."""
    match = EXAMPLE_HEAD.search(text)
    if match:
        return text[:match.start()].strip(), text[match.start():]
    match = LABEL.search(text)
    if match:
        return text[:match.start()].strip(), text[match.start():]
    raise PasteError(_NO_EXAMPLES)


def _take_constraints(text):
    """The constraints block, and the text with it removed."""
    match = CONSTRAINTS_HEAD.search(text)
    if not match:
        return [], text
    lines = text[match.end():].split("\n")
    kept, consumed = [], 0
    for position, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if kept:
                consumed = position
                break
            consumed = position + 1
            continue
        if STOP_HEAD.match(stripped) and kept:
            consumed = position
            break
        if not kept and not _looks_like_constraint(stripped):
            consumed = position
            break
        kept.append(stripped)
        consumed = position + 1
    end = match.end() + sum(len(line) + 1 for line in lines[:consumed])
    return kept, text[:match.start()] + "\n" + text[min(end, len(text)):]


def _looks_like_constraint(line):
    return bool(re.match(r"^(?:[-*\u2022]|\d+\s*[<>=]|[a-zA-Z_]\w*\s*[<>=])", line)
                or re.search(r"<=|>=|==|10\^|\^", line))


# ---------------------------------------------------------------- the examples
def _example_blocks(text):
    """One block per example, or one block for the whole example region."""
    starts = [m.start() for m in EXAMPLE_HEAD.finditer(text)]
    if not starts:
        return [text.strip()] if text.strip() else []
    blocks = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(text)
        blocks.append(text[start:end].strip())
    return blocks


def _sample(block, index):
    """(Sample, layout lines) for one example block."""
    where = "example %d" % index
    labelled = list(LABEL_ANY.finditer(block))
    if labelled:
        parts = {}
        for position, hit in enumerate(labelled):
            end = labelled[position + 1].start() if position + 1 < len(labelled) else len(block)
            name = hit.group(1).lower()
            body = block[hit.end():end].strip()
            if name in parts:
                raise PasteError("%s has two %s: blocks, and there is no way to tell which "
                                 "one is the answer. Keep one." % (where, name))
            parts[name] = body
        raw_input = parts.get("input", "")
        raw_output = parts.get("output", "")
        explanation = parts.get("explanation", "")
        if not raw_input and not raw_output:
            raise PasteError("%s has no Input: and no Output: label at all. Every example "
                             "needs both, each followed by its value." % where)
        if not raw_input:
            raise PasteError("%s has an Output: but no Input:. Every example needs both."
                             % where)
        if not raw_output:
            raise PasteError("%s has an Input: but no Output:. Without the expected answer "
                             "there is nothing to check the generated oracle against, and a "
                             "wrong oracle accuses correct solutions. Nothing was built."
                             % where)
    else:
        raw_input, raw_output, explanation = _unlabelled(block, where)

    token_input, layout = _tokenise_input(raw_input, where)
    output = _tokenise_output(raw_output, where)
    return Sample(input=token_input, output=output, raw_input=raw_input.strip(),
                  raw_output=raw_output.strip(), explanation=explanation.strip(),
                  where=where), layout


def _unlabelled(block, where):
    """An example with no Input:/Output: labels: the last value is the answer.

    A line that is not `name = value` ends the input. If every line is an assignment,
    or no line is, there is nothing to tell the two halves apart and this refuses.
    """
    lines = [line for line in block.split("\n")
             if line.strip() and not EXAMPLE_HEAD.match(line)]
    if not lines:
        raise PasteError("%s is empty" % where)
    cut = None
    for position, line in enumerate(lines):
        if not ASSIGNMENT.match(line) and position > 0:
            cut = position
            break
    if cut is None:
        raise PasteError(
            "%s has no \"Input:\" or \"Output:\" label and every line reads like an input "
            "(`name = value`), so there is no way to tell which line is the expected "
            "answer. Add the labels, or put the answer on its own line after the input."
            % where)
    answer = [lines[cut]]
    explanation = []
    for line in lines[cut + 1:]:
        if STOP_HEAD.match(line.strip()):
            break
        explanation.append(line)
    return "\n".join(lines[:cut]), "\n".join(answer), "\n".join(explanation)


# ------------------------------------------------------------------ conversion
def _tokenise_input(raw, where):
    """(token form, layout lines) for one example's input."""
    text = raw.strip()
    if not text:
        raise PasteError("%s has an empty Input:" % where)
    arguments = _arguments(text)
    if arguments is None:                      # already a token stream
        return _normalise_tokens(text), ["the input exactly as pasted (token form)"]
    return _convert(arguments, where)


def _arguments(text):
    """[(name, value)] from `a = 1, b = [2,3]`, or None when it is not that form."""
    pieces = _split_top_level(text)
    if not pieces:
        return None
    arguments = []
    for piece in pieces:
        match = ASSIGNMENT.match(piece.strip())
        if not match:
            if arguments:
                raise PasteError("`%s` is not written as `name = value`, so the argument "
                                 "list cannot be read" % " ".join(piece.split())[:60])
            return None
        arguments.append((match.group(1), _literal(match.group(2).strip(), match.group(1))))
    return arguments or None


def _split_top_level(text):
    """Split on commas that are not inside brackets, quotes or braces."""
    parts, buf, depth, quote, escape = [], [], 0, None, False
    for char in text:
        if quote:
            buf.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char in "[({":
            depth += 1
        elif char in "])}":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(char)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return [part.strip() for part in parts if part.strip()]


def _literal(text, name):
    """The Python value of one argument, or a refusal naming it."""
    cleaned = text.strip().rstrip(",;")
    if cleaned in ("null", "NULL", "None"):
        raise PasteError("`%s = null` is not a value a test input can carry" % name)
    replacements = {"true": "True", "false": "False", "null": "None"}
    for word, python in replacements.items():
        if cleaned.lower() == word:
            cleaned = python
    try:
        return ast.literal_eval(cleaned)
    except (ValueError, SyntaxError):
        pass
    if re.match(r"^[+-]?\d+$", cleaned):
        return int(cleaned)
    if re.match(r"^[+-]?\d*\.\d+([eE][+-]?\d+)?$", cleaned):
        return float(cleaned)
    raise PasteError("`%s = %s` is not a value I can read as an argument: expected a "
                     "number, a quoted string, or a list like [1,2,3]"
                     % (name, " ".join(text.split())[:80]))


def _convert(arguments, where):
    """(token form, layout lines) for parsed `name = value` arguments."""
    header, body = [], []
    header_steps, body_steps = [], []
    seen_list = False
    for name, value in arguments:
        if isinstance(value, (list, tuple)):
            if seen_list:
                raise PasteError(
                    "%s has more than one list argument (%s), and one input can hold one "
                    "list: the checker cannot tell where the first ends and the second "
                    "begins. Paste the problem with a single list, or write the input "
                    "format by hand." % (where, name))
            seen_list = True
            rows = _rows(value, name, where)
            if rows is None:
                header.append(str(len(value)))
                body.append(" ".join(_token(item, name, where) for item in value))
                header_steps.append("%d = the number of element(s) of %s"
                                    % (len(value), name))
                body_steps.append("the %d element(s) of %s, space separated"
                                  % (len(value), name))
            else:
                for row in value:
                    body.append(" ".join(_token(item, name, where) for item in row))
                body_steps.append("the %d row(s) of %s, %d value(s) per row, one row per line"
                                  % (len(value), name, rows))
        else:
            header.append(_token(value, name, where))
            header_steps.append("%s = %s" % (name, _token(value, name, where)))
    lines = []
    if header:
        lines.append(" ".join(header))
    lines.extend(body)
    if not lines:
        raise PasteError("%s has an input with nothing in it" % where)
    return "\n".join(lines) + "\n", _layout_lines(header_steps, body_steps)


def _layout_lines(header_steps, body_steps):
    """The layout as someone would write it: what line 1 holds, then what follows."""
    out = []
    if header_steps:
        out.append("line 1: " + ", ".join(header_steps))
    for position, step in enumerate(body_steps):
        if header_steps or position:
            out.append("then: " + step)
        else:
            out.append("line 1: " + step)
    out.append("and nothing after it")
    return out


def _rows(value, name, where):
    """The row width of a nested list, None for a flat one, or a refusal."""
    nested = [item for item in value if isinstance(item, (list, tuple))]
    if not nested:
        return None
    if len(nested) != len(value):
        raise PasteError("`%s` mixes lists and single values, which is not a rectangular "
                         "input the checker can read" % name)
    widths = {len(row) for row in value}
    if len(widths) != 1:
        raise PasteError("the rows of `%s` have different lengths (%s), and a matrix input "
                         "needs one width for every row" % (name, sorted(widths)))
    width = widths.pop()
    if width == 0:
        raise PasteError("`%s` has empty rows" % name)
    for row in value:
        for item in row:
            if isinstance(item, (list, tuple, dict)):
                raise PasteError("`%s` is nested more than two deep, which no method "
                                 "parameter in this build can be filled from" % name)
    return width


def _token(value, name, where):
    """One value as one token."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        if not value or re.search(r"\s", value):
            raise PasteError("`%s` has the string %r, and a token cannot hold a space"
                             % (name, value))
        return value
    if isinstance(value, (int, float)):
        return repr(value) if isinstance(value, float) else str(value)
    raise PasteError("`%s` holds %s, which is not a value a token can carry"
                     % (name, type(value).__name__))


def _tokenise_output(raw, where):
    """The expected answer, in the form brute.py will print it."""
    text = raw.strip()
    if not text:
        raise PasteError("%s has an empty Output:" % where)
    text = text.split("\n\n")[0].strip()
    value = _literal_output(text, where)
    return _printed(value, where)


def _literal_output(text, where):
    cleaned = text.strip().rstrip(",;")
    for word, python in (("true", "True"), ("false", "False")):
        if cleaned.lower() == word:
            cleaned = python
    try:
        return ast.literal_eval(cleaned)
    except (ValueError, SyntaxError):
        pass
    if re.match(r"^[+-]?\d+$", cleaned):
        return int(cleaned)
    if re.match(r"^[+-]?\d*\.\d+([eE][+-]?\d+)?$", cleaned):
        return float(cleaned)
    if re.match(r"^[+-]?[\w.\-]+$", cleaned):
        return cleaned                       # a bare word: the answer is that word
    raise PasteError("%s has an output I cannot read: %s"
                     % (where, " ".join(text.split())[:80]))


def _printed(value, where):
    """The answer as the wrapper prints it: one token per value, rows on their own line."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value) if isinstance(value, float) else str(value)
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        if value and all(isinstance(item, (list, tuple)) for item in value):
            return "\n".join(" ".join(_printed(item, where) for item in row) for row in value)
        return " ".join(_printed(item, where) for item in value)
    raise PasteError("%s has an output of type %s, which no answer check can compare"
                     % (where, type(value).__name__))


def _normalise_tokens(text):
    """A paste that is already a token stream: keep it, minus blank lines."""
    lines = [" ".join(line.split()) for line in text.split("\n") if line.split()]
    return "\n".join(lines) + "\n"
