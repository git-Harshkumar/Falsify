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
from judgekit.submission import SubmissionRefused     # noqa: E402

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
    cors_origins: list = field(default_factory=lambda: [
        o.strip() for o in os.environ.get(
            "JUDGE_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()])

    @property
    def provider(self):
        """Statement -> test suite needs a model. Off unless asked for, by name."""
        return os.environ.get("JUDGE_PROVIDER", "stub").strip().lower()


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
            "error": self.error,
            "queue": None,
        }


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
        self.refresh_catalog()
        self.probe()

    # -- startup -----------------------------------------------------------
    def refresh_catalog(self):
        from . import catalog as catalog_mod
        self.catalog = catalog_mod.load(ROOT)
        self.problems = catalog_mod.index(self.catalog)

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
        statement_enabled = self.settings.provider == "gemini" and bool(
            os.environ.get("GEMINI_API_KEY", "").strip())
        return {
            "ok": True,
            "version": __version__,
            "execution": self.execution,
            "problems": len(self.catalog),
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
                "enabled": statement_enabled,
                "reason": ("a pasted statement needs the model-backed suite builder; this "
                           "deployment has it off, so the workbench runs the bundled "
                           "problems only") if not statement_enabled else "",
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
        if problem_id not in self.problems:
            raise ValueError("unknown problem %r: this server judges %s"
                             % (problem_id, ", ".join(sorted(self.problems)) or "nothing"))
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
                  problem_name=self.problems[problem_id]["name"], language=language,
                  code=code, options=_clean_options(options, self.settings), client=client)
        return run

    # -- the worker --------------------------------------------------------
    def _work(self, run):
        settings = self.settings
        run.status = "running"
        run_dir = Path(tempfile.mkdtemp(prefix=run.id + "-", dir=str(settings.runs_dir)))
        try:
            problem = Problem(ROOT / "problems" / run.problem_id, run_dir)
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
                "problem": self.problems[run.problem_id],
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
