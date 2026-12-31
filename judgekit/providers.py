"""Where the model call happens. One interface, three implementations.

    Provider.complete(prompt, attempt) -> reply text

  StubProvider    returns a recorded reply from a fixture folder. No network, no
                  key, no spend. Generation tests use this provider.
  GeminiProvider  the real thing. Tests mock its HTTP transport; no live API call
                  or paid key is used by the test suite.

Nothing else in judgekit talks to a network. The search, the minimiser and the
verdict never see a model.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import time
from pathlib import Path

_sleep = time.sleep


class ProviderError(Exception):
    """The model did not answer.

    `retryable` separates "the provider is down right now" - a 503, a timeout, a dropped
    connection - from "this call can never work" - a missing stub fixture, a bad key, a
    malformed endpoint. Only the first kind is worth retrying without using up an attempt.
    """

    def __init__(self, message, status=None, retryable=True):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class Provider:
    name = "provider"

    def complete(self, prompt, attempt):
        raise NotImplementedError

    def complete_text(self, prompt, attempt, role="text", suffix=".txt"):
        """A plain-text answer: a hint, or a corrected program.

        Separate from `complete` because that one asks for the asset JSON and sets
        `responseMimeType: application/json`; a hint is prose and a fix is code, and
        asking for either as JSON would only make the model wrap it.
        """
        raise NotImplementedError

    def describe(self):
        return self.name


# --------------------------------------------------------------------------- stub
class StubProvider(Provider):
    """Replays recorded replies from a fixture folder.

    Layout of a fixture folder (one folder per stub scenario):

        attempt1.txt        a raw reply, returned verbatim (use this to fake a
                            malformed answer: prose, truncated JSON, nothing at all)
        attempt1/           a reply assembled from real files in this folder:
                              meta.json, gen.py, validator.py, brute.py,
                              shrink.py (optional), explain.py (optional),
                              notes.txt (optional)

    Attempt N uses attemptN if it exists, else the highest attempt below N, else
    the lowest one available. So a single good fixture answers every attempt
    identically, and a fixture with attempt1 and attempt2 shows a model that
    fixes its mistake on the second try.
    """

    def __init__(self, directory):
        self.dir = Path(directory).expanduser().resolve()
        if not self.dir.is_dir():
            raise ProviderError("no such stub folder: %s" % self.dir, retryable=False)
        self.available = sorted({self._index(p) for p in self.dir.iterdir()
                                 if self._index(p) is not None})
        if not self.available:
            raise ProviderError("%s holds no attempt1.txt or attempt1/ fixture" % self.dir,
                                retryable=False)
        self.name = "stub:%s" % self.dir.name
        self.calls = []

    @staticmethod
    def _index(path):
        stem = path.stem if path.is_file() else path.name
        if not stem.startswith("attempt"):
            return None
        rest = stem[len("attempt"):]
        return int(rest) if rest.isdigit() else None

    def _pick(self, attempt):
        if attempt in self.available:
            return attempt
        below = [n for n in self.available if n < attempt]
        if below:
            return max(below)
        return min(self.available)

    def _next_failure(self):
        """A queued failure to raise before any reply, one line at a time from
        `errors.txt` in the stub folder. This is how a test asks for "503, 503, then a
        good reply" without a network: the file shrinks as the failures are spent."""
        path = self.dir / "errors.txt"
        if not path.is_file():
            return None
        lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                 if line.strip()]
        if not lines:
            return None
        head, rest = lines[0], lines[1:]
        path.write_text(("\n".join(rest) + "\n") if rest else "", encoding="utf-8")
        return head

    def complete(self, prompt, attempt):
        failure = self._next_failure()
        if failure is not None:
            status = None
            parts = failure.split()
            if len(parts) >= 2 and parts[0].upper() == "HTTP" and parts[1].isdigit():
                status = int(parts[1])
            self.calls.append((attempt, None, "error: " + failure))
            raise ProviderError(failure, status=status)
        index = self._pick(attempt)
        raw = self.dir / ("attempt%d.txt" % index)
        if raw.is_file():
            text = raw.read_text(encoding="utf-8")
            self.calls.append((attempt, index, raw.name))
            return text
        folder = self.dir / ("attempt%d" % index)
        if not folder.is_dir():
            raise ProviderError("stub fixture for attempt %d is missing in %s"
                                % (index, self.dir), retryable=False)
        meta_path = folder / "meta.json"
        if not meta_path.is_file():
            raise ProviderError("%s has no meta.json" % folder, retryable=False)
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ProviderError("%s is not valid JSON: %s" % (meta_path, exc), retryable=False)
        reply = {"meta": meta}
        for key, filename in (("gen_py", "gen.py"), ("validator_py", "validator.py"),
                              ("brute_py", "brute.py"), ("shrink_py", "shrink.py"),
                              ("explain_py", "explain.py")):
            path = folder / filename
            if path.is_file():
                reply[key] = path.read_text(encoding="utf-8")
        notes = folder / "notes.txt"
        reply["notes"] = (notes.read_text(encoding="utf-8").strip() if notes.is_file()
                          else "stub fixture %s" % folder.name)
        self.calls.append((attempt, index, str(folder.name)))
        return json.dumps(reply, indent=2)

    def complete_text(self, prompt, attempt, role="text", suffix=".txt"):
        """Replay a recorded answer for this role: `<role><suffix>` in the stub folder.

        No attempt folders and no JSON: a hint is `hint.txt`, a corrected C++ program
        is `fix.cpp`. Missing is an error that names the file to add, never an empty
        answer dressed up as one.
        """
        # a hardening round asks again and again, so a fixture may be per attempt:
        # fix2.cpp for round 2, fix.cpp for any round that has no file of its own
        path = self.dir / (role + str(attempt) + suffix)
        if not path.is_file():
            path = self.dir / (role + suffix)
        if not path.is_file():
            raise ProviderError(
                "the stub folder %s has no %s%s, so there is no recorded %s to replay. "
                "Add the file, or run with a real provider."
                % (self.dir, role, suffix, role))
        self.calls.append((attempt, None, path.name))
        return path.read_text(encoding="utf-8")

    def describe(self):
        return "stub:%s (%s)" % (self.dir.name, ", ".join("attempt%d" % n for n in self.available))


