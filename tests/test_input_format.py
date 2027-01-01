"""meta.json's `format`: the schema, the token arithmetic, and the derivation.

The bug this pins: a generated suite whose meta.json had no `format` passed the
self-check, was cached, and then the run died when a solution was pasted -
"meta.json declares no `format`, so nothing says how the tokens of an input map onto
the method's parameters". The suite could judge a program that reads stdin, and could
never judge the class-shaped paste this tool exists for, and nothing noticed until the
end.

So there are three things to hold here:

  * the contract refuses a reply with no usable `format`, by name, before its code runs
  * the self-check refuses a `format` that does not consume the official samples, and
    says which token and which line structure do not add up, so the model can fix it
  * the wrapper can express the layouts real inputs have - including a count that is
    not the row count (n nodes, n-1 edges) - and derives one from the samples when a
    problem declares none, instead of guessing

    python -m unittest discover -s tests -v
    python tests/test_input_format.py
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent

from judgekit import inputformat  # noqa: E402
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import contract, inputformat, selfcheck            # noqa: E402
from judgekit.spec import load as load_spec                       # noqa: E402
from judgekit.submission import (InputShape, SubmissionRefused,    # noqa: E402
                                 analyse)

STAR_SAMPLES = ["4\n1 2\n2 3\n4 2\n", "3\n1 3\n2 3\n", "5\n3 1\n3 2\n3 4\n3 5\n"]
STAR_FORMAT = {"count_token": 0, "matrix": {"rest": True, "cols": 2, "start": 1}}

CORRECT_CPP = """class Solution {
public:
    int findCenter(vector<vector<int>>& edges) {
        int a = edges[0][0], b = edges[0][1];
        int c = edges[1][0], d = edges[1][1];
        if (a == c || a == d) return a;
        return b;
    }
};
"""

CORRECT_PY = """from typing import List


class Solution:
    def findCenter(self, edges: List[List[int]]) -> int:
        a, b = edges[0]
        c, d = edges[1]
        return a if a in (c, d) else b
