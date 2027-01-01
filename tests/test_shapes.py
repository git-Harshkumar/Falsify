"""Edge shapes the harness builds from `format`, and the ones it declines to invent.

A model writing gen.py covers a different edge shape every attempt and forgets the one
it covered before. The layout in meta.json already says where every token goes, so the
structural shapes - smallest, largest, all-equal, ascending, descending - are built
here, and gen.py is left with the random ones.

What this does NOT claim: that every problem's layout can express every shape. A string
array, a star-shaped edge list, or a matrix wider than a probe should carry is skipped
with the reason, and the reason is the point.

    python -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import inputformat, shapes        # noqa: E402
from judgekit.problem import Problem            # noqa: E402


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(prefix="shapes-test-")
        self.addCleanup(self.tmpdir.cleanup)
        self.tmp = Path(self.tmpdir.name)

    def problem(self, name):
        return Problem(ROOT / "problems" / name, self.tmp / ("run-" + name))

    def test_a_numeric_array_gets_every_structural_shape(self):
        problem = self.problem("max_subarray")
        for shape in shapes.STRUCTURAL:
            with self.subTest(shape=shape):
                text, label = shapes.build(problem, shape)
                self.assertTrue(text.strip())
                ok, why = inputformat.consumes(problem.format, text)
                self.assertTrue(ok, why)
                valid, why = problem.validate(text)
                self.assertTrue(valid, why)
                self.assertTrue(label.startswith("n="))

    def test_max_n_stops_at_the_oracle_cap(self):
        problem = self.problem("max_subarray")
        text, _ = shapes.build(problem, "max_n")
        self.assertEqual(len(text.split()), problem.n_cap() + 1)

    def test_a_word_array_is_built_as_words_when_the_validator_says_so(self):
        # kth_distinct declares a_i as 1..5 (an index range) and has no samples, so the
        # builder's first reading of the container is numbers. Its validator wants
        # lowercase words, and the validator is the arbiter.
        problem = self.problem("kth_distinct")
        text, _label = shapes.build(problem, "min_n")
        self.assertTrue(any(not token.lstrip("-").isdigit() for token in text.split()),
                        "no word in the input it built: %s" % text)

    def test_a_validator_that_refuses_every_reading_is_reported_as_such(self):
        import json
        spec = Path(self.tmpdir.name) / "refuser"
        (spec / "samples").mkdir(parents=True)
        (spec / "meta.json").write_text(json.dumps({
            "name": "Refuses everything", "time_limit_ms": 1000,
            "answer": {"check": "tokens"},
            "limits": {"n": {"min": 1, "max": 100}, "a_i": {"min": 1, "max": 9}},
            "format": {"count_token": 0, "list_start": 1}}, indent=2), encoding="utf-8")
        (spec / "validator.py").write_text(
            'import sys\nprint("invalid: no", file=sys.stderr)\nraise SystemExit(1)\n',
            encoding="utf-8")
        (spec / "gen.py").write_text("print(1)\nprint(1)\n", encoding="utf-8")
        (spec / "brute.py").write_text("print(1)\n", encoding="utf-8")
        with self.assertRaises(shapes.CannotBuild) as caught:
            shapes.build(Problem(spec, Path(self.tmpdir.name) / "run"), "min_n")
        self.assertIn("validator refused", str(caught.exception))

    def test_a_shape_that_is_not_structural_is_left_to_gen_py(self):
        with self.assertRaises(shapes.CannotBuild):
            shapes.build(self.problem("max_subarray"), "random_small")

    def test_generate_says_which_side_built_the_input(self):
        problem = self.problem("max_subarray")
        _text, _label, source = problem.generate_with_source("all_equal", 0)
        self.assertEqual(source, "harness")
        _text, _label, source = problem.generate_with_source("random_small", 0)
        self.assertEqual(source, "gen.py")


if __name__ == "__main__":
    unittest.main(verbosity=2)