# ------------------------------------------------------------------------- gemini
GEMINI_ENDPOINT = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   "{model}:generateContent")


class GeminiProvider(Provider):
    """Real model call. Live API behavior is unverified here: tests mock the HTTP
    transport, and the test suite makes no paid request.

    To use it you need a Gemini API key of your own in the environment:

        setx GEMINI_API_KEY "your-key"        (Windows, then open a new terminal)
        export GEMINI_API_KEY=your-key        (macOS / Linux)

    then add --provider gemini. JUDGE_MODEL overrides the model name.
    """

    name = "gemini"

    def __init__(self, model=None, timeout=180):
        self.key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not self.key:
            raise ProviderError(
                "GEMINI_API_KEY is not set. This build ships no key and calls no paid "
                "API; see the README for the two lines that wire your own key in, or "
                "run with --provider stub to use the recorded fixtures.")
        self.model = model or os.environ.get("JUDGE_MODEL", "gemini-3.8-flash")
        self.timeout = timeout

    def complete(self, prompt, attempt):
        return self._post(prompt, attempt, json_mode=True)

    def complete_text(self, prompt, attempt, role="text", suffix=".txt"):
        return self._post(prompt, attempt, json_mode=False)

    def _post(self, prompt, attempt, json_mode=True):
        import urllib.error
        import urllib.request

        config = {"temperature": 0.2}
        if json_mode:
            config["responseMimeType"] = "application/json"
        body = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        }).encode("utf-8")
        request = urllib.request.Request(
            GEMINI_ENDPOINT.format(model=self.model), data=body, method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.key})

        # Three upstream tries share the configured timeout. Backoff is capped at
        # three seconds total (one, then two seconds at the default timeout).
        budget = max(0.001, float(self.timeout))
        deadline = time.monotonic() + budget
        backoff_total = min(3.0, budget * 0.1)
        delays = (backoff_total / 3.0, backoff_total * 2.0 / 3.0)
        last_message = "the Gemini call failed"
        last_status = None
        payload = None

        for request_attempt in range(1, 4):
            remaining = deadline - time.monotonic()
            delay_reserve = sum(delays[request_attempt - 1:])
            tries_left = 4 - request_attempt
            request_timeout = (remaining - delay_reserve) / tries_left
            if request_timeout <= 0:
                break
            try:
                with urllib.request.urlopen(request, timeout=request_timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:500]
                last_status = exc.code
                last_message = "Gemini returned HTTP %s: %s" % (exc.code, detail)
                retryable = exc.code == 429 or 500 <= exc.code <= 599
            except (urllib.error.URLError, http.client.HTTPException, socket.timeout,
                    TimeoutError, ConnectionError, OSError) as exc:
                last_status = None
                last_message = "the Gemini call failed: %s" % exc
                retryable = True
            except Exception as exc:
                raise ProviderError("the Gemini call failed: %s" % exc)

            if not retryable:
                # 400, 404, a bad key: retrying cannot help, so this is not an outage
                raise ProviderError(last_message, status=last_status, retryable=False)
            if request_attempt == 3:
                status_text = ("HTTP %s" % last_status if last_status is not None
                               else "network/timeout error")
                raise ProviderError(
                    "%s (after %d retries; last status %s)"
                    % (last_message, request_attempt - 1, status_text),
                    status=last_status)
            delay = delays[request_attempt - 1]
            if deadline - time.monotonic() <= delay:
                status_text = ("HTTP %s" % last_status if last_status is not None
                               else "network/timeout error")
                raise ProviderError(
                    "%s (retry skipped because the provider timeout budget was spent; "
                    "last status %s)" % (last_message, status_text),
                    status=last_status)
            _sleep(delay)
        if payload is None:
            status_text = ("HTTP %s" % last_status if last_status is not None
                           else "network/timeout error")
            raise ProviderError(
                "%s (retry budget ended; last status %s)" % (last_message, status_text),
                status=last_status)

        candidates = payload.get("candidates") or []
        if not candidates:
            raise ProviderError("Gemini returned no candidates: %s"
                                % json.dumps(payload)[:400])
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts)
        if not text.strip():
            finish = candidates[0].get("finishReason", "unknown")
            raise ProviderError("Gemini returned an empty reply (finishReason=%s)" % finish)
        return text

    def describe(self):
        return "gemini:%s (unverified)" % self.model


def get_provider(kind, stub_dir=None, model=None):
    if kind == "stub":
        if not stub_dir:
            raise ProviderError("--provider stub needs --stub DIR with recorded replies")
        return StubProvider(stub_dir)
    if kind == "gemini":
        return GeminiProvider(model=model)
    raise ProviderError("unknown provider %r: use stub or gemini" % (kind,))
