"""A timing point that never started must say so, not print "exit code None".

The run that started this: a class-only submission cleared the search, then the timing
stage reported "it exited non-zero at n = 64: exit code None". A program that never
started has no exit code, and the one fact worth having - why it could not start - was
being thrown away by `run_command` and then replaced with the word None.

    python -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit.runner import run_command        # noqa: E402


class NeverStartedTest(unittest.TestCase):
    def test_a_command_that_cannot_start_carries_the_reason(self):
        result = run_command(["/nonexistent/definitely-not-a-program"], "", 1000,
                             tempfile.mkdtemp(prefix="never-"))
        self.assertEqual(result.status, "runtime_error")
        self.assertIsNone(result.exit_code, "a program that never started has no exit code")
        self.assertIn("never started", result.detail)
        self.assertIn("/nonexistent/definitely-not-a-program", result.detail)

    def test_a_program_that_exits_non_zero_still_reports_its_code(self):
        result = run_command([sys.executable, "-c", "raise SystemExit(3)"], "", 5000,
                             tempfile.mkdtemp(prefix="exits-"))
        self.assertEqual(result.status, "runtime_error")
        self.assertEqual(result.exit_code, 3)
        self.assertEqual(result.detail, "exit code 3")


if __name__ == "__main__":
    unittest.main(verbosity=2)
