"""Two failures a retry has to be able to fix, and the words it needs to fix them.

The run that started this: every harness-built shape passed and only gen.py's random
shapes failed, all with "the input it printed is not valid: Expected exactly 1 line, got
2" - a generator that printed a trailing blank line. Attempt 1 had also written a
validator expecting "s = " in front of the sample, an invented prefix, and the retry was
never told which file was wrong.

So: a trailing blank line is not extra content, and a validator that disagrees with the
official sample is named as the file to fix, with the sample quoted.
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

from judgekit.assets import build_assets                      # noqa: E402
from judgekit.problem import _tidy                            # noqa: E402
from judgekit.providers import StubProvider                   # noqa: E402

META = {
    "name": "Sum of two numbers", "time_limit_ms": 2000,
    "oracle_time_limit_ms": 8000, "oracle_max_n": 100,
    "answer": {"check": "tokens"},
    "limits": {"n": {"min": 1, "max": 2}, "a_i": {"min": -1000, "max": 1000}},
    "format": {"count_token": 0, "list_start": 1},
}
GEN_TRAILING = '''import argparse, random, sys
ap = argparse.ArgumentParser()
ap.add_argument("--shape", required=True)
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--n-cap", type=int, default=100)
a = ap.parse_args(); rnd = random.Random(a.seed)
n = 2 if a.shape != "min_n" else 1
vals = [rnd.randint(-5, 5) for _ in range(n)]
print(n); print(" ".join(str(v) for v in vals))
print("SIZE n=%d" % n, file=sys.stderr)
print()
'''
GEN_TIDY = GEN_TRAILING.replace("print()\n", "")
VAL_PREFIX = '''import sys
lines = sys.stdin.read().split("\\n")
if len(lines) != 2:
    print("invalid: Expected exactly 1 line, got %d" % (len(lines) - 1), file=sys.stderr)
    raise SystemExit(1)
if not lines[0].startswith("s = "):
    print("invalid: Expected line to start with 's = '", file=sys.stderr)
    raise SystemExit(1)
'''
VAL_PLAIN = '''import sys
toks = sys.stdin.read().split()
if not toks or not all(x.lstrip("-").isdigit() for x in toks):
    print("invalid: expected integers", file=sys.stderr); raise SystemExit(1)
if int(toks[0]) != len(toks) - 1:
    print("invalid: the count does not match the values", file=sys.stderr); raise SystemExit(1)
'''
BRUTE = '''import sys
t = sys.stdin.read().split()
print(sum(int(x) for x in t[1:1 + int(t[0])]))
'''


class TidyTest(unittest.TestCase):
    def test_a_trailing_blank_line_is_not_extra_content(self):
        self.assertEqual(_tidy("8\n\n"), "8\n")
        self.assertEqual(_tidy("8  \nYES\n\n\n"), "8\nYES\n")

    def test_real_content_is_untouched(self):
        self.assertEqual(_tidy("1 2\n2 3\n"), "1 2\n2 3\n")


class RetryFixesBothTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="retry-fixes-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        stub = self.tmp / "stub"
        for attempt, gen, val in ((1, GEN_TRAILING, VAL_PREFIX), (2, GEN_TIDY, VAL_PLAIN)):
            folder = stub / ("attempt%d" % attempt)
            folder.mkdir(parents=True)
            (folder / "meta.json").write_text(json.dumps(META, indent=2), encoding="utf-8")
            (folder / "gen.py").write_text(gen, encoding="utf-8")
            (folder / "validator.py").write_text(val, encoding="utf-8")
            (folder / "brute.py").write_text(BRUTE, encoding="utf-8")
            (folder / "notes.txt").write_text("two numbers\n", encoding="utf-8")
        self.stub = stub
        spec = self.tmp / "spec"
        (spec / "samples").mkdir(parents=True)
        (spec / "statement.md").write_text(
            "Sum of two numbers\n\nThe first token is n, then n integers. Print their sum.\n\n"
            "Constraints:\n1 <= n <= 2\n-1000 <= a_i <= 1000\n", encoding="utf-8")
        (spec / "samples" / "01.in").write_text("2 3 4\n", encoding="utf-8")
        (spec / "samples" / "01.out").write_text("7\n", encoding="utf-8")
        (spec / "samples" / "02.in").write_text("1 -5\n", encoding="utf-8")
        (spec / "samples" / "02.out").write_text("-5\n", encoding="utf-8")
        self.spec = spec

    def test_attempt_two_fixes_the_prefix_and_the_blank_line(self):
        class Recording:
            def __init__(self, stub):
                self.stub = stub
                self.prompts = []

            def complete(self, prompt, attempt):
                self.prompts.append(prompt)
                return self.stub.complete(prompt, attempt)

            def describe(self):
                return self.stub.describe()

        provider = Recording(StubProvider(self.stub))
        outcome = build_assets(self.spec, self.tmp / "out", provider, attempts=2,
                               workroot=str(self.tmp))
        self.assertEqual(outcome.attempts, 2)
        self.assertTrue(outcome.checks.ok, outcome.checks.lines())
        second = provider.prompts[1]
        self.assertIn("the validator refused the official sample", second)
        self.assertIn("'s = '", second, "the retry must quote the prefix it invented")
        self.assertIn("the sample reads : 2 3 4", second)
        self.assertIn("validator.py is the file to fix", second)


if __name__ == "__main__":
    unittest.main(verbosity=2)
