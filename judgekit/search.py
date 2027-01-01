"""The deterministic search: no model, no randomness beyond the generator's seeds.

The plan is DERIVED from the declared constraints in meta.json, not typed out by
hand, so a new problem gets a sensible plan for free and every shape can explain
which constraint put it there.

SHAPES below is the single table of shapes this tool knows. It is read twice:
once here, to build the plan for a particular problem, and once in contract.py,
to tell the model which shapes its generator has to answer. Three milestones
used to carry two copies of that list, which is exactly the kind of drift that
lets a prompt ask for a shape the plan never runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import symmetry
from .runner import DEFAULT_OUTPUT_LIMIT, run_command


@dataclass
class Shape:
    name: str
    seeds: list
    why: str


@dataclass(frozen=True)
class Limits:
    """The parts of meta.json the plan reads, with the defaults the format implies."""

    nmin: int
    nmax: int
    tmax: int
    vmin: int
    vmax: int
    cap: int

    @property
    def biggest(self):
        return max(abs(self.vmin), abs(self.vmax))

    @property
    def two_biggest(self):
        return 2 * self.biggest

    @property
    def medium(self):
        return min(self.cap, 200)


@dataclass(frozen=True)
class ShapeSpec:
    name: str
    condition: str      # when this shape applies, in the statement's own terms
    summary: str        # one phrase, for the prompt's shape table
    why: object         # (Limits) -> the sentence the plan prints
    when: object        # (Limits) -> bool
    seeds: tuple


SHAPES = (
    ShapeSpec("random_tiny", "always", "n <= 4, small values",
              lambda L: "n <= 4, small values: the cheapest place for a logic bug "
                        "to show itself",
              lambda L: True, (0, 1, 2, 3, 4, 5, 6, 7)),

    ShapeSpec("multi_case", "t.max >= 2", "several test cases in one input",
              lambda L: "t up to %d test cases in one input: per-case state that is "
                        "never reset between cases" % L.tmax,
              lambda L: L.tmax >= 2, (0, 1)),

    ShapeSpec("min_n", "n.min <= 1", "n at its declared minimum",
              lambda L: "n at its declared minimum (%d): degenerate sizes are the first "
                        "thing most solutions get wrong" % L.nmin,
              lambda L: L.nmin <= 1, (0, 1)),

    ShapeSpec("all_negative", "a_i.min < 0", "every value at the negative extreme",
              lambda L: "values at the declared minimum (%d): breaks solutions that "
                        "assume non-negative input or start the answer at 0" % L.vmin,
              lambda L: L.vmin < 0, (0, 1)),

    ShapeSpec("all_equal", "always", "every element identical",
              lambda L: "every element identical: duplicate counting, dedup and "
                        "'move both pointers on a match' bugs",
              lambda L: True, (0, 1)),

    ShapeSpec("extreme_values", "2*max(|a_i|) > 2147483647",
              "values that overflow a 32-bit sum",
              lambda L: "2 * max|value| = %d > 2^31-1: pairwise sums and accumulators "
                        "can overflow a 32-bit int" % L.two_biggest,
              lambda L: bool(L.biggest) and L.two_biggest > 2 ** 31 - 1, (0,)),

    ShapeSpec("random_small", "always", "n <= 12, wider value range",
              lambda L: "n <= 12, wider value range than random_tiny",
              lambda L: True, (0, 1, 2, 3)),

    ShapeSpec("sorted_asc", "always", "already sorted",
              lambda L: "already sorted: two-pointer, dedup and 'first greater than' logic",
              lambda L: True, (0,)),

    ShapeSpec("sorted_desc", "always", "reverse sorted",
              lambda L: "reverse sorted: the mirror image of the above",
              lambda L: True, (0,)),

    ShapeSpec("random_medium", "always", "n up to 200",
              lambda L: "n up to %d: bugs that only appear once there are more elements"
                        % L.medium,
              lambda L: True, (0, 1)),

    ShapeSpec("max_n", "always", "n at the oracle ceiling",
              lambda L: "n = %d, the largest input the brute-force oracle can still "
                        "check" % L.cap,
              lambda L: True, (0,)),
)

SHAPE_BY_NAME = {spec.name: spec for spec in SHAPES}


@dataclass
class Attempt:
    shape: str
    seed: int
    size: str
    status: str            # pass | fail | rejected | error
    kind: str = ""         # wrong_answer | runtime_error | timeout | output_limit
    note: str = ""
    input_text: str = ""
    expected: str = ""
    got: str = ""


@dataclass
class SearchResult:
    attempts: list = field(default_factory=list)
    rejected: list = field(default_factory=list)   # (shape, seed, reason)
    failure: object = None
    errors: list = field(default_factory=list)
    adversarial_tried: int = 0
    adversarial_skipped: list = field(default_factory=list)
    bounds_tried: int = 0
    bounds_skipped: list = field(default_factory=list)

    @property
    def passed(self):
        return self.failure is None


def _bounds(limits, key, default_min, default_max):
    entry = limits.get(key, {})
    return int(entry.get("min", default_min)), int(entry.get("max", default_max))


def limits_of(problem):
    limits = problem.limits
    nmin, nmax = _bounds(limits, "n", 1, 100)
    tmin, tmax = _bounds(limits, "t", 1, 1)
    vmin, vmax = _bounds(limits, "a_i", 0, 0)
    return Limits(nmin=nmin, nmax=nmax, tmax=tmax, vmin=vmin, vmax=vmax,
                  cap=problem.n_cap())


def build_plan(problem):
    """Every shape whose condition the declared limits satisfy, in plan order."""
    L = limits_of(problem)
    plan = []
    for spec in SHAPES:
        if not spec.when(L):
            continue
        plan.append(Shape(spec.name, list(spec.seeds), spec.why(L)))
    return plan


def check_answer(problem, expected, got):
    mode = problem.answer.get("check", "tokens")
    exp_t = expected.split()
    got_t = got.split()
    if mode == "float":
        eps = float(problem.answer.get("epsilon", 1e-6))
        if len(exp_t) != len(got_t):
            return False, "expected %d tokens, got %d" % (len(exp_t), len(got_t))
        for a, b in zip(exp_t, got_t):
            try:
                if abs(float(a) - float(b)) > eps:
                    return False, "%s vs %s" % (a, b)
            except ValueError:
                if a != b:
                    return False, "%s vs %s" % (a, b)
        return True, ""
    if exp_t == got_t:
        return True, ""
    return False, ""


def judge_one(problem, solution_cmd, text, time_limit_ms, tag, wrap=None):
    """Run one input through validator -> oracle -> solution. Returns an outcome dict."""
    valid, why = problem.validate(text)
    if not valid:
        return {"status": "rejected", "reason": why}
    oracle = problem.oracle(text)
    if oracle.status != "ok":
        return {"status": "error",
                "reason": "the brute-force oracle failed on this input (%s)" % oracle.status}
    # The cap is here to stop a program that floods stdout, not to accuse one that prints a
    # legitimate answer. A declared-bound input can have a large expected answer (row_sums
    # at n = 200000 prints 200000 numbers, about 3 MB), so the cap follows the answer the
    # oracle already produced: four times it, plus slack, and never less than the default.
    limit = max(DEFAULT_OUTPUT_LIMIT, 4 * len(oracle.stdout.encode("utf-8")) + (64 << 10))
    run = run_command(solution_cmd, text, time_limit_ms, problem.workdir / tag,
                      wrap=wrap, output_limit=limit)
    if run.status == "timeout":
        return {"status": "fail", "kind": "timeout", "expected": oracle.stdout,
                "got": "", "reason": "no output within %d ms" % time_limit_ms}
    if run.status == "output_limit":
        return {"status": "fail", "kind": "output_limit", "expected": oracle.stdout,
                "got": "", "reason": "output cap hit"}
    if run.status == "runtime_error":
        first = (run.stderr.strip().splitlines() or [""])[-1]
        return {"status": "fail", "kind": "runtime_error", "expected": oracle.stdout,
                "got": run.stdout, "reason": first or "exit code %s" % run.exit_code}
    same, note = check_answer(problem, oracle.stdout, run.stdout)
    if not same:
        return {"status": "fail", "kind": "wrong_answer", "expected": oracle.stdout,
                "got": run.stdout, "reason": note}
    return {"status": "pass", "expected": oracle.stdout, "got": run.stdout}


def run_search(problem, solution_cmd, plan, time_limit_ms, max_tests, gen_override=None,
               on_attempt=None, wrap=None):
    result = SearchResult()
    for shape in plan:
        for seed in shape.seeds:
            if len(result.attempts) >= max_tests:
                break
            text, label = problem.generate(shape.name, seed, gen_override=gen_override)
            attempt = Attempt(shape.name, seed, label or problem.size_label(text), "pass",
                              input_text=text)
            outcome = judge_one(problem, solution_cmd, text, time_limit_ms,
                                "run-%s-%d" % (shape.name, seed), wrap=wrap)
            attempt.status = outcome["status"]
            attempt.kind = outcome.get("kind", "")
            attempt.note = outcome.get("reason", "")
            attempt.expected = outcome.get("expected", "")
            attempt.got = outcome.get("got", "")
            if attempt.status == "rejected":
                result.rejected.append((shape.name, seed, attempt.note))
            if attempt.status == "error":
                result.errors.append(attempt.note)
            result.attempts.append(attempt)
            if on_attempt:
                on_attempt(attempt)
            if attempt.status == "pass":
                # The input passed, but only in the orientation it was generated in. Ask
                # the same question of every answer-preserving rewrite of it: a solution
                # that leans on one orientation breaks here and nowhere else.
                failure, tried, skipped = symmetry.adversarial(
                    problem, text,
                    lambda variant, name: judge_one(
                        problem, solution_cmd, variant, time_limit_ms,
                        "adv-%s-%d-%s" % (shape.name, seed, name), wrap=wrap))
                result.adversarial_tried += tried
                result.adversarial_skipped.extend(skipped)
                if failure is not None:
                    outcome = failure["outcome"]
                    changed = Attempt(shape.name, seed, attempt.size, "fail",
                                      input_text=failure["text"])
                    changed.kind = outcome.get("kind", "")
                    changed.expected = outcome.get("expected", "")
                    changed.got = outcome.get("got", "")
                    changed.note = ("it only holds in the orientation it was generated "
                                    "in: %s broke it%s"
                                    % (failure["name"],
                                       (": " + outcome.get("reason", ""))
                                       if outcome.get("reason") else ""))
                    result.attempts.append(changed)
                    if on_attempt:
                        on_attempt(changed)
                    result.failure = changed
                    return result
            if attempt.status == "fail":
                result.failure = attempt
                return result
        else:
            continue
        break                     # the plan's budget ran out

    # The generator samples sizes it chose. The statement declares a maximum, and a
    # solution that is wrong only above the sizes it happened to try passes a suite that
    # never went there. These are built from the declared bounds, not from gen.py.
    from . import shapes as shapes_module
    for index, (label, text, why) in enumerate(shapes_module.bounds_inputs(problem)):
        if text is None:
            result.bounds_skipped.append((label, why))
            continue
        # the plan's budget is the plan's; a declared-bound input is never dropped for it
        result.bounds_tried += 1
        attempt = Attempt("bounds", index, problem.size_label(text), "pass", input_text=text)
        outcome = judge_one(problem, solution_cmd, text, time_limit_ms,
                            "bounds-%d" % index, wrap=wrap)
        attempt.status = outcome["status"]
        attempt.kind = outcome.get("kind", "")
        attempt.note = outcome.get("reason", "")
        attempt.expected = outcome.get("expected", "")
        attempt.got = outcome.get("got", "")
        result.attempts.append(attempt)
        if on_attempt:
            on_attempt(attempt)
        if attempt.status == "fail":
            result.failure = attempt
            return result
        if attempt.status == "error":
            result.errors.append(attempt.note)
    return result
