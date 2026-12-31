"""Custom problems: paste a statement and its samples, get a suite to judge against.

    statement + samples
        -> a hash          the cache key (see cache_key)
        -> a spec folder   judgekit/spec.py's layout, written to a temp directory
        -> build_assets    judgekit/assets.py: the model writes gen.py, validator.py,
                           brute.py and meta.json, then judgekit/selfcheck.py runs its
                           seven rules against the official samples
        -> a cache entry   <JUDGE_CUSTOM_DIR>/<hash>/, outside the repo and outside git
        -> a problem id    custom_<12 hex>, runnable exactly like a bundled problem

This is the only part of the API that spends money, so it is the strictest part:

  * nothing is generated twice. The key covers the statement, every sample AND
    CONTRACT_VERSION, so the same problem submitted again is served from disk and
    never reaches the model, while a suite built under an older contract is not
    served at all. A cache hit costs nothing and does not count against a cap.
  * a suite built under an older contract is set aside on load, not listed and not
    runnable: an old suite can be missing something the current contract requires,
    and serving it puts the same refusal back in front of someone with no way to
    tell why. The folder is moved to `<JUDGE_CUSTOM_DIR>/.stale/`, never deleted.
  * a request that cannot work is refused before the first model call: no key, no
    samples, too much text, too many samples, over a cap.
  * the caps are numbers in this file's settings, reported by limits() to
    /api/custom/limits, /api/health and the workbench form.

Nothing here re-implements the pipeline. Generation is `build_assets` from
judgekit, with the same three attempts and the same self-check the CLI runs; a
problem that fails its self-check is refused, not cached, and the reason is kept
for whoever asked.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from judgekit import paste as paste_module
from judgekit.assets import Refused, SetupError, build_assets
from judgekit.contract import CONTRACT_VERSION
from judgekit.providers import ProviderError, get_provider
from judgekit.spec import _clean_input, _clean_output

# Ids are what the client sends back, so they are as plain as a bundled one.
ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"

# Suites built under an older CONTRACT_VERSION go here instead of the catalog.
STALE_DIR = ".stale"
FIRST_CONTRACT = "1"


class CustomError(Exception):
    """A request this endpoint refuses, with the status code it deserves."""

    def __init__(self, code, message, status=400, retry_after=0):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retry_after = retry_after


def _token(n=10):
    import random
    return "".join(random.choice(ALPHABET) for _ in range(n))


# ------------------------------------------------------------------ the cache key
def cache_key(statement, samples):
    """One hash over the statement and every sample.

    Normalised the same way the spec loader will normalise them (line endings,
    trailing blank lines), so the same problem typed twice, or pasted once from
    Windows and once from Linux, is one entry. CONTRACT_VERSION is in the key:
    when the asset contract changes, old suites are not reused for a new one.
    """
    payload = {
        "contract": CONTRACT_VERSION,
        "statement": statement.replace("\r\n", "\n").replace("\r", "\n").strip(),
        "samples": [[s["input"], s["output"]] for s in samples],
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def clean_statement(text, limit):
    if not isinstance(text, str) or not text.strip():
        raise CustomError(
            "bad_request",
            "the statement is empty. Paste the problem text, the way the judge "
            "should read it: what to compute, the input format, and the constraints.")
    size = len(text.encode("utf-8"))
    if size > limit:
        raise CustomError(
            "statement_too_large",
            "the statement is %d bytes; this server accepts %d. Cut it down to the "
            "statement itself (the input format and the constraints matter most)."
            % (size, limit), status=413)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def clean_samples(raw, limit, bytes_each):
    """At least one sample, or there is nothing to check the model's code against."""
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise CustomError("bad_request", "samples must be a list of {input, output} objects")
    if not raw:
        raise CustomError(
            "bad_request",
            "a problem needs at least one sample: an input and the answer it should "
            "produce. Without one there is nothing to check the generated test suite "
            "against, and an unchecked suite would accuse correct solutions.")
    if len(raw) > limit:
        raise CustomError(
            "too_many_samples",
            "%d samples sent; this server accepts %d. A handful is enough: they are "
            "the yardstick the generated oracle is checked against, not the test data."
            % (len(raw), limit), status=413)
    out = []
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise CustomError("bad_request", "sample %d is not an object" % index)
        for key in ("input", "output"):
            if not isinstance(item.get(key), str):
                raise CustomError(
                    "bad_request",
                    'sample %d has no "%s" text. Both are required; the expected '
                    "output may be empty, but it must be there." % (index, key))
        text = _clean_input(item["input"])
        answer = _clean_output(item["output"])
        if not text.strip():
            raise CustomError("bad_request", "sample %d has an empty input" % index)
        for label, value in (("input", text), ("expected output", answer)):
            if len(value.encode("utf-8")) > bytes_each:
                raise CustomError(
                    "sample_too_large",
                    "sample %d: the %s is larger than %d bytes"
                    % (index, label, bytes_each), status=413)
        out.append({"input": text, "output": answer})
    return out


