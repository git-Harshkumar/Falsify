"""The HTTP surface. Thin on purpose: every decision lives in judgekit.

    GET  /api/health                  what this server can do, asked by trying
    GET  /api/problems                the bundled problems, with statements
    POST /api/runs                    start a run from code + a problem id
    GET  /api/runs/{id}?after=N       poll: status plus the events since N
    POST /api/runs/{id}/hint          one model call: why this input breaks that code
    POST /api/runs/{id}/fix           one model call, then the fix is run before it is shown
    GET  /api/results/{slug}          a finished result, for its permalink
    GET  /r/{slug}                    the share page (the built web app)

    GET  /api/custom/limits           can this server build a suite, and at what caps
    POST /api/custom/parse            a whole pasted problem -> what was read out of it
    POST /api/custom/problems         statement + samples, or one paste -> a generated problem
    GET  /api/custom/problems/{id}    that generation's progress, then the problem

Run it:

    python -m api.app                 # 127.0.0.1:8000, serves web/dist if built
    uvicorn api.app:app --port 8000
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import judgekit.dotenv                              # noqa: E402

# Match the CLI; the loader defaults to preserving real environment variables.
judgekit.dotenv.load_env(ROOT)

from fastapi import FastAPI, Request                      # noqa: E402
from fastapi.middleware.cors import CORSMiddleware        # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse  # noqa: E402
from pydantic import BaseModel, Field                     # noqa: E402

from judgekit import sandbox as sandbox_mod               # noqa: E402
from .custom import CustomError                            # noqa: E402
from .service import (AdviceUnavailable, Busy, RateLimited, Service,  # noqa: E402
                      Settings, StatementNotEnabled, LANGUAGES)

WEB_DIST = Path(os.environ.get("JUDGE_WEB_DIST", str(ROOT / "web" / "dist")))

settings = Settings()
service = Service(settings)

app = FastAPI(title="counterexample finder", version="1.2.0",
              docs_url="/api/docs", openapi_url="/api/openapi.json")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["content-type"],
)


class RunOptions(BaseModel):
    minimise: bool = True
    timing: bool = True
    max_tests: int | None = None
    time_limit_ms: int | None = None
    timing_points: int | None = None


class PasteRequest(BaseModel):
    paste: str = Field(..., max_length=40000)


class CustomProblemRequest(BaseModel):
    statement: str | None = None
    samples: list | None = None
    paste: str | None = None          # a whole problem pasted in one go, instead


class RunRequest(BaseModel):
    problem_id: str = Field(..., max_length=48)
    language: str = Field(..., max_length=12)
    code: str
    options: RunOptions | None = None
    statement: str | None = None      # only used when the suite builder is enabled
    samples: list[dict] | None = None


def _client(request: Request):
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.exception_handler(sandbox_mod.SandboxUnavailable)
def _no_sandbox(request: Request, exc: sandbox_mod.SandboxUnavailable):
    return JSONResponse(status_code=503, content={
        "error": "sandbox_unavailable",
        "message": exc.message,
        "execution": service.execution,
    })


@app.get("/api/health")
def health():
    return service.health()


@app.get("/api/problems")
def problems():
    return {"problems": service.all_problems()}


@app.get("/api/problems/{problem_id}/examples")
def problem_examples(problem_id: str):
    if service.describe(problem_id) is None:
        return JSONResponse(status_code=404, content={"error": "not_found",
                                                      "message": "no such problem"})
    from .catalog import examples as load_examples
    return {"examples": load_examples(ROOT, problem_id)}


@app.post("/api/runs", status_code=201)
def create_run(payload: RunRequest, request: Request):
    client = _client(request)
    try:
        service.guard(client, "request")
    except RateLimited as exc:
        return JSONResponse(status_code=429,
                            content={"error": "rate_limited", "message": exc.message},
                            headers={"Retry-After": str(exc.retry_after)})
    try:
        run = service.create(payload.problem_id, payload.code, payload.language,
                             payload.options.model_dump() if payload.options else None,
                             client=client)
    except sandbox_mod.SandboxUnavailable as exc:
        return JSONResponse(status_code=503, content={
            "error": "sandbox_unavailable", "message": exc.message,
            "execution": service.execution})
    except RateLimited as exc:
        return JSONResponse(status_code=429,
                            content={"error": "rate_limited", "message": exc.message},
                            headers={"Retry-After": str(exc.retry_after)})
    except Busy as exc:
        return JSONResponse(status_code=429,
                            content={"error": "busy", "message": str(exc)},
                            headers={"Retry-After": "10"})
    except StatementNotEnabled as exc:
        return JSONResponse(status_code=422,
                            content={"error": "statement_not_enabled", "message": exc.message})
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": "bad_request",
                                                      "message": str(exc)})
    return {"id": run.id, "slug": run.slug, "status": run.status,
            "poll": "/api/runs/%s" % run.id}


@app.post("/api/runs/{run_id}/harden")
def harden_run(run_id: str, request: Request):
    """Attack the fix (or the submission) until it survives, and say what it survived.

    Several model calls, so nothing happens until this is asked for. The run's `harden`
    field carries the progress: round N of 5 while it runs, then "survived" with the list
    of attacks, or "refused" with the input that killed the last attempt.
    """
    try:
        return service.harden(run_id, client=_client(request))
    except AdviceUnavailable as exc:
        return JSONResponse(status_code=exc.status,
                            content={"error": "harden_unavailable", "message": exc.message})


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, after: int = 0):
    run = service.get(run_id)
    if run is None:
        return JSONResponse(status_code=404, content={"error": "not_found",
                                                      "message": "no such run"})
    return run.public(after=after)


@app.post("/api/runs/{run_id}/hint")
def run_hint(run_id: str, request: Request):
    client = _client(request)
    try:
        service.guard(client, "request")
    except RateLimited as exc:
        return JSONResponse(status_code=429,
                            content={"error": "rate_limited", "message": exc.message},
                            headers={"Retry-After": str(exc.retry_after)})
    try:
        return service.hint(run_id, client)
    except AdviceUnavailable as exc:
        return JSONResponse(status_code=exc.status,
                            content={"error": "hint_unavailable", "message": exc.message})


@app.post("/api/runs/{run_id}/fix")
def run_fix(run_id: str, request: Request):
    client = _client(request)
    try:
        service.guard(client, "request")
    except RateLimited as exc:
        return JSONResponse(status_code=429,
                            content={"error": "rate_limited", "message": exc.message},
                            headers={"Retry-After": str(exc.retry_after)})
    try:
        return service.fix(run_id, client)
    except AdviceUnavailable as exc:
        return JSONResponse(status_code=exc.status,
                            content={"error": "fix_unavailable", "message": exc.message})


@app.get("/api/results/{slug}")
def get_result(slug: str):
    found = service.shared(slug)
    if found is None:
        return JSONResponse(status_code=404, content={"error": "not_found",
                                                      "message": "no such result"})
    return found


@app.get("/api/results/{slug}/report.txt", response_class=PlainTextResponse)
def get_report(slug: str):
    found = service.shared(slug)
    if found is None:
        return PlainTextResponse("no such result", status_code=404)
    return found["result"].get("report_text", "")


# ------------------------------------------------------- custom problems
@app.get("/api/custom/limits")
def custom_limits():
    """The caps, the usage, and whether the suite builder can run at all."""
    return service.custom.limits()


@app.post("/api/custom/parse")
def parse_custom_problem(payload: PasteRequest):
    """Read a paste and say what it found, before anything is built or cached.

    The same reading `POST /api/custom/problems` uses; this one only reports it, so the
    form can show the samples and the conversion and let someone see that the reading is
    wrong before it costs a generation.
    """
    try:
        return service.custom.parse_paste(payload.paste)
    except CustomError as exc:
        return JSONResponse(status_code=exc.status,
                            content={"error": exc.code, "message": exc.message})


@app.post("/api/custom/problems", status_code=201)
def create_custom_problem(payload: CustomProblemRequest, request: Request):
    client = _client(request)
    try:
        service.guard(client, "request")
    except RateLimited as exc:
        return JSONResponse(status_code=429,
                            content={"error": "rate_limited", "message": exc.message},
                            headers={"Retry-After": str(exc.retry_after)})
    try:
        if payload.paste is not None:
            job = service.custom.create_from_paste(payload.paste, client)
        else:
            job = service.custom.create(payload.statement, payload.samples, client)
    except CustomError as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        return JSONResponse(status_code=exc.status,
                            content={"error": exc.code, "message": exc.message},
                            headers=headers)
    return {"id": job.id, "status": job.status, "cache": job.cache or None,
            "problem": job.problem.catalog() if job.problem else None,
            "poll": "/api/custom/problems/%s" % job.id}


@app.get("/api/custom/problems/{job_id}")
def get_custom_problem(job_id: str, after: int = 0):
    job = service.custom.get_job(job_id)
    if job is None:
        return JSONResponse(status_code=404, content={
            "error": "not_found", "message": "no such generation; it may have expired"})
    return job.public(after=after)


# ------------------------------------------------------------------ the site
@app.get("/{path:path}")
def site(path: str):
    if path.startswith("api/"):
        return JSONResponse(status_code=404, content={"error": "not_found"})
    if not WEB_DIST.is_dir():
        return PlainTextResponse(
            "The API is running, but the web app is not built yet.\n"
            "  cd web && npm install && npm run build\n"
            "or run the dev server:  cd web && npm run dev\n", status_code=200)
    candidate = (WEB_DIST / path).resolve()
    if path and candidate.is_file() and WEB_DIST.resolve() in candidate.parents:
        return FileResponse(candidate)
    return FileResponse(WEB_DIST / "index.html")


def main():
    import uvicorn
    host = os.environ.get("JUDGE_HOST", "127.0.0.1")
    port = int(os.environ.get("JUDGE_PORT", "8000"))
    health_report = service.execution
    print("counterexample finder api")
    print("  sandbox   : %s%s" % (health_report.get("backend"),
                                  "" if health_report.get("jail") else " (NO JAIL)"))
    if not health_report.get("ready"):
        print("  execution : REFUSED - %s" % " ".join(health_report.get("reasons", [])))
    print("  problems  : %d" % len(service.catalog))
    print("  listening : http://%s:%d" % (host, port))
    uvicorn.run(app, host=host, port=port, log_level=os.environ.get("JUDGE_LOG", "info"))


if __name__ == "__main__":
    main()
