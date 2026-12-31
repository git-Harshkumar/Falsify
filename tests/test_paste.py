"""One pasted problem in, a statement and usable samples out.

The thing that has to hold: the samples a paste produces are the same token form the
checker binds against, so a suite built from a paste can judge a pasted solution. That
means the display form has to be converted, not passed through - `nums = [2,7,11,15],
target = 9` is not what the wrapper reads - and a paste that cannot be read has to say
so instead of producing an invented sample.

    python -m unittest discover -s tests -v
    python tests/test_paste.py
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.custom import CustomError, CustomProblems        # noqa: E402
from api.service import Settings                          # noqa: E402
from judgekit.paste import PasteError, parse              # noqa: E402

STUB = ROOT / "stubs" / "custom_kth"

LEETCODE_ONE_LINE = """1. Two Sum

Given an array of integers nums and an integer target, return indices of the two
numbers such that they add up to target.

Example 1:
Input: nums = [2,7,11,15], target = 9
Output: [0,1]
Explanation: Because nums[0] + nums[1] == 9, we return [0, 1].

Example 2:
Input: nums = [3,2,4], target = 6
Output: [1,2]

Constraints:

2 <= nums.length <= 104
-109 <= nums[i] <= 109
-109 <= target <= 109
Only one valid answer exists.
"""

UNLABELLED = """Kth Distinct String in an Array

A distinct string is a string that is present only once in an array.

Example 1:
arr = ["d","b","c","b","c","a"], k = 2
"a"

Example 2:
arr = ["aaa","aa","a"], k = 1
"aaa"

Constraints:
1 <= k <= arr.length <= 1000
1 <= arr[i].length <= 5
"""

BARE_LABELS = """A. Watermelon

Pete and his friend Billy decided to buy a watermelon.

Input
The first line contains integer w (1 <= w <= 100).

Output
Print YES if the watermelon can be split into two even parts, and NO otherwise.

Examples
input
8
output
YES
"""

NESTED = """1791. Find Center of Star Graph

There is an undirected star graph consisting of n nodes labeled from 1 to n.

Example 1:

Input: edges = [[1,2],[2,3],[4,2]]
Output: 2
Explanation: node 2 is connected to every other node.

Example 2:

Input: edges = [[1,2]]
Output: 1

Constraints:

3 <= n <= 105
edges.length == n - 1
"""

HACKERRANK = """Sum of an array

Read n numbers and print their sum.

Sample Input 1

4
1 2 3 4

Sample Output 1

10
"""

NO_OUTPUT = """Two Sum

