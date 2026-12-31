"""Hints and fixes: the prompts, the code extraction, and the stub roles.

The rule that matters is that a fix is never shown unverified; that is exercised end to
end against a running server (see the report), because it needs a real run, a real
suite and the sandbox. What is pinned here is the part that can be checked cheaply:
the prompt carries the counterexample, the code is taken out of a fenced block and
nothing else is, and a stub folder without a recorded hint says so by name.

    python -m unittest discover -s tests -v
"""

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import advice                      # noqa: E402
from judgekit.providers import ProviderError, StubProvider   # noqa: E402
from api.service import Service, Settings                    # noqa: E402

STATEMENT = (ROOT / "specs" / "kth_distinct" / "statement.md").read_text(
    encoding="utf-8")
SAMPLES = [
    {"input": "6 2\nd b c b c a\n", "output": "a"},
    {"input": "3 1\naaa aa a\n", "output": "aaa"},
]

FAILURE = advice.Failure(
    problem="Find Center of Star Graph",
    statement="n nodes, then n-1 edges of a star.",
    language="c++",
    code="class Solution { public: int findCenter(vector<vector<int>>& edges) { "
         "return edges[0][0]; } };",
    counterexample="3 2 1 1 3", expected="1", got="2", kind="wrong_answer", tests_run=3)


class PromptTest(unittest.TestCase):
    def test_the_hint_prompt_carries_the_counterexample_and_forbids_code(self):
        prompt = advice.hint_prompt(FAILURE)
        self.assertIn("3 2 1 1 3", prompt)
        self.assertIn("EXPECTED: 1", prompt)
        self.assertIn("GOT     : 2", prompt)
        self.assertIn("return edges[0][0]", prompt)
        self.assertIn("do not write code", prompt)

    def test_the_fix_prompt_asks_for_a_whole_file_and_can_carry_a_rejection(self):
        prompt = advice.fix_prompt(FAILURE, "it is still wrong on this input: 3 2 1 1 3")
        self.assertIn("YOUR PREVIOUS ATTEMPT WAS REJECTED", prompt)
        self.assertIn("still wrong", prompt)
        self.assertIn("same shape as the submission", prompt)


class ExtractTest(unittest.TestCase):
    def test_one_fenced_cpp_block(self):
        reply = "Here you go:\n```cpp\nclass Solution {};\n```\nThat should do it."
        self.assertEqual(advice.extract_code(reply, "c++"), "class Solution {};\n")

    def test_the_longest_block_wins_and_python_is_recognised(self):
        reply = ("```\nnot code\n```\n```python\nclass Solution:\n    pass\n```")
        self.assertEqual(advice.extract_code(reply, "python"),
                         "class Solution:\n    pass\n")

    def test_no_fence_is_no_code(self):
        self.assertEqual(advice.extract_code("Just change the comparison.", "c++"), "")

    def test_an_empty_fence_is_no_code(self):
        self.assertEqual(advice.extract_code("```cpp\n\n```", "c++"), "")

    def test_the_suffix_follows_the_language(self):
        self.assertEqual(advice.suffix_for("python"), ".py")
        self.assertEqual(advice.suffix_for("cpp"), ".cpp")


class StubRoleTest(unittest.TestCase):
    def test_a_recorded_hint_is_replayed(self):
        provider = StubProvider(ROOT / "stubs" / "star_graph")
        text = provider.complete_text("prompt", 1, role="hint")
        self.assertIn("first edge", text)

    def test_a_recorded_fix_is_replayed_as_code(self):
        provider = StubProvider(ROOT / "stubs" / "star_graph")
        code = advice.extract_code(provider.complete_text("p", 1, role="fix", suffix=".cpp"),
                                   "c++")
        self.assertIn("int findCenter", code)

    def test_a_missing_fixture_names_the_file(self):
        provider = StubProvider(ROOT / "stubs" / "star_graph_noformat")
        with self.assertRaises(ProviderError) as caught:
            provider.complete_text("p", 1, role="hint")
        self.assertIn("hint.txt", str(caught.exception))


