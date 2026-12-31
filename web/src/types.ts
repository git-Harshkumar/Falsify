export type Sample = { input: string; output: string };

/** One example as the paste had it, and as the checker will read it. */
export type ParsedSample = {
  where: string;
  input: string;
  output: string;
  raw_input: string;
  raw_output: string;
  explanation: string;
};

/** What judgekit/paste.py read out of one pasted problem. */
export type ParsedPaste = {
  statement: string;
  constraints: string[];
  layout: string[];
  notes: string[];
  text_for_model: string;
  samples: ParsedSample[];
};

export type Problem = {
  id: string;
  name: string;
  limits: string;
  time_limit_ms: number;
  oracle_max_n: number;
  multi_test: boolean;
  statement: string;
  samples: Sample[];
  /** "bundled" for the problems in problems/, "custom" for one built from a paste. */
  source?: "bundled" | "custom";
  created?: string;
  attempts?: number;
  provider?: string;
};

/** The caps on the model-backed suite builder, as the server reports them. */
export type CustomCaps = {
  per_hour: number;
  per_day: number;
  statement_bytes: number;
  samples: number;
  sample_bytes: number;
  attempts: number;
  pending: number;
};

export type CustomUsage = {
  today: number;
  per_day: number;
  cached: number;
  generated: number;
  cache_hits: number;
  refused: number;
};

export type StatementRuns = {
  enabled: boolean;
  reason: string;
  provider: string;
  model: string;
  caps: CustomCaps;
  usage: CustomUsage;
  caps_text?: string;
};

/** One line of a generation: an attempt, one self-check rule, or the outcome. */
export type CustomStep = {
  seq: number;
  at_ms: number;
  kind: string;
  text: string;
  ok?: boolean;
  name?: string;
  detail?: string;
  attempt?: number;
  attempts?: number;
};

export type CustomJob = {
  id: string;
  status: "queued" | "generating" | "ready" | "refused" | "error";
  created_at: number;
  finished_at: number | null;
  cache: "hit" | "miss" | null;
  provider_calls: number;
  steps: CustomStep[];
  problem: Problem | null;
  error: { code: string; message: string; history?: string[] } | null;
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
  statement_runs: StatementRuns;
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
  bounds?: { tried?: number; skipped?: { input: string; why: string }[] };
  adversarial?: { tried?: number; skipped?: { transform: string; why: string }[] };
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

export type Hint = {
  text: string;
  provider: string;
  at: string;
  cached?: boolean;
};

export type Fix =
  | {
      status: "verified";
      code: string;
      language: string;
      tests_run: number;
      note: string;
      attempts: number;
      provider: string;
      at: string;
      cached?: boolean;
    }
  | {
      status: "refused";
      reason: string;
      attempts: { attempt: number; result: string }[];
      provider: string;
      at: string;
      cached?: boolean;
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
  hint?: Hint | null;
  fix?: Fix | null;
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

export type Harden = {
  status: "running" | "survived" | "refused";
  round?: number;
  rounds?: number;
  code?: string;
  language?: string;
  starting_from?: string;
  reason?: string;
  provider?: string;
  at?: string;
  attempts?: { round: number; cleared: boolean; note: string }[];
  coverage?: {
    tests_run?: number;
    bounds?: { tried?: number; skipped?: { input: string; why: string }[] };
    rewrites?: { tried?: number; skipped?: { transform: string; why: string }[] };
    timing?: { verdict?: string | null; checked_up_to?: (number | null)[]; limit_ms?: number | null };
  };
  cached?: boolean;
};
