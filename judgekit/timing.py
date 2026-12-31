"""Milestone 3: a solution can be correct and still be too slow.

Why this is a separate stage, and why it cannot reuse the search
---------------------------------------------------------------
The search in search.py decides correctness by comparing the candidate against
brute.py. That only works at sizes the oracle can afford: meta.json declares
`oracle_max_n`, and for a quadratic oracle that is a few hundred. At the sizes
where slowness actually shows (n = 200000), the oracle would take hours. So
this stage runs the candidate ALONE at large sizes and measures it. No oracle,
no expected answer, nothing compared.

That asymmetry is the whole point, and it is why the output never says "wrong":

    a run over the limit at a real size        -> MEASURED too slow
    a fit that says the maximum is out of reach -> PREDICTED too slow
    everything finishing inside the limit       -> fine, and it says so

What this stage does NOT establish: that the answer is right at those sizes.
Nothing here checks an answer. A solution that prints 0 very fast is "fine" to
this stage; catching that is the search's job, at small sizes.

Cost: at most `points` runs of the candidate, each killed at the per-run limit,
plus one throwaway warm-up. A rung that times out ends the ladder - running
larger sizes after a timeout would only waste time.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .runner import run_command
from .verdict import (TIMING_FINE, TIMING_INCOMPLETE, TIMING_MEASURED, TIMING_PREDICTED,
                      TIMING_SKIPPED, timing_exit)

# Below this declared maximum, timing says nothing: a quadratic over n = 300 is
# instant, so every solution would pass and the stage would only add noise.
MIN_MEANINGFUL_N = 2000

# Sizes. Two close together at the bottom give the growth fit a foothold without
# being dominated by interpreter start-up; the rest are four times apart and the
# last one is the declared maximum itself.
LADDER_FACTOR = 4
START_DIVISOR = 2048
START_MIN, START_MAX = 64, 1000
DEFAULT_POINTS = 6

# A timing point only enters the growth fit if it beat the start-up floor by this
# much. Below that, the number is mostly "time to import sys", and including it
# drags the exponent towards zero.
NET_FLOOR_MS = 5

# How sure the fit has to be before the maximum is skipped instead of measured.
PREDICT_MIN_POINTS = 3      # three points, or it is a line through two dots
PREDICT_MIN_EXPONENT = 1.4  # clearly superlinear, not noise around linear
PREDICT_MIN_PAIRWISE = 1.4  # ... and the last two points have to agree
PREDICT_MIN_RATIO = 4.0     # predicted time at the maximum >= 4x the limit



@dataclass
class Point:
    target_n: int
    n: int
    elapsed_ms: int
    status: str                 # ok | timeout | runtime_error | output_limit | invalid
    note: str = ""

    @property
    def completed(self):
        return self.status == "ok"


@dataclass
class Fit:
    exponent: float
    constant: float             # ms at n = 1, floor already subtracted
    used: list = field(default_factory=list)   # [(n, net_ms)]

    @property
    def span(self):
        if len(self.used) < 2:
            return 1.0
        return self.used[-1][0] / max(1, self.used[0][0])

    def at(self, n):
        return self.constant * (n ** self.exponent)

    @property
    def pairwise(self):
        """Exponent between the two largest usable points."""
        if len(self.used) < 2:
            return None
        (n1, t1), (n2, t2) = self.used[-2], self.used[-1]
        if n2 <= n1 or t1 <= 0 or t2 <= 0:
            return None
        return math.log(t2 / t1) / math.log(n2 / n1)


@dataclass
class TimingResult:
    verdict: str = TIMING_SKIPPED
    reason: str = ""
    limit_ms: int = 0
    n_max: int = 0
    n_min: int = 1
    floor_ms: int = 0
    points: list = field(default_factory=list)
    fit: object = None
    stopped_early: str = ""     # why the ladder did not reach the maximum
    worst: object = None        # the point that decided it
    predicted_ms: float = 0.0
    full: bool = False

    @property
    def too_slow(self):
        return self.verdict in (TIMING_MEASURED, TIMING_PREDICTED)

    @property
    def exit_code(self):
        """The one place a timing result becomes a process exit code."""
        return timing_exit(self.verdict)


def _fit(points, floor_ms):
    usable = [(p.n, p.elapsed_ms - floor_ms) for p in points
              if p.completed and p.elapsed_ms - floor_ms >= NET_FLOOR_MS]
    if len(usable) < 2:
        return None
    xs = [math.log(n) for n, _ in usable]
    ys = [math.log(t) for _, t in usable]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    var = sum((x - mx) ** 2 for x in xs)
    if var <= 0:
        return None
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    exponent = cov / var
    constant = math.exp(my - exponent * mx)
    return Fit(exponent=exponent, constant=constant, used=usable)


def _ladder(n_max, n_min, count):
    start = n_max // START_DIVISOR
    start = max(START_MIN, min(START_MAX, start))
    start = max(start, n_min)
    if start >= n_max:
        return [n_max]
    sizes = [start, start * 2]
    step = start * 2
    while len(sizes) < count - 1:
        step *= LADDER_FACTOR
        if step >= n_max * 0.8:
            break
        sizes.append(step)
    sizes = [s for s in sizes if s < n_max]
    sizes = sorted(set(sizes))
    sizes.append(n_max)
    return sizes[:max(1, count)]


_N_RE = re.compile(r"\bn=(\d+)")
_TOTAL_RE = re.compile(r"total_n=(\d+)")


def _actual_n(problem, label, text):
    """The size the generator actually produced, not the size we asked for."""
    m = _TOTAL_RE.search(label or "")
    if m:
        return int(m.group(1))
    m = _N_RE.search(label or "")
    if m:
        return int(m.group(1))
    tokens = text.split()
    ct = problem.format.get("count_token")
    try:
        if ct is not None and ct < len(tokens):
            return int(tokens[ct])
    except (TypeError, ValueError):
        pass
    return len(tokens)


def _one_line(text, width=140):
    lines = [line.strip() for line in str(text).strip().splitlines() if line.strip()]
    line = lines[-1] if lines else ""
    return line[:width]


# 64 MiB: far past any legitimate answer, so the cap only catches a runaway loop
TIMING_OUTPUT_LIMIT = 64 << 20


def _measure(problem, cmd, target_n, limit_ms, tag, seed=0, wrap=None, ran_ok=False):
    """Generate one legal input of about target_n, validate it, and time the run."""
    try:
        text, label = problem.generate("max_n", seed, n_cap=target_n)
    except Exception as exc:                      # noqa: BLE001 - reported, not raised
        return Point(target_n, target_n, 0, "invalid",
                     "the generator failed: %s" % _one_line(exc))
    n = _actual_n(problem, label, text)
    valid, why = problem.validate(text)
    if not valid:
        return Point(target_n, n, 0, "invalid", why or "the validator rejected it")
    # Timing measures how long the program runs, not how much it prints. A problem whose
    # answer is one token per row writes megabytes at the declared maximum, and the
    # default 1 MiB cap killed it and called it "flooded stdout" - a correct solution
    # reported as broken, which then masked the sizes it should have measured.
    run = run_command(cmd, text, limit_ms, problem.workdir / tag, wrap=wrap,
                      output_limit=TIMING_OUTPUT_LIMIT)
    if run.status == "timeout":
        return Point(target_n, n, run.elapsed_ms, "timeout", run.detail)
    if run.status == "output_limit":
        return Point(target_n, n, run.elapsed_ms, "output_limit", run.detail)
    if run.status == "runtime_error":
        # A program that exited non-zero has a code and a last line of stderr. A program
        # that never started has neither, and saying "exit code None" about it hides the
        # one fact worth having: why it could not start.
        first = (run.stderr.strip().splitlines() or [""])[-1]
        note = first or run.detail or ("exit code %s" % run.exit_code
                                       if run.exit_code is not None
                                       else "it did not start and reported nothing")
        if run.exit_code is None and "never started" in (run.detail or "") and ran_ok:
            # The search ran this same program and it worked, so the file is not the
            # problem: this launch is. Say that, instead of implying a broken build.
            note += (" (the search ran this same program successfully, so the file is "
                     "fine and this launch path is not the one it used)")
        return Point(target_n, n, run.elapsed_ms, "runtime_error", note)
    return Point(target_n, n, run.elapsed_ms, "ok")


def measure_solution(problem, cmd, limit_ms=None, points=DEFAULT_POINTS, full=False,
                     wrap=None, ran_ok=False):
    """Run the candidate alone at increasing sizes and decide what the timings imply."""
    limit = int(limit_ms or problem.time_limit_ms)
    n_max = int(problem.limits.get("n", {}).get("max", 0) or 0)
    n_min = int(problem.limits.get("n", {}).get("min", 1) or 1)
    result = TimingResult(limit_ms=limit, n_max=n_max, n_min=n_min, full=full)

    if n_max < MIN_MEANINGFUL_N:
        result.reason = ("the declared maximum is n = %d, where even a quadratic finishes "
                         "almost at once; measuring it would say nothing" % n_max)
        return result
    if limit <= 0:
        result.reason = "no per-run limit, so there is nothing to measure against"
        return result

    # The floor: the same program on the smallest legal input. Everything below
    # is measured against it, so interpreter start-up does not masquerade as work.
    floor = None
    for tiny in (n_min, max(2, n_min), 8, 32):
        floor = _measure(problem, cmd, tiny, limit, "timing-floor", wrap=wrap,
                         ran_ok=ran_ok)
        if floor.status != "invalid":
            break
    if floor.status == "invalid":
        result.points = [floor]
        result.verdict = TIMING_SKIPPED
        result.reason = ("the generator could not produce any small legal input to "
                         "measure start-up against (%s)" % floor.note)
        return result
    if floor.status == "timeout":
        result.points = [floor]
        result.worst = floor
        result.verdict = TIMING_MEASURED
        result.reason = ("it did not finish the smallest legal input (n = %d) inside the "
                         "%d ms limit - that is not slowness, it is a run that does not "
                         "end" % (floor.n, limit))
        return result
    if floor.status != "ok":
        result.points = [floor]
        result.verdict = TIMING_INCOMPLETE
        result.worst = floor
        result.reason = "it failed on the smallest legal input: %s" % floor.note
        return result
    result.floor_ms = floor.elapsed_ms

    sizes = _ladder(n_max, n_min, max(2, points))
    for index, target in enumerate(sizes):
        # wrap=wrap matters: without it this point runs the program on the host,
        # while the search and the floor above ran it inside the jail. A binary
        # built by a Linux jail is not a Windows program, and the host says so
        # (error 216) at the first point, every run.
        point = _measure(problem, cmd, target, limit, "timing-%d" % index, wrap=wrap,
                         ran_ok=ran_ok)
        result.points.append(point)

        if point.status in ("timeout", "output_limit", "runtime_error", "invalid"):
            result.worst = point
            if point.status == "invalid":
                result.verdict = TIMING_SKIPPED
                result.reason = ("the generator could not produce a legal input at n = %d "
                                 "(%s), so the large sizes could not be measured"
                                 % (point.n, point.note))
            elif point.status == "runtime_error":
                result.verdict = TIMING_INCOMPLETE
                result.reason = "it exited non-zero at n = %d: %s" % (point.n, point.note)
            elif point.status == "output_limit":
                result.verdict = TIMING_INCOMPLETE
                result.reason = "it flooded stdout at n = %d" % point.n
            else:
                result.verdict = TIMING_MEASURED
            return result

        if point.n >= n_max:
            break

        result.fit = _fit(result.points, result.floor_ms)
        stop = _should_predict(result, limit, n_max, full)
        if stop:
            result.stopped_early = stop
            break

    result.fit = _fit(result.points, result.floor_ms)
    if result.fit is not None:
        result.predicted_ms = result.fit.at(n_max)

    if result.verdict == TIMING_MEASURED or result.verdict == TIMING_INCOMPLETE:
        return result

    if result.stopped_early:
        result.verdict = TIMING_PREDICTED
        return result

    last = result.points[-1] if result.points else None
    if last is not None and last.completed and last.n >= n_max:
        result.verdict = TIMING_FINE
        return result

    if last is not None and last.completed:
        result.verdict = TIMING_SKIPPED
        result.reason = ("the ladder stopped at n = %d, below the declared maximum of %d, "
                         "without ever exceeding the limit" % (last.n, n_max))
        return result

    result.verdict = TIMING_SKIPPED
    result.reason = "no usable measurements"
    return result


def _should_predict(result, limit, n_max, full):
    """Return a reason string when the fit is strong enough to skip the maximum."""
    if full:
        return ""
    fit = result.fit
    if fit is None or len(fit.used) < PREDICT_MIN_POINTS:
        return ""
    if fit.used[-1][0] < n_max / 64.0:
        return ""
    if fit.exponent < PREDICT_MIN_EXPONENT:
        return ""
    pairwise = fit.pairwise
    if pairwise is None or pairwise < PREDICT_MIN_PAIRWISE:
        return ""
    predicted = fit.at(n_max)
    if predicted < PREDICT_MIN_RATIO * limit:
        return ""
    result.predicted_ms = predicted
    return ("the fit puts n = %d at about %s, %sx the limit, so the run at the declared "
            "maximum was skipped" % (n_max, _duration(predicted), _ratio(predicted, limit)))


def _duration(ms):
    if ms < 1000:
        return "%d ms" % round(ms)
    seconds = ms / 1000.0
    if seconds < 90:
        return "%.1f s" % seconds
    minutes = seconds / 60.0
    if minutes < 90:
        return "%.0f min" % minutes
    hours = minutes / 60.0
    if hours < 48:
        return "%.1f h" % hours
    return "%.1f days" % (hours / 24.0)


def _ratio(predicted, limit):
    value = predicted / max(1, limit)
    if value < 10:
        return "%.1f" % value
    return "%.0f" % value
