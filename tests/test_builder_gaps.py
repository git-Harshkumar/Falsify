"""The shapes the builder could not express, and why each one now can.

Three problems were recorded as skips for every structural shape, and two of them also for
every declared-bound input. Each was a different cause:

  kth_distinct  a_i reads as 1..5 (an index range) and the folder has no samples, so the
                builder wrote numbers while the validator wanted lowercase words
  star_graph    "n nodes, then n-1 edges": the row count was the node count, and the cells
                were generic pairs, so no input was a star
  row_sums      200000 x 200000 is 4e10 tokens; the builder refused instead of building the
                largest probe that fits

The declared-bound builder had the same two faults, plus one of its own: it filled every
value with the declared minimum, and a statement can forbid its own minimum ("digits does
not contain any leading zeros" with a_i from 0). That is the Plus One case below.
"""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import contract, inputformat, shapes    # noqa: E402
from judgekit.problem import Problem               # noqa: E402

PLUS_ONE_META = {
    "name": "Plus One",
    "time_limit_ms": 2000,
    "oracle_time_limit_ms": 8000,
    "oracle_max_n": 100,
    "answer": {"check": "tokens"},
    "limits": {"n": {"min": 1, "max": 100}, "a_i": {"min": 0, "max": 9}},
    "format": {"count_token": 0, "list_start": 1},
}

PLUS_ONE_VALIDATOR = '''import sys

tokens = sys.stdin.read().split()
if not tokens:
    print("invalid: empty", file=sys.stderr); raise SystemExit(1)
try:
    n = int(tokens[0]); digits = [int(x) for x in tokens[1:]]
except ValueError:
    print("invalid: not integers", file=sys.stderr); raise SystemExit(1)
if not (1 <= n <= 100) or len(digits) != n:
    print("invalid: n does not match the digits", file=sys.stderr); raise SystemExit(1)
if not all(0 <= d <= 9 for d in digits):
    print("invalid: digit out of range", file=sys.stderr); raise SystemExit(1)
if digits[0] == 0:
    print("invalid: leading zero", file=sys.stderr); raise SystemExit(1)
'''

PLUS_ONE_GEN = '''import argparse, random

ap = argparse.ArgumentParser()
ap.add_argument("--shape", required=True)
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--n-cap", type=int, default=100)
a = ap.parse_args(); rnd = random.Random(a.seed)
n = 1 if a.shape == "min_n" else min(a.n_cap, 100)
digits = [rnd.randint(0, 9) for _ in range(n)]
digits[0] = digits[0] or 1
print(n); print(" ".join(str(d) for d in digits))
'''

PLUS_ONE_BRUTE = '''import sys

t = sys.stdin.read().split()
digits = [int(x) for x in t[1:1 + int(t[0])]]
i = len(digits) - 1
while i >= 0 and digits[i] == 9:
    digits[i] = 0
    i -= 1
if i < 0:
    digits = [1] + digits
else:
    digits[i] += 1
print(" ".join(str(d) for d in digits))
'''


def _problem(name, tmp):
    return Problem(ROOT / "problems" / name, tmp)


class StructuralGapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="builder-gaps-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_every_structural_shape_is_built_and_accepted(self):
        for name in ("kth_distinct", "star_graph", "row_sums"):
            problem = _problem(name, self.tmp / name)
            for shape in shapes.STRUCTURAL:
                try:
                    text, label = shapes.build(problem, shape)
                except shapes.CannotBuild as exc:
                    self.fail("%s %s: %s" % (name, shape, exc))
                valid, why = problem.validate(text)
                self.assertTrue(valid, "%s %s: %s\n%s" % (name, shape, why, text[:200]))
                self.assertTrue(label)

    def test_row_sums_is_capped_rather_than_refused(self):
        problem = _problem("row_sums", self.tmp / "row_sums")
        text, label = shapes.build(problem, "max_n")
        self.assertIn("capped", label)
        self.assertLessEqual(len(text.split()), shapes.MAX_TOKENS + 2,
                             "the probe carries more than the ceiling: %d tokens" % len(text.split()))
        self.assertGreater(len(text.split()), 1000, "the probe is too small to be worth running")

    def test_star_graph_builds_a_real_star(self):
        problem = _problem("star_graph", self.tmp / "star_graph")
        text, _label = shapes.build(problem, "min_n")
        tokens = [int(t) for t in text.split()]
        n = tokens[0]
        edges = tokens[1:]
        self.assertEqual(len(edges), 2 * (n - 1))
        degree = {}
        for index in range(0, len(edges), 2):
            for node in (edges[index], edges[index + 1]):
                degree[node] = degree.get(node, 0) + 1
        centres = [node for node, count in degree.items() if count == n - 1]
        self.assertEqual(len(centres), 1, "not a star: degrees %s" % degree)


class DeclaredBoundsGapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bounds-gaps-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_the_two_problems_that_built_nothing_at_the_bounds_now_build(self):
        for name in ("kth_distinct", "star_graph"):
            problem = _problem(name, self.tmp / name)
            built = [(label, text) for label, text, _why in shapes.bounds_inputs(problem)
                     if text]
            self.assertTrue(built, "%s still builds nothing at its declared bounds" % name)
            for label, text in built:
                valid, why = problem.validate(text)
                self.assertTrue(valid, "%s %s: %s" % (name, label, why))

    def test_a_statement_that_forbids_its_own_minimum_still_gets_a_bounds_input(self):
        spec = self.tmp / "plus_one"
        (spec / "samples").mkdir(parents=True)
        (spec / "meta.json").write_text(json.dumps(PLUS_ONE_META, indent=2), encoding="utf-8")
        (spec / "validator.py").write_text(PLUS_ONE_VALIDATOR, encoding="utf-8")
        (spec / "gen.py").write_text(PLUS_ONE_GEN, encoding="utf-8")
        (spec / "brute.py").write_text(PLUS_ONE_BRUTE, encoding="utf-8")
        (spec / "samples" / "01.in").write_text("3\n1 2 3\n", encoding="utf-8")
        (spec / "samples" / "01.out").write_text("1 2 4\n", encoding="utf-8")
        problem = Problem(spec, self.tmp / "run")
        built = [(label, text) for label, text, _why in shapes.bounds_inputs(problem)
                 if text]
        self.assertTrue(built, "Plus One builds nothing at its declared bounds: %s"
                        % shapes.bounds_inputs(problem))
        for label, text in built:
            first = int(text.split()[1])
            self.assertNotEqual(first, 0, "a leading zero got through on %s" % label)
            valid, why = problem.validate(text)
            self.assertTrue(valid, "%s: %s" % (label, why))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class PairSumBoundsTest(unittest.TestCase):
    """The declared-bound input for pair_sum used to answer itself.

    Every value sat at the declared minimum (-2e9) and k was the size (200000), so no pair
    could sum to k, the true answer was 0, and any solution that prints 0 passed the input
    that existed to convict it. The scalar now comes from two of the values actually
    written, so the input has an answer worth computing.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pair-bounds-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.problem = Problem(ROOT / "problems" / "pair_sum", self.tmp / "run")

    def test_the_bound_input_has_a_nonzero_answer(self):
        import subprocess
        small = [(label, text) for label, text, _why in shapes.bounds_inputs(self.problem)
                 if text and len(text.split()) < 5000]
        self.assertTrue(small, "no bounds input small enough to check with the oracle")
        for label, text in small:
            tokens = text.split()
            n, k = int(tokens[0]), int(tokens[1])
            values = [int(t) for t in tokens[2:2 + n]]
            answer = subprocess.run([sys.executable, str(ROOT / "problems" / "pair_sum"
                                                         / "brute.py")],
                                    input=text, capture_output=True, text=True, timeout=60)
            self.assertEqual(answer.returncode, 0, answer.stderr)
            self.assertNotEqual(answer.stdout.strip(), "0",
                                "%s has a trivially zero answer (k=%d, first values %s)"
                                % (label, k, values[:3]))
            self.assertEqual(k, values[0] + values[1],
                             "%s: k is not taken from the values it is compared against"
                             % label)

    def test_a_solution_wrong_only_past_the_generator_sizes_is_convicted(self):
        # Correct for everything gen.py samples (it samples up to the oracle cap) and wrong
        # one size above it. Before the scalar fix this problem PASSED: the declared-bound
        # input's answer was 0, so printing 0 was right for the wrong reason.
        from judgekit.engine import CheckOptions, run_check
        solution = self.tmp / "cheat.py"
        solution.write_text('''import sys

t = sys.stdin.read().split()
n = int(t[0]); k = int(t[1]); a = [int(x) for x in t[2:2 + n]]
if n >= 400:
    print(0)
    raise SystemExit
seen = {}
total = 0
for v in a:
    total += seen.get(k - v, 0)
    seen[v] = seen.get(v, 0) + 1
print(total)
''', encoding="utf-8")
        result = run_check(self.problem, solution, CheckOptions(max_tests=20, timing=False))
        self.assertEqual(result.verdict, "fail", "the cheat passed the whole suite")
        self.assertEqual((result.detail.get("found_by") or {}).get("shape"), "bounds",
                         "convicted, but not by a declared-bound input: %s"
                         % (result.detail.get("found_by"),))


class MultiCaseLayoutTest(unittest.TestCase):
    """count_distinct's input: t, then for each case its own size and values.

    No static token map can say that, so `cases` says it: n_token and list_start are offsets
    from the start of a case, because a case's position depends on the sizes before it.
    """

    CASES = {"cases": {"t_token": 0, "n_token": 0, "list_start": 1}}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="multi-case-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_the_layout_is_accepted_and_described(self):
        layout = inputformat.validate(self.CASES)
        self.assertEqual(layout["cases"]["list_start"], 1)
        self.assertIn("number of cases", inputformat.describe(self.CASES))

    def test_a_case_must_read_its_size_before_its_values(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.validate({"cases": {"t_token": 0, "n_token": 1, "list_start": 1}})
        self.assertIn("list_start", str(caught.exception))

    def test_it_cannot_be_declared_alongside_another_layout(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.validate({"count_token": 0, "list_start": 1,
                                  "cases": {"t_token": 0, "n_token": 0, "list_start": 1}})
        self.assertIn("cases", str(caught.exception))

    def test_consumes_walks_every_case(self):
        ok, why = inputformat.consumes(self.CASES, "2 5 1 2 3 4 5 3 5 5 5")
        self.assertTrue(ok, why)
        ok, why = inputformat.consumes(self.CASES, "2 5 1 2 3 4 5")
        self.assertFalse(ok)
        self.assertIn("case 2", why)
        ok, why = inputformat.consumes(self.CASES, "1 2 1 2 9 9")
        self.assertFalse(ok)
        self.assertIn("after the last", why)

    def test_count_distinct_builds_every_shape_and_its_declared_bounds(self):
        problem = _problem("count_distinct", self.tmp / "count_distinct")
        self.assertIn("cases", problem.format, "count_distinct's meta lost its cases layout")
        for shape in shapes.STRUCTURAL:
            try:
                text, label = shapes.build(problem, shape)
            except shapes.CannotBuild as exc:
                self.fail("%s: %s" % (shape, exc))
            valid, why = problem.validate(text)
            self.assertTrue(valid, "%s: %s\n%s" % (shape, why, text[:200]))
            self.assertTrue(label)
        built = [(label, text) for label, text, _why in shapes.bounds_inputs(problem)
                 if text]
        self.assertTrue(built, "count_distinct builds nothing at its declared bounds")
        for label, text in built:
            valid, why = problem.validate(text)
            self.assertTrue(valid, "%s: %s" % (label, why))

    def test_a_generated_reply_cannot_declare_cases_yet(self):
        # The builders can write a multi-case layout; the wrapper that fills a pasted
        # method's parameters cannot bind one, so the contract refuses it by name rather
        # than keeping a suite it cannot run a `class Solution` against.
        meta = {"name": "multi", "limits": {"t": {"min": 1, "max": 10},
                                           "n": {"min": 1, "max": 10}},
                "format": {"cases": {"t_token": 0, "n_token": 0, "list_start": 1}}}
        text = json.dumps({"meta": meta, "gen_py": "print(1)\n",
                           "validator_py": "print(1)\n", "brute_py": "print(1)\n"})
        with self.assertRaises(contract.AssetError) as caught:
            contract.parse_reply(text)
        self.assertIn("multi-case", str(caught.exception))