class CustomProblemAdviceTest(unittest.TestCase):
    """A run against a problem generated from a pasted statement gets the same two answers.

    Nothing in the hint or the fix may key off the bundled problem list: the suite a fix
    is verified against has to be the custom problem's own generator, validator and brute
    force, because that is the suite the run used.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="advice-custom-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.stub = self.tmp / "stub"
        shutil.copytree(str(ROOT / "stubs" / "custom_kth"), str(self.stub))
        (self.stub / "hint.txt").write_text(
            "Your solution assumes the k-th element of arr is the k-th distinct string. "
            "Distinctness is about the whole array, and k counts only the strings that "
            "appear once, in order of first appearance.\n", encoding="utf-8")
        fixed = (ROOT / "solutions" / "kth_distinct_fixed_class_only.cpp").read_text(
            encoding="utf-8")
        (self.stub / "fix.cpp").write_text("```cpp\n" + fixed.rstrip() + "\n```\n",
                                           encoding="utf-8")
        for name in ("JUDGE_PROVIDER", "JUDGE_STUB_DIR", "GEMINI_API_KEY"):
            self.addCleanup(os.environ.pop, name, None)
        os.environ["JUDGE_PROVIDER"] = "stub"
        os.environ["JUDGE_STUB_DIR"] = str(self.stub)
        os.environ.pop("GEMINI_API_KEY", None)
        settings = Settings()
        settings.custom_dir = self.tmp / "custom"
        settings.runs_dir = self.tmp / "runs"
        settings.max_tests = 12
        settings.run_budget_s = 90
        self.service = Service(settings)
        self.wrong = (ROOT / "solutions" / "kth_distinct_class_only.cpp").read_text(
            encoding="utf-8")

    def _custom_problem(self):
        job = self.service.custom.create(STATEMENT, SAMPLES, client="test")
        deadline = time.time() + 180
        while job.status not in ("ready", "refused", "error"):
            if time.time() > deadline:
                self.fail("generation did not finish: %s" % job.status)
            time.sleep(0.05)
        self.assertEqual(job.status, "ready", getattr(job, "error", ""))
        return job.problem.id

    def _run(self, problem_id):
        run = self.service.create(problem_id, self.wrong, "cpp", {"timing": False},
                                  client="test")
        deadline = time.time() + 180
        while run.status not in ("done", "error"):
            if time.time() > deadline:
                self.fail("the run did not finish: %s" % run.status)
            time.sleep(0.05)
        self.assertEqual(run.status, "done", run.error)
        return run

    def test_a_custom_problem_answers_a_hint_and_a_verified_fix(self):
        problem_id = self._custom_problem()
        run = self._run(problem_id)
        self.assertEqual(run.result["detail"]["verdict"], "fail", "the run must convict it")
        hint = self.service.hint(run.id)
        self.assertTrue(hint["text"].strip())
        fix = self.service.fix(run.id)
        self.assertEqual(fix["status"], "verified", fix)
        self.assertIn("kthDistinct", fix["code"])
        self.assertGreater(fix["tests_run"], 0)

    def test_a_fix_that_is_still_wrong_is_refused_with_the_input(self):
        problem_id = self._custom_problem()
        run = self._run(problem_id)
        (self.stub / "fix.cpp").write_text(
            "```cpp\n" + self.wrong.rstrip() + "\n```\n", encoding="utf-8")
        fix = self.service.fix(run.id)
        self.assertEqual(fix["status"], "refused", fix)
        self.assertNotIn("code", fix, "unverified code must never be shown")
        self.assertIn("it is still wrong on this input", fix["reason"])
        self.assertIn("expected:", fix["reason"])


CHEAT = """class Solution {
public:
    int findCenter(vector<vector<int>>& edges) {
        return edges[0][0];
    }
};
"""


class HardenTest(unittest.TestCase):
    """Attack the fix until it survives, and say exactly what it survived."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="harden-test-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.stub = self.tmp / "stub"
        shutil.copytree(str(ROOT / "stubs" / "star_graph"), str(self.stub))
        for name in ("JUDGE_PROVIDER", "JUDGE_STUB_DIR", "GEMINI_API_KEY"):
            self.addCleanup(os.environ.pop, name, None)
        os.environ["JUDGE_PROVIDER"] = "stub"
        os.environ["JUDGE_STUB_DIR"] = str(self.stub)
        os.environ.pop("GEMINI_API_KEY", None)
        settings = Settings()
        settings.runs_dir = self.tmp / "runs"
        settings.custom_dir = self.tmp / "custom"
        settings.max_tests = 12
        settings.run_budget_s = 120
        self.service = Service(settings)

    def _run(self):
        run = self.service.create("star_graph", CHEAT, "cpp", {"timing": False},
                                  client="test")
        deadline = time.time() + 180
        while run.status not in ("done", "error"):
            if time.time() > deadline:
                self.fail("the run did not finish: %s" % run.status)
            time.sleep(0.05)
        self.assertEqual(run.status, "done", run.error)
        return run

    def _fix_fixture(self, source, attempt=None):
        name = "fix%d.cpp" % attempt if attempt else "fix.cpp"
        (self.stub / name).write_text("```cpp\n" + source.strip() + "\n```\n",
                                      encoding="utf-8")

    def test_a_cheat_is_hardened_into_something_that_survives(self):
        self._fix_fixture((ROOT / "solutions" / "star_graph_class_only_correct.cpp")
                          .read_text(encoding="utf-8"))
        run = self._run()
        result = self.service.harden(run.id)
        self.assertEqual(result["status"], "survived", result)
        self.assertEqual(result["rounds"], 2, result)
        self.assertEqual(result["starting_from"], "the submission")
        self.assertIn("findCenter", result["code"])
        coverage = result["coverage"]
        self.assertGreater(coverage["tests_run"], 0)
        self.assertIn("bounds", coverage)
        self.assertIn("rewrites", coverage)

    def test_a_model_that_never_gets_there_is_refused_with_the_killing_input(self):
        self._fix_fixture(CHEAT)
        run = self._run()
        result = self.service.harden(run.id)
        self.assertEqual(result["status"], "refused", result)
        self.assertEqual(result["rounds"], 5)
        self.assertIn("it is still wrong on this input", result["reason"])
        self.assertIn("expected:", result["reason"])
        self.assertNotIn("code", result)

    def test_the_last_round_does_not_ask_for_an_answer_it_never_attacks(self):
        """A replacement asked for after the final attack would never be run, so the
        refusal would describe a program the harness had not seen."""
        self._fix_fixture(CHEAT)
        run = self._run()
        asked = []
        real = self.service._advice_provider

        def counting():
            provider = real()

            class Counted:
                def complete_text(self, prompt, attempt, **kw):
                    asked.append(attempt)
                    return provider.complete_text(prompt, attempt, **kw)

                def describe(self):
                    return provider.describe()

            return Counted()

        self.service._advice_provider = counting
        try:
            result = self.service.harden(run.id)
        finally:
            self.service._advice_provider = real
        self.assertEqual(result["status"], "refused", result)
        self.assertEqual(len(asked), 4,
                         "five attacks leave four replacements: %r" % (asked,))
        self.assertEqual(asked, [1, 2, 3, 4])
        self.assertIn("it is still wrong on this input", result["reason"])

    def test_a_verified_fix_starts_from_there_and_survives_round_one(self):
        self._fix_fixture((ROOT / "solutions" / "star_graph_class_only_correct.cpp")
                          .read_text(encoding="utf-8"))
        run = self._run()
        fix = self.service.fix(run.id)
        self.assertEqual(fix["status"], "verified", fix)
        result = self.service.harden(run.id)
        self.assertEqual(result["status"], "survived", result)
        self.assertEqual(result["rounds"], 1, result)
        self.assertEqual(result["starting_from"], "the verified fix")


if __name__ == "__main__":
    unittest.main(verbosity=2)