Example 1:
Input: nums = [2,7,11,15], target = 9
"""


class StylesTest(unittest.TestCase):
    def test_the_leetcode_one_line_form(self):
        parsed = parse(LEETCODE_ONE_LINE)
        self.assertTrue(parsed.statement.startswith("1. Two Sum"))
        self.assertNotIn("Example", parsed.statement)
        self.assertEqual(len(parsed.samples), 2)
        self.assertEqual(parsed.samples[0].input, "4 9\n2 7 11 15\n")
        self.assertEqual(parsed.samples[0].output, "0 1")
        self.assertIn("nums[0] + nums[1]", parsed.samples[0].explanation)
        self.assertEqual(parsed.constraints[0], "2 <= nums.length <= 104")
        self.assertEqual(len(parsed.constraints), 4)

    def test_examples_without_input_output_labels(self):
        parsed = parse(UNLABELLED)
        self.assertEqual(len(parsed.samples), 2)
        self.assertEqual(parsed.samples[0].input, "6 2\nd b c b c a\n")
        self.assertEqual(parsed.samples[0].output, "a", "the quotes are the display, "
                                                       "not the answer")
        self.assertEqual(parsed.samples[1].output, "aaa")
        self.assertEqual(len(parsed.constraints), 2)

    def test_a_bare_input_line_without_a_colon(self):
        parsed = parse(BARE_LABELS)
        self.assertEqual(len(parsed.samples), 1)
        self.assertEqual(parsed.samples[0].input, "8\n")
        self.assertEqual(parsed.samples[0].output, "YES")

    def test_rows_of_a_nested_list_become_rows_of_tokens(self):
        parsed = parse(NESTED)
        self.assertEqual(parsed.samples[0].input, "1 2\n2 3\n4 2\n")
        self.assertEqual(parsed.samples[1].input, "1 2\n")
        self.assertEqual(parsed.samples[0].output, "2")
        self.assertIn("2 value(s) per row", " ".join(parsed.layout))

    def test_the_statement_keeps_the_constraints_and_the_layout(self):
        text = parse(LEETCODE_ONE_LINE).text_for_model()
        self.assertIn("Constraints:", text)
        self.assertIn("2 <= nums.length <= 104", text)
        self.assertIn("Input format", text)
        self.assertIn("line 1:", text)


class RefusalTest(unittest.TestCase):
    def test_an_unknown_example_style_is_named(self):
        with self.assertRaises(PasteError) as caught:
            parse(HACKERRANK)
        self.assertIn("Sample Input 1", str(caught.exception))
        self.assertIn("nothing was built", str(caught.exception))

    def test_an_input_without_an_output_is_refused(self):
        with self.assertRaises(PasteError) as caught:
            parse(NO_OUTPUT)
        self.assertIn("has an Input: but no Output:", str(caught.exception))

    def test_a_paste_with_no_examples_at_all_is_refused(self):
        with self.assertRaises(PasteError) as caught:
            parse("Reverse a string\n\nReverse it in place.\n\nConstraints:\n"
                  "1 <= s.length <= 105\n")
        self.assertIn("no examples found", str(caught.exception))

    def test_two_lists_in_one_input_are_refused(self):
        paste = ("Example 1:\nInput: a = [1,2], b = [3,4]\nOutput: 0\n")
        with self.assertRaises(PasteError) as caught:
            parse(paste)
        self.assertIn("more than one list argument", str(caught.exception))

    def test_rows_of_different_widths_are_refused(self):
        paste = ("Example 1:\nInput: grid = [[1,2],[3]]\nOutput: 0\n")
        with self.assertRaises(PasteError) as caught:
            parse(paste)
        self.assertIn("different lengths", str(caught.exception))

    def test_a_value_that_is_not_a_literal_is_refused_by_name(self):
        paste = ("Example 1:\nInput: root = TreeNode(1)\nOutput: 0\n")
        with self.assertRaises(PasteError) as caught:
            parse(paste)
        self.assertIn("root", str(caught.exception))

    def test_an_unlabelled_example_of_only_assignments_is_refused(self):
        paste = ("Example 1:\na = 1\nb = 2\n")
        with self.assertRaises(PasteError) as caught:
            parse(paste)
        self.assertIn("no way to tell which line is the expected answer",
                      str(caught.exception))

    def test_nothing_is_invented_when_the_answer_cannot_be_read(self):
        paste = ("Example 1:\nInput: nums = [1,2]\nOutput: see the figure\n")
        with self.assertRaises(PasteError):
            parse(paste)


class ApiTest(unittest.TestCase):
    """The paste reaches the same pipeline the separate fields reach."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="paste-api-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for name in ("JUDGE_PROVIDER", "JUDGE_STUB_DIR", "GEMINI_API_KEY", "JUDGE_MODEL"):
            self.addCleanup(os.environ.pop, name, None)
        os.environ["JUDGE_PROVIDER"] = "stub"
        os.environ["JUDGE_STUB_DIR"] = str(STUB)
        os.environ.pop("GEMINI_API_KEY", None)

    def store(self):
        settings = Settings()
        settings.custom_dir = Path(self.tmp)
        settings.custom_attempts = 3
        return CustomProblems(settings)

    def test_one_paste_builds_a_suite_through_the_real_path(self):
        import time
        store = self.store()
        job = store.create_from_paste(UNLABELLED, "1.2.3.4")
        deadline = time.time() + 120
        while time.time() < deadline and job.status not in ("ready", "refused", "error"):
            time.sleep(0.05)
        self.assertEqual(job.status, "ready", job.error)
        self.assertEqual(job.cache, "miss")
        self.assertTrue(any(step["kind"] == "paste" for step in job.steps),
                        "the job should say the samples came from a paste")
        problem = store.get(job.problem.id)
        self.assertEqual([s["input"] for s in problem.samples],
                         ["6 2\nd b c b c a\n", "3 1\naaa aa a\n"])

    def test_an_unreadable_paste_costs_nothing(self):
        store = self.store()
        calls = []
        real = store.provider_factory

        def factory(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        store.provider_factory = factory
        with self.assertRaises(CustomError) as caught:
            store.create_from_paste(HACKERRANK, "1.2.3.4")
        self.assertEqual(caught.exception.code, "paste_unreadable")
        self.assertEqual(caught.exception.status, 422)
        self.assertEqual(calls, [], "no model call for a paste that cannot be read")


PLUS_ONE = """66. Plus One

You are given a large integer represented as an integer array digits, where each digits[i]
is the ith digit of the integer. The digits are ordered from most significant to least
significant in left-to-right order. The large integer does not contain any leading 0's.

Increment the large integer by one and return the resulting array of digits.

Example 1:

Input: digits = [1,2,3]

Output: [1,2,4]

Explanation:

The array represents the integer 123. Incrementing by one gives 123 + 1 = 124. The last digit is less than 9, so it only changes.

Example 2:

Input: digits = [4,3,2,1]

Output: [4,3,2,2]

Example 3:

Input: digits = [9]

Output: [1,0]

Constraints:

- 1 <= digits.length <= 100
- 0 <= digits[i] <= 9
- digits does not contain any leading zeros.
"""


class BlankLineTest(unittest.TestCase):
    """LeetCode's copy puts a blank line after every label, including between Input and
    Output. That used to separate the two, and every real paste was refused."""

    def test_his_exact_paste_reads_three_examples(self):
        parsed = parse(PLUS_ONE)
        self.assertEqual(len(parsed.samples), 3)
        self.assertEqual([(s.input.strip(), s.output.strip()) for s in parsed.samples],
                         [("3\n1 2 3", "1 2 4"), ("4\n4 3 2 1", "4 3 2 2"),
                          ("1\n9", "1 0")])
        self.assertEqual(parsed.constraints[0], "- 1 <= digits.length <= 100")
        self.assertIn("line 1: 3 = the number of element(s) of digits", parsed.layout[0])

    def test_the_same_paste_without_the_blank_lines_reads_the_same(self):
        squashed = "\n".join(line for line in PLUS_ONE.split("\n") if line.strip())
        parsed = parse(squashed)
        self.assertEqual(len(parsed.samples), 3)
        self.assertEqual(parsed.samples[0].output.strip(), "1 2 4")

    def test_an_example_with_no_input_is_refused_for_that_reason(self):
        broken = ("Example 1:\n\nInput: digits = [1,2,3]\n\nOutput: [1,2,4]\n\n"
                  "Example 2:\n\nOutput: [9]\n")
        with self.assertRaises(PasteError) as caught:
            parse(broken)
        self.assertIn("has an Output: but no Input:", str(caught.exception))

    def test_an_example_with_no_labels_says_so_instead_of_blaming_a_missing_input(self):
        with self.assertRaises(PasteError) as caught:
            parse("Example 1:\n\n1 2 3\n")
        self.assertIn("no \"Input:\" or \"Output:\" label", str(caught.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
