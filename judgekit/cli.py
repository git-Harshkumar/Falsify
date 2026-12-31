"""The command line: one entry point, one way in, one set of exit codes.

    python judge.py check  TARGET --solution FILE     search, then time
    python judge.py assets SPEC   --out DIR           statement -> checked suite
    python judge.py timing TARGET --solution FILE     the timing stage alone
    python judge.py plan   TARGET                     the plan, before any run
    python judge.py problems                          what is bundled
    python judge.py paste  FILE|-                     one pasted problem, read into
                                                     a statement, its constraints and
                                                     samples the checker can bind

TARGET is either a problem folder (meta.json, gen.py, validator.py, brute.py) or
a spec folder (statement.md plus samples). `check` takes both: given a spec it
writes the assets, self-checks them, and then runs the search and the timing
stage on the result, so "statement in, counterexample out" is one command and
one code path. `timing` and `plan` take a prepared problem only, because they
have nothing to say about a statement.

Every exit code comes from judgekit/verdict.py; nothing here invents one.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from . import __version__
from . import report as rpt
from .assets import Refused, SetupError, build_assets
from .console import Console
from .engine import BudgetExceeded, BuildError, CheckOptions, run_check, timing_json
from .problem import Problem, ProblemError
from .providers import ProviderError, get_provider
from .runner import build_program
from .search import build_plan
from .spec import SpecError
from .submission import SubmissionRefused
from .timing import DEFAULT_POINTS, measure_solution
from .verdict import EXIT_INCOMPLETE, EXIT_OK, EXIT_REFUSED, EXIT_USAGE

ROOT = Path(__file__).resolve().parent.parent


class Usage(Exception):
    """A bad invocation or a bad path. Printed as `error: ...`, exit 2."""


# --------------------------------------------------------------------- parser
def build_parser():
    parser = argparse.ArgumentParser(
        prog="judge.py",
        description="Find the smallest input that proves a solution wrong, then catch "
                    "a solution that is correct and too slow.")
    parser.add_argument("--version", action="version",
                        version="counterexample finder v%s" % __version__)
    sub = parser.add_subparsers(dest="cmd")

    check = sub.add_parser("check", help="search for a counterexample, then time the solution")
    check.add_argument("target", help="problem folder, or a spec folder to generate one from")
    check.add_argument("--solution", required=True, help="candidate solution: .py or .cpp")
    check.add_argument("--gen", help="override the problem's generator (used to demo the validator)")
    check.add_argument("--only-input", help="skip the search; judge exactly this input file")
    check.add_argument("--time-limit-ms", type=int, default=None)
    check.add_argument("--max-tests", type=int, default=60)
    check.add_argument("--no-minimise", action="store_true")
    check.add_argument("--keep-temp", action="store_true")
    check.add_argument("--json", action="store_true")
    check.add_argument("--quiet", action="store_true")
    check.add_argument("--no-timing", action="store_true",
                       help="skip the timing stage (it runs by default once the search "
                            "finds nothing)")
    check.add_argument("--timing-limit-ms", type=int, default=None,
                       help="per-run wall-clock limit for the timing stage "
                            "(default: the problem's time_limit_ms)")
    check.add_argument("--timing-points", type=int, default=DEFAULT_POINTS,
                       help="how many sizes to measure (default %d)" % DEFAULT_POINTS)
    check.add_argument("--timing-full", action="store_true",
                       help="always measure the declared maximum instead of trusting the "
                            "growth fit's prediction")
    _provider_flags(check)
    check.add_argument("--assets-out", help="where to write assets generated from a spec "
                                            "(default: problems/<spec folder name>)")
    check.add_argument("--force", action="store_true",
                       help="overwrite a problem folder this tool generated earlier")

    assets = sub.add_parser("assets",
                            help="write gen.py, validator.py and brute.py from a statement")
    assets.add_argument("target", help="spec folder: statement.md plus samples")
    assets.add_argument("--out", required=True, help="problem directory to write")
    assets.add_argument("--force", action="store_true",
                        help="overwrite a problem folder this tool generated earlier")
    assets.add_argument("--quiet", action="store_true")
    assets.add_argument("--json", action="store_true")
    _provider_flags(assets)

    timing = sub.add_parser("timing",
                            help="measure a solution at large sizes; no oracle, no answer check")
    timing.add_argument("target", help="problem folder (generate the assets first)")
    timing.add_argument("--solution", required=True)
    timing.add_argument("--limit-ms", type=int, default=None)
    timing.add_argument("--points", type=int, default=DEFAULT_POINTS)
    timing.add_argument("--full", action="store_true")
    timing.add_argument("--json", action="store_true")

    plan = sub.add_parser("plan", help="print the search plan for a problem")
    plan.add_argument("target", help="problem folder")

    sub.add_parser("problems", help="list the bundled problem directories")

    paste = sub.add_parser("paste", help="read a whole pasted problem: statement, "
                                         "constraints, samples")
    paste.add_argument("source", help="a file holding the paste, or - for stdin")
    paste.add_argument("--json", action="store_true",
                       help="the same reading as one JSON object, for a script")
    return parser


def _provider_flags(parser):
    parser.add_argument("--provider", default="stub", choices=("stub", "gemini"),
                        help="stub = recorded replies, no network (default); gemini = a real "
                             "call, needs GEMINI_API_KEY and spends money")
    parser.add_argument("--stub", help="folder of recorded replies for --provider stub")
    parser.add_argument("--attempts", type=int, default=3,
                        help="how many times to ask the model before refusing (default 3)")


# ------------------------------------------------------------------- dispatch
HANDLERS = {}


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return EXIT_USAGE
    try:
        return HANDLERS[args.cmd](args)
    except Usage as exc:
        print("error: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    except (ProblemError, SpecError, SetupError, ProviderError,
            SubmissionRefused) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return EXIT_USAGE


def command(name):
    def register(func):
        HANDLERS[name] = func
        return func
    return register


# --------------------------------------------------------------------- check
@command("check")
def cmd_check(args):
    workdir = Path(tempfile.mkdtemp(prefix="judge-"))
    try:
        problem, code = _open_target(args, workdir)
        if code:
            return code
        solution = Path(args.solution).expanduser()
        if not solution.is_file():
            raise Usage("no such solution file: %s" % solution)

        # One renderer for the terminal and for the API (judgekit/console.py),
        # driven by the same events the web app streams.
        quiet = args.quiet or args.json
        console = Console((lambda *a: None) if quiet else print)
        options = CheckOptions(time_limit_ms=args.time_limit_ms,
                               max_tests=args.max_tests,
                               minimise=not args.no_minimise,
                               timing=not args.no_timing,
                               timing_limit_ms=args.timing_limit_ms,
                               timing_points=args.timing_points,
                               timing_full=args.timing_full,
                               gen_override=args.gen,
                               only_input=args.only_input)
        try:
            result = run_check(problem, solution, options, on_event=console.on_event)
        except BuildError as exc:
            raise Usage(exc.message)
        except BudgetExceeded as exc:
            print("error: %s - this run did not finish, so it is neither a pass nor a "
                  "counterexample." % exc.message, file=sys.stderr)
            return EXIT_INCOMPLETE

        if result.verdict == "fail":
            # the reproduce line in the report points at this file
            Path("counterexample.txt").write_text(result.final_text, encoding="utf-8")
        if args.json and result.verdict != "single":
            print(json.dumps(result.payload, indent=2))
        return result.exit_code
    finally:
        if args.keep_temp:
            if not args.json:
                print("\n(temp files kept in %s)" % workdir)
        else:
            shutil.rmtree(workdir, ignore_errors=True)


def _open_target(args, workdir):
    """TARGET -> (Problem, exit code). A spec folder is turned into a problem first."""
    target = Path(args.target).expanduser()
    if (target / "meta.json").is_file():
        return Problem(target, workdir), None
    if (target / "statement.md").is_file():
        code, outcome = _generate(args, target, args.assets_out)
        if code:
            return None, code
        return Problem(outcome.out_dir, workdir), None
    raise Usage("%s is neither a problem folder (no meta.json) nor a spec folder "
                "(no statement.md)" % target)


# -------------------------------------------------------------------- assets
@command("assets")
def cmd_assets(args):
    code, outcome = _generate(args, args.target, args.out)
    if code:
        return code
    if args.json:
        print(json.dumps({
            "out": str(outcome.out_dir),
            "attempts": outcome.attempts,
            "provider": outcome.provider,
            "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail}
                       for c in outcome.checks.checks],
            "notes": outcome.notes,
        }, indent=2))
    elif not args.quiet:
        workdir = Path(tempfile.mkdtemp(prefix="judge-assets-plan-"))
        try:
            problem = Problem(outcome.out_dir, workdir)
            print("")
            print(rpt.header(problem, "(none)", "-"))
            print(rpt.plan_block(build_plan(problem)))
            print("next:")
            print("  python judge.py check %s --solution solutions/your_solution.py"
                  % rpt.short_path(outcome.out_dir))
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    return EXIT_OK


def _generate(args, spec_dir, out_dir=None):
    """Ask the provider for the assets and check them. Returns (exit code, outcome)."""
    provider = get_provider(args.provider, args.stub)
    out_dir = (Path(out_dir).expanduser() if out_dir
               else ROOT / "problems" / Path(spec_dir).resolve().name)
    quiet = args.quiet or args.json
    say = (lambda *a: None) if quiet else print

    try:
        outcome = build_assets(Path(spec_dir), out_dir, provider, attempts=args.attempts,
                               force=args.force, say=say, refused_root=ROOT / "refused")
    except Refused as exc:
        _print_refusal(exc)
        return EXIT_REFUSED, None
    return EXIT_OK, outcome


def _print_refusal(exc):
    sys.stdout.flush()
    print("", file=sys.stderr)
    print(rpt.BAR, file=sys.stderr)
    print("REFUSED: no usable test suite", file=sys.stderr)
    print(rpt.BAR, file=sys.stderr)
    print("reason   : %s" % exc.message, file=sys.stderr)
    for line in exc.history:
        print("           %s" % line, file=sys.stderr)
    if exc.saved_dir:
        print("kept     : %s  (the model's last reply, for inspection)" % exc.saved_dir,
              file=sys.stderr)
    print("", file=sys.stderr)
    print("Nothing was written to a problem folder. A suite whose brute force", file=sys.stderr)
    print("disagrees with the official samples would accuse correct solutions, so", file=sys.stderr)
    print("this refuses instead of handing one back.", file=sys.stderr)
    print(rpt.BAR, file=sys.stderr)


# -------------------------------------------------------------------- timing
@command("timing")
def cmd_timing(args):
    workdir = Path(tempfile.mkdtemp(prefix="judge-timing-"))
    try:
        problem = _prepared_problem(args.target, workdir)
        solution = Path(args.solution).expanduser()
        if not solution.is_file():
            raise Usage("no such solution file: %s" % solution)
        cmd, kind, note, wrapper = build_program(solution, workdir / "build", problem)
        if cmd is None:
            raise Usage("cannot run %s: %s" % (solution, note))
        say = (lambda *a: None) if args.json else print
        say(rpt.header(problem, solution, kind, wrapper))
        result = measure_solution(problem, cmd, args.limit_ms, args.points, full=args.full)
        say(rpt.timing_block(result, problem))
        say(rpt.footer())
        if args.json:
            print(json.dumps(timing_json(result), indent=2))
        return result.exit_code
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# --------------------------------------------------------------- plan, problems
@command("plan")
def cmd_plan(args):
    workdir = Path(tempfile.mkdtemp(prefix="judge-plan-"))
    try:
        problem = _prepared_problem(args.target, workdir)
        print(rpt.header(problem, "(none)", "-"))
        print(rpt.plan_block(build_plan(problem)))
        return EXIT_OK
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _prepared_problem(target, workdir):
    """A problem folder, or a message that says what to do about a spec folder."""
    path = Path(target).expanduser()
    if (path / "meta.json").is_file():
        return Problem(path, workdir)
    if (path / "statement.md").is_file():
        raise Usage("%s is a spec folder (a statement, not a suite). `python judge.py check "
                    "%s --solution FILE --stub DIR` writes the assets and then runs both "
                    "stages; `python judge.py assets %s --out DIR --stub DIR` only writes "
                    "them." % (path, path, path))
    raise Usage("%s is neither a problem folder (no meta.json) nor a spec folder "
                "(no statement.md)" % path)


@command("paste")
def cmd_paste(args):
    """One pasted problem in, the parts the suite builder needs out.

    Reads, converts and reports; it never invents a sample. A paste it cannot read
    is a `error:` line naming what was missing and exit 2.
    """
    from .paste import PasteError, parse

    if args.source == "-":
        text = sys.stdin.read()
    else:
        path = Path(args.source).expanduser()
        if not path.is_file():
            raise Usage("no such file: %s" % path)
        text = path.read_text(encoding="utf-8")
    try:
        parsed = parse(text)
    except PasteError as exc:
        raise Usage(str(exc))

    if args.json:
        print(json.dumps({
            "statement": parsed.statement,
            "constraints": parsed.constraints,
            "layout": parsed.layout,
            "notes": parsed.notes,
            "samples": [{"where": s.where, "input": s.input, "output": s.output,
                         "raw_input": s.raw_input, "raw_output": s.raw_output,
                         "explanation": s.explanation} for s in parsed.samples],
            "text_for_model": parsed.text_for_model(),
        }, indent=2))
        return EXIT_OK

    print("statement (%d characters):" % len(parsed.statement))
    for line in parsed.statement.splitlines():
        print("  " + line)
    print("")
    print("constraints: %s" % (", ".join(parsed.constraints) if parsed.constraints
                               else "(none found)"))
    print("layout: %s" % "; ".join(parsed.layout))
    print("")
    for sample in parsed.samples:
        print("%s" % sample.where)
        print("  pasted  : %s" % " / ".join(sample.raw_input.splitlines()))
        print("  tokens  : %s" % " / ".join(sample.input.splitlines()))
        print("  answer  : %s" % sample.raw_output)
        print("  expected: %s" % " / ".join(sample.output.splitlines()))
        if sample.explanation:
            print("  why     : %s" % " ".join(sample.explanation.split())[:100])
    for note in parsed.notes:
        print("note: %s" % note)
    return EXIT_OK


@command("problems")
def cmd_problems(args):
    base = ROOT / "problems"
    found = sorted(p.name for p in base.iterdir() if (p / "meta.json").is_file())
    print("problems next to this script (%s):" % base)
    for name in found:
        try:
            meta = json.loads((base / name / "meta.json").read_text(encoding="utf-8"))
            title = meta.get("name", name)
        except ValueError:
            title = name
        print("  %-16s %s" % (name, title))
    return EXIT_OK