# -------------------------------------------------------------------- one problem
@dataclass
class CustomProblem:
    id: str
    key: str
    dir: Path
    statement: str
    samples: list
    name: str
    limits: str
    time_limit_ms: int
    oracle_max_n: int
    multi_test: bool
    created: str
    attempts: int
    provider: str
    contract: str = ""              # CONTRACT_VERSION the suite was built under

    def catalog(self):
        """The shape api/catalog.py gives a bundled problem, plus where it came from."""
        return {
            "id": self.id,
            "name": self.name,
            "limits": self.limits,
            "time_limit_ms": self.time_limit_ms,
            "oracle_max_n": self.oracle_max_n,
            "multi_test": self.multi_test,
            "statement": self.statement,
            "samples": [{"input": s["input"], "output": s["output"]}
                        for s in self.samples[:12]],
            "source": "custom",
            "created": self.created,
            "attempts": self.attempts,
            "provider": self.provider,
        }


def _limits_text(meta):
    parts = []
    for key in ("t", "n", "m", "k", "a_i"):
        entry = (meta.get("limits") or {}).get(key)
        if entry:
            parts.append("%s <= %s <= %s" % (entry.get("min"), key, entry.get("max")))
    return ", ".join(parts)


# ------------------------------------------------------------------- one request
@dataclass
class Job:
    id: str
    client: str
    key: str
    statement: str
    samples: list
    status: str = "queued"          # queued | generating | ready | refused | error
    created_at: float = field(default_factory=time.time)
    finished_at: object = None
    steps: list = field(default_factory=list)
    seq: int = 0
    problem: object = None
    cache: str = ""                 # "hit" | "miss"
    provider_calls: int = 0
    error: object = None

    def add(self, kind, text, **extra):
        self.seq += 1
        step = {"seq": self.seq, "kind": kind, "text": text,
                "at_ms": int((time.time() - self.created_at) * 1000)}
        step.update(extra)
        self.steps.append(step)
        return step

    def public(self, after=0):
        return {
            "id": self.id,
            "status": self.status,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "cache": self.cache or None,
            "provider_calls": self.provider_calls,
            "steps": [s for s in self.steps if s["seq"] > after],
            "problem": self.problem.catalog() if self.problem else None,
            "error": self.error,
        }


