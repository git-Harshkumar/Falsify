"""Hints and fixes: the prompts, the code extraction, and the stub roles.

The rule that matters is that a fix is never shown unverified; that is exercised end to
end against a running server (see the report), because it needs a real run, a real
suite and the sandbox. What is pinned here is the part that can be checked cheaply:
the prompt carries the counterexample, the code is taken out of a fenced block and
nothing else is, and a stub folder without a recorded hint says so by name.

    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import advice                      # noqa: E402
from judgekit.providers import ProviderError, StubProvider   # noqa: E402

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
