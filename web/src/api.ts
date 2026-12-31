import type {
  CustomJob,
  Fix,
  Harden,
  Hint,
  Example,
  Health,
  ParsedPaste,
  Problem,
  Run,
  Sample,
  SharedResult,
  StatementRuns,
} from "./types";

// Empty means "same origin": the API serves this build in production-single-origin
// and the Vite dev server proxies /api to it. On Vercel, set VITE_API_BASE.
const BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = { message: text.slice(0, 400) };
  }
  if (!res.ok) {
    const b = body as {
      error?: string;
      message?: string;
      // FastAPI's own validation failures arrive as `detail`, not `message`: without
      // reading it the UI can only say "Unprocessable Entity" and the field that was
      // missing is lost. Name the field instead.
      detail?: { loc?: (string | number)[]; msg?: string }[] | string;
    };
    let detail = "";
    if (Array.isArray(b?.detail)) {
      detail = b.detail
        .map((d) => `${(d.loc ?? []).join(".")}: ${d.msg ?? "invalid"}`)
        .join("; ");
    } else if (typeof b?.detail === "string") {
      detail = b.detail;
    }
    throw new ApiError(res.status, b?.error ?? "http_" + res.status,
      b?.message ?? (detail || res.statusText));
  }
  return body as T;
}

export const api = {
  health: () => call<Health>("/api/health"),
  problems: () => call<{ problems: Problem[] }>("/api/problems").then((r) => r.problems),
  examples: (id: string) =>
    call<{ examples: Example[] }>(`/api/problems/${encodeURIComponent(id)}/examples`)
      .then((r) => r.examples),
  startRun: (body: {
    problem_id: string;
    language: string;
    code: string;
    options?: { minimise?: boolean; timing?: boolean; max_tests?: number };
  }) => call<{ id: string; slug: string; status: string }>("/api/runs", {
    method: "POST",
    body: JSON.stringify(body),
  }),
  run: (id: string, after = 0) =>
    call<Run>(`/api/runs/${encodeURIComponent(id)}?after=${after}`),
  customLimits: () => call<StatementRuns>("/api/custom/limits"),
  parsePaste: (paste: string) =>
    call<ParsedPaste>("/api/custom/parse", {
      method: "POST",
      body: JSON.stringify({ paste }),
    }),
  createCustom: (body: { statement: string; samples: Sample[] } | { paste: string }) =>
    call<{ id: string; status: string; cache: string | null; problem: Problem | null }>(
      "/api/custom/problems",
      { method: "POST", body: JSON.stringify(body) },
    ),
  hint: (runId: string) =>
    call<Hint>("/api/runs/" + encodeURIComponent(runId) + "/hint", { method: "POST" }),
  fix: (runId: string) =>
    call<Fix>("/api/runs/" + encodeURIComponent(runId) + "/fix", { method: "POST" }),
  harden: (runId: string) =>
    call<Harden>("/api/runs/" + encodeURIComponent(runId) + "/harden", { method: "POST" }),
  customJob: (id: string, after = 0) =>
    call<CustomJob>(`/api/custom/problems/${encodeURIComponent(id)}?after=${after}`),
  result: (slug: string) =>
    call<SharedResult>(`/api/results/${encodeURIComponent(slug)}`),
};

export function shareUrl(slug: string): string {
  return `${window.location.origin}/r/${slug}`;
}
