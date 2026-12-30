export type Sample = { input: string; output: string };

export type Problem = {
  id: string;
  name: string;
  limits: string;
  time_limit_ms: number;
  oracle_max_n: number;
  multi_test: boolean;
  statement: string;
  samples: Sample[];
};

export type SandboxCheck = { backend: string; ok: boolean; detail: string };

export type Execution = {
  ready: boolean;
  backend: string | null;
  jail: boolean;
  checks: SandboxCheck[];
  reasons: string[];
  warning?: string;
};

export type Health = {
  ok: boolean;
  version: string;
  execution: Execution;
  problems: number;
  limits: {
    code_bytes: number;
    max_tests: number;
    max_time_limit_ms: number;
    run_budget_s: number;
    max_concurrent: number;
    max_queue: number;
    runs_per_hour: number;
  };
  statement_runs: { enabled: boolean; reason: string };
};

export type RunEvent = {
  seq: number;
  type: string;
  at_ms: number;
  [key: string]: unknown;
};

export type Attempt = {
  shape: string;
  seed: number;
  size: string;
  status: "pass" | "fail" | "rejected" | "error";
  kind: string;
  note: string;
  input: string;
  expected: string;
  got: string;
};

export type Shape = { name: string; seeds: number[]; why: string };

export type Wrapper = {
  generated: boolean;
  entry: string;
  signature: string;
  reads: string;
  assumption: string;
};

export type Detail = {
  problem: {
    id: string;
    name: string;
    limits_text: string;
    n_cap: number;
    time_limit_ms: number;
    oracle_time_limit_ms: number;
    multi_test: boolean;
  };
  solution: { path: string; name: string; kind: string; bytes: number };
  wrapper: Wrapper | null;
  plan: Shape[];
  attempts: Attempt[];
  tests_run: number;
  rejected: { shape: string; seed: number; reason: string }[];
  errors: string[];
  max_tests: number;
  verdict: "pass" | "fail";
  kind: string;
  found_by?: { shape: string; seed: number; size: string; note: string };
  counterexample: string;
  expected: string;
  got: string;
  explanation: string;
  minimised: null | {
    text: string;
    evaluations: number;
    start_tokens: number;
    end_tokens: number;
  };
  timing: null | {
    verdict: string;
    too_slow: boolean;
    limit_ms: number;
    n_max: number;
    floor_ms: number;
    points: { target_n: number; n: number; ms: number; status: string; note: string }[];
    exponent: number | null;
    fit_points: number;
    predicted_ms_at_max: number | null;
    stopped_early: string;
    reason: string;
  };
  exit_code: number;
};

export type RunResult = {
  detail: Detail;
  payload: Record<string, unknown>;
  report_text: string;
  elapsed_s: number;
  share_url: string;
  problem: Problem;
};

export type Run = {
  id: string;
  slug: string;
  status: "queued" | "running" | "done" | "error" | "timeout";
  problem_id: string;
  problem_name: string;
  language: string;
  created_at: number;
  events: RunEvent[];
  result: RunResult | null;
  error: { code: string; message: string } | null;
};

export type SharedResult = {
  id: string;
  slug: string;
  language: string;
  code: string;
  created_at: number;
  result: RunResult;
};

export type Example = { label: string; language: string; code: string };
