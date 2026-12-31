"""Runs: a queue, a store, and the one place a submission is executed.

The pipeline is not reimplemented here. A run is
`judgekit.engine.run_check(...)` with a sandbox wrapper and an event callback;
everything the site shows is the same data the CLI prints.

What this layer adds is the part a server needs and a laptop does not:

  * a jail per run (judgekit/sandbox.py), and a refusal to run without one
  * a wall-clock budget, so a solution that is slow on purpose cannot hold a
    worker forever
  * caps on everything the client sends, and a per-IP rate limit
  * a queue with a fixed width, so 50 people pasting at once do not spawn 50
    compilers
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import __version__                      # noqa: E402
from judgekit import sandbox as sandbox_mod           # noqa: E402
from judgekit.assets import Refused, SetupError       # noqa: E402
from judgekit.console import Console                  # noqa: E402
from judgekit.engine import (BudgetExceeded, BuildError, CheckOptions,  # noqa: E402
                             run_check)
from judgekit.problem import Problem, ProblemError    # noqa: E402
from judgekit import advice                           # noqa: E402
from judgekit.providers import ProviderError, get_provider  # noqa: E402
from judgekit.submission import SubmissionRefused     # noqa: E402
from .custom import CustomProblems                    # noqa: E402

LANGUAGES = {"cpp": "solution.cpp", "python": "solution.py"}
ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


@dataclass
class Settings:
    runs_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("JUDGE_RUNS_DIR", str(ROOT / "api" / "var" / "runs"))))
    backend: str = field(default_factory=lambda: os.environ.get("JUDGE_SANDBOX", "auto"))
    max_concurrent: int = field(default_factory=lambda: _env_int("JUDGE_MAX_CONCURRENT", 2))
    max_queue: int = field(default_factory=lambda: _env_int("JUDGE_MAX_QUEUE", 8))
    run_budget_s: int = field(default_factory=lambda: _env_int("JUDGE_RUN_BUDGET_S", 90))
    max_tests: int = field(default_factory=lambda: _env_int("JUDGE_MAX_TESTS", 60))
    max_time_limit_ms: int = field(default_factory=lambda: _env_int("JUDGE_MAX_TIME_LIMIT_MS", 5000))
    code_bytes: int = field(default_factory=lambda: _env_int("JUDGE_MAX_CODE_BYTES", 65536))
    statement_bytes: int = field(default_factory=lambda: _env_int("JUDGE_MAX_STATEMENT_BYTES", 32768))
    max_samples: int = field(default_factory=lambda: _env_int("JUDGE_MAX_SAMPLES", 20))
    ttl_hours: int = field(default_factory=lambda: _env_int("JUDGE_RUN_TTL_HOURS", 24))
    runs_per_hour: int = field(default_factory=lambda: _env_int("JUDGE_RUNS_PER_HOUR", 20))
    requests_per_minute: int = field(default_factory=lambda: _env_int("JUDGE_REQUESTS_PER_MINUTE", 240))
    # ---- custom problems: the model-backed suite builder, and its caps.
    # The cache lives outside the repo on purpose: generated suites are not source,
    # they are a cache, and `git status` should never mention them.
    custom_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("JUDGE_CUSTOM_DIR")
        or (Path.home() / ".counterexample" / "custom")))
    custom_per_hour: int = field(default_factory=lambda: _env_int("JUDGE_CUSTOM_PER_HOUR", 5))
    custom_per_day: int = field(default_factory=lambda: _env_int("JUDGE_CUSTOM_PER_DAY", 20))
    custom_statement_bytes: int = field(default_factory=lambda: _env_int(
        "JUDGE_CUSTOM_STATEMENT_BYTES", 8000))
    custom_samples: int = field(default_factory=lambda: _env_int("JUDGE_CUSTOM_SAMPLES", 6))
    custom_sample_bytes: int = field(default_factory=lambda: _env_int(
        "JUDGE_CUSTOM_SAMPLE_BYTES", 20000))
    custom_attempts: int = field(default_factory=lambda: _env_int("JUDGE_CUSTOM_ATTEMPTS", 3))
    custom_pending: int = field(default_factory=lambda: _env_int("JUDGE_CUSTOM_PENDING", 3))
    cors_origins: list = field(default_factory=lambda: [
        o.strip() for o in os.environ.get(
            "JUDGE_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()])

    @property
    def provider(self):
        """Statement -> test suite needs a model. Off unless asked for, by name."""
        return os.environ.get("JUDGE_PROVIDER", "stub").strip().lower()

    @property
    def stub_dir(self):
        return os.environ.get("JUDGE_STUB_DIR", "").strip() or None

    @property
    def model(self):
        return os.environ.get("JUDGE_MODEL", "gemini-3.8-flash")

    def suite_builder(self):
        """Can this deployment generate a suite, and if not, exactly why not.

        There is no fallback here on purpose: a stub that answered silently would
        hand back a suite for a different problem, and the workbench would then
        judge a solution against test data that has nothing to do with the
        statement. A refusal with a reason is the only honest answer.
        """
        provider = self.provider
        if provider == "gemini":
            if not os.environ.get("GEMINI_API_KEY", "").strip():
                return {
                    "enabled": False, "provider": "gemini", "model": self.model,
                    "reason": ("GEMINI_API_KEY is not set on this server, so it cannot "
                               "write a test suite. It will not fall back to a stub. Set "
                               "the key and restart, or run one of the bundled problems."),
                }
            return {"enabled": True, "provider": "gemini", "model": self.model,
                    "reason": ""}
        if provider == "stub":
            stub = self.stub_dir
            if not stub:
                return {
                    "enabled": False, "provider": "stub", "model": "",
                    "reason": ("this server is set to replay recorded model replies "
                               "(JUDGE_PROVIDER=stub) and JUDGE_STUB_DIR is not set, so "
                               "there is nothing to replay. Set JUDGE_STUB_DIR to a "
                               "fixture folder, or JUDGE_PROVIDER=gemini with a key."),
                }
            if not Path(stub).expanduser().is_dir():
                return {
                    "enabled": False, "provider": "stub", "model": "",
                    "reason": ("JUDGE_STUB_DIR points at %s, which is not a folder."
                               % stub),
                }
            return {"enabled": True, "provider": "stub", "model": "", "reason": ""}
        return {
            "enabled": False, "provider": provider, "model": "",
            "reason": ("JUDGE_PROVIDER=%r is not a provider: use gemini (a real call, "
                       "needs GEMINI_API_KEY) or stub (recorded replies, for tests)."
                       % provider),
        }


class StatementNotEnabled(Exception):
    """A pasted statement needs the model-backed suite builder, which is off."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class RateLimited(Exception):
    def __init__(self, message, retry_after):
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


