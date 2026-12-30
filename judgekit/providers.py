"""Where the model call happens. One interface, three implementations.

    Provider.complete(prompt, attempt) -> reply text

  StubProvider    returns a recorded reply from a fixture folder. No network, no
                  key, no spend. This is what every test in this build runs on.
  GeminiProvider  the real thing, written but NEVER executed here: it refuses
                  unless GEMINI_API_KEY is set in the environment, and this build
                  ships no key. Read the README before you point it at your own.

Nothing else in judgekit talks to a network. The search, the minimiser and the
verdict never see a model.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


class ProviderError(Exception):
    pass


class Provider:
    name = "provider"

    def complete(self, prompt, attempt):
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
            raise ProviderError("no such stub folder: %s" % self.dir)
        self.available = sorted({self._index(p) for p in self.dir.iterdir()
                                 if self._index(p) is not None})
        if not self.available:
            raise ProviderError("%s holds no attempt1.txt or attempt1/ fixture" % self.dir)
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

    def complete(self, prompt, attempt):
        index = self._pick(attempt)
        raw = self.dir / ("attempt%d.txt" % index)
        if raw.is_file():
            text = raw.read_text(encoding="utf-8")
            self.calls.append((attempt, index, raw.name))
            return text
        folder = self.dir / ("attempt%d" % index)
        if not folder.is_dir():
            raise ProviderError("stub fixture for attempt %d is missing in %s"
                                % (index, self.dir))
        meta_path = folder / "meta.json"
        if not meta_path.is_file():
            raise ProviderError("%s has no meta.json" % folder)
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ProviderError("%s is not valid JSON: %s" % (meta_path, exc))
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

    def describe(self):
        return "stub:%s (%s)" % (self.dir.name, ", ".join("attempt%d" % n for n in self.available))


# ------------------------------------------------------------------------- gemini
GEMINI_ENDPOINT = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   "{model}:generateContent")


class GeminiProvider(Provider):
    """Real model call. UNVERIFIED in this build: it has never been executed here,
    because that needs a paid key and this build spends nothing.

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
        self.model = model or os.environ.get("JUDGE_MODEL", "gemini-2.5-flash")
        self.timeout = timeout

    def complete(self, prompt, attempt):
        import urllib.error
        import urllib.request

        body = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2,
                                 "responseMimeType": "application/json"},
        }).encode("utf-8")
        request = urllib.request.Request(
            GEMINI_ENDPOINT.format(model=self.model), data=body, method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise ProviderError("Gemini returned HTTP %s: %s" % (exc.code, detail))
        except Exception as exc:
            raise ProviderError("the Gemini call failed: %s" % exc)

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
