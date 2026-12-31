"""Terminal output. Plain text on purpose: it has to read well pasted into a chat."""

from __future__ import annotations

from pathlib import Path

from . import __version__
from .verdict import (TIMING_FINE, TIMING_INCOMPLETE, TIMING_MEASURED, TIMING_PREDICTED,
                      TIMING_SKIPPED, kind_text)

RULE = "-" * 72
BAR = "=" * 72


def short_path(path):
    """Show a path relative to where the user is standing, when it is under it."""
    try:
        return str(Path(path).resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def header(problem, solution, kind, wrapper=None):
    lines = [
        BAR,
        "counterexample finder  -  v%s" % __version__,
        BAR,
        "problem : %s   (%s)" % (problem.name, short_path(problem.dir)),
        "solution: %s   [%s]" % (solution, kind),
    ]
    if wrapper is not None and wrapper.wrapped:
        lines.append("entry   : no main() in the file - generated a wrapper around %s"
                     % wrapper.entry)
        lines.append("wrapper : reads stdin as %s" % wrapper.reads)
        if wrapper.assumption:
            lines.append("          %s" % wrapper.assumption)
    lines.extend([
        "limits  : %s" % problem.limits_text(),
        "oracle  : brute.py, checked on inputs up to n = %d" % problem.n_cap(),
        "",
    ])
    return "\n".join(lines)


def plan_block(plan):
    lines = ["search plan (derived from the limits above, in this order):"]
    for index, shape in enumerate(plan, 1):
        lines.append("  %2d. %-14s x%-2d %s" % (index, shape.name, len(shape.seeds), shape.why))
    lines.append("")
    return "\n".join(lines)


def attempt_line(attempt):
    tag = {"pass": "pass", "fail": "FAIL", "rejected": "rejected", "error": "error"}.get(
        attempt.status, attempt.status)
    line = "  %-13s seed %-2d %-16s %s" % (attempt.shape, attempt.seed, attempt.size, tag)
    if attempt.status == "rejected":
        line += "  " + attempt.note
    return line


def fail_block(problem, problem_arg, failure, final_text, expected, got, explanation,
               mini, solution):
    lines = [RULE, "VERDICT: %s" % kind_text(failure.kind), RULE]
    lines.append("found by : shape %s, seed %d  (%s)" % (failure.shape, failure.seed, failure.size))
    if failure.kind in ("runtime_error", "timeout", "output_limit") and failure.note:
        lines.append("detail   : %s" % failure.note)
    if mini is not None:
        if mini.start_tokens > mini.end_tokens:
            lines.append("minimised: %d tokens -> %d tokens in %d oracle-checked evaluations"
                         % (mini.start_tokens, mini.end_tokens, mini.evaluations))
        else:
            lines.append("minimised: already minimal (%d tokens); %d smaller candidates were "
                         "checked and none of them still failed" % (mini.end_tokens, mini.evaluations))
    lines.append("")
    lines.append("smallest input that still breaks it:")
    lines.append("")
    for row in final_text.strip().splitlines():
        lines.append("    " + row.rstrip())
    lines.append("")
    lines.append("  expected: %s" % (" ".join(expected.split()) or "(no output)"))
    lines.append("  got     : %s" % (" ".join(got.split()) or "(no output)"))
    if explanation:
        lines.append("")
        lines.append("what it disproves:")
        for row in explanation.splitlines():
            lines.append("  " + row.rstrip())
    lines.append("")
    lines.append("reproduce:")
    lines.append("  python judge.py check %s --solution %s --only-input counterexample.txt"
                 % (problem_arg, solution))
    lines.append("")
    return "\n".join(lines)


def _unique(pairs):
    """The same reason is often recorded once per seed. Say it once."""
    seen = []
    for pair in pairs:
        if pair not in seen:
            seen.append(pair)
    return seen


def coverage_lines(search):
    """What the suite could not express. A pass that stays silent about this is a false pass.

    The generator samples the sizes it chose. The statement declares a maximum, and the
    rewrites ask whether the answer survives a different orientation. Where either of those
    could not be built, the verdict has to say so in the same breath as the pass, because
    "no counterexample found" over a suite that never went there is not the same claim.
    """
    built = search.bounds_tried
    missing = list(search.bounds_skipped)
    rewrites = search.adversarial_tried
    rewrites_missing = list(search.adversarial_skipped)
    if not (built or missing or rewrites or rewrites_missing):
        return []
    lines = ["what the suite could not express:"]
    if not missing:
        lines.append("  declared bounds: %d built, every declared maximum among them" % built)
    elif built:
        lines.append("  declared bounds: %d built, %d the layout could not express:"
                     % (built, len(missing)))
    else:
        lines.append("  declared bounds: none could be built, so nothing here tests the sizes")
        lines.append("                   the statement declares:")
    for label, why in _unique(missing)[:3]:
        lines.append("    %s: %s" % (label, why))
    if len(_unique(missing)) > 3:
        lines.append("    ... and %d more" % (len(_unique(missing)) - 3))
    if not rewrites_missing:
        if rewrites:
            lines.append("  rewrites       : %d answer-preserving rewrites, none skipped"
                         % rewrites)
        else:
            lines.append("  rewrites       : none ran - this layout has no rewrite that keeps"
                         " the answer")
    else:
        lines.append("  rewrites       : %d tried, %d skipped:"
                     % (rewrites, len(rewrites_missing)))
        for name, why in _unique(rewrites_missing)[:2]:
            lines.append("    %s: %s" % (name, why))
        if len(_unique(rewrites_missing)) > 2:
            lines.append("    ... and %d more" % (len(_unique(rewrites_missing)) - 2))
    return lines


def pass_block(search, tests_run):
    lines = [RULE, "VERDICT: NO COUNTEREXAMPLE FOUND", RULE]
    lines.append("ran %d generated tests, oracle-checked every one of them." % tests_run)
    if search.rejected:
        lines.append("%d input(s) were rejected by the validator and never used:" % len(search.rejected))
        for shape, seed, reason in search.rejected[:3]:
            lines.append("  %s seed %d: %s" % (shape, seed, reason))
        if len(search.rejected) > 3:
            lines.append("  ... and %d more" % (len(search.rejected) - 3))
    if search.errors:
        lines.append("%d test(s) could not be judged (oracle failure): %s"
                     % (len(search.errors), search.errors[0]))
    lines.extend(coverage_lines(search))
    lines.append("")
    lines.append("this is evidence, not proof: the suite is finite, and it shares the")
    lines.append("oracle's blind spots. A bug the brute force also has, it cannot see.")
    lines.append("")
    return "\n".join(lines)


def footer():
    return "\n".join([
        RULE,
        "not checked by any of this: interactive problems, special judges,",
        "problems whose statement the generator misread, and whether the answer is",
        "right at the large sizes - the measurement there is of time only, with no",
        "oracle. The sandbox is a time limit, an output cap and a temp directory -",
        "not a container. Run your own code in it, not a stranger's.",
        RULE,
    ])


def timing_block(result, problem):
    """The timing stage. Every line here has to survive being read literally."""
    from .timing import _duration, _ratio

    lines = [RULE,
             "timing stage  -  the candidate alone, no oracle",
             RULE]

    if result.verdict == TIMING_SKIPPED:
        lines.append("skipped  : %s" % result.reason)
        lines.append("")
        lines.append("VERDICT: TIMING NOT MEASURED - nothing above is a statement about")
        lines.append("         speed at large inputs. It was not run, so it was not")
        lines.append("         cleared either.")
        lines.append("")
        return "\n".join(lines)

    lines.append("limit    : %d ms per run (--timing-limit-ms)" % result.limit_ms)
    lines.append("sizes    : from the declared maximum n = %d; the generator produced"
                 % result.n_max)
    lines.append("           each input and the validator checked it before the run")
    if result.floor_ms:
        lines.append("floor    : %d ms on n = %d, the smallest legal input (start-up;"
                     % (result.floor_ms, result.n_min))
        lines.append("           subtracted before fitting, so imports are not mistaken")
        lines.append("           for work)")
    lines.append("")
    lines.append("   %-10s %10s" % ("n", "time"))
    for point in result.points:
        if point.status == "ok":
            tail = ""
            if point.n >= result.n_max:
                tail = "   <- the declared maximum"
            lines.append("   %-10d %7d ms%s" % (point.n, point.elapsed_ms, tail))
        elif point.status == "timeout":
            lines.append("   %-10d %7d ms   KILLED at the %d ms limit"
                         % (point.n, point.elapsed_ms, result.limit_ms))
        elif point.status == "invalid":
            lines.append("   %-10d %10s   %s" % (point.n, "-", point.note))
        else:
            lines.append("   %-10d %7d ms   %s (%s)"
                         % (point.n, point.elapsed_ms, point.status.upper(), point.note))
    if result.stopped_early:
        lines.append("   %-10s %10s   not run: %s" % (result.n_max, "-", "prediction was sure enough"))
    lines.append("")

    fit = result.fit
    if fit is not None:
        note = "" if len(fit.used) >= 3 else "  (two points: a line through two dots, weak)"
        lines.append("growth   : t ~ n^%.2f over %d point(s), n = %d .. %d%s"
                     % (fit.exponent, len(fit.used), fit.used[0][0], fit.used[-1][0], note))
        pairwise = fit.pairwise
        if pairwise is not None:
            lines.append("           between the last two points: n^%.2f" % pairwise)
        if result.predicted_ms:
            ratio = result.predicted_ms / max(1, result.limit_ms)
            if ratio >= 1:
                lines.append("implies  : the fit puts n = %d at about %s, %sx the %d ms limit"
                             % (result.n_max, _duration(result.predicted_ms),
                                _ratio(result.predicted_ms, result.limit_ms),
                                result.limit_ms))
            else:
                lines.append("implies  : the fit puts n = %d at about %s, inside the %d ms "
                             "limit" % (result.n_max, _duration(result.predicted_ms),
                                        result.limit_ms))
    else:
        completed = [p for p in result.points if p.completed]
        if len(completed) >= 2:
            spread = max(p.elapsed_ms for p in completed) - result.floor_ms
            lines.append("growth   : no fit - every run landed within %d ms of the %d ms "
                         "start-up" % (spread, result.floor_ms))
            lines.append("           floor, so there is no work here worth fitting a curve to")
        else:
            lines.append("growth   : no fit - fewer than two runs finished below the limit,")
            lines.append("           so there is nothing to fit a curve through")
    lines.append("")

    if result.verdict == TIMING_FINE:
        lines.append("VERDICT: TIMING OK - it finished the declared maximum (n = %d) in"
                     % result.n_max)
        lines.append("         %d ms, inside the %d ms limit."
                     % (result.points[-1].elapsed_ms, result.limit_ms))
        lines.append("         Not accused of anything. This says nothing about the answer")
        lines.append("         being right at that size; no oracle ran here.")
    elif result.verdict == TIMING_MEASURED:
        worst = result.worst or result.points[-1]
        lines.append("VERDICT: TOO SLOW (MEASURED) - killed at the %d ms limit on a legal"
                     % result.limit_ms)
        lines.append("         input of n = %d, inside the declared maximum of %d."
                     % (worst.n, result.n_max))
        if result.reason:
            lines.append("         because: %s" % result.reason)
        lines.append("         This is a timing verdict, not a wrong-answer verdict: the")
        lines.append("         answer at these sizes was never checked.")
    elif result.verdict == TIMING_PREDICTED:
        lines.append("VERDICT: TOO SLOW (PREDICTED) - no run went over the limit. The growth")
        lines.append("         fit says n = %d would take about %s, and the run at the"
                     % (result.n_max, _duration(result.predicted_ms)))
        lines.append("         maximum was therefore skipped to save time.")
        lines.append("         This is a prediction, not a measurement. Re-run with")
        lines.append("         --timing-full to actually measure the maximum, or raise")
        lines.append("         --timing-limit-ms if the limit you care about is larger.")
    elif result.verdict == TIMING_INCOMPLETE:
        lines.append("VERDICT: DID NOT COMPLETE - %s" % (result.reason or "see above"))
        lines.append("         This is neither a timing nor a wrong-answer verdict: the")
        lines.append("         run stopped before there was anything to time.")
    lines.append("")
    return "\n".join(lines)

