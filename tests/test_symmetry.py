"""A pass that only holds in one orientation is not a pass.

The submission that started this always answers `edges[0][0]`. Every generated star graph
wrote the centre first, so it passed 19 checks and the run said NO COUNTEREXAMPLE FOUND.
The fix is an adversarial pass over answer-preserving rewrites of each generated input.
"""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import symmetry                        # noqa: E402
from judgekit.engine import CheckOptions, run_check   # noqa: E402
from judgekit.problem import Problem                  # noqa: E402

HIS_SUBMISSION = """class Solution {
public:
    int findCenter(vector<vector<int>>& edges) {
      if(edges[0][0]==edges[1][0] || edges[0][0]==edges[1][1])return edges[0][0];
      return edges[0][0];
    }
};
"""

CORRECT = (ROOT / "solutions" / "star_graph_class_only_correct.cpp").read_text(
    encoding="utf-8")


class TransformsTest(unittest.TestCase):
    def test_an_edge_list_gets_its_ends_swapped_and_its_rows_reversed(self):
        problem = Problem(ROOT / "problems" / "star_graph", Path(tempfile.mkdtemp()))
        names = [name for name, _ in symmetry.transforms(problem, "3 1 2 2 3\n")]
        self.assertIn("swap_edge_ends", names)
        self.assertIn("reverse_rows", names)
        swapped = dict(symmetry.transforms(problem, "3 1 2 2 3\n"))["swap_edge_ends"]
        self.assertEqual(swapped.split(), ["3", "2", "1", "3", "2"])

    def test_a_flat_list_only_gets_reversed(self):
        problem = Problem(ROOT / "problems" / "pair_sum", Path(tempfile.mkdtemp()))
        names = [name for name, _ in symmetry.transforms(problem, "2 5 1 4\n")]
        self.assertEqual(names, ["reverse_values"])


class ConvictedTest(unittest.TestCase):
    """His exact submission, on the problem it passed."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="symmetry-test-"))

    def _run(self, source):
        run_dir = self.tmp / "run"
        run_dir.mkdir()
        solution = run_dir / "solution.cpp"
        solution.write_text(source, encoding="utf-8")
        problem = Problem(ROOT / "problems" / "star_graph", run_dir)
        return run_check(problem, solution, CheckOptions(max_tests=12, timing=False))

    def test_a_solution_that_always_answers_the_first_endpoint_is_convicted(self):
        result = self._run(HIS_SUBMISSION)
        self.assertEqual(result.verdict, "fail", result.detail)
        detail = result.detail
        self.assertGreater(detail["adversarial"]["tried"], 0)
        counterexample = detail["counterexample"].split()
        n, first_edge = int(counterexample[0]), counterexample[1:3]
        centre = detail["expected"].strip()
        self.assertNotEqual(first_edge[0], centre,
                            "the counterexample must break the assumption: %r"
                            % detail["counterexample"])
        self.assertIn("swap_edge_ends", (detail["attempts"] or [{}])[-1].get("note", ""))

    def test_the_correct_solution_still_passes_the_adversarial_pass(self):
        result = self._run(CORRECT)
        self.assertEqual(result.verdict, "pass", result.detail)
        self.assertGreater(result.detail["adversarial"]["tried"], 0,
                           "the pass must actually have run")


if __name__ == "__main__":
    unittest.main(verbosity=2)
