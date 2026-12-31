"""Transient upstream failures retry without spending a suite-generation attempt."""

import io
import json
import shutil
import os
import socket
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import call, patch

from judgekit.assets import Refused, build_assets
from judgekit.providers import GeminiProvider, StubProvider

ROOT = Path(__file__).resolve().parent.parent
STUB = ROOT / "stubs" / "custom_kth"
SPEC = ROOT / "specs" / "kth_distinct"


class FakeResponse:
    def __init__(self, reply):
        self.body = json.dumps({
            "candidates": [{"content": {"parts": [{"text": reply}]}}]
        }).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


def _http_error(status, body="upstream failure"):
    return urllib.error.HTTPError(
        "https://generativelanguage.googleapis.com/", status, "upstream failure", {},
        io.BytesIO(body.encode("utf-8")))


class ProviderRetryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="provider-retry-test-")
        self.addCleanup(self.tmp.cleanup)
        self.reply = StubProvider(STUB).complete("ignored prompt", 1)

    def _build(self, provider, attempts=3, budget=0.0):
        """No real waiting: the budget is what decides how long a dead provider is retried,
        and these tests hand it zero so a dead provider is reported at once."""
        root = Path(self.tmp.name)
        return build_assets(SPEC, root / "generated", provider, attempts=attempts,
                            workroot=str(root), provider_budget_s=budget,
                            sleep=lambda seconds: None)

    def test_503_then_good_reply_succeeds_on_same_suite_attempt(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            provider = GeminiProvider()
            response = FakeResponse(self.reply)
            with patch("urllib.request.urlopen",
                       side_effect=[_http_error(503), response]) as urlopen, \
                    patch("judgekit.providers._sleep") as sleep:
                outcome = self._build(provider)

        self.assertEqual(outcome.attempts, 1)
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_400_fails_without_retry(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            provider = GeminiProvider()
            with patch("urllib.request.urlopen", side_effect=[_http_error(400)]) as urlopen, \
                    patch("judgekit.providers._sleep") as sleep:
                with self.assertRaises(Refused) as caught:
                    self._build(provider)

        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()
        self.assertIn("Gemini returned HTTP 400", caught.exception.message)
        self.assertEqual(caught.exception.attempts, 0)

    def test_exhausted_503_retries_report_count_and_last_status(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            provider = GeminiProvider()
            with patch("urllib.request.urlopen",
                       side_effect=[_http_error(503), _http_error(503),
                                    _http_error(503)]) as urlopen, \
                    patch("judgekit.providers._sleep") as sleep:
                with self.assertRaises(Refused) as caught:
                    self._build(provider)

        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(1.0), call(2.0)])
        # a provider that stays down is reported as unavailable, and it never used up an
        # attempt: no model answer was ever received
        self.assertIn("provider unavailable", caught.exception.message)
        self.assertIn("last status HTTP 503", caught.exception.message)
        self.assertEqual(caught.exception.attempts, 0)

    def test_network_timeout_is_retried(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            provider = GeminiProvider()
            response = FakeResponse(self.reply)
            with patch("urllib.request.urlopen",
                       side_effect=[urllib.error.URLError(socket.timeout("timed out")),
                                    response]) as urlopen, \
                    patch("judgekit.providers._sleep") as sleep:
                reply = provider.complete("ignored prompt", 1)

        self.assertEqual(reply, self.reply)
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_404_model_message_is_preserved_and_not_retried(self):
        error_body = '{"error":"model no longer available"}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            provider = GeminiProvider()
            with patch("urllib.request.urlopen",
                       side_effect=[_http_error(404, error_body)]) as urlopen, \
                    patch("judgekit.providers._sleep") as sleep:
                with self.assertRaises(Refused) as caught:
                    self._build(provider)

        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()
        self.assertIn("Gemini returned HTTP 404: " + error_body, caught.exception.message)
        self.assertEqual(caught.exception.attempts, 0)


class Recording:
    """A stub provider that keeps every prompt it was given."""

    def __init__(self, stub):
        self.stub = stub
        self.prompts = []

    def complete(self, prompt, attempt):
        self.prompts.append((attempt, prompt))
        return self.stub.complete(prompt, attempt)

    def describe(self):
        return self.stub.describe()


class GenerationRetryTest(unittest.TestCase):
    """What a failed attempt and a dead provider each do to the next prompt."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="generation-retry-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _copy_stub(self, name="stub-copy"):
        stub = self.root / name
        shutil.copytree(str(STUB), str(stub))
        return stub

    def _build(self, stub, attempts=3, budget=0.0):
        provider = Recording(StubProvider(stub))
        steps = []
        try:
            outcome = build_assets(SPEC, self.root / "out", provider, attempts=attempts,
                                   workroot=str(self.root), provider_budget_s=budget,
                                   sleep=lambda seconds: None, on_step=steps.append)
        except Refused as exc:
            return None, provider, steps, exc
        return outcome, provider, steps, None

    def test_two_503s_then_a_good_reply_still_generates_on_attempt_1(self):
        stub = self._copy_stub("stub-503")
        (stub / "errors.txt").write_text("HTTP 503 service unavailable\n"
                                         "HTTP 503 service unavailable\n", encoding="utf-8")
        outcome, provider, steps, refused = self._build(stub, budget=30.0)
        self.assertIsNone(refused)
        self.assertEqual(outcome.attempts, 1, "a 503 is not the model's answer")
        self.assertEqual(len(provider.stub.calls), 3, provider.stub.calls)
        self.assertEqual(provider.stub.calls[-1][2], "attempt1")
        self.assertEqual([s["type"] for s in steps].count("provider_retry"), 2)
        self.assertEqual([s["type"] for s in steps].count("attempt"), 1,
                         "the retry must not use up an attempt")

    def test_a_dead_provider_is_reported_as_unavailable_not_as_an_attempt(self):
        stub = self._copy_stub("stub-down")
        (stub / "errors.txt").write_text("\n".join(["HTTP 503 down"] * 50) + "\n",
                                         encoding="utf-8")
        outcome, provider, steps, refused = self._build(stub, budget=0.0)
        self.assertIsNotNone(refused)
        self.assertIn("provider unavailable", refused.message)
        self.assertEqual(refused.attempts, 0, "no attempt was used up")

    def test_the_second_prompt_names_every_check_that_failed(self):
        stub = self._copy_stub("stub-broken-gen")
        # one generator shape now prints something the validator refuses
        gen = stub / "attempt1" / "gen.py"
        gen.write_text(gen.read_text(encoding="utf-8").replace(
            "def main():", "def main():\n    print(10 ** 9)  # out of range on purpose\n    return"),
            encoding="utf-8")
        (stub / "attempt2").mkdir()
        for item in (stub / "attempt1").iterdir():
            shutil.copy(str(item), str(stub / "attempt2" / item.name))
        outcome, provider, steps, refused = self._build(stub, attempts=2)
        failed = [s["name"] for s in steps
                  if s["type"] == "check" and s["attempt"] == 1 and not s["ok"]]
        self.assertTrue(failed, "the first attempt was supposed to fail")
        second_prompt = provider.prompts[1][1]
        for name in failed[:3]:
            self.assertIn(name, second_prompt,
                          "attempt 2 must be told which check failed: %s" % name)
        self.assertIn("input shapes", second_prompt)
        self.assertIn("Cover each one", second_prompt)

    def test_a_brute_that_contradicts_a_sample_is_shown_side_by_side(self):
        stub = self._copy_stub("stub-bad-brute")
        brute = stub / "attempt1" / "brute.py"
        brute.write_text(brute.read_text(encoding="utf-8").replace(
            "if __name__ == \"__main__\":", "if __name__ == \"__main__\":\n"
            "    import sys; sys.stdout.write('WRONG\\n'); raise SystemExit(0)"),
            encoding="utf-8")
        outcome, provider, steps, refused = self._build(stub, attempts=2)
        second_prompt = provider.prompts[1][1]
        self.assertIn("brute.py disagrees with the official sample", second_prompt)
        self.assertIn("input    :", second_prompt)
        self.assertIn("expected :", second_prompt)
        self.assertIn("brute.py :", second_prompt)
        self.assertIn("brute.py is the file to fix", second_prompt)

    def test_a_refusal_names_the_brute_rather_than_the_generator(self):
        stub = self._copy_stub("stub-bad-brute-2")
        brute = stub / "attempt1" / "brute.py"
        brute.write_text(brute.read_text(encoding="utf-8").replace(
            "if __name__ == \"__main__\":", "if __name__ == \"__main__\":\n"
            "    import sys; sys.stdout.write('WRONG\\n'); raise SystemExit(0)"),
            encoding="utf-8")
        outcome, provider, steps, refused = self._build(stub, attempts=1)
        self.assertIsNotNone(refused)
        self.assertIn("brute.py never matched the official samples", refused.message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
