"""Transient upstream failures retry without spending a suite-generation attempt."""

import io
import json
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

    def _build(self, provider, attempts=3):
        root = Path(self.tmp.name)
        return build_assets(SPEC, root / "generated", provider, attempts=attempts,
                            workroot=str(root))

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
        self.assertIn("after 2 retries", caught.exception.message)
        self.assertIn("last status HTTP 503", caught.exception.message)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