"""


def fake_problem(directory, fmt=None, multi_test=False):
    """The parts of judgekit.problem.Problem that analyse() reads."""
    directory = Path(directory)
    return SimpleNamespace(dir=directory, workdir=directory / "work", name="test",
                           limits={}, multi_test=multi_test,
                           answer={"check": "tokens"}, format=fmt or {})


def reply(meta, code="print('x')\n"):
    return json.dumps({"meta": meta, "gen_py": code, "validator_py": code,
                       "brute_py": code})


BASE_META = {"limits": {"n": {"min": 3, "max": 100000}}}


# --------------------------------------------------------------------- schema
class ValidateTest(unittest.TestCase):
    def test_every_documented_layout_is_accepted(self):
        for layout in ({"count_token": 0, "list_start": 1},
                       {"count_token": 0, "scalar_tokens": [1], "list_start": 2},
                       {"matrix": {"rows_token": 0, "cols_token": 1, "start": 2}},
                       {"matrix": {"rows_token": 0, "cols": 2, "start": 1}},
                       {"matrix": {"rest": True, "cols": 2, "start": 1}},
                       {"cases": {"t_token": 0, "n_token": 0, "list_start": 1}}):
            with self.subTest(layout=layout):
                self.assertEqual(inputformat.validate(layout)["matrix"]
                                 if "matrix" in layout else None,
                                 layout.get("matrix"))

    def test_a_misspelled_key_is_refused(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.validate({"countToken": 0})
        self.assertIn("countToken", str(caught.exception))

    def test_an_empty_format_is_refused(self):
        with self.assertRaises(inputformat.FormatError):
            inputformat.validate({})

    def test_a_matrix_needs_to_say_how_many_rows(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.validate({"matrix": {"cols_token": 1, "start": 2}})
        self.assertIn("rows_token", str(caught.exception))

    def test_a_constant_width_needs_a_row_count_or_rest(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.validate({"matrix": {"cols": 2, "start": 1}})
        self.assertIn("rows_token", str(caught.exception))

    def test_rest_and_a_count_token_are_contradictory(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.validate({"matrix": {"rest": True, "cols": 2,
                                             "rows_token": 0, "start": 1}})
        self.assertIn("rest", str(caught.exception))

    def test_rest_needs_a_width(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.validate({"matrix": {"rest": True, "start": 1}})
        self.assertIn("cols", str(caught.exception))

    def test_a_list_and_a_matrix_at_once_is_refused(self):
        with self.assertRaises(inputformat.FormatError):
            inputformat.validate({"count_token": 0, "list_start": 1,
                                  "matrix": {"rest": True, "cols": 2, "start": 1}})


# ----------------------------------------------------------------- arithmetic
class ConsumesTest(unittest.TestCase):
    def check(self, fmt, text):
        return inputformat.consumes(fmt, text)

    def test_a_count_then_that_many_values(self):
        self.assertEqual(self.check({"count_token": 0, "list_start": 1}, "3 5 6 7\n"),
                         (True, ""))

    def test_a_trailing_token_is_not_consumed(self):
        ok, why = self.check({"count_token": 0, "list_start": 1}, "3 5 6 7 8\n")
        self.assertFalse(ok)
        self.assertIn("after the last one the format uses", why)

    def test_a_count_larger_than_the_input(self):
        ok, why = self.check({"count_token": 0, "list_start": 1}, "5 1 2\n")
        self.assertFalse(ok)
        self.assertIn("needs 6 token(s) and has 3", why)

    def test_a_leading_token_nothing_explains(self):
        ok, why = self.check({"count_token": 0, "list_start": 2}, "3 9 5 6 7\n")
        self.assertFalse(ok)
        self.assertIn("token(s) 1", why)

    def test_rows_and_columns_then_the_cells(self):
        fmt = {"matrix": {"rows_token": 0, "cols_token": 1, "start": 2}}
        self.assertEqual(self.check(fmt, "2 3 1 2 3 4 5 6\n"), (True, ""))

    def test_a_constant_row_width(self):
        fmt = {"count_token": 0, "matrix": {"rows_token": 0, "cols": 2, "start": 1}}
        self.assertEqual(self.check(fmt, "3 1 2 2 3 4 2\n"), (True, ""))

    def test_rows_running_to_the_end(self):
        self.assertEqual(self.check(STAR_FORMAT, STAR_SAMPLES[0]), (True, ""))
        ok, why = self.check(STAR_FORMAT, "4\n1 2\n2 3\n4 2\n9\n")
        self.assertFalse(ok)
        self.assertIn("whole number of rows", why)

    def test_a_count_that_is_not_an_integer(self):
        ok, why = self.check({"count_token": 0, "list_start": 1}, "four 1 2 3 4\n")
        self.assertFalse(ok)
        self.assertIn("not an integer", why)


# ------------------------------------------------------- derived from samples
class DeriveTest(unittest.TestCase):
    def test_star_graph_samples_settle_a_count_then_pairs_layout(self):
        fmt, why = inputformat.derive(STAR_SAMPLES, "matrix", 0)
        self.assertEqual(fmt, STAR_FORMAT)
        self.assertIn("rows of 2", why)

    def test_a_count_then_values_settles_a_list_layout(self):
        samples = ["5 3\n1 2 3 4 5\n", "4 1\n9 9 8 7\n"]
        fmt, _ = inputformat.derive(samples, "list", 1)
        self.assertEqual(fmt, {"count_token": 0, "scalar_tokens": [1], "list_start": 2})

    def test_two_readings_that_read_the_same_values_are_one_layout(self):
        # "rows cols then cells" and "rows, then a fixed width" both fit, and on these
        # samples they read exactly the same positions, so the choice is not a guess.
        samples = ["2 2\n1 2\n3 4\n", "3 2\n1 2\n3 4\n5 6\n"]
        fmt, _ = inputformat.derive(samples, "matrix", 0)
        self.assertIn("matrix", fmt)

    def test_the_bundled_pair_sum_samples_settle_a_list_with_a_scalar(self):
        samples = inputformat.read_samples(ROOT / "specs" / "pair_sum")
        self.assertEqual(len(samples), 3)
        fmt, _ = inputformat.derive(samples, "list", 1)
        self.assertEqual(fmt, {"count_token": 0, "scalar_tokens": [1], "list_start": 2})

    def test_one_line_samples_do_not_settle_a_matrix(self):
        with self.assertRaises(inputformat.FormatError):
            inputformat.derive(["4 1 2 2 3 4 2\n"], "matrix", 0)

    def test_samples_that_read_differently_are_refused_as_a_guess(self):
        # A grid whose rows are written one per line, and a flat list of the same
        # tokens: both consume the samples, and they fill different parameters.
        samples = ["2 2\n1 2\n3 4\n", "2 3\n1 2 3\n4 5 6\n"]
        with self.assertRaises(inputformat.FormatError):
            inputformat.derive(samples, "auto", 0)

    def test_a_scalar_count_that_does_not_fit_is_refused(self):
        with self.assertRaises(inputformat.FormatError) as caught:
            inputformat.derive(STAR_SAMPLES, "matrix", 2)
        self.assertIn("scalar", str(caught.exception))


# ---------------------------------------------------------------- the contract
class ContractTest(unittest.TestCase):
    def test_a_reply_with_no_format_is_rejected_by_name(self):
        with self.assertRaises(contract.AssetError) as caught:
            contract.parse_reply(reply(dict(BASE_META)))
        self.assertIn("meta.format is missing", caught.exception.message)

    def test_a_reply_with_an_unusable_format_is_rejected(self):
        meta = dict(BASE_META, format={"matrix": {"cols": 2, "start": 1}})
        with self.assertRaises(contract.AssetError) as caught:
            contract.parse_reply(reply(meta))
        self.assertIn("meta.format cannot be used", caught.exception.message)

    def test_a_reply_with_a_usable_format_is_kept(self):
        meta = dict(BASE_META, format=STAR_FORMAT)
        assets = contract.parse_reply(reply(meta))
        self.assertEqual(assets["meta"]["format"], STAR_FORMAT)

    def test_the_prompt_asks_for_it_and_says_why(self):
        spec = load_spec(ROOT / "specs" / "star_graph")
        prompt = contract.build_prompt(spec)
        self.assertIn("meta.format is REQUIRED", prompt)
        self.assertIn('"rest": true', prompt)
        self.assertIn("consume every token of every official sample", prompt)


# ---------------------------------------------------------------- self-check
class SelfcheckTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="judge-format-test-"))
        self.spec = load_spec(ROOT / "specs" / "star_graph")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def suite(self, meta_overrides, drop=()):
        source = ROOT / "stubs" / "star_graph" / "attempt1"
        target = self.work / "problem"
        shutil.copytree(source, target)
        meta = json.loads((target / "meta.json").read_text(encoding="utf-8"))
        meta.update(meta_overrides)
        for key in drop:
            meta.pop(key, None)
        (target / "meta.json").write_text(json.dumps(meta, indent=2) + "\n",
                                          encoding="utf-8")
        return target

    def named(self, report, name):
        for check in report.checks:
            if check.name == name:
                return check
        self.fail("no check named %r in %r" % (name, [c.name for c in report.checks]))

    def test_a_suite_with_the_right_format_passes(self):
        report = selfcheck.run_checks(self.suite({}), self.spec, self.work / "w1")
        check = self.named(report, "meta.json's format binds every official sample")
        self.assertTrue(check.ok, check.detail)
        self.assertTrue(report.ok)

    def test_a_suite_with_no_format_fails_and_says_what_to_add(self):
        report = selfcheck.run_checks(self.suite({}, drop=("format",)),
                                      self.spec, self.work / "w2")
        check = self.named(report, "meta.json's format binds every official sample")
        self.assertFalse(check.ok)
        self.assertIn("declares no `format`", check.detail)
        self.assertIn("1, 2, 2, 2", check.detail)      # the line structure it saw
        self.assertFalse(report.ok)

    def test_a_suite_whose_format_leaves_tokens_over_fails_with_the_arithmetic(self):
        report = selfcheck.run_checks(
            self.suite({"format": {"count_token": 0, "list_start": 1}}),
            self.spec, self.work / "w3")
        check = self.named(report, "meta.json's format binds every official sample")
        self.assertFalse(check.ok)
        self.assertIn("2 token(s) after the last one the format uses", check.detail)
        self.assertIn("sample 1", check.detail)
        self.assertFalse(report.ok)

    def test_the_failure_is_fed_back_to_the_model(self):
        report = selfcheck.run_checks(self.suite({}, drop=("format",)),
                                      self.spec, self.work / "w4")
        feedback = report.feedback()
        self.assertIn("meta.json's format binds every official sample", feedback)
        self.assertIn("Declare one of", feedback)


# ------------------------------------------------------------- the wrapper
@unittest.skipUnless(shutil.which("g++"), "no C++ compiler on PATH")
class CppWrapperTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="judge-wrapper-test-"))

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def run_cpp(self, problem, source=CORRECT_CPP):
        path = self.work / "solution.cpp"
        path.write_text(source, encoding="utf-8")
        plan = analyse(path, problem)
        exe = self.work / "solution"
        build = subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(exe),
                                plan.wrapper_path],
                               capture_output=True, text=True)
        self.assertEqual(build.returncode, 0, build.stderr)

        def run(text):
            done = subprocess.run([str(exe)], input=text, capture_output=True, text=True)
            return done.returncode, done.stdout.strip(), done.stderr.strip()
        return plan, run

    def test_rows_running_to_the_end_bind_the_edges(self):
        problem = fake_problem(self.work, STAR_FORMAT)
        plan, run = self.run_cpp(problem)
        self.assertIn("rows of 2", plan.reads)
        for text, expected in zip(STAR_SAMPLES, ("2", "3", "3")):
            code, out, err = run(text)
            self.assertEqual((code, out), (0, expected), err)

    def test_a_constant_row_width_with_a_row_count(self):
        problem = fake_problem(self.work, {"count_token": 0, "matrix": {
            "rows_token": 0, "cols": 2, "start": 1}})
        plan, run = self.run_cpp(problem)
        self.assertIn("the row count", plan.reads)
        code, out, err = run("3 1 2 2 3 4 2\n")
        self.assertEqual((code, out), (0, "2"), err)

    def test_rows_and_columns_from_two_tokens_still_work(self):
        problem = fake_problem(self.work, {"count_token": 0, "matrix": {
            "rows_token": 0, "cols_token": 1, "start": 2}})
        _, run = self.run_cpp(problem)
        code, out, err = run("3 2 1 2 2 3 4 2\n")
        self.assertEqual((code, out), (0, "2"), err)

    def test_no_declared_format_is_derived_from_the_samples(self):
        problem = fake_problem(self.work, None)
        shutil.copytree(ROOT / "specs" / "star_graph" / "samples",
                        self.work / "samples")
        plan, run = self.run_cpp(problem)
        self.assertIn("derived from the 3 official sample", plan.assumption)
        code, out, err = run(STAR_SAMPLES[0])
        self.assertEqual((code, out), (0, "2"), err)

    def test_samples_that_do_not_settle_a_layout_are_refused_not_guessed(self):
        problem = fake_problem(self.work, None)
        (self.work / "samples.json").write_text(json.dumps(
            [{"input": "2 3 1 2 3 4 5 6\n", "output": "1"}]), encoding="utf-8")
        with self.assertRaises(SubmissionRefused) as caught:
            analyse(self.write_cpp(), problem)
        self.assertIn("do not settle one either", caught.exception.message)

    def write_cpp(self):
        path = self.work / "solution.cpp"
        path.write_text(CORRECT_CPP, encoding="utf-8")
        return path


class PythonWrapperTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="judge-wrapper-py-test-"))

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_an_annotated_python_class_reads_the_pairs(self):
        source = self.work / "solution.py"
        source.write_text(CORRECT_PY, encoding="utf-8")
        plan = analyse(source, fake_problem(self.work, STAR_FORMAT))
        self.assertIn("Solution.findCenter", plan.entry)
        for text, expected in zip(STAR_SAMPLES, ("2", "3", "3")):
            done = subprocess.run([sys.executable, plan.wrapper_path], input=text,
                                  capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout.strip()), (0, expected),
                             done.stderr)

    def test_an_unannotated_class_still_derives_the_one_reading_the_samples_allow(self):
        source = self.work / "solution.py"
        source.write_text(CORRECT_PY.replace("edges: List[List[int]]", "edges")
                          .replace("from typing import List\n\n\n", ""),
                          encoding="utf-8")
        shutil.copytree(ROOT / "specs" / "star_graph" / "samples",
                        self.work / "samples")
        plan = analyse(source, fake_problem(self.work, None))
        self.assertIn("derived from the 3 official sample", plan.assumption)
        done = subprocess.run([sys.executable, plan.wrapper_path], input=STAR_SAMPLES[0],
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "2"), done.stderr)

    def test_the_wrapper_refuses_an_input_that_is_not_whole_rows(self):
        source = self.work / "solution.py"
        source.write_text(CORRECT_PY, encoding="utf-8")
        plan = analyse(source, fake_problem(self.work, STAR_FORMAT))
        done = subprocess.run([sys.executable, plan.wrapper_path], input="4 1 2 2 3 4 2 9\n",
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 3)
        self.assertIn("whole number of rows", done.stderr)


class ShapeWithoutACountTest(unittest.TestCase):
    """A method that takes two strings has no count token and no list.

    The run that started this: a statement whose answer is true/false from two strings
    was refused three times over - "count_token is -1", then an empty explain.py, then a
    matrix that said nothing about rows. Every one of them was the validator refusing a
    shape it can actually express.
    """

    def test_a_negative_count_token_means_it_does_not_apply(self):
        fmt = inputformat.validate({"count_token": -1, "scalar_tokens": [0, 1]})
        self.assertNotIn("count_token", fmt)
        self.assertEqual(fmt["scalar_tokens"], [0, 1])

    def test_two_strings_are_two_scalar_tokens(self):
        fmt = {"scalar_tokens": [0, 1]}
        self.assertEqual(inputformat.validate(fmt), fmt)
        ok, why = inputformat.consumes(fmt, "12 34")
        self.assertTrue(ok, why)

    def test_a_negative_matrix_slot_does_not_apply_either(self):
        fmt = inputformat.validate({"matrix": {"rows_token": -1, "cols": 2, "start": 1,
                                               "rest": True}})
        self.assertNotIn("rows_token", fmt["matrix"])
        self.assertTrue(fmt["matrix"]["rest"])

    def test_the_prompt_offers_the_two_container_layout(self):
        from judgekit.contract import build_prompt
        from judgekit.spec import load as load_spec
        spec = load_spec(ROOT / "specs" / "star_graph")
        text = build_prompt(spec)
        self.assertIn('"list": {"count_token": 8, "start": 9}', text)
        self.assertIn("a matrix AND a list", text)
        self.assertIn("int maxProfit(int n, vector<vector<int>>& edges", text)
        self.assertNotIn("Declare exactly one of these layouts", text)

    def test_the_prompt_offers_the_shape_with_no_count(self):
        from judgekit.contract import build_prompt
        from judgekit.spec import load as load_spec
        spec = load_spec(ROOT / "specs" / "star_graph")
        text = build_prompt(spec)
        self.assertIn('"scalar_tokens": [0, 1]', text)
        self.assertIn("no count and no list", text)
        self.assertIn("Omit a key the shape does not have", text)


@unittest.skipUnless(shutil.which("g++"), "needs g++ to build the wrapper")
class TwoContainersTest(unittest.TestCase):
    """A signature that takes a nested vector and a vector, which used to be refused.

    "Maximum Profit from DAG Topological Order" is the shape: n, then m edges, then the
    profit of each node. One container was all a format could describe, so this signature
    could not be wrapped at all.
    """

    FORMAT = {"scalar_tokens": [0],
              "matrix": {"rows_token": 1, "cols": 2, "start": 2},
              "list": {"count_token": 8, "start": 9}}
    SOURCE = """class Solution {
public:
    int maxProfit(int n, vector<vector<int>>& edges, vector<int>& profit) {
        int total = 0;
        for (int p : profit) total += p;
        return total;
    }
};
"""

    def test_the_wrapper_fills_both_containers(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            source = work / "solution.cpp"
            source.write_text(self.SOURCE, encoding="utf-8")
            plan = analyse(source, fake_problem(work, self.FORMAT))
            self.assertIn("second count", plan.reads)
            exe = work / "solution.exe"
            build = subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(exe),
                                    str(plan.wrapper_path)], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr[:600])
            done = subprocess.run([str(exe)], input="4 3 1 2 2 3 3 4 4 10 20 30 40\n",
                                  capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout.strip()), (0, "100"), done.stderr)


# ------------------------------------------------------- several cases per input
CASES_FORMAT = {"cases": {"t_token": 0, "n_token": 0, "list_start": 1}}
CASES_SOURCE_CPP = """class Solution {
public:
    int distinctCounts(int n, vector<int>& a) {
        set<int> s(a.begin(), a.end());
        return (int)s.size();
    }
};
"""
CASES_SOURCE_PY = """from typing import List


