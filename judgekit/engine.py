"""One check, as a function: the CLI, the API and the tests all drive this.

Before this module the whole pipeline lived inside `cli.cmd_check`, which meant
the only way to run a check was to be a command line. The web API needs the same
work with progress it can stream, and it must not grow a second copy of the
search, the minimisation or the verdicts - a second copy drifts, and then the
site and the tool disagree about the same solution.

So the flow moved here, unchanged, and it reports itself as it goes:

    for event in ... :            # a dict per step, JSON-able
    result = run_check(...)       # the same facts, once it is over

`cli.cmd_check` prints the events through judgekit/console.py, which is the same
renderer the API uses for the report text. Nothing about what is decided moved:
the plan still comes from search.build_plan, the verdict still comes from
verdict.py, the shrinker is still minimise.minimise.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .minimise import MinimiseResult, minimise
from .runner import build_program
from .search import build_plan, judge_one, run_search
from .timing import DEFAULT_POINTS, measure_solution
from .verdict import EXIT_OK, EXIT_USAGE, EXIT_WRONG, timing_exit


class BudgetExceeded(Exception):
    """A wall-clock budget set by the caller ran out mid-run.

    Only the API sets one (a stranger's solution on a server needs a ceiling the
    CLI never does). The run is reported as "did not finish", never as a pass:
    a search that stopped early has not cleared anything.
    """

    def __init__(self, message, stage=""):
        super().__init__(message)
        self.message = message
        self.stage = stage


class BuildError(Exception):
    """The solution file cannot be turned into something runnable."""

    def __init__(self, message, note=""):
        super().__init__(message)
        self.message = message
        self.note = note


@dataclass
class CheckOptions:
    """Everything the command line can set, as one object."""

    time_limit_ms: object = None
    max_tests: int = 60
    minimise: bool = True
    timing: bool = True
    timing_limit_ms: object = None
    timing_points: int = DEFAULT_POINTS
    timing_full: bool = False
    gen_override: object = None
    only_input: object = None
    budget_s: object = None          # wall clock for the whole run; None = no ceiling


@dataclass
class CheckResult:
    """What happened, both as the CLI's --json payload and as facts for a UI."""

    verdict: str = ""                    # "fail" | "pass" | "single"
    exit_code: int = EXIT_OK
    payload: dict = field(default_factory=dict)     # exactly what --json prints
    detail: dict = field(default_factory=dict)      # the same facts, wider
    final_text: str = ""                 # the smallest input that still breaks it
    expected: str = ""
    got: str = ""
    explanation: str = ""
    tests_run: int = 0
    solution_path: str = ""
    language: str = ""
    wrapper: object = None               # submission.Plan


def timing_json(result):
    """The timing stage as data. One copy: cli and the API both read this."""
    return {
        "verdict": result.verdict,
        "too_slow": result.too_slow,
        "limit_ms": result.limit_ms,
        "n_max": result.n_max,
        "floor_ms": result.floor_ms,
        "points": [{"target_n": p.target_n, "n": p.n, "ms": p.elapsed_ms,
                    "status": p.status, "note": p.note} for p in result.points],
        "exponent": round(result.fit.exponent, 3) if result.fit else None,
        "fit_points": len(result.fit.used) if result.fit else 0,
        "predicted_ms_at_max": round(result.predicted_ms, 1) if result.predicted_ms else None,
        "stopped_early": result.stopped_early,
        "reason": result.reason,
    }


def _attempt_json(attempt):
    return {"shape": attempt.shape, "seed": attempt.seed, "size": attempt.size,
            "status": attempt.status, "kind": attempt.kind, "note": attempt.note,
            "input": attempt.input_text, "expected": attempt.expected,
            "got": attempt.got}


