"""The part that decides whether a generated suite can be trusted.

A model-written gen.py / validator.py / brute.py is not used to judge anything
until it has answered the official samples correctly and shown that its own
generator stays inside its own validator. Seven rules, in this order:

  1. every generated file compiles
  2. meta.json loads and declares a usable size bound
  3. meta.json's `format` consumes every official sample exactly (judgekit/inputformat.py)
  4. the validator accepts every official sample input
  5. the brute force reproduces every official sample answer
  6. for every shape the search plan will ask for, the generator produces an
     input the validator accepts and the brute force answers
  7. if the model also wrote explain.py, it runs on one sample without crashing

Rule 3 is the one that stops a suite from being accepted and cached while it cannot
call the class a person actually pastes: `format` is what the generated wrapper reads
to fill the method's parameters, and a format that does not add up against the samples
dies at the first pasted solution instead of here. Rule 4 and 5 are the ones that
matter for correctness. A brute force that disagrees with the official samples is a
wrong oracle, and a wrong oracle accuses correct solutions. Rule 6 is what stops a
generator from emitting `n=0` or a short array and having the validator throw it away
silently for every single test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import inputformat
from .problem import Problem, ProblemError
from .search import build_plan, check_answer

GENERATED_FILES = ("gen.py", "validator.py", "brute.py", "shrink.py", "explain.py")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class Report:
    checks: list = field(default_factory=list)

    @property
    def ok(self):
        return all(check.ok for check in self.checks) and bool(self.checks)

    @property
    def passed(self):
        return sum(1 for check in self.checks if check.ok)

    @property
    def total(self):
        return len(self.checks)

    def failures(self):
        return [check for check in self.checks if not check.ok]

    def summary(self):
        return "self-check: %d/%d passed" % (self.passed, self.total)

    def lines(self):
        out = []
        for check in self.checks:
            out.append("  %-6s %s%s" % ("ok" if check.ok else "FAILED", check.name,
                                        (": " + check.detail) if check.detail else ""))
        out.append("  " + self.summary())
        return "\n".join(out)

    def feedback(self):
        """What goes back to the model on the next attempt."""
        if self.ok:
            return ""
        out = ["Your assets failed the self-check. %d of %d checks failed."
               % (len(self.failures()), self.total), ""]
        for check in self.failures():
            out.append("- %s: %s" % (check.name, check.detail or "failed"))
        out.append("")
        shapes = []
        for check in self.failures():
            shape = _shape_in(check.name)
            if shape and shape not in shapes:
                shapes.append(shape)
        if shapes:
            out.append("The generator failed on these input shapes: %s. Cover each one "
                       "explicitly - a new seed or a wider range does not produce a shape "
                       "gen.py never generates." % ", ".join(shapes))
            out.append("")
        out.append("These are real runs of your own code, not a static review.")
        return "\n".join(out)


def _shape_in(check_name):
    """The input shape a failing generator check was about, from its name:
    "gen.py sorted_asc (seed 0)" -> "sorted_asc"."""
    import re
    match = re.match(r"gen\.py\s+(\S+)\s+\(seed", check_name or "")
    return match.group(1) if match else ""


def _truncate(text, limit=300):
    text = " ".join(str(text).split())
    return text[:limit] + ("..." if len(text) > limit else "")


def _format_check(problem, spec):
    """Rule 3: does the declared layout read every official sample, once, to the end?"""
    fmt = getattr(problem, "format", None) or {}
    if not fmt:
        return False, (
            "meta.json declares no `format`, so nothing says how the tokens of an input map "
            "onto the method's parameters: a class-shaped solution could not be wrapped at "
            "all. Sample 1 is %s. Declare one of: %s"
            % (inputformat.shape_text(spec.samples[0]["input"]),
               " / ".join(inputformat.EXAMPLES)))
    if getattr(problem, "multi_test", False) and "cases" in fmt:
        # The multi-case layout says where each case begins and ends, so the samples can be
        # walked the same way the wrapper walks an input at run time.
        for index, sample in enumerate(spec.samples, 1):
            ok, why = inputformat.consumes(fmt, sample["input"])
            if not ok:
                return False, ("sample %d (%s) is %s: %s. The declared format reads %s."
                               % (index, sample["where"],
                                  inputformat.shape_text(sample["input"]), why,
                                  inputformat.describe(fmt)))
        return True, inputformat.describe(fmt)
    if getattr(problem, "multi_test", False):
        # One input file holds several cases, and the format does not say where one case
        # ends and the next begins, so no method call maps onto it. The format is still
        # required, and all the harness reads from it here is which token labels the run.
        if "count_token" not in fmt:
            return False, ("this problem's input holds several test cases in one file "
                           "(multi_test), so a method can only be bound case by case: add "
                           "`format.cases` = {t_token, n_token, list_start} so the wrapper "
                           "can read each case, or `count_token` if the input is one case.")
        for index, sample in enumerate(spec.samples, 1):
            tokens = sample["input"].split()
            position = fmt["count_token"]
            try:
                int(tokens[position])
            except (IndexError, ValueError):
                return False, ("sample %d (%s) has no integer at token %d, where the format "
                               "puts the test-case count" % (index, sample["where"], position))
        return True, "token %d = the test-case count" % fmt["count_token"]
    for index, sample in enumerate(spec.samples, 1):
        try:
            ok, why = inputformat.consumes(fmt, sample["input"])
        except inputformat.FormatError as exc:
            return False, "meta.json's format cannot be used: %s" % exc
        if not ok:
            return False, ("sample %d (%s) is %s: %s. The declared format reads %s."
                           % (index, sample["where"],
                              inputformat.shape_text(sample["input"]), why,
                              inputformat.describe(fmt)))
    return True, inputformat.describe(fmt)


def run_checks(problem_dir, spec, workdir, on_check=None):
    """Run every rule against a directory of generated assets. Never raises.

    `on_check` is called with each Check the moment it is decided, so a caller
    that has someone watching (the API's generation progress) can report which
    rule is running instead of waiting for the whole report. The checks
    themselves are unchanged, and so is their order.
    """
    problem_dir = Path(problem_dir)
    workdir = Path(workdir)
    report = Report()

    def add(check):
        report.checks.append(check)
        if on_check is not None:
            on_check(check)
        return check

    for filename in GENERATED_FILES:
        path = problem_dir / filename
        if not path.is_file():
            continue
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
            add(Check("%s compiles" % filename, True))
        except SyntaxError as exc:
            add(Check("%s compiles" % filename, False,
                                       "SyntaxError at line %s: %s" % (exc.lineno, exc.msg)))
    if not report.ok:
        return report

    try:
        problem = Problem(problem_dir, workdir / "selfcheck")
    except ProblemError as exc:
        add(Check("problem folder loads", False, str(exc)))
        return report
    add(Check("meta.json loads", True, problem.limits_text()))
    ok, detail = _format_check(problem, spec)
    add(Check("meta.json's format binds every official sample", ok, detail))

    for index, sample in enumerate(spec.samples, 1):
        valid, why = problem.validate(sample["input"])
        if not valid:
            # The official sample is the reference. A validator that wants something the
            # sample does not have - an invented prefix, a different order - is the file
            # at fault, and the next attempt has to be told that in those words.
            why = ("the validator refused the official sample: %s\n"
                   "    the sample reads : %s\n"
                   "    If validator.py expects something this line does not contain - a "
                   "prefix such as `s = `, a different order, an extra header - then "
                   "validator.py is the file to fix: the sample is the reference, not the "
                   "validator." % (_truncate(why, 200),
                                   _truncate(" ".join(sample["input"].split()), 200)))
        add(Check("sample %d accepted by validator" % index, valid, why))
        if not valid:
            continue
        oracle = problem.oracle(sample["input"])
        if oracle.status != "ok":
            add(Check("sample %d answered by brute.py" % index, False,
                                       "brute.py did not finish cleanly (%s)%s"
                                       % (oracle.status,
                                          (": " + _truncate(oracle.stderr)) if oracle.stderr else "")))
            continue
        same, note = check_answer(problem, sample["output"], oracle.stdout)
        detail = ""
        if not same:
            # The official answer is the reference, so a disagreement is brute.py's fault -
            # not the generator's, and not the statement's. Show all three side by side:
            # without the input, the model cannot tell a misread problem from a bad sample.
            detail = ("brute.py disagrees with the official sample.\n"
                      "    input    : %s\n"
                      "    expected : %s\n"
                      "    brute.py : %s%s\n"
                      "    The statement's own answer is the reference, so brute.py is the "
                      "file to fix here, not gen.py."
                      % (_truncate(" ".join(sample["input"].split()), 200),
                         _truncate(sample["output"], 120),
                         _truncate(oracle.stdout, 120),
                         ("\n    note     : " + note) if note else ""))
        add(Check("sample %d answered by brute.py" % index, same, detail))

    plan = build_plan(problem)
    for shape in plan:
        seed = shape.seeds[0]
        label = "gen.py %s (seed %d)" % (shape.name, seed)
        try:
            text, _size, source = problem.generate_with_source(shape.name, seed)
        except ProblemError as exc:
            add(Check(label, False, _truncate(exc)))
            continue
        if source == "harness":
            # the layout expressed this shape, so the harness built it and gen.py never
            # had to remember it
            label = "harness %s" % shape.name
        valid, why = problem.validate(text)
        if not valid:
            add(Check(label, False,
                                       "the input it printed is not valid: %s" % why))
            continue
        oracle = problem.oracle(text)
        ok = oracle.status == "ok"
        add(Check(label, ok,
                                   "" if ok else "brute.py failed on that input (%s)"
                                   % oracle.status))

    if (problem_dir / "explain.py").is_file():
        sample = spec.samples[0]
        text = problem.explain({"problem": problem.name, "input": sample["input"],
                                "expected": sample["output"], "got": sample["output"],
                                "kind": "wrong_answer", "shape": "sample", "seed": 0,
                                "solution": "(sample)"})
        add(Check("explain.py runs", bool(text),
                  "" if text else ("explain.py printed nothing on the first official "
                                   "sample. Make it print a short plain-English "
                                   "explanation of why the answer is wrong, or leave "
                                   "explain_py out of the reply - it is optional.")))

    return report
