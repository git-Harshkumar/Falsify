"""The new-problem form's own payload, posted to the parse endpoint.

A 422 on every paste, with nothing but "Unprocessable Entity" on screen, is what a
contract break between the form and the route looks like from the outside: FastAPI
refuses the body and the reason never reaches the person pasting.

This posts exactly what `api.parsePaste` builds - one JSON object with a `paste` field -
and holds the answer at 200, plus the two failures that must stay diagnosable.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fastapi.testclient import TestClient
except Exception:                                    # noqa: BLE001 - optional dependency
    TestClient = None


@unittest.skipUnless(TestClient, "needs fastapi's TestClient")
class ParseContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="parse-contract-")
        self.addCleanup(lambda: None)
        for name, value in (("JUDGE_PROVIDER", "stub"),
                            ("JUDGE_STUB_DIR", str(ROOT / "stubs" / "custom_kth")),
                            ("JUDGE_CUSTOM_DIR", self.tmp)):
            self.addCleanup(os.environ.pop, name, None)
            os.environ[name] = value
        os.environ.pop("GEMINI_API_KEY", None)
        from api.app import app                          # imported after the environment
        self.client = TestClient(app)

    def _paste(self):
        return (ROOT / "specs" / "kth_distinct" / "statement.md").read_text(
            encoding="utf-8") + (
            "\nExample 1:\nInput: arr = [\"d\",\"b\",\"c\",\"b\",\"c\",\"a\"], k = 2\n"
            "Output: \"a\"\n")

    def test_the_forms_payload_is_accepted(self):
        # exactly what web/src/api.ts parsePaste sends: one JSON object, a `paste` field
        payload = {"paste": self._paste()}
        response = self.client.post("/api/custom/parse", json=payload)
        self.assertEqual(response.status_code, 200, response.text[:400])
        body = response.json()
        self.assertIn("statement", body)
        self.assertTrue(body["samples"])

    def test_a_body_without_paste_says_which_field_is_missing(self):
        response = self.client.post("/api/custom/parse", json={"statement": "x"})
        self.assertEqual(response.status_code, 422)
        detail = response.json().get("detail")
        self.assertIsInstance(detail, list)
        self.assertEqual(detail[0]["loc"][-1], "paste",
                         "the reason has to name the field: %r" % (detail,))

    def test_an_unreadable_paste_is_our_422_with_a_message(self):
        response = self.client.post("/api/custom/parse", json={"paste": ""})
        self.assertEqual(response.status_code, 422)
        body = response.json()
        self.assertEqual(body.get("error"), "paste_unreadable")
        self.assertTrue(body.get("message"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
