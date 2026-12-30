"""Custom problems: the cache, the caps, and the refusals that cost nothing.

Every test here runs on the stub provider (recorded replies in
`stubs/custom_kth/`), so nothing calls a model and nothing is spent. What is
tested is the part that decides whether a model is asked at all:

  * the cache key covers the statement and every sample, and is stable across
    line endings, so the same problem typed twice is generated once
  * a second submission is served from disk with no provider call
  * no key, no stub folder, no samples, too much text: refused before the model
  * the per-client hourly cap and the global daily cap both trip, and the daily
    counter survives a restart
  * the cache lives outside the repo, and a restart finds what it holds

What this does NOT establish: that a real model writes a usable suite. That
needs a key, and this build makes no paid call.

    python -m unittest discover -s tests -v
    python tests/test_custom_problems.py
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

from api.custom import CustomError, CustomProblems, cache_key   # noqa: E402
from api.service import Settings                                # noqa: E402

STUB = ROOT / "stubs" / "custom_kth"
STATEMENT = (ROOT / "specs" / "kth_distinct" / "statement.md").read_text(
    encoding="utf-8")
SAMPLES = [
    {"input": "6 2\nd b c b c a\n", "output": "a"},
    {"input": "3 1\naaa aa a\n", "output": "aaa"},
    {"input": "3 3\na b a\n", "output": ""},
]


def _settings(directory, **overrides):
    """Settings pointed at a temp cache. The provider comes from the environment,
    which Base.setUp puts on the recorded replies for every test."""
    settings = Settings()
    settings.custom_dir = Path(directory)
    settings.custom_attempts = 3
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


def _wait(job, store, timeout=120):
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        if job.status in ("ready", "refused", "error"):
            return job
        time.sleep(0.05)
    raise AssertionError("the generation did not finish: %s" % job.status)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="custom-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for name in ("JUDGE_PROVIDER", "JUDGE_STUB_DIR", "GEMINI_API_KEY", "JUDGE_MODEL"):
            self.addCleanup(os.environ.pop, name, None)
        os.environ["JUDGE_PROVIDER"] = "stub"
        os.environ["JUDGE_STUB_DIR"] = str(STUB)
        os.environ.pop("GEMINI_API_KEY", None)

    def store(self, **overrides):
        return CustomProblems(_settings(self.tmp, **overrides))


class KeyTest(Base):
    def test_the_same_problem_is_one_key(self):
        a = cache_key(STATEMENT, SAMPLES)
        b = cache_key(STATEMENT, SAMPLES)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 64)

    def test_line_endings_do_not_make_a_second_entry(self):
        crlf = STATEMENT.replace("\n", "\r\n")
        self.assertEqual(cache_key(STATEMENT, SAMPLES), cache_key(crlf, SAMPLES))

    def test_a_changed_sample_is_a_different_problem(self):
        other = [dict(SAMPLES[0], output="b")] + SAMPLES[1:]
        self.assertNotEqual(cache_key(STATEMENT, SAMPLES), cache_key(STATEMENT, other))

    def test_a_changed_statement_is_a_different_problem(self):
        self.assertNotEqual(cache_key(STATEMENT, SAMPLES),
                            cache_key(STATEMENT + "\nExtra constraint: none.\n", SAMPLES))


class GenerationTest(Base):
    def test_generates_once_then_serves_the_cache(self):
        store = self.store()
        calls = []
        real = store.provider_factory

        def factory(*args, **kwargs):
            provider = real(*args, **kwargs)
            calls.append(provider.describe())
            return provider

        store.provider_factory = factory

        first = _wait(store.create(STATEMENT, SAMPLES, "1.2.3.4"), store)
        self.assertEqual(first.status, "ready", first.error)
        self.assertEqual(first.cache, "miss")
        self.assertEqual(first.provider_calls, 1, "the stub should have been asked once")
        self.assertEqual(len(calls), 1)
        problem = first.problem
        self.assertRegex(problem.id, r"^custom_[0-9a-f]{12}$")
        self.assertTrue((problem.dir / "meta.json").is_file())
        self.assertTrue((problem.dir / "brute.py").is_file())
        self.assertTrue((problem.dir / "generated" / "manifest.json").is_file())

        second = store.create(STATEMENT, SAMPLES, "1.2.3.4")
        self.assertEqual(second.status, "ready")
        self.assertEqual(second.cache, "hit")
        self.assertEqual(second.provider_calls, 0, "a cache hit must not call the model")
        self.assertEqual(second.problem.id, problem.id)
        self.assertEqual(len(calls), 1, "the provider factory ran twice")
        self.assertEqual(store.totals["cache_hits"], 1)

    def test_the_generation_reports_each_self_check_rule(self):
        store = self.store()
        job = _wait(store.create(STATEMENT, SAMPLES, "1.2.3.4"), store)
        kinds = [step["kind"] for step in job.steps]
        self.assertIn("attempt", kinds)
        self.assertIn("check", kinds)
        self.assertIn("accepted", kinds)
        checks = [s for s in job.steps if s["kind"] == "check"]
        self.assertGreaterEqual(len(checks), 6)
        self.assertTrue(all(c["ok"] for c in checks), checks)
        names = " ".join(c["name"] for c in checks)
        self.assertIn("compiles", names)
        self.assertIn("answered by brute.py", names)

    def test_the_cache_is_outside_the_repo_and_survives_a_restart(self):
        store = self.store()
        job = _wait(store.create(STATEMENT, SAMPLES, "1.2.3.4"), store)
        cache = Path(store.dir).resolve()
        self.assertNotIn(str(ROOT.resolve()), str(cache))
        self.assertTrue(any(cache.iterdir()))

        again = CustomProblems(_settings(self.tmp))
        self.assertIn(job.problem.id, again.problems)
        hit = again.create(STATEMENT, SAMPLES, "5.6.7.8")
        self.assertEqual(hit.cache, "hit")
        self.assertEqual(hit.provider_calls, 0)

    def test_a_problem_without_samples_never_reaches_the_model(self):
        store = self.store()
        asked = []
        store.provider_factory = lambda *a, **k: asked.append(a) or None
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT, [], "1.2.3.4")
        self.assertEqual(caught.exception.code, "bad_request")
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("at least one sample", caught.exception.message)
        self.assertEqual(asked, [])
        self.assertEqual(store.jobs, {})

    def test_an_empty_statement_is_refused(self):
        store = self.store()
        with self.assertRaises(CustomError) as caught:
            store.create("   \n", SAMPLES, "1.2.3.4")
        self.assertEqual(caught.exception.code, "bad_request")


class RefusalTest(Base):
    def test_no_key_refuses_and_says_which_key(self):
        os.environ["JUDGE_PROVIDER"] = "gemini"
        os.environ.pop("GEMINI_API_KEY", None)
        store = CustomProblems(_settings(self.tmp))
        limits = store.limits()
        self.assertFalse(limits["enabled"])
        self.assertIn("GEMINI_API_KEY", limits["reason"])
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT, SAMPLES, "1.2.3.4")
        self.assertEqual(caught.exception.status, 422)
        self.assertEqual(caught.exception.code, "statement_not_enabled")
        self.assertIn("GEMINI_API_KEY", caught.exception.message)
        self.assertIn("will not fall back to a stub", caught.exception.message)

    def test_stub_without_a_fixture_folder_refuses(self):
        os.environ["JUDGE_PROVIDER"] = "stub"
        os.environ.pop("JUDGE_STUB_DIR", None)
        store = CustomProblems(_settings(self.tmp))
        self.assertFalse(store.limits()["enabled"])
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT, SAMPLES, "1.2.3.4")
        self.assertIn("JUDGE_STUB_DIR", caught.exception.message)

    def test_an_unknown_provider_refuses(self):
        os.environ["JUDGE_PROVIDER"] = "openai"
        store = CustomProblems(_settings(self.tmp))
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT, SAMPLES, "1.2.3.4")
        self.assertIn("is not a provider", caught.exception.message)

    def test_a_statement_over_the_limit_is_refused_with_both_numbers(self):
        store = self.store(custom_statement_bytes=200)
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT, SAMPLES, "1.2.3.4")
        self.assertEqual(caught.exception.status, 413)
        self.assertIn("200", caught.exception.message)

    def test_too_many_samples_is_refused(self):
        store = self.store(custom_samples=2)
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT, SAMPLES, "1.2.3.4")
        self.assertEqual(caught.exception.status, 413)
        self.assertIn("3 samples", caught.exception.message)

    def test_a_sample_without_an_output_is_refused(self):
        store = self.store()
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT, [{"input": "1 1\nx\n"}], "1.2.3.4")
        self.assertIn('"output"', caught.exception.message)


class CapTest(Base):
    def test_the_hourly_cap_trips_and_a_cache_hit_is_still_free(self):
        store = self.store(custom_per_hour=1)
        first = _wait(store.create(STATEMENT, SAMPLES, "1.2.3.4"), store)
        self.assertEqual(first.status, "ready")
        hit = store.create(STATEMENT, SAMPLES, "1.2.3.4")
        self.assertEqual(hit.cache, "hit", "a cache hit must not count against the cap")
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT + "\nSecond problem.\n", SAMPLES, "1.2.3.4")
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(caught.exception.code, "rate_limited")
        self.assertGreater(caught.exception.retry_after, 0)
        # another client has its own window
        other = _wait(store.create(STATEMENT + "\nThird problem.\n", SAMPLES, "5.6.7.8"),
                      store)
        self.assertEqual(other.status, "ready")

    def test_the_daily_cap_trips_across_clients(self):
        store = self.store(custom_per_hour=10, custom_per_day=1)
        self.assertEqual(_wait(store.create(STATEMENT, SAMPLES, "1.1.1.1"), store).status,
                         "ready")
        with self.assertRaises(CustomError) as caught:
            store.create(STATEMENT + "\nSecond.\n", SAMPLES, "2.2.2.2")
        self.assertEqual(caught.exception.code, "daily_limit")
        self.assertIn("1 new problem", caught.exception.message)

    def test_the_daily_counter_survives_a_restart(self):
        store = self.store(custom_per_day=1, custom_per_hour=10)
        _wait(store.create(STATEMENT, SAMPLES, "1.1.1.1"), store)
        restarted = CustomProblems(_settings(self.tmp, custom_per_day=1,
                                             custom_per_hour=10))
        self.assertEqual(restarted.day_count, 1)
        with self.assertRaises(CustomError) as caught:
            restarted.create(STATEMENT + "\nSecond.\n", SAMPLES, "2.2.2.2")
        self.assertEqual(caught.exception.code, "daily_limit")

    def test_usage_is_reported_where_the_ui_can_read_it(self):
        store = self.store(custom_per_day=3)
        _wait(store.create(STATEMENT, SAMPLES, "1.1.1.1"), store)
        limits = store.limits()
        self.assertEqual(limits["usage"]["today"], 1)
        self.assertEqual(limits["usage"]["per_day"], 3)
        self.assertEqual(limits["caps"]["statement_bytes"], 8000)
        self.assertEqual(limits["caps"]["samples"], 6)
        self.assertIn("per hour", store.caps_text())


class CatalogTest(Base):
    def test_a_generated_problem_looks_like_a_bundled_one(self):
        store = self.store()
        job = _wait(store.create(STATEMENT, SAMPLES, "1.2.3.4"), store)
        entry = job.problem.catalog()
        for key in ("id", "name", "limits", "time_limit_ms", "oracle_max_n",
                    "multi_test", "statement", "samples"):
            self.assertIn(key, entry)
        self.assertEqual(entry["source"], "custom")
        self.assertEqual(entry["samples"][0]["output"], "a")
        self.assertIn("n", entry["limits"])
        self.assertEqual(store.catalog()[0]["id"], job.problem.id)


if __name__ == "__main__":
    unittest.main(verbosity=2)