class Solution:
    def distinctCounts(self, n: int, values: List[int]) -> int:
        return len(set(values))
"""


class MultiCaseWrapperTest(unittest.TestCase):
    """An input that holds several test cases, which used to be refused by name.

    count_distinct is the shape: t, then for each case its own size and its values, with
    one answer per case. One method call cannot read that, so the wrapper reads every case
    and calls the method once per case - and says so in the report, because a wrapper that
    passed all the values at once would accuse a correct solution.
    """

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="judge-multi-case-"))
        self.addCleanup(shutil.rmtree, str(self.work), True)
        self.problem = fake_problem(self.work, CASES_FORMAT, multi_test=True)

    def source(self, name, text):
        path = self.work / name
        path.write_text(text, encoding="utf-8")
        return path

    @unittest.skipUnless(shutil.which("g++"), "no C++ compiler on PATH")
    def test_the_cpp_wrapper_calls_the_method_once_per_case(self):
        plan = analyse(self.source("solution.cpp", CASES_SOURCE_CPP), self.problem)
        self.assertIn("the number of cases", plan.reads)
        self.assertIn("one call per case, one answer per line", plan.reads)
        exe = self.work / "solution"
        build = subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(exe),
                                plan.wrapper_path], capture_output=True, text=True)
        self.assertEqual(build.returncode, 0, build.stderr[:800])
        done = subprocess.run([str(exe)], input="2 5 1 2 3 4 5 3 5 5 5",
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout.split()), (0, ["5", "1"]),
                         done.stderr)

    @unittest.skipUnless(shutil.which("g++"), "no C++ compiler on PATH")
    def test_the_cpp_wrapper_refuses_an_input_it_cannot_read_whole(self):
        plan = analyse(self.source("solution.cpp", CASES_SOURCE_CPP), self.problem)
        exe = self.work / "solution"
        build = subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(exe),
                                plan.wrapper_path], capture_output=True, text=True)
        self.assertEqual(build.returncode, 0, build.stderr[:800])
        for text, reason in (("2 5 1 2 3 4 5", "case 2"),
                             ("1 2 1 2 9 9", "after the last")):
            done = subprocess.run([str(exe)], input=text, capture_output=True, text=True)
            self.assertEqual(done.returncode, 3, done.stdout)
            self.assertIn(reason, done.stderr)

    def test_the_python_wrapper_calls_the_method_once_per_case(self):
        plan = analyse(self.source("solution.py", CASES_SOURCE_PY), self.problem)
        self.assertEqual(plan.entry, "Solution.distinctCounts")
        done = subprocess.run([sys.executable, plan.wrapper_path],
                              input="2 5 1 2 3 4 5 3 5 5 5", capture_output=True,
                              text=True)
        self.assertEqual((done.returncode, done.stdout.split()), (0, ["5", "1"]),
                         done.stderr)
        done = subprocess.run([sys.executable, plan.wrapper_path], input="1 2 1 2 9 9",
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 3)
        self.assertIn("after the last", done.stderr)

    def test_an_unannotated_parameter_is_read_as_each_case_s_values(self):
        source = self.source("unannotated.py", CASES_SOURCE_PY
                             .replace("values: List[int]", "values")
                             .replace("from typing import List\n\n\n", ""))
        plan = analyse(source, self.problem)
        self.assertIn("each case's values", plan.assumption)
        done = subprocess.run([sys.executable, plan.wrapper_path], input="2 3 1 1 2 2 9 9",
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout.split()), (0, ["2", "1"]),
                         done.stderr)

    def test_a_nested_vector_has_no_case_to_fill_it(self):
        source = self.source("matrix.cpp", """class Solution {
public:
    int distinctCounts(vector<vector<int>> a) { return (int)a.size(); }
};
""")
        with self.assertRaises(SubmissionRefused) as caught:
            analyse(source, self.problem)
        self.assertIn("multi-case input", caught.exception.message)
        self.assertIn("vector<int>", caught.exception.message)

    def test_two_scalars_have_no_per_case_reading(self):
        source = self.source("two_scalars.py", """from typing import List