class Busy(Exception):
    pass


# --------------------------------------------------------------------- events
def _clip(text, limit=8192):
    text = text if isinstance(text, str) else ""
    return text if len(text) <= limit else text[:limit] + "\n... (%d bytes cut)" % (
        len(text) - limit)


def _public(event):
    """Events carry live objects for the terminal renderer; the wire gets JSON."""
    return {k: v for k, v in event.items() if not k.startswith("_")}


def _clip_event(event):
    event = dict(event)
    if event.get("type") == "attempt":
        event["attempt"] = dict(event["attempt"], input=_clip(event["attempt"].get("input", "")))
    return event


# ------------------------------------------------------------------------ run
@dataclass
class Run:
    id: str
    slug: str
    problem_id: str
    problem_name: str
    language: str
    code: str
    options: dict
    client: str
    created_at: float = field(default_factory=time.time)
    status: str = "queued"          # queued | running | done | error | timeout
    events: list = field(default_factory=list)
    result: object = None
    error: object = None
    finished_at: object = None
    seq: int = 0
    hint: object = None            # cached: asking twice costs one model call
    fix: object = None             # cached: and only ever holds a verified program
    harden: object = None          # the attack log, then "survived" or "refused"

    def add(self, event):
        self.seq += 1
        event = _clip_event(_public(event))
        event["seq"] = self.seq
        event["at_ms"] = int((time.time() - self.created_at) * 1000)
        self.events.append(event)
        return event

    def public(self, after=0):
        return {
            "id": self.id,
            "slug": self.slug,
            "status": self.status,
            "problem_id": self.problem_id,
            "problem_name": self.problem_name,
            "language": self.language,
            "created_at": self.created_at,
            "events": [e for e in self.events if e["seq"] > after],
            "result": self.result,
            "hint": self.hint,
            "fix": self.fix,
            "harden": self.harden,
            "error": self.error,
            "queue": None,
        }