# --------------------------------------------------------------------- the store
class CustomProblems:
    """The cache, the caps and the jobs. One instance per API process."""

    def __init__(self, settings, provider_factory=None):
        self.settings = settings
        self.provider_factory = provider_factory or get_provider
        self.dir = Path(settings.custom_dir).expanduser()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.problems = {}
        self.stale = {}                   # problem id -> the contract it was built under
        self.jobs = {}
        self.pending = {}                 # cache key -> job id, while generating
        self.lock = threading.Lock()
        self.window = {}                  # "client" -> [timestamps]
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="custom")
        self.totals = {"generated": 0, "cache_hits": 0, "refused": 0, "provider_calls": 0}
        self._load_usage()
        self._load_cache()

    # -- what the deployment can do ---------------------------------------
    def limits(self):
        settings = self.settings
        builder = settings.suite_builder()
        return {
            "enabled": builder["enabled"],
            "reason": builder["reason"],
            "provider": builder["provider"],
            "model": builder["model"],
            "caps": {
                "per_hour": settings.custom_per_hour,
                "per_day": settings.custom_per_day,
                "statement_bytes": settings.custom_statement_bytes,
                "samples": settings.custom_samples,
                "sample_bytes": settings.custom_sample_bytes,
                "attempts": settings.custom_attempts,
                "pending": settings.custom_pending,
            },
            "usage": {
                "today": self.day_count,
                "per_day": settings.custom_per_day,
                "cached": len(self.problems),
                "set_aside": len(self.stale),
                "generated": self.totals["generated"],
                "cache_hits": self.totals["cache_hits"],
                "refused": self.totals["refused"],
            },
            "cache_dir": str(self.dir),
        }

    def caps_text(self):
        settings = self.settings
        return ("%d new problem%s per hour, %d per day, statement up to %s, up to %d "
                "samples of %s each"
                % (settings.custom_per_hour, "" if settings.custom_per_hour == 1 else "s",
                   settings.custom_per_day, _bytes(settings.custom_statement_bytes),
                   settings.custom_samples, _bytes(settings.custom_sample_bytes)))

    # -- the daily counter, which survives a restart ------------------------
    def _usage_path(self):
        return self.dir / "usage.json"

    def _load_usage(self):
        self.day = date.today().isoformat()
        self.day_count = 0
        path = self._usage_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict) and data.get("day") == self.day:
            try:
                self.day_count = max(0, int(data.get("count", 0)))
            except (TypeError, ValueError):
                self.day_count = 0

    def _save_usage(self):
        try:
            self._usage_path().write_text(
                json.dumps({"day": self.day, "count": self.day_count}) + "\n",
                encoding="utf-8")
        except OSError:
            pass

    # -- the cache ---------------------------------------------------------
    def _load_cache(self):
        if not self.dir.is_dir():
            return
        for folder in sorted(self.dir.iterdir()):
            if not folder.is_dir() or folder.name.startswith("."):
                continue
            record = folder / "record.json"
            if not (record.is_file() and (folder / "problem" / "meta.json").is_file()):
                continue
            try:
                data = json.loads(record.read_text(encoding="utf-8"))
                problem = self._problem_from_record(folder, data)
            except (OSError, ValueError, KeyError):
                continue
            if problem.contract != CONTRACT_VERSION:
                self._set_aside(folder, problem)
                continue
            self.problems[problem.id] = problem

    def _set_aside(self, folder, problem):
        """Move a suite built under an older contract out of the catalog.

        Not deleted: the folder is the record of what the model wrote, and moving it
        back is a rename. It is not loaded, so it cannot be listed or run by id, which
        is the point - a suite built under an older contract can be missing something
        the current one requires (a `format`, before contract 2), and serving it puts
        the same refusal back in front of someone with no way to see why.
        """
        self.stale[problem.id] = problem.contract or FIRST_CONTRACT
        target = self.dir / STALE_DIR / folder.name
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            os.replace(folder, target)
        except OSError:
            pass                 # a read-only cache still must not serve it

    def stale_reason(self, problem_id):
        """The older contract a set-aside suite was built under, or ""."""
        return self.stale.get(problem_id, "")

    def _problem_from_record(self, folder, data):
        meta_path = Path(folder) / "problem" / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return CustomProblem(
            id=data["id"], key=data.get("key", Path(folder).name),
            dir=Path(folder) / "problem",
            statement=data.get("statement", ""),
            samples=data.get("samples", []),
            name=meta.get("name", data.get("name", data["id"])),
            limits=_limits_text(meta),
            time_limit_ms=int(meta.get("time_limit_ms", 2000)),
            oracle_max_n=int(meta.get("oracle_max_n", 200)),
            multi_test=bool(meta.get("multi_test", False)),
            created=data.get("created", ""),
            attempts=int(data.get("attempts", 0)),
            provider=data.get("provider", ""),
            # A record written before contract versions were stamped in it is a
            # contract 1 record: that is the only version that ever shipped.
            contract=str(data.get("contract") or FIRST_CONTRACT))

    def cached(self, key):
        for problem in self.problems.values():
            if problem.key == key:
                return problem
        return None

    def get(self, problem_id):
        return self.problems.get(problem_id)

    def catalog(self):
        """Newest first: the problem someone just made should be at the top."""
        return [p.catalog() for p in sorted(
            self.problems.values(), key=lambda p: p.created, reverse=True)]

    def problem_dir(self, problem_id):
        problem = self.problems.get(problem_id)
        return problem.dir if problem else None

    # -- jobs --------------------------------------------------------------
    def get_job(self, job_id):
        return self.jobs.get(job_id)

    def create(self, statement, samples, client):
        """Validate, then either answer from the cache or start one generation."""
        builder = self.settings.suite_builder()
        if not builder["enabled"]:
            raise CustomError("statement_not_enabled", builder["reason"], status=422)

        statement = clean_statement(statement, self.settings.custom_statement_bytes)
        samples = clean_samples(samples, self.settings.custom_samples,
                                self.settings.custom_sample_bytes)
        key = cache_key(statement, samples)

        cached = self.cached(key)
        if cached is not None:
            job = Job(id="c_" + _token(), client=client, key=key,
                      statement=statement, samples=samples, status="ready",
                      cache="hit", problem=cached,
                      finished_at=time.time())
            job.add("cache", "already generated as %s on %s: served from the cache, "
                             "no model call" % (cached.id, cached.created or "earlier"))
            with self.lock:
                self.totals["cache_hits"] += 1
                self.jobs[job.id] = job
            return job

        with self.lock:
            running = self.pending.get(key)
            if running and running in self.jobs:
                return self.jobs[running]
            if sum(1 for j in self.jobs.values()
                   if j.status in ("queued", "generating")) >= self.settings.custom_pending:
                raise CustomError(
                    "busy",
                    "another problem is still being generated; this server does one at "
                    "a time. Try again when it finishes.", status=429, retry_after=15)
            self._take_quota(client)

            job = Job(id="c_" + _token(), client=client, key=key,
                      statement=statement, samples=samples, cache="miss")
            job.add("queued", "queued: %d sample%s, %d bytes of statement"
                    % (len(samples), "" if len(samples) == 1 else "s",
                       len(statement.encode("utf-8"))))
            self.jobs[job.id] = job
            self.pending[key] = job.id
        self.pool.submit(self._work, job)
        return job

    def parse_paste(self, raw):
        """What one paste reads as, or a CustomError naming what could not be read."""
        try:
            parsed = paste_module.parse(raw)
        except paste_module.PasteError as exc:
            raise CustomError("paste_unreadable", str(exc), status=422)
        return {
            "statement": parsed.statement,
            "constraints": parsed.constraints,
            "layout": parsed.layout,
            "notes": parsed.notes,
            "text_for_model": parsed.text_for_model(),
            "samples": [{"where": s.where, "input": s.input, "output": s.output,
                         "raw_input": s.raw_input, "raw_output": s.raw_output,
                         "explanation": s.explanation} for s in parsed.samples],
        }

    def create_from_paste(self, raw, client):
        """One pasted problem instead of a statement field and a samples field.

        The paste is read here, not in the browser, so the same reading applies to the
        site, to curl and to the CLI: `judgekit/paste.py` splits the statement, the
        constraints and the examples, converts the display form into the token form the
        checker binds against, and refuses by name when it cannot. A paste it cannot
        read never reaches the model and is never cached.
        """
        try:
            parsed = paste_module.parse(raw)
        except paste_module.PasteError as exc:
            raise CustomError("paste_unreadable", str(exc), status=422)
        job = self.create(parsed.text_for_model(), parsed.sample_pairs(), client)
        job.add("paste", "read from one paste: %d sample(s)%s"
                % (len(parsed.samples),
                   (", %d constraint(s)" % len(parsed.constraints))
                   if parsed.constraints else ""),
                samples=[{"where": s.where, "input": s.input, "output": s.output}
                         for s in parsed.samples])
        return job

    def _take_quota(self, client):
        """Per client per hour, and one global counter per day. Called under the lock."""
        settings = self.settings
        now = time.time()
        stamps = [t for t in self.window.get(client, []) if now - t < 3600]
        self.window[client] = stamps
        if len(stamps) >= settings.custom_per_hour:
            retry = int(3600 - (now - stamps[0])) + 1
            raise CustomError(
                "rate_limited",
                "%d new problem%s per hour is the limit for one client. The same "
                "statement and samples again are free: they come from the cache."
                % (settings.custom_per_hour,
                   "" if settings.custom_per_hour == 1 else "s"),
                status=429, retry_after=retry)

        today = date.today().isoformat()
        if today != self.day:
            self.day = today
            self.day_count = 0
        if self.day_count >= settings.custom_per_day:
            raise CustomError(
                "daily_limit",
                "the daily cap is spent: %d new problem%s today. It resets at "
                "midnight; cached problems still run, and so do the bundled ones."
                % (settings.custom_per_day,
                   "" if settings.custom_per_day == 1 else "s"),
                status=429, retry_after=3600)
        stamps.append(now)
        self.day_count += 1
        self._save_usage()

    # -- the worker --------------------------------------------------------
    def _work(self, job):
        settings = self.settings
        job.status = "generating"
        tmp_root = self.dir / (".tmp-" + job.id)
        provider = None
        try:
            spec_dir = tmp_root / "spec"
            spec_dir.mkdir(parents=True, exist_ok=True)
            (spec_dir / "statement.md").write_text(job.statement, encoding="utf-8")
            (spec_dir / "samples.json").write_text(
                json.dumps([{"input": s["input"], "output": s["output"]}
                            for s in job.samples], indent=2) + "\n", encoding="utf-8")

            provider = self.provider_factory(settings.provider, settings.stub_dir,
                                             settings.model)
            job.add("provider", "provider: %s" % provider.describe())
            job.add("stage", "asking for the suite, up to %d attempt%s"
                    % (settings.custom_attempts,
                       "" if settings.custom_attempts == 1 else "s"))

            out_dir = tmp_root / "problem"
            outcome = build_assets(
                spec_dir, out_dir, provider, attempts=settings.custom_attempts,
                workroot=str(tmp_root), on_step=lambda event: self._on_step(job, event))

            meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
            problem_id = "custom_" + job.key[:12]
            record = {
                "id": problem_id,
                "key": job.key,
                "contract": CONTRACT_VERSION,
                "statement": job.statement,
                "samples": job.samples,
                "name": meta.get("name", problem_id),
                "limits": _limits_text(meta),
                "time_limit_ms": int(meta.get("time_limit_ms", 2000)),
                "oracle_max_n": int(meta.get("oracle_max_n", 200)),
                "multi_test": bool(meta.get("multi_test", False)),
                "created": datetime.now().astimezone().isoformat(timespec="seconds"),
                "attempts": outcome.attempts,
                "provider": outcome.provider,
                "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail}
                           for c in outcome.checks.checks],
                "notes": outcome.notes,
                "warning": ("written by a model and checked against your samples only. "
                            "A bug the generated oracle shares with a candidate stays "
                            "invisible."),
            }
            (tmp_root / "record.json").write_text(
                json.dumps(record, indent=2) + "\n", encoding="utf-8")

            target = self.dir / job.key
            if target.exists():
                shutil.rmtree(tmp_root, ignore_errors=True)
            else:
                os.replace(tmp_root, target)

            problem = self._problem_from_record(target, record)
            job.problem = problem
            job.status = "ready"
            job.finished_at = time.time()
            with self.lock:
                self.problems[problem.id] = problem
                self.totals["generated"] += 1
            job.add("ready", "ready: %s (%s)" % (problem.name, problem.id))
        except Refused as exc:
            job.status = "refused"
            job.error = {"code": "refused", "message": exc.message,
                         "history": list(exc.history or [])}
            job.add("refused", "refused: %s" % exc.message)
            with self.lock:
                self.totals["refused"] += 1
        except ProviderError as exc:
            job.status = "error"
            job.error = {"code": "provider_error", "message": str(exc)}
            job.add("error", "the model call failed: %s" % exc)
        except SetupError as exc:
            job.status = "error"
            job.error = {"code": "bad_spec", "message": str(exc)}
            job.add("error", str(exc))
        except Exception as exc:                       # noqa: BLE001
            job.status = "error"
            job.error = {"code": "internal", "message": "%s: %s" % (type(exc).__name__, exc)}
            job.add("error", "internal error: %s" % exc)
            traceback.print_exc()
        finally:
            if job.finished_at is None:
                job.finished_at = time.time()
            job.provider_calls = len(getattr(provider, "calls", []) or [])
            with self.lock:
                self.totals["provider_calls"] += job.provider_calls
                self.pending.pop(job.key, None)
            shutil.rmtree(tmp_root, ignore_errors=True)
            self._prune()

    def _on_step(self, job, event):
        kind = event.get("type")
        if kind == "attempt":
            job.add("attempt", "attempt %d of %d"
                    % (event["attempt"], event["attempts"]),
                    attempt=event["attempt"], attempts=event["attempts"])
        elif kind == "check":
            detail = event.get("detail") or ""
            job.add("check", event["name"], name=event["name"],
                    ok=bool(event["ok"]), detail=detail)
        elif kind == "reply_rejected":
            job.add("reply_rejected", "the reply could not be used: %s" % event["message"],
                    ok=False)
        elif kind == "provider_error":
            job.add("error", "the model call failed: %s" % event["message"], ok=False)
        elif kind == "accepted":
            job.add("accepted", "self-check passed: %d of %d rules, on attempt %d"
                    % (event["passed"], event["total"], event["attempt"]), ok=True)

    def _prune(self):
        cutoff = time.time() - 6 * 3600
        with self.lock:
            stale = [k for k, j in self.jobs.items()
                     if j.finished_at and j.finished_at < cutoff]
            for key in stale:
                self.jobs.pop(key, None)
            self.window = {k: [t for t in v if time.time() - t < 3600]
                           for k, v in self.window.items() if v}


def _bytes(n):
    if n >= 1024 and n % 1024 == 0:
        return "%d KiB" % (n // 1024)
    if n >= 1024:
        return "%.1f KiB" % (n / 1024)
    return "%d bytes" % n