def run_check(problem, solution, options=None, wrap=None, on_event=None):
    """Search for a counterexample, then time the solution. Returns CheckResult.

    `wrap` is a sandbox hook from judgekit/sandbox.py; without it the solution
    runs exactly the way the CLI has always run it. `on_event` receives one dict
    per step as the run happens; every event also carries the live objects under
    "_live" for the terminal renderer, which is the only consumer that wants them.
    """
    options = options or CheckOptions()
    solution = Path(solution)
    emit = on_event or (lambda event: None)
    deadline = (time.monotonic() + options.budget_s) if options.budget_s else None

    def budget(stage):
        if deadline is not None and time.monotonic() > deadline:
            raise BudgetExceeded(
                "the run exceeded its %ds wall-clock budget while %s"
                % (options.budget_s, stage), stage)

    def send(event_type, **payload):
        event = {"type": event_type}
        event.update(payload)
        emit(event)
        return event

    cmd, kind, note, wrapper = build_program(solution, problem.workdir / "build",
                                             problem, wrap=wrap)
    if cmd is None:
        raise BuildError("cannot run %s: %s" % (solution, note), note)

    time_limit = options.time_limit_ms or problem.time_limit_ms

    send("start",
         problem={"id": problem.dir.name, "name": problem.name,
                  "dir": str(problem.dir), "limits_text": problem.limits_text(),
                  "n_cap": problem.n_cap(), "time_limit_ms": problem.time_limit_ms,
                  "multi_test": problem.multi_test},
         solution={"path": str(solution), "name": solution.name, "kind": kind,
                   "bytes": solution.stat().st_size},
         wrapper=wrapper.json() if wrapper is not None and wrapper.wrapped else None,
         _live={"problem": problem, "solution": str(solution), "kind": kind,
                "wrapper": wrapper})

    if options.only_input:
        return _check_one(problem, cmd, solution, kind, wrapper, options, time_limit,
                          send)

    plan = build_plan(problem)
    send("plan", shapes=[{"name": s.name, "seeds": list(s.seeds), "why": s.why}
                         for s in plan])
    send("search_start")

    def on_attempt(attempt):
        budget("running the search")
        send("attempt", attempt=_attempt_json(attempt), _live={"attempt": attempt})

    search = run_search(problem, cmd, plan, time_limit, options.max_tests,
                        gen_override=options.gen_override,
                        on_attempt=on_attempt, wrap=wrap)

    tests_run = len(search.attempts) - len(search.rejected)
    detail_common = {
        "problem": {"id": problem.dir.name, "name": problem.name,
                    "limits_text": problem.limits_text(), "n_cap": problem.n_cap(),
                    "time_limit_ms": problem.time_limit_ms,
                    "oracle_time_limit_ms": problem.oracle_time_limit_ms,
                    "multi_test": problem.multi_test},
        "solution": {"path": str(solution), "name": solution.name, "kind": kind,
                     "bytes": solution.stat().st_size},
        "wrapper": wrapper.json() if wrapper is not None and wrapper.wrapped else None,
        "plan": [{"name": s.name, "seeds": list(s.seeds), "why": s.why} for s in plan],
        "attempts": [_attempt_json(a) for a in search.attempts],
        "tests_run": tests_run,
        "rejected": [{"shape": s, "seed": sd, "reason": r} for s, sd, r in search.rejected],
        "errors": list(search.errors),
        "max_tests": options.max_tests,
        "bounds": {"tried": search.bounds_tried,
                   "skipped": [{"input": name, "why": why}
                               for name, why in search.bounds_skipped[:6]]},
        "adversarial": {"tried": search.adversarial_tried,
                        "skipped": [{"transform": name, "why": why}
                                    for name, why in search.adversarial_skipped[:6]]},
    }

    # ---- nothing failed: the timing stage gets its say -------------------
    if search.passed:
        timing = None
        if options.timing:
            budget("starting the timing stage")
            send("timing_start")
            # the same cmd object the search just ran: not a name, not a cache entry
            timing = measure_solution(problem, cmd, options.timing_limit_ms,
                                      options.timing_points, full=options.timing_full,
                                      wrap=wrap, ran_ok=search.passed)
            send("timing", timing=timing_json(timing), _live={"timing": timing})

        payload = {"verdict": "pass", "problem": problem.name,
                   "tests_run": tests_run, "rejected": len(search.rejected),
                   "adversarial_tried": search.adversarial_tried}
        if wrapper is not None and wrapper.wrapped:
            payload["wrapper"] = wrapper.json()
        if timing is not None:
            payload["timing"] = timing_json(timing)

        exit_code = timing.exit_code if timing is not None else EXIT_OK
        detail = dict(detail_common)
        detail.update({
            "verdict": "pass",
            "kind": "pass",
            "counterexample": "",
            "expected": "",
            "got": "",
            "explanation": "",
            "minimised": None,
            "timing": timing_json(timing) if timing is not None else None,
            "exit_code": exit_code,
        })
        result = CheckResult(verdict="pass", exit_code=exit_code, payload=payload,
                             detail=detail, tests_run=tests_run,
                             solution_path=str(solution), language=kind,
                             wrapper=wrapper)
        send("result", result=payload, _live={"result": result, "problem": problem,
                                             "search": search})
        return result

    # ---- a counterexample: minimise it -----------------------------------
    failure = search.failure
    final_text = failure.input_text
    expected, got = failure.expected, failure.got
    mini = None

    if options.minimise:
        send("minimising")

        def still_fails(text):
            budget("minimising")
            return judge_one(problem, cmd, text, time_limit, "shrink",
                             wrap=wrap)["status"] == "fail"

        def on_step(before, after):
            if after < before:
                send("minimise_step", before=before, after=after)

        mini = minimise(problem, still_fails, failure.input_text, on_step=on_step)
        check = judge_one(problem, cmd, mini.text, time_limit, "final", wrap=wrap)
        if check["status"] == "fail":
            final_text = mini.text
            expected, got = check.get("expected", ""), check.get("got", "")
        else:
            mini = None

    explanation = problem.explain({
        "problem": problem.name,
        "input": final_text,
        "expected": expected,
        "got": got,
        "kind": failure.kind,
        "shape": failure.shape,
        "seed": failure.seed,
        "solution": str(solution),
    })

    payload = {
        "verdict": "fail",
        "kind": failure.kind,
        "problem": problem.name,
        "shape": failure.shape,
        "seed": failure.seed,
        "counterexample": final_text,
        "expected": expected,
        "got": got,
        "explanation": explanation,
        "tests_run": tests_run,
        "rejected": len(search.rejected),
    }
    if wrapper is not None and wrapper.wrapped:
        payload["wrapper"] = wrapper.json()

    detail = dict(detail_common)
    detail.update({
        "verdict": "fail",
        "kind": failure.kind,
        "found_by": {"shape": failure.shape, "seed": failure.seed,
                     "size": failure.size, "note": failure.note},
        "counterexample": final_text,
        "expected": expected,
        "got": got,
        "explanation": explanation,
        "minimised": ({"text": mini.text, "evaluations": mini.evaluations,
                       "start_tokens": mini.start_tokens,
                       "end_tokens": mini.end_tokens} if mini is not None else None),
        "timing": None,
        "exit_code": EXIT_WRONG,
    })
    result = CheckResult(verdict="fail", exit_code=EXIT_WRONG, payload=payload,
                         detail=detail, final_text=final_text, expected=expected,
                         got=got, explanation=explanation, tests_run=tests_run,
                         solution_path=str(solution), language=kind, wrapper=wrapper)
    send("result", result=payload,
         _live={"result": result, "problem": problem, "search": search,
                "failure": failure, "mini": mini, "final_text": final_text,
                "expected": expected, "got": got, "explanation": explanation,
                "solution": str(solution)})
    return result


def _check_one(problem, cmd, solution, kind, wrapper, options, time_limit, send):
    """--only-input: judge exactly one file, no plan, no minimisation."""
    text = Path(options.only_input).read_text(encoding="utf-8")
    outcome = judge_one(problem, cmd, text, time_limit, "only")
    status = outcome["status"]
    exit_code = {"pass": EXIT_OK, "rejected": EXIT_USAGE}.get(status, EXIT_WRONG)
    send("single", path=str(options.only_input), status=status,
         reason=outcome.get("reason", ""), kind=outcome.get("kind", ""),
         expected=outcome.get("expected", ""), got=outcome.get("got", ""))
    result = CheckResult(verdict="single", exit_code=exit_code,
                         payload={"verdict": status},
                         detail={"verdict": status, "kind": outcome.get("kind", ""),
                                 "counterexample": text,
                                 "expected": outcome.get("expected", ""),
                                 "got": outcome.get("got", ""),
                                 "exit_code": exit_code},
                         final_text=text, expected=outcome.get("expected", ""),
                         got=outcome.get("got", ""), tests_run=1,
                         solution_path=str(solution), language=kind, wrapper=wrapper)
    send("result", result=result.payload, _live={"result": result, "problem": problem})
    return result