# a hardening run attacks, then asks for a better answer, up to this many times
HARDEN_ROUNDS = 5
# and it searches harder than a normal run before it calls something "survived"
HARDEN_TESTS = 90


class AdviceUnavailable(Exception):
    """A hint or a fix cannot be asked for right now, with the reason to show."""

    def __init__(self, message, status=422):
        super().__init__(message)
        self.message = message
        self.status = status


class RateLimiter:
    """A sliding window per client. Small, in memory, and honest about it."""

    def __init__(self):
        self.hits = {}
        self.lock = threading.Lock()

    def check(self, key, limit, window_s):
        now = time.time()
        with self.lock:
            stamps = [t for t in self.hits.get(key, []) if now - t < window_s]
            if len(stamps) >= limit:
                self.hits[key] = stamps
                return False, int(window_s - (now - stamps[0])) + 1
            stamps.append(now)
            self.hits[key] = stamps
            return True, 0


class Service:
    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self.settings.runs_dir.mkdir(parents=True, exist_ok=True)
        self.runs = {}
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=self.settings.max_concurrent,
                                       thread_name_prefix="judge")
        self.limiter = RateLimiter()
        self.pending = 0
        self.problems = {}
        self.catalog = []
        self.execution = {"ready": False, "backend": None, "jail": False,
                          "checks": [], "reasons": []}
        self.custom = CustomProblems(self.settings)
        self.refresh_catalog()
        self.probe()

    # -- startup -----------------------------------------------------------
    def refresh_catalog(self):
        from . import catalog as catalog_mod
        self.catalog = catalog_mod.load(ROOT)
        self.problems = catalog_mod.index(self.catalog)

    # -- what can be judged: the bundled problems, then the custom ones ----
    def all_problems(self):
        return self.catalog + self.custom.catalog()

    def describe(self, problem_id):
        """The catalog entry for a problem id, bundled or custom. None if neither."""
        entry = self.problems.get(problem_id)
        if entry is not None:
            return entry
        problem = self.custom.get(problem_id)
        return problem.catalog() if problem else None

    def problem_dir(self, problem_id):
        """Where a problem's own scripts live. The client never names a path."""
        if problem_id in self.problems:
            return ROOT / "problems" / problem_id
        return self.custom.problem_dir(problem_id)

    def _missing_problem_message(self, problem_id):
        """Why a problem id is gone, when it was a custom suite built under an older
        contract: that is a different thing from a typo, and the answer is different."""
        contract = self.custom.stale_reason(problem_id)
        if contract:
            return ("problem %s was built under an older asset contract (%s) and is no "
                    "longer listed: it cannot bind a pasted solution, which is what the "
                    "current contract's `format` check is for. Make the problem again from "
                    "its statement and samples; the new suite declares the input format."
                    % (problem_id, contract))
        return "problem %s is no longer available" % problem_id

    def probe(self):
        """Ask the host, by trying, whether it can jail a run."""
        try:
            report = sandbox_mod.probe(str(self.settings.runs_dir))
            self.execution = {
                "ready": report["backend"] is not None,
                "backend": report["backend"],
                "jail": report["jail"],
                "checks": report["checks"],
                "reasons": report["reasons"],
            }
            if report["backend"] == "local":
                self.execution["warning"] = (
                    "running with no jail: JUDGE_ALLOW_UNSANDBOXED=1. Do not expose this.")
        except Exception as exc:                        # noqa: BLE001
            self.execution = {"ready": False, "backend": None, "jail": False,
                              "checks": [], "reasons": [str(exc)]}
        return self.execution

    def health(self):
        builder = self.settings.suite_builder()
        custom = self.custom.limits()
        return {
            "ok": True,
            "version": __version__,
            "execution": self.execution,
            "problems": len(self.catalog) + len(self.custom.problems),
            "limits": {
                "code_bytes": self.settings.code_bytes,
                "max_tests": self.settings.max_tests,
                "max_time_limit_ms": self.settings.max_time_limit_ms,
                "run_budget_s": self.settings.run_budget_s,
                "max_concurrent": self.settings.max_concurrent,
                "max_queue": self.settings.max_queue,
                "runs_per_hour": self.settings.runs_per_hour,
            },
            "statement_runs": {
                "enabled": builder["enabled"],
                "reason": builder["reason"],
                "provider": builder["provider"],
                "model": builder["model"],
                "caps": custom["caps"],
                "usage": custom["usage"],
                "caps_text": self.custom.caps_text(),
            },
        }

    # -- rate limiting -----------------------------------------------------
    def guard(self, client, kind):
        limit = (self.settings.runs_per_hour if kind == "run"
                 else self.settings.requests_per_minute)
        window = 3600 if kind == "run" else 60
        ok, retry = self.limiter.check("%s:%s" % (kind, client), limit, window)
        if not ok:
            raise RateLimited(
                "%d %ss per %s is the limit for one client"
                % (limit, kind, "hour" if kind == "run" else "minute"), retry)

    # -- creating ----------------------------------------------------------
    def create(self, problem_id, code, language, options=None, client="?"):
        settings = self.settings
        if not self.execution.get("ready"):
            raise sandbox_mod.SandboxUnavailable(
                "this server has no sandbox for running submitted code, so it refuses to "
                "run anything. " + " ".join(self.execution.get("reasons", [])))
        if language not in LANGUAGES:
            raise ValueError("language must be one of %s" % ", ".join(sorted(LANGUAGES)))
        if not isinstance(code, str) or not code.strip():
            raise ValueError("code is empty")
        if len(code.encode("utf-8")) > settings.code_bytes:
            raise ValueError("code is larger than %d bytes" % settings.code_bytes)
        if self.describe(problem_id) is None:
            raise ValueError("unknown problem %r: this server judges %s"
                             % (problem_id, ", ".join(
                                 sorted(self.problems) + sorted(self.custom.problems))
                                or "nothing"))
        self.guard(client, "run")

        with self.lock:
            active = sum(1 for r in self.runs.values() if r.status in ("queued", "running"))
            if active >= settings.max_concurrent + settings.max_queue:
                raise Busy("the judge is at capacity (%d runs in flight); try again in a "
                           "moment" % active)
            run = self._new_run(problem_id, code, language, options or {}, client)
            self.runs[run.id] = run
        self._prune()
        self.pool.submit(self._work, run)
        return run

    def _new_run(self, problem_id, code, language, options, client):
        slug = "%s%s" % (time.strftime("%y%m%d"), _token())
        run = Run(id="r_" + _token(10), slug=slug, problem_id=problem_id,
                  problem_name=self.describe(problem_id)["name"], language=language,
                  code=code, options=_clean_options(options, self.settings), client=client)
        return run

    # -- the worker --------------------------------------------------------
    def _work(self, run):
        settings = self.settings
        run.status = "running"
        run_dir = Path(tempfile.mkdtemp(prefix=run.id + "-", dir=str(settings.runs_dir)))
        try:
            problem_dir = self.problem_dir(run.problem_id)
            if problem_dir is None:
                raise ProblemError(self._missing_problem_message(run.problem_id))
            problem = Problem(problem_dir, run_dir)
            box = sandbox_mod.make(run_dir, settings.backend)
            run.add({"type": "sandbox", "backend": box.name, "jail": box.jail,
                     "detail": box.describe().get("isolation", "no isolation")})

            solution = run_dir / LANGUAGES[run.language]
            solution.write_text(run.code, encoding="utf-8")

            console = Console(lambda line: None, problem_arg=run.problem_id,
                              solution_label=solution.name)
            lines = []

            def say(line):
                lines.append(line)

            console.say = say

            def on_event(event):
                run.add(event)
                console.on_event(event)

            options = CheckOptions(
                time_limit_ms=run.options.get("time_limit_ms"),
                max_tests=run.options.get("max_tests", settings.max_tests),
                minimise=run.options.get("minimise", True),
                timing=run.options.get("timing", True),
                timing_points=run.options.get("timing_points", 4),
                budget_s=settings.run_budget_s)

            started = time.time()
            result = run_check(problem, solution, options, wrap=box.wrap,
                               on_event=on_event)
            run.status = "done"
            run.result = {
                "detail": result.detail,
                "payload": result.payload,
                "report_text": "\n".join(lines),
                "elapsed_s": round(time.time() - started, 2),
                "share_url": "/r/%s" % run.slug,
                "problem": self.describe(run.problem_id),
            }
        except sandbox_mod.SandboxUnavailable as exc:
            run.status = "error"
            run.error = {"code": "sandbox_unavailable", "message": exc.message}
        except BudgetExceeded as exc:
            run.status = "timeout"
            run.error = {"code": "budget_exceeded", "message": exc.message}
        except BuildError as exc:
            run.status = "error"
            run.error = {"code": "build_failed", "message": exc.message}
        except (SubmissionRefused, ProblemError, SetupError, Refused) as exc:
            run.status = "error"
            run.error = {"code": "refused",
                         "message": getattr(exc, "message", str(exc))}
        except Exception as exc:                        # noqa: BLE001
            run.status = "error"
            run.error = {"code": "internal", "message": "%s: %s" % (type(exc).__name__, exc)}
            traceback.print_exc()
        finally:
            run.finished_at = time.time()
            run.add({"type": "finished", "status": run.status})
            self._persist(run)
            if run.status == "done":
                shutil.rmtree(run_dir, ignore_errors=True)

    # -- persistence -------------------------------------------------------
    def _persist(self, run):
        if run.status != "done" or run.result is None:
            return
        target = self.settings.runs_dir / run.slug
        try:
            target.mkdir(parents=True, exist_ok=True)
            (target / "result.json").write_text(json.dumps({
                "id": run.id, "slug": run.slug, "problem_id": run.problem_id,
                "problem_name": run.problem_name, "language": run.language,
                "code": run.code, "created_at": run.created_at,
                "finished_at": run.finished_at, "result": run.result,
            }), encoding="utf-8")
        except OSError:
            pass

    def shared(self, slug):
        """A finished result by its permalink, from memory or from disk."""
        with self.lock:
            for run in self.runs.values():
                if run.slug == slug and run.status == "done":
                    return {"id": run.id, "slug": run.slug, "language": run.language,
                            "code": run.code, "created_at": run.created_at,
                            "result": run.result}
        path = self.settings.runs_dir / slug / "result.json"
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                return None
        return None

    def _prune(self):
        cutoff = time.time() - self.settings.ttl_hours * 3600
        with self.lock:
            stale = [k for k, r in self.runs.items()
                     if r.finished_at and r.finished_at < cutoff]
            for key in stale:
                self.runs.pop(key, None)
        if not self.settings.runs_dir.is_dir():
            return
        for folder in self.settings.runs_dir.iterdir():
            try:
                if folder.is_dir() and folder.stat().st_mtime < cutoff:
                    shutil.rmtree(folder, ignore_errors=True)
            except OSError:
                pass

    def get(self, run_id):
        with self.lock:
            return self.runs.get(run_id)

    # -- two answers a person can ask for, after a run has convicted something
    def _failure(self, run):
        """The facts a hint or a fix needs, or None when there is no counterexample."""
        detail = ((run.result or {}).get("detail") or {})
        if detail.get("verdict") != "fail":
            return None
        description = self.describe(run.problem_id) or {}
        return advice.Failure(
            problem=run.problem_name or run.problem_id,
            statement=description.get("statement") or "",
            language=run.language,
            code=run.code,
            counterexample=detail.get("counterexample") or "",
            expected=detail.get("expected") or "",
            got=detail.get("got") or "",
            kind=detail.get("kind") or "",
            tests_run=detail.get("tests_run") or 0)

    def _advice_provider(self):
        builder = self.settings.suite_builder()
        if not builder["enabled"]:
            raise AdviceUnavailable(
                "no model is configured on this server, so a hint or a fix cannot be "
                "asked for: %s" % (builder["reason"] or "the provider is off"))
        return get_provider(self.settings.provider, self.settings.stub_dir,
                            self.settings.model)

    def hint(self, run_id, client="?"):
        """One model call: why this input breaks that code. Cached on the run."""
        run = self.get(run_id)
        if run is None:
            raise AdviceUnavailable("no such run", status=404)
        with self.lock:
            if run.hint is not None:
                return dict(run.hint, cached=True)
        failure = self._failure(run)
        if failure is None:
            raise AdviceUnavailable(
                "this run has no counterexample to explain: the search did not convict "
                "the solution, so there is nothing a hint could be about.")
        provider = self._advice_provider()
        try:
            text = provider.complete_text(advice.hint_prompt(failure), 1, role="hint")
        except ProviderError as exc:
            raise AdviceUnavailable("the model call failed: %s" % exc)
        text = (text or "").strip()
        if not text:
            raise AdviceUnavailable("the model returned nothing, so there is no hint to show")
        with self.lock:
            if run.hint is None:
                run.hint = {"text": text, "provider": provider.describe(),
                            "at": datetime.now().astimezone().isoformat(timespec="seconds")}
            return dict(run.hint, cached=False)

    def fix(self, run_id, client="?"):
        """One model call, then the harness runs the answer before anyone sees it.

        A fix is shown only when `run_check` clears it against the same suite: no
        counterexample, and the timing stage has nothing to say. A fix that fails is
        retried once with the failure fed back, and then refused with the reason. The
        program is never returned unverified.
        """
        run = self.get(run_id)
        if run is None:
            raise AdviceUnavailable("no such run", status=404)
        with self.lock:
            if run.fix is not None:
                return dict(run.fix, cached=True)
        failure = self._failure(run)
        if failure is None:
            raise AdviceUnavailable(
                "this run has no counterexample: the solution was not convicted, so there "
                "is nothing to correct.")
        problem_dir = self.problem_dir(run.problem_id)
        if problem_dir is None:
            raise AdviceUnavailable(self._missing_problem_message(run.problem_id), status=409)
        provider = self._advice_provider()
        previous, attempts = None, []
        for attempt in (1, 2):
            try:
                reply = provider.complete_text(
                    advice.fix_prompt(failure, previous), attempt, role="fix",
                    suffix=advice.suffix_for(run.language))
            except ProviderError as exc:
                raise AdviceUnavailable("the model call failed: %s" % exc)
            code = advice.extract_code(reply, run.language)
            if not code:
                attempts.append({"attempt": attempt, "result": "no code block in the reply"})
                previous = ("Your reply held no fenced code block, so there was nothing to "
                            "run. Return the whole file inside one fenced block.")
                continue
            verdict = self._verify_fix(run, problem_dir, code)
            attempts.append({"attempt": attempt, "result": verdict["note"]})
            if verdict["cleared"]:
                with self.lock:
                    run.fix = {"status": "verified", "code": code,
                               "language": run.language, "tests_run": verdict["tests_run"],
                               "note": verdict["note"], "attempts": attempt,
                               "provider": provider.describe(),
                               "at": datetime.now().astimezone().isoformat(timespec="seconds")}
                    return dict(run.fix, cached=False)
            previous = verdict["reason"]
        with self.lock:
            run.fix = {"status": "refused", "reason": previous, "attempts": attempts,
                       "provider": provider.describe(),
                       "at": datetime.now().astimezone().isoformat(timespec="seconds")}
            return dict(run.fix, cached=False)

    def harden(self, run_id, client="?"):
        """Attack a solution until it survives everything, or refuse and say what killed it.

        This is not a proof and the answer never claims to be one: it says which attacks
        were run and that the program survived them. Starting point is the verified fix
        when there is one, otherwise the submission itself.
        """
        run = self.get(run_id)
        if run is None:
            raise AdviceUnavailable("no such run", status=404)
        with self.lock:
            if run.harden is not None and run.harden.get("status") in ("survived", "refused"):
                return dict(run.harden, cached=True)
            if run.harden is not None and run.harden.get("status") == "running":
                return dict(run.harden)
            run.harden = {"status": "running", "round": 0, "rounds": HARDEN_ROUNDS,
                          "attempts": [], "started": datetime.now().astimezone()
                          .isoformat(timespec="seconds")}
        failure = self._failure(run)
        if failure is None:
            with self.lock:
                run.harden = None
            raise AdviceUnavailable(
                "this run has no counterexample: the solution was not convicted, so there "
                "is nothing to harden against yet.")
        problem_dir = self.problem_dir(run.problem_id)
        if problem_dir is None:
            with self.lock:
                run.harden = None
            raise AdviceUnavailable(self._missing_problem_message(run.problem_id), status=409)
        provider = self._advice_provider()
        with self.lock:
            fixed = (run.fix or {})
            code = fixed.get("code") if fixed.get("status") == "verified" else run.code
            starting_from = "the verified fix" if fixed.get("status") == "verified" else "the submission"

        previous = None
        for round_number in range(1, HARDEN_ROUNDS + 1):
            with self.lock:
                if run.harden is not None:
                    run.harden["round"] = round_number
            attack = self._attack(run, problem_dir, code)
            with self.lock:
                if run.harden is not None:
                    run.harden["attempts"].append({
                        "round": round_number, "cleared": attack["cleared"],
                        "note": attack["note"], "coverage": attack["coverage"]})
            if attack["cleared"]:
                result = {"status": "survived", "code": code, "language": run.language,
                          "rounds": round_number, "starting_from": starting_from,
                          "coverage": attack["coverage"], "provider": provider.describe(),
                          "at": datetime.now().astimezone().isoformat(timespec="seconds")}
                with self.lock:
                    run.harden = result
                return dict(result, cached=False)
            previous = attack["reason"]
            if round_number == HARDEN_ROUNDS:
                # the last round has no round after it to attack a replacement in, so
                # asking for one would only make the refusal describe a program that was
                # never run
                break
            try:
                reply = provider.complete_text(
                    advice.fix_prompt(failure, previous), round_number, role="fix",
                    suffix=advice.suffix_for(run.language))
            except ProviderError as exc:
                raise AdviceUnavailable("the model call failed: %s" % exc)
            candidate = advice.extract_code(reply, run.language)
            if not candidate:
                previous = ("Your reply held no fenced code block, so there was nothing to "
                            "run. Return the whole file inside one fenced block.")
                continue
            code = candidate

        result = {"status": "refused", "reason": previous, "rounds": HARDEN_ROUNDS,
                  "starting_from": starting_from, "provider": provider.describe(),
                  "at": datetime.now().astimezone().isoformat(timespec="seconds")}
        with self.lock:
            run.harden = result
        return dict(result, cached=False)

    def _attack(self, run, problem_dir, code):
        """Every attack the harness has, against one candidate program."""
        settings = self.settings
        run_dir = Path(tempfile.mkdtemp(prefix="harden-", dir=str(settings.runs_dir)))
        try:
            problem = Problem(problem_dir, run_dir)
            box = sandbox_mod.make(run_dir, settings.backend)
            source = run_dir / ("harden" + advice.suffix_for(run.language))
            source.write_text(code, encoding="utf-8")
            options = CheckOptions(
                time_limit_ms=run.options.get("time_limit_ms"),
                max_tests=max(settings.max_tests, HARDEN_TESTS), minimise=True,
                timing=True, timing_points=3, budget_s=settings.run_budget_s)
            result = run_check(problem, source, options, wrap=box.wrap)
            detail = result.detail or {}
            timing = detail.get("timing") or {}
            coverage = {
                "tests_run": result.tests_run,
                "bounds": detail.get("bounds") or {},
                "rewrites": detail.get("adversarial") or {},
                "timing": {"verdict": timing.get("verdict"),
                           "checked_up_to": [p.get("n") for p in (timing.get("points") or [])
                                             if p.get("status") == "ok"]},
                "limit_ms": timing.get("limit_ms"),
            }
            if result.exit_code == 0:
                return {"cleared": True, "coverage": coverage,
                        "note": "survived %d tests" % result.tests_run}
            if detail.get("verdict") == "fail":
                reason = ("it is still wrong on this input:\n%s\nexpected: %s\ngot     : %s"
                          % ((detail.get("counterexample") or "").strip(),
                             (detail.get("expected") or "").strip(),
                             (detail.get("got") or "").strip()))
            else:
                reason = ("the search cleared it but the timing stage did not: %s"
                          % (timing.get("reason") or "too slow"))
            return {"cleared": False, "coverage": coverage, "reason": reason,
                    "note": reason.splitlines()[0][:160]}
        except (BuildError, ProblemError, sandbox_mod.SandboxUnavailable) as exc:
            reason = "it would not run: %s" % getattr(exc, "message", exc)
            return {"cleared": False, "coverage": {}, "reason": reason, "note": reason}
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)

    def _verify_fix(self, run, problem_dir, code):
        """Run the candidate fix against the same suite. Nothing is shown before this."""
        settings = self.settings
        run_dir = Path(tempfile.mkdtemp(prefix="fix-", dir=str(settings.runs_dir)))
        try:
            problem = Problem(problem_dir, run_dir)
            box = sandbox_mod.make(run_dir, settings.backend)
            source = run_dir / ("fix" + advice.suffix_for(run.language))
            source.write_text(code, encoding="utf-8")
            options = CheckOptions(
                time_limit_ms=run.options.get("time_limit_ms"),
                max_tests=settings.max_tests, minimise=False, timing=True,
                timing_points=1, budget_s=settings.run_budget_s)
            result = run_check(problem, source, options, wrap=box.wrap)
            detail = result.detail or {}
            if result.exit_code == 0:
                return {"cleared": True, "tests_run": result.tests_run,
                        "note": "cleared: %d oracle-checked tests, no counterexample, and "
                                "the timing stage passed" % result.tests_run}
            if detail.get("verdict") == "fail":
                reason = ("it is still wrong on this input:\n%s\nexpected: %s\ngot     : %s"
                          % ((detail.get("counterexample") or "").strip(),
                             (detail.get("expected") or "").strip(),
                             (detail.get("got") or "").strip()))
            else:
                timing = detail.get("timing") or {}
                reason = ("the search cleared it but the timing stage did not: %s"
                          % (timing.get("reason") or "too slow"))
            return {"cleared": False, "tests_run": result.tests_run,
                    "note": reason.splitlines()[0][:120], "reason": reason}
        except (BuildError, ProblemError, sandbox_mod.SandboxUnavailable) as exc:
            return {"cleared": False, "tests_run": 0, "note": "it would not run",
                    "reason": "it would not run: %s" % getattr(exc, "message", exc)}
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)


def _clean_options(options, settings):
    """Clamp what the client asks for. Nothing unbounded reaches the pipeline."""
    options = options or {}
    out = {"minimise": bool(options.get("minimise", True)),
           "timing": bool(options.get("timing", True)),
           "max_tests": max(1, min(int(options.get("max_tests") or settings.max_tests),
                                   settings.max_tests)),
           "timing_points": max(1, min(int(options.get("timing_points") or 4), 6))}
    limit = options.get("time_limit_ms")
    if limit:
        out["time_limit_ms"] = max(100, min(int(limit), settings.max_time_limit_ms))
    return out


_ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"


def _token(n=8):
    import random
    return "".join(random.choice(_ALPHABET) for _ in range(n))
