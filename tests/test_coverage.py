"""A pass has to say what it never tried.

The audit that started this: star_graph passed with a green "NO COUNTEREXAMPLE FOUND"
and nothing anywhere in the verdict said that not one input at the declared sizes could
be built. A pass over a suite that never reached n = 100000 is a narrower claim than it
looks, and the verdict is where the user reads it.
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

from judgekit import report, shapes                        # noqa: E402
from judgekit.engine import CheckOptions, run_check        # noqa: E402
from judgekit.problem import Problem                       # noqa: E402
from judgekit.search import SearchResult                   # noqa: E402


class CoverageLineTest(unittest.TestCase):
    def test_a_pass_that_built_nothing_at_the_bounds_says_so(self):
        search = SearchResult(bounds_tried=0, bounds_skipped=[
            ("bounds n=100000", "the validator refused it: invalid: n=100000 needs 199998"),
            ("bounds n=99999", "the validator refused it: invalid: n=99999 needs 199996"),
        ], adversarial_tried=41)
        text = report.pass_block(search, 19)
        self.assertIn("what the suite could not express", text)
        self.assertIn("none could be built", text)
        self.assertIn("nothing here tests the sizes", text)
        self.assertIn("bounds n=100000", text)
        self.assertIn("41 answer-preserving rewrites", text)

    def test_a_pass_that_built_every_bound_says_that(self):
        search = SearchResult(bounds_tried=3, adversarial_tried=17)
        text = report.pass_block(search, 25)
        self.assertIn("3 built, every declared maximum among them", text)
        self.assertIn("17 answer-preserving rewrites, none skipped", text)

    def test_no_rewrite_ran_is_not_reported_as_none_skipped(self):
        text = report.pass_block(SearchResult(bounds_tried=1, adversarial_tried=0), 5)
        self.assertIn("none ran", text)
        self.assertNotIn("0 answer-preserving rewrites, none skipped", text)

    def test_one_reason_is_not_repeated_once_per_seed(self):
        why = "the brute force answers it differently, so it is not answer-preserving here"
        search = SearchResult(bounds_tried=1, adversarial_tried=9,
                              adversarial_skipped=[("relabel_nodes", why)] * 16)
        text = report.pass_block(search, 9)
        self.assertEqual(text.count(why), 1, text)

    def test_the_verdict_keeps_the_line_it_always_had(self):
        text = report.pass_block(SearchResult(bounds_tried=1), 5)
        self.assertIn("ran 5 generated tests, oracle-checked every one of them.", text)
        self.assertIn("this is evidence, not proof", text)


class RealProblemCoverageTest(unittest.TestCase):
    def test_a_problem_whose_bounds_cannot_be_built_says_so_in_the_verdict(self):
        # A layout the validator will never accept, whatever the builder writes: the case
        # this line exists for. star_graph used to be it and now builds, so the test carries
        # its own problem rather than pinning a bundled one that keeps getting better.
        tmp = Path(tempfile.mkdtemp(prefix="coverage-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        spec = tmp / "refuser"
        (spec / "samples").mkdir(parents=True)
        (spec / "meta.json").write_text(json.dumps({
            "name": "Refuses everything", "time_limit_ms": 1000,
            "answer": {"check": "tokens"},
            "limits": {"n": {"min": 1, "max": 100000}, "a_i": {"min": 1, "max": 9}},
            "format": {"count_token": 0, "list_start": 1}}, indent=2), encoding="utf-8")
        (spec / "validator.py").write_text(
            'import sys\nprint("invalid: no", file=sys.stderr)\nraise SystemExit(1)\n',
            encoding="utf-8")
        (spec / "gen.py").write_text(
            'import argparse\nap = argparse.ArgumentParser()\n'
            'ap.add_argument("--shape", required=True)\n'
            'ap.add_argument("--seed", type=int, default=0)\n'
            'ap.add_argument("--n-cap", type=int, default=100)\n'
            'ap.parse_args()\nprint(1)\nprint(1)\n', encoding="utf-8")
        (spec / "brute.py").write_text("print(1)\n", encoding="utf-8")
        problem = Problem(spec, tmp / "run")
        skipped = [(label, why) for label, text, why in shapes.bounds_inputs(problem)
                   if not text]
        self.assertTrue(skipped, "the refusing problem built a bounds input")
        text = report.pass_block(SearchResult(bounds_skipped=skipped), 19)
        self.assertIn("none could be built", text)
        self.assertIn("bounds n=100000", text)

    def test_the_detail_carries_the_coverage_the_ui_reads(self):
        tmp = Path(tempfile.mkdtemp(prefix="coverage-run-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        run_dir = tmp / "run"
        run_dir.mkdir()
        problem = Problem(ROOT / "problems" / "max_subarray", run_dir)
        result = run_check(problem, ROOT / "solutions" / "max_subarray_correct.py",
                           CheckOptions(max_tests=5, timing=False))
        self.assertEqual(result.verdict, "pass", result.detail)
        self.assertIn("bounds", result.detail)
        self.assertIn("adversarial", result.detail)
        self.assertGreater(result.detail["bounds"]["tried"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
