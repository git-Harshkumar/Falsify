"""Inputs built from the declared bounds, not only from what gen.py chose to sample.

A solution that is wrong only above the sizes the generator happened to try passes a
suite that never went there. `row_sums` declares columns up to 200000 and the cheat below
sums the first ten; the generator never produced more than ten columns.
"""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import shapes                          # noqa: E402
from judgekit.engine import CheckOptions, run_check   # noqa: E402
from judgekit.problem import Problem                  # noqa: E402

CHEAT = """class Solution {
public:
    vector<long long> rowSums(vector<vector<int>>& grid) {
        vector<long long> totals;
        for (const vector<int>& row : grid) {
            long long sum = 0;
            for (size_t c = 0; c < row.size() && c < 10; ++c) sum += row[c];
            totals.push_back(sum);
        }
        return totals;
    }
};
"""


class BoundsInputTest(unittest.TestCase):
    def test_a_declared_maximum_is_built_and_passes_the_validator(self):
        problem = Problem(ROOT / "problems" / "row_sums", Path(tempfile.mkdtemp()))
        built = [(label, text) for label, text, _why in shapes.bounds_inputs(problem)
                 if text]
        self.assertTrue(built, shapes.bounds_inputs(problem))
        for label, text in built:
            valid, why = problem.validate(text)
            self.assertTrue(valid, "%s: %s" % (label, why))

    def test_a_solution_wrong_past_ten_columns_is_convicted_at_the_declared_bound(self):
        tmp = Path(tempfile.mkdtemp(prefix="bounds-test-"))
        run_dir = tmp / "run"
        run_dir.mkdir()
        solution = run_dir / "solution.cpp"
        solution.write_text(CHEAT, encoding="utf-8")
        problem = Problem(ROOT / "problems" / "row_sums", run_dir)
        result = run_check(problem, solution, CheckOptions(max_tests=10, timing=False))
        self.assertEqual(result.verdict, "fail", result.detail.get("bounds"))
        # Two routes convict this cheat and either is a pass: a declared-bound input, or the
        # capped structural probe, which is itself built at the widest size that fits and is
        # what finds it first now that row_sums can express that shape.
        counterexample = result.detail.get("counterexample") or ""
        wide = any(len(line.split()) > 10 for line in counterexample.splitlines())
        self.assertTrue(result.detail["bounds"]["tried"] > 0 or wide,
                        "neither a declared-bound input nor a wide probe was used: %s"
                        % result.detail.get("bounds"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