class Solution:
    def distinctCounts(self, n: int, k: int, values: List[int]) -> int:
        return len(set(values))
""")
        with self.assertRaises(SubmissionRefused) as caught:
            analyse(source, self.problem)
        self.assertIn("one number per case", caught.exception.message)

    def test_a_multi_test_problem_with_no_cases_layout_says_what_to_declare(self):
        problem = fake_problem(self.work, {"count_token": 0, "list_start": 1},
                               multi_test=True)
        with self.assertRaises(SubmissionRefused) as caught:
            analyse(self.source("solution.py", CASES_SOURCE_PY), problem)
        self.assertIn("format.cases", caught.exception.message)


class MultiCaseContractTest(unittest.TestCase):
    """The gate is gone: the contract keeps a `cases` reply, and the prompt offers it."""

    def test_a_reply_may_declare_a_multi_case_layout(self):
        meta = dict(BASE_META, multi_test=True, format=CASES_FORMAT)
        assets = contract.parse_reply(reply(meta))
        self.assertEqual(assets["meta"]["format"]["cases"], CASES_FORMAT["cases"])

    def test_the_prompt_offers_the_multi_case_layout(self):
        prompt = contract.build_prompt(load_spec(ROOT / "specs" / "count_distinct"))
        self.assertIn('"cases": {"t_token": 0, "n_token": 0, "list_start": 1}', prompt)
        self.assertIn("one answer per line", prompt)

    def test_the_self_check_walks_a_multi_case_sample(self):
        work = Path(tempfile.mkdtemp(prefix="judge-multi-selfcheck-"))
        self.addCleanup(shutil.rmtree, str(work), True)
        target = work / "problem"
        shutil.copytree(ROOT / "stubs" / "count_distinct" / "attempt1", target)
        meta = json.loads((target / "meta.json").read_text(encoding="utf-8"))
        meta["format"] = CASES_FORMAT
        (target / "meta.json").write_text(json.dumps(meta, indent=2) + "\n",
                                           encoding="utf-8")
        spec = load_spec(ROOT / "specs" / "count_distinct")
        report = selfcheck.run_checks(target, spec, work / "run")
        check = next(c for c in report.checks
                     if c.name == "meta.json's format binds every official sample")
        self.assertTrue(check.ok, check.detail)
        self.assertIn("number of cases", check.detail)

    def test_a_multi_case_format_that_leaves_a_case_short_is_refused(self):
        work = Path(tempfile.mkdtemp(prefix="judge-multi-selfcheck-"))
        self.addCleanup(shutil.rmtree, str(work), True)
        target = work / "problem"
        shutil.copytree(ROOT / "stubs" / "count_distinct" / "attempt1", target)
        meta = json.loads((target / "meta.json").read_text(encoding="utf-8"))
        meta["format"] = {"cases": {"t_token": 0, "n_token": 1, "list_start": 2}}
        (target / "meta.json").write_text(json.dumps(meta, indent=2) + "\n",
                                           encoding="utf-8")
        spec = load_spec(ROOT / "specs" / "count_distinct")
        report = selfcheck.run_checks(target, spec, work / "run")
        check = next(c for c in report.checks
                     if c.name == "meta.json's format binds every official sample")
        self.assertFalse(check.ok)
        self.assertIn("sample 1", check.detail)


if __name__ == "__main__":
    unittest.main(verbosity=2)
