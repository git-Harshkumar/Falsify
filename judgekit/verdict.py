"""Every verdict this tool can print, and the exit code that goes with it.

A verdict and its exit code are one decision, so they live in one table. Three
milestones were built one after another and each grew its own copy of this
mapping; nothing outside this file may invent either half again.

Exit codes, once, for the whole tool:

    0   a pass: no counterexample found, assets accepted, timing fine or skipped
    1   a counterexample was found. Only the search produces this
    2   bad invocation: a path that is not a problem, a missing solution file
    3   refused: the model never produced a usable suite, nothing was written
    4   timing: measured or predicted over the per-run limit
    5   timing: the run did not complete, so there was nothing to time; also a run
        that hit the wall-clock budget the API sets (it did not finish either)
"""

from __future__ import annotations

EXIT_OK = 0
EXIT_WRONG = 1
EXIT_USAGE = 2
EXIT_REFUSED = 3
EXIT_TOO_SLOW = 4
EXIT_INCOMPLETE = 5

# What the search can find. These are the four ways a candidate solution fails.
WRONG_ANSWER = "wrong_answer"
RUNTIME_ERROR = "runtime_error"
TIME_LIMIT = "timeout"
OUTPUT_LIMIT = "output_limit"
NO_COUNTEREXAMPLE = "pass"

# What the timing stage can find. None of these is a wrong-answer verdict.
TIMING_FINE = "fine"
TIMING_MEASURED = "measured"
TIMING_PREDICTED = "predicted"
TIMING_INCOMPLETE = "crash"
TIMING_SKIPPED = "skipped"

TEXT = {
    WRONG_ANSWER: "WRONG ANSWER",
    RUNTIME_ERROR: "RUNTIME ERROR",
    TIME_LIMIT: "TIME LIMIT EXCEEDED",
    OUTPUT_LIMIT: "OUTPUT LIMIT EXCEEDED",
}


def kind_text(kind):
    """The words printed above the counterexample."""
    return TEXT.get(kind, "FAILED")


def timing_exit(verdict):
    """0 fine or skipped, 4 too slow, 5 did not complete. Never 1."""
    if verdict in (TIMING_MEASURED, TIMING_PREDICTED):
        return EXIT_TOO_SLOW
    if verdict == TIMING_INCOMPLETE:
        return EXIT_INCOMPLETE
    return EXIT_OK
