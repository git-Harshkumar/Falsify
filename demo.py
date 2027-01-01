#!/usr/bin/env python3
"""One demo: the whole tool, end to end, and then the four regression suites.

    python demo.py              the story, then every suite (51 scenarios)
    python demo.py --suite story   only the story (5 acts)
    python demo.py --suite 1       only the correctness suite (7)
    python demo.py --suite 2       only the generated-assets suite (15)
    python demo.py --suite 3       only the timing suite (11)
    python demo.py --suite 4       only the submission-shape suite (13)

Every scenario runs the real CLI in a subprocess and checks the exit code and the
words it printed, so this is an acceptance test and not a transcript. The only
thing faked anywhere is the model: the stub provider replays recorded replies,
which is what lets the whole thing run with no key and no spend.

Prints each run as it happens, writes all of it to demo-transcript.txt, and
exits 0 only if every scenario behaved as expected.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = Path(tempfile.mkdtemp(prefix="judge-demo-"))
BAR = "=" * 72


def _p(*parts):
    return str(WORK.joinpath(*parts))


# ------------------------------------------------------------------ the story
# A problem statement goes in; a checked suite comes out; that suite convicts a
# wrong solution with the smallest input that does it, clears a correct one, and
# the timing stage catches a solution the correctness search cannot see. The last
# act is the refusal, which is why any of the rest can be trusted.
STORY = [
    {
        "title": "1. a statement and its samples go in, a checked suite comes out",
        "args": ["assets", "specs/pair_sum", "--out", _p("story", "pair_sum"),
                 "--stub", "stubs/pair_sum"],
        "exit": 0,
        "expect": ["attempt 1/3", "sample 1 answered by brute.py",
                   "self-check: 23/23 passed", "accepted on attempt 1",
                   "model notes:", "assets written to"],
    },
    {
        "title": "2. that suite convicts the wrong solution, on the smallest input that does it",
        "args": ["check", _p("story", "pair_sum"), "--solution", "solutions/pair_sum_dups.py"],
        "exit": 1,
        # The minimiser is free to find a different equally small input, and it did: this
        # asserted one exact counterexample and rotted the moment the search changed. What
        # the demo is actually about is that a counterexample is found, minimised, and
        # explained - so assert that, not one particular set of tokens.
        "expect": ["VERDICT: WRONG ANSWER", "smallest input that still breaks it:",
                   "minimised:", "expected: ", "got     : ", "what it disproves",
                   "Pairs that sum to k"],
    },
    {
        "title": "3. and leaves a correct solution alone, timing it at the declared maximum",
        "args": ["check", _p("story", "pair_sum"), "--solution", "solutions/pair_sum_correct.py"],
        "exit": 0,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND", "oracle-checked every one",
                   "timing stage", "TIMING OK", "Not accused of anything"],
    },
    {
        "title": "4. the case the search cannot see: correct, and too slow",
        "args": ["check", _p("story", "pair_sum"), "--solution", "solutions/pair_sum_quadratic.py"],
        "exit": 4,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND", "TOO SLOW (MEASURED)",
                   "KILLED at the 2000 ms limit", "not a wrong-answer verdict"],
    },
    {
        "title": "5. when the model's brute force is wrong, it refuses instead of guessing",
        "args": ["assets", "specs/pair_sum", "--out", _p("story", "refused"),
                 "--stub", "stubs/broken_brute"],
        "exit": 3,
        "expect": ["REFUSED: no usable test suite", "attempt 3: 1 of 21 checks failed",
                   "Nothing was written to a problem folder", "kept     :"],
        "absent": _p("story", "refused"),
    },
]

# ---------------------------------------------------- suite 1: the correctness
SUITE_1 = [
    {
        "title": "1. WRONG on duplicates: two-pointer that steps both pointers on a match",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_dups.py"],
        "exit": 1,
        # Which counterexample the search finds first is not the point of this scenario,
        # and pinning the explanation text to one of them rots as soon as the search does.
        "expect": ["VERDICT: WRONG ANSWER", "smallest input that still breaks it:",
                   "what it disproves"],
    },
    {
        "title": "2. the reproduce command the report printed actually reproduces it",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_dups.py",
                 "--only-input", "counterexample.txt"],
        "exit": 1,
        "expect": ["WRONG ANSWER"],
    },
    {
        "title": "3. WRONG on large values: C++ solution with a 32-bit sum",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_overflow.cpp"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "extreme_values", "2147483647"],
    },
    {
        "title": "4. CORRECT solution: must not be accused of anything",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_correct.py"],
        "exit": 0,
        # The exact number of generated tests is the search's business, not the demo's.
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND",
                   "generated tests, oracle-checked every one of them"],
    },
    {
        "title": "5. the validator earning its keep: same correct solution, broken generator",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_correct.py",
                 "--gen", "problems/pair_sum/gen_broken.py"],
        "exit": 0,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND", "rejected by the validator",
                   "input(s) were rejected by the validator and never used"],
    },
    {
        "title": "6. WRONG on all-negative input: accumulator seeded at 0",
        "args": ["check", "problems/max_subarray", "--solution", "solutions/max_subarray_neg.py"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "expected: -1"],
    },
    {
        "title": "7. WRONG across test cases: set created once, never reset",
        "args": ["check", "problems/count_distinct", "--solution", "solutions/count_distinct_state.py"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "expected: 1 1"],
    },
]

# ------------------------------------------------- suite 2: generated assets
SUITE_2 = [
    {
        "title": "1. statement + samples in, a checked suite out (pairs with sum k)",
        "args": ["assets", "specs/pair_sum", "--out", _p("m2", "pair_sum"),
                 "--stub", "stubs/pair_sum"],
        "exit": 0,
        "expect": ["self-check: 23/23 passed", "accepted on attempt 1",
                   "model notes:", "assets written to"],
    },
    {
        "title": "2. that suite catches the duplicate bug, and minimises it",
        "args": ["check", _p("m2", "pair_sum"), "--solution", "solutions/pair_sum_dups.py"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "smallest input that still breaks it:",
                   "minimised:", "expected: ", "got     : ", "what it disproves",
                   "Pairs that sum to k"],
    },
    {
        "title": "3. and leaves a correct solution alone",
        "args": ["check", _p("m2", "pair_sum"), "--solution", "solutions/pair_sum_correct.py"],
        "exit": 0,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND", "oracle-checked every one"],
    },
    {
        "title": "4a. second problem, assets written from its statement (maximum subarray)",
        "args": ["assets", "specs/max_subarray", "--out", _p("m2", "max_subarray"),
                 "--stub", "stubs/max_subarray"],
        "exit": 0,
        "expect": ["search plan", "oracle  : brute.py"],
    },
    {
        "title": "4b. Kadane seeded at 0 is caught on an all-negative input",
        "args": ["check", _p("m2", "max_subarray"), "--solution", "solutions/max_subarray_neg.py"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "expected: -1", "got     : 0"],
    },
    {
        "title": "5a. third problem, multi-test input, so the model also wrote shrink.py",
        "args": ["assets", "specs/count_distinct", "--out", _p("m2", "count_distinct"),
                 "--stub", "stubs/count_distinct"],
        "exit": 0,
        "expect": ["multi_case", "1 <= t <= 10000"],
    },
    {
        "title": "5b. per-case state that is never reset is caught and minimised to two cases",
        "args": ["check", _p("m2", "count_distinct"),
                 "--solution", "solutions/count_distinct_state.py"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "expected: 1 1", "got     : 1 2"],
    },
    {
        "title": "6. a brute force that misses a sample is retried, then accepted when fixed",
        "args": ["assets", "specs/pair_sum", "--out", _p("m2", "recovered"),
                 "--stub", "stubs/broken_then_fixed"],
        "exit": 0,
        "expect": ["attempt 1/3", "FAILED sample 2 answered by brute.py",
                   "brute.py disagrees with the official sample",
                   "expected : 2", "attempt 2/3",
                   "accepted on attempt 2"],
    },
    {
        "title": "7. the same mistake three times: refuse, and write nothing",
        "args": ["assets", "specs/pair_sum", "--out", _p("m2", "refused"),
                 "--stub", "stubs/broken_brute"],
        "exit": 3,
        "expect": ["REFUSED: no usable test suite", "attempt 3: 1 of 21 checks failed",
                   "Nothing was written to a problem folder", "kept     :"],
        "absent": _p("m2", "refused"),
    },
    {
        "title": "7b. a count then pairs of nodes: the suite is accepted, and says what binds it",
        "args": ["assets", "specs/star_graph", "--out", _p("m2", "star_graph"),
                 "--stub", "stubs/star_graph"],
        "exit": 0,
        "expect": ["meta.json's format binds every official sample: token 0 = the count, "
                   "rows of 2 from token 1 to the end",
                   "self-check: 18/18 passed", "accepted on attempt 1"],
    },
    {
        "title": "7c. a reply with no format at all is refused by name, before its code runs",
        "args": ["assets", "specs/star_graph", "--out", _p("m2", "no_format"),
                 "--stub", "stubs/star_graph_noformat", "--attempts", "1"],
        "exit": 3,
        "expect": ["meta.format is missing", "Nothing was written to a problem folder"],
        "absent": _p("m2", "no_format"),
    },
    {
        "title": "7d. a format that leaves tokens over is refused, with the arithmetic",
        "args": ["assets", "specs/star_graph", "--out", _p("m2", "bad_format"),
                 "--stub", "stubs/star_graph_badformat"],
        "exit": 3,
        "expect": ["FAILED meta.json's format binds every official sample",
                   "2 token(s) after the last one the format uses",
                   "1 of 18 checks failed"],
        "absent": _p("m2", "bad_format"),
    },
    {
        "title": "8. a reply that is prose, not JSON, is rejected without a traceback",
        "args": ["assets", "specs/pair_sum", "--out", _p("m2", "bad_json"),
                 "--stub", "stubs/malformed_json", "--attempts", "1"],
        "exit": 3,
        "expect": ["the reply is not JSON", "it began: Sure! Here are the three files"],
    },
    {
        "title": "9. a reply with no brute_py at all is rejected by name",
        "args": ["assets", "specs/pair_sum", "--out", _p("m2", "no_brute"),
                 "--stub", "stubs/missing_brute", "--attempts", "1"],
        "exit": 3,
        "expect": ["the reply is missing brute_py"],
    },
    {
        "title": "10. code that will not parse is rejected before anything runs",
        "args": ["assets", "specs/pair_sum", "--out", _p("m2", "bad_syntax"),
                 "--stub", "stubs/syntax_error", "--attempts", "1"],
        "exit": 3,
        "expect": ["gen_py does not compile: SyntaxError at line 7"],
    },
    {
        "title": "11. impossible constraints are rejected before anything runs",
        "args": ["assets", "specs/pair_sum", "--out", _p("m2", "bad_meta"),
                 "--stub", "stubs/bad_meta", "--attempts", "1"],
        "exit": 3,
        "expect": ["meta.limits.n has min 10 > max 5"],
    },
    {
        "title": "12. one command: statement in, counterexample out",
        "args": ["check", "specs/pair_sum", "--assets-out", _p("m2", "one_shot"),
                 "--stub", "stubs/pair_sum", "--solution", "solutions/pair_sum_dups.py"],
        "exit": 1,
        "expect": ["accepted on attempt 1", "VERDICT: WRONG ANSWER",
                   "smallest input that still breaks it:"],
    },
]

# ---------------------------------------------------------- suite 3: the timing
SUITE_3 = [
    {
        "title": "1. a correct O(n log n) solution at the declared maximum: passes, not accused",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_correct.py"],
        "exit": 0,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND", "timing stage", "TIMING OK",
                   "the declared maximum (n = 200000)", "Not accused of anything",
                   "no oracle ran here"],
    },
    {
        "title": "2. a correct quadratic: no test can convict it, so the timing stage does",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_quadratic.py"],
        "exit": 4,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND", "TOO SLOW (MEASURED)",
                   "KILLED at the 2000 ms limit", "n^", "not a wrong-answer verdict"],
    },
    {
        "title": "3. a correct cubic: steep growth, so the fit has almost nothing to work with",
        "args": ["timing", "problems/pair_sum", "--solution", "solutions/pair_sum_cubic.py"],
        "exit": 4,
        "expect": ["TOO SLOW (MEASURED)", "growth   :", "n^",
                   "two points: a line through two dots, weak"],
    },
    {
        # The prediction gate needs three usable points in the growth fit, and the
        # two smallest rungs of the ladder sit near the start-up floor. On a quiet
        # machine the fit reads n^1.9 and predicts; on a noisy one the smallest
        # rung is 6 ms of jitter and the fit reads n^1.3, so the maximum gets
        # measured instead. Both are honest outcomes and both exit 4. What must
        # never change is that it is a timing verdict with its evidence attached,
        # and the next scenario pins the prediction's exact wording.
        "title": "4. quadratic in C: too slow, measured or predicted, and never called wrong",
        "args": ["timing", "problems/pair_sum", "--solution", "solutions/pair_sum_count.py"],
        "exit": 4,
        "expect": ["TOO SLOW ("],
        "expect_any": [["inside the declared maximum of 200000",
                        "This is a prediction, not a measurement"]],
    },
    {
        "title": "4b. the prediction's own wording, rendered from a predicted result",
        "raw": ["-c", "import sys; sys.path.insert(0,'.');"
                      "from judgekit.timing import TimingResult, Point, Fit, TIMING_PREDICTED;"
                      "from judgekit import report;"
                      "r=TimingResult(verdict=TIMING_PREDICTED, limit_ms=2000, n_max=200000,"
                      "floor_ms=11, points=[Point(776,776,26,'ok'),Point(3104,3104,252,'ok')],"
                      "fit=Fit(1.98,1e-9,[(776,15),(3104,241)]), predicted_ms=240000.0,"
                      "stopped_early='the fit puts n = 200000 at about 4.0 min');"
                      "print(report.timing_block(r, None))"],
        "exit": 0,
        "expect": ["TOO SLOW (PREDICTED)", "This is a prediction, not a measurement",
                   "--timing-full", "growth   :"],
    },
    {
        "title": "5. the same solution with --timing-full: the prediction gets measured",
        "args": ["timing", "problems/pair_sum", "--solution", "solutions/pair_sum_count.py",
                 "--full"],
        "exit": 4,
        "expect": ["TOO SLOW (MEASURED)", "input of n = 200000, inside the declared maximum"],
    },
    {
        "title": "6. a solution that never terminates: killed at the limit, and says so",
        "args": ["timing", "problems/pair_sum", "--solution", "solutions/pair_sum_hang.py"],
        "exit": 4,
        "expect": ["TOO SLOW (MEASURED)", "KILLED at the 2000 ms limit",
                   "it is a run that does not end"],
        "orphan": "solutions/pair_sum_hang.py",
    },
    {
        "title": "7. a problem whose maximum n is tiny: the stage is skipped, with a reason",
        "args": ["timing", "problems/tiny_pairs", "--solution", "solutions/pair_sum_quadratic.py"],
        "exit": 0,
        "expect": ["TIMING NOT MEASURED", "the declared maximum is n = 300",
                   "measuring it would say nothing"],
    },
    {
        "title": "8. a wrong solution is still wrong: timing does not get a say",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_dups.py"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "smallest input that still breaks it:"],
        "absent_text": ["timing stage", "TIMING OK"],
    },
    {
        "title": "9. the machine-readable verdict, so this can be driven from a script",
        "args": ["timing", "problems/pair_sum", "--solution", "solutions/pair_sum_quadratic.py",
                 "--json"],
        "exit": 4,
        "expect": ['"verdict": "measured"', '"too_slow": true', '"n_max": 200000',
                   '"status": "timeout"'],
    },
    {
        "title": "10. --no-timing leaves the stage out entirely",
        "args": ["check", "problems/pair_sum", "--solution", "solutions/pair_sum_correct.py",
                 "--no-timing"],
        "exit": 0,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND"],
        "absent_text": ["timing stage"],
    },
]

# ------------------------------------------- suite 4: the submission adapter
# What a student pastes is the LeetCode shape: a class with a method, no main.
# These scenarios are the proof that the wrapper runs their own code - the wrong
# ones are still convicted, the correct ones are still cleared, and the shapes
# that cannot be read from an input are refused by name instead of guessed at.
SUITE_4 = [
    {
        "title": "1. a real LeetCode submission, class only, unmodified: the same counterexample as the hand-written wrapper",
        "args": ["check", "problems/kth_distinct",
                 "--solution", "solutions/kth_distinct_class_only.cpp", "--no-timing"],
        "exit": 1,
        "expect": ["entry   : no main() in the file - generated a wrapper around "
                   "Solution::kthDistinct",
                   "wrapper : reads stdin as token 0 = the count, token 1 -> k, "
                   "n values from token 2 -> arr",
                   "VERDICT: WRONG ANSWER", "2 1 qszd tioc",
                   "expected: qszd", "got     : tioc"],
    },
    {
        "title": "2. the same logic with a main he wrote by hand: untouched, same counterexample, no wrapper",
        "args": ["check", "problems/kth_distinct",
                 "--solution", "solutions/kth_distinct_hashmap.cpp", "--no-timing"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "2 1 qszd tioc", "expected: qszd"],
        "absent_text": ["generated a wrapper"],
    },
    {
        "title": "3. a correct class-only C++ solution is cleared, not accused",
        "args": ["check", "problems/kth_distinct",
                 "--solution", "solutions/kth_distinct_fixed_class_only.cpp", "--no-timing"],
        "exit": 0,
        "expect": ["generated a wrapper around Solution::kthDistinct",
                   "VERDICT: NO COUNTEREXAMPLE FOUND"],
    },
    {
        "title": "4. a Python class-only submission, wrong the same way: convicted, so the wrapper really ran it",
        "args": ["check", "problems/kth_distinct",
                 "--solution", "solutions/kth_distinct_class_only_wrong.py", "--no-timing"],
        "exit": 1,
        "expect": ["generated a wrapper around Solution.kthDistinct",
                   "VERDICT: WRONG ANSWER", "expected:", "got     :"],
    },
    {
        "title": "5. a plain Python script is still run exactly as it is",
        "args": ["check", "problems/kth_distinct",
                 "--solution", "solutions/kth_distinct_correct.py", "--no-timing"],
        "exit": 0,
        "expect": ["VERDICT: NO COUNTEREXAMPLE FOUND"],
        "absent_text": ["generated a wrapper"],
    },
    {
        "title": "6. no type annotations: it prints which convention it used instead of guessing quietly",
        "args": ["check", "problems/kth_distinct",
                 "--solution", "solutions/kth_distinct_class_only_unannotated.py",
                 "--no-timing"],
        "exit": 0,
        "expect": ["no type annotation on", "`arr` is read as the list",
                   "annotate them to remove the guess"],
    },
    {
        "title": "7. a TreeNode parameter cannot be built from tokens: refused by name, no traceback",
        "args": ["check", "problems/max_subarray",
                 "--solution", "solutions/tree_node_class_only.cpp"],
        "exit": 2,
        "expect": ["error:", "TreeNode*", "Supported:"],
    },
    {
        "title": "8. several test cases in one input: the wrapper reads each case and calls "
                 "the method once per case",
        "args": ["check", "problems/count_distinct",
                 "--solution", "solutions/count_distinct_class_only.py"],
        "exit": 0,
        "expect": ["generated a wrapper around Solution.distinctCounts",
                   "token 0 = the number of cases",
                   "one call per case, one answer per line",
                   "multi_case",
                   "VERDICT: NO COUNTEREXAMPLE FOUND"],
    },
    {
        "title": "9. a nested vector: rows and columns come from the input, then the cells",
        "args": ["check", "problems/row_sums", "--solution", "solutions/row_sums_class_only.cpp",
                 "--no-timing"],
        "exit": 0,
        "expect": ["generated a wrapper around Solution::rowSums",
                   "tokens 0 and 1 = rows and columns",
                   "VERDICT: NO COUNTEREXAMPLE FOUND"],
    },
    {
        "title": "10. the same shape with an int accumulator: a row sum overflows, and that is a finding",
        "args": ["check", "problems/row_sums",
                 "--solution", "solutions/row_sums_class_only_overflow.cpp",
                 "--no-timing", "--no-minimise"],
        "exit": 1,
        "expect": ["VERDICT: WRONG ANSWER", "max_n"],
    },
    {
        "title": "11. the same matrix problem in Python, annotated: same wrapper, other language",
        "args": ["check", "problems/row_sums", "--solution", "solutions/row_sums_class_only.py",
                 "--no-timing"],
        "exit": 0,
        "expect": ["generated a wrapper around Solution.rowSums",
                   "VERDICT: NO COUNTEREXAMPLE FOUND"],
    },
    {
        "title": "12. a count then pairs of nodes: the wrapper fills vector<vector<int>> and "
                 "convicts the wrong centre",
        "args": ["check", "problems/star_graph",
                 "--solution", "solutions/star_graph_class_only_wrong.cpp", "--no-timing"],
        "exit": 1,
        "expect": ["generated a wrapper around Solution::findCenter",
                   "rows of 2 value(s) from token 1 to the end",
                   "VERDICT: WRONG ANSWER", "expected: 1", "got     : 3"],
    },
    {
        "title": "13. and clears the right one",
        "args": ["check", "problems/star_graph",
                 "--solution", "solutions/star_graph_class_only_correct.cpp", "--no-timing"],
        "exit": 0,
        "expect": ["generated a wrapper around Solution::findCenter",
                   "VERDICT: NO COUNTEREXAMPLE FOUND"],
    },
]

SUITES = {"story": STORY, "1": SUITE_1, "2": SUITE_2, "3": SUITE_3, "4": SUITE_4}


def _orphans(needle):
    """Processes still running the solution after the run was killed."""
    try:
        listing = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True)
    except OSError:
        return []
    return [line for line in listing.stdout.splitlines()
            if needle in line and "ps -eo" not in line]


def run_suite(name, scenarios, transcript):
    failures = 0
    for scenario in scenarios:
        if scenario.get("raw"):
            command = [sys.executable] + scenario["raw"]
            shown = "python " + " ".join(scenario["raw"])
        else:
            command = [sys.executable, "judge.py"] + scenario["args"]
            shown = "python " + " ".join(["judge.py"] + scenario["args"])
        header = "\n".join([BAR, scenario["title"], "  $ " + shown, BAR])

        proc = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True)
        output = proc.stdout + (("\n[stderr]\n" + proc.stderr) if proc.stderr.strip() else "")

        problems = []
        if proc.returncode != scenario["exit"]:
            problems.append("exit %d, expected %d" % (proc.returncode, scenario["exit"]))
        for needle in scenario["expect"]:
            if needle not in output:
                problems.append("missing from output: %r" % needle)
        for group in scenario.get("expect_any", []):
            if not any(needle in output for needle in group):
                problems.append("none of %r is in the output" % (group,))
        for needle in scenario.get("absent_text", []):
            if needle in output:
                problems.append("should not be in the output: %r" % needle)
        if "Traceback (most recent call last)" in output:
            problems.append("it crashed with a traceback")
        absent = scenario.get("absent")
        if absent and Path(absent).exists():
            problems.append("it wrote %s anyway" % absent)
        orphan = scenario.get("orphan")
        if orphan:
            left = _orphans(orphan)
            if left:
                problems.append("left %d process(es) behind: %s"
                                % (len(left), left[0].strip()[:120]))

        verdict = "OK" if not problems else "MISMATCH"
        if problems:
            failures += 1

        block = "\n".join([header, output.rstrip(),
                           "  -> %s (exit %d)" % (verdict, proc.returncode)])
        print(block)
        for problem in problems:
            print("     ! " + problem)
        transcript.append(block)
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the demo and the acceptance suites.")
    parser.add_argument("--suite", default="all",
                        choices=("all", "story", "1", "2", "3", "4"),
                        help="which part to run (default: all)")
    args = parser.parse_args(argv)

    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    names = list(SUITES) if args.suite == "all" else [args.suite]
    transcript = []
    failures = 0
    total = 0
    for name in names:
        scenarios = SUITES[name]
        label = "the story" if name == "story" else "suite %s" % name
        intro = "\n".join([BAR, "DEMO: %s  (%d scenarios)" % (label, len(scenarios)), BAR])
        print(intro)
        transcript.append(intro)
        failures += run_suite(name, scenarios, transcript)
        total += len(scenarios)

    summary = "\n".join([BAR, "%d/%d scenarios behaved as expected" % (total - failures, total),
                         BAR])
    print("\n" + summary)
    transcript.append(summary)

    out_path = ROOT / "demo-transcript.txt"
    out_path.write_text("\n\n".join(transcript) + "\n", encoding="utf-8")
    print("full transcript: %s" % out_path)
    shutil.rmtree(WORK, ignore_errors=True)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
