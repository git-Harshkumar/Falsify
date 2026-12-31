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


class OneBuildPerRunTest(unittest.TestCase):
    """The timing stage runs the binary the search built; it never builds its own.

    A second build with a different name or flags is how the two stages can disagree
    about which file they are running, and it is what a machine-type mismatch needs.
    """

    def test_a_full_run_compiles_once_and_times_that_same_binary(self):
        import shutil
        from judgekit import engine
        from judgekit.problem import Problem
        with tempfile.TemporaryDirectory() as tmp:
            self._run(engine, Problem, shutil, Path(tmp))

    def _run(self, engine, Problem, shutil, tmp):
        run_dir = tmp / "run"
        run_dir.mkdir()
        problem = Problem(ROOT / "problems" / "star_graph", run_dir)
        solution = run_dir / "solution.cpp"
        shutil.copy(str(ROOT / "solutions" / "star_graph_class_only_correct.cpp"),
                    str(solution))
        builds = []

        def wrap(cmd):
            builds.append(list(cmd))
            return list(cmd)               # same compiler, same flags, no jail rewrite

        timed = []
        real = engine.measure_solution

        def spy(prob, cmd, *a, **k):
            timed.append(list(cmd))
            return real(prob, cmd, *a, **k)

        engine.measure_solution = spy
        try:
            result = engine.run_check(
                problem, solution,
                engine.CheckOptions(timing=True, max_tests=6, timing_points=2), wrap=wrap)
        finally:
            engine.measure_solution = real

        self.assertEqual(result.verdict, "pass")
        # wrap() sees every command the jail is asked to run, builds and runs alike
        compiles = [c for c in builds if "-o" in c]
        self.assertEqual(len(compiles), 1, "one build per run, got %r" % (compiles,))
        built = compiles[0][compiles[0].index("-o") + 1]
        runs = [c for c in builds if "-o" not in c]
        self.assertTrue(runs, "the search never ran anything")
        for cmd in runs:
            self.assertEqual(cmd, [built],
                             "every stage must run the one binary that was built")
        self.assertEqual(timed[0], [built],
                         "the timing stage must run the binary the search built")
        self.assertTrue(Path(built).is_file())
        self.assertGreater(Path(built).stat().st_size, 0)


class TimingPointsStayInTheSandboxTest(unittest.TestCase):
    """Every timing point must run the program the way the search ran it.

    A point that runs on the host instead of in the jail is how a Linux-built binary
    reached a Windows launcher: the search passed, the floor passed, and the first
    point at n = 64 failed with error 216 on every run.
    """

    def test_every_timing_point_carries_the_sandbox(self):
        from judgekit import timing
        from judgekit.problem import Problem
        seen = []
        real = timing.run_command

        def spy(cmd, text, limit_ms, workdir, wrap=None, **kw):
            seen.append(wrap)
            return real(cmd, text, limit_ms, workdir, wrap=wrap, **kw)

        def wrap(cmd):
            return list(cmd)
        wrap.tools = ()

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            problem = Problem(ROOT / "problems" / "star_graph", run_dir)
            timing.run_command = spy
            try:
                result = timing.measure_solution(
                    problem, [sys.executable, "-c", "import sys; sys.stdin.read()"],
                    points=2, wrap=wrap)
            finally:
                timing.run_command = real

        self.assertTrue(seen, "no timing point ran")
        self.assertTrue(result.points, "the ladder produced no points")
        for carried in seen:
            self.assertIs(carried, wrap,
                          "a timing point ran outside the sandbox the search used")


if __name__ == "__main__":
    unittest.main(verbosity=2)
