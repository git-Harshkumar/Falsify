"""The custom-suite cache and CONTRACT_VERSION: what a contract change invalidates.

The question this answers, because it came up as "the old `format` refusal is still
happening": the key is a hash of the statement, every sample and CONTRACT_VERSION, so
a suite built under contract 1 is never *served* for a contract 2 request. What was
missing is the other half - such a suite stayed on disk, was loaded at startup, was
listed in the catalog and could still be run by id. Running it gives the old refusal
back with nothing on screen to explain it.

So the tests here are:

  * the key changes when the contract changes, and only then
  * a suite built under an older contract is set aside on load: not listed, not
    runnable, not deleted, and visible as a count
  * the same statement submitted again is a cache miss, so it is rebuilt under the
    current contract
  * the run against a set-aside id says why, instead of "no longer available"

    python -m unittest discover -s tests -v
    python tests/test_cache_contract.py
"""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api import custom as custom_module                        # noqa: E402
from api.custom import (CONTRACT_VERSION, STALE_DIR, CustomProblems,  # noqa: E402
                        cache_key)
from api.service import Settings                               # noqa: E402
from judgekit.contract import CONTRACT_VERSION as KIT_VERSION   # noqa: E402

STUB = ROOT / "stubs" / "custom_kth"
STATEMENT = (ROOT / "specs" / "kth_distinct" / "statement.md").read_text(encoding="utf-8")
SAMPLES = [
    {"input": "6 2\nd b c b c a\n", "output": "a"},
    {"input": "3 1\naaa aa a\n", "output": "aaa"},
    {"input": "3 3\na b a\n", "output": ""},
]


def _settings(directory):
    settings = Settings()
    settings.custom_dir = Path(directory)
    settings.custom_attempts = 3
    return settings


def _wait(job, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if job.status in ("ready", "refused", "error"):
            return job
        time.sleep(0.05)
    raise AssertionError("the generation did not finish: %s" % job.status)


def _entry(directory, key, contract=None, problem_id=None):
    """A cache entry on disk, the way a build writes one. `contract=None` is a
    record from before the contract was stamped in it, i.e. a contract 1 suite."""
    problem_id = problem_id or "custom_" + key[:12]
    folder = Path(directory) / key
    problem = folder / "problem"
    problem.mkdir(parents=True)
    for name in ("gen.py", "validator.py", "brute.py"):
        (problem / name).write_text("print()\n", encoding="utf-8")
    (problem / "meta.json").write_text(json.dumps({
        "name": "Kth Distinct String in an Array",
        "limits": {"n": {"min": 1, "max": 1000}},
        "format": {"count_token": 0, "list_start": 2, "scalar_tokens": [1]},
    }), encoding="utf-8")
    record = {"id": problem_id, "key": key, "statement": STATEMENT, "samples": SAMPLES,
              "name": "Kth Distinct String in an Array", "created": "2026-12-20T10:00:00",
              "attempts": 1, "provider": "stub"}
    if contract is not None:
        record["contract"] = contract
    (folder / "record.json").write_text(json.dumps(record), encoding="utf-8")
    return folder, problem_id


class KeyTest(unittest.TestCase):
    def test_the_contract_is_in_the_key(self):
        with patch.object(custom_module, "CONTRACT_VERSION", "1"):
            old = cache_key(STATEMENT, SAMPLES)
        with patch.object(custom_module, "CONTRACT_VERSION", "2"):
            new = cache_key(STATEMENT, SAMPLES)
        self.assertNotEqual(old, new, "a contract change must not reuse the old key")

    def test_the_same_contract_and_problem_is_one_key(self):
        self.assertEqual(cache_key(STATEMENT, SAMPLES), cache_key(STATEMENT, SAMPLES))
        self.assertEqual(CONTRACT_VERSION, KIT_VERSION,
                         "the API and the asset pipeline must agree on the version")


class SetAsideTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cache-contract-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for name in ("JUDGE_PROVIDER", "JUDGE_STUB_DIR", "GEMINI_API_KEY", "JUDGE_MODEL"):
            self.addCleanup(os.environ.pop, name, None)
        os.environ["JUDGE_PROVIDER"] = "stub"
        os.environ["JUDGE_STUB_DIR"] = str(STUB)
        os.environ.pop("GEMINI_API_KEY", None)

    def test_a_suite_from_an_older_contract_is_not_listed_and_not_runnable(self):
        folder, problem_id = _entry(self.tmp, "a" * 64)          # no contract stamped
        store = CustomProblems(_settings(self.tmp))
        self.assertEqual(store.catalog(), [])
        self.assertIsNone(store.get(problem_id))
        self.assertIsNone(store.problem_dir(problem_id))
        self.assertEqual(store.stale_reason(problem_id), "1")
        self.assertEqual(store.limits()["usage"]["set_aside"], 1)
        self.assertFalse(folder.exists(), "it should have been moved, not left in place")
        moved = Path(self.tmp) / STALE_DIR / ("a" * 64)
        self.assertTrue((moved / "record.json").is_file())
        self.assertTrue((moved / "problem" / "meta.json").is_file(),
                        "nothing is deleted; moving it back is a rename")

    def test_a_suite_from_the_current_contract_loads(self):
        _, problem_id = _entry(self.tmp, "b" * 64, contract=CONTRACT_VERSION)
        store = CustomProblems(_settings(self.tmp))
        self.assertEqual([p["id"] for p in store.catalog()], [problem_id])
        self.assertEqual(store.stale_reason(problem_id), "")

    def test_a_stamped_older_contract_is_set_aside_too(self):
        _, problem_id = _entry(self.tmp, "c" * 64, contract="1")
        store = CustomProblems(_settings(self.tmp))
        self.assertIsNone(store.get(problem_id))
        self.assertEqual(store.stale_reason(problem_id), "1")

    def test_the_same_statement_is_rebuilt_rather_than_served(self):
        _entry(self.tmp, "d" * 64)                               # a contract 1 suite
        store = CustomProblems(_settings(self.tmp))
        self.assertEqual(store.catalog(), [], "the old entry must not be served")
        job = _wait(store.create(STATEMENT, SAMPLES, "1.2.3.4"))
        self.assertEqual(job.cache, "miss", "a contract change is a cache miss, not a hit")
        self.assertEqual(job.status, "ready", job.error)
        self.assertNotEqual(job.problem.key, "d" * 64)

    def test_a_set_aside_id_explains_itself_instead_of_vanishing(self):
        from api.service import Service
        _, problem_id = _entry(self.tmp, "e" * 64)
        service = Service.__new__(Service)
        service.problems = {}
        service.custom = CustomProblems(_settings(self.tmp))
        message = service._missing_problem_message(problem_id)
        self.assertIn("older asset contract (1)", message)
        self.assertIn("Make the problem again", message)
        self.assertIn("no longer available",
                      service._missing_problem_message("custom_nothere"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
