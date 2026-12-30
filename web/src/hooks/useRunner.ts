import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type { Attempt, Run, RunEvent, RunResult, Shape } from "../types";

export type RunState = {
  id: string | null;
  status: Run["status"] | "idle";
  events: RunEvent[];
  result: RunResult | null;
  error: { code: string; message: string } | null;
  startedAt: number | null;
};

const EMPTY: RunState = {
  id: null,
  status: "idle",
  events: [],
  result: null,
  error: null,
  startedAt: null,
};

export type StartBody = {
  problem_id: string;
  language: string;
  code: string;
  options?: { minimise?: boolean; timing?: boolean; max_tests?: number };
};

/** Start a run and follow it to the end. Used by the workbench and by the
 *  one-click example on the landing page. */
export function useRunner() {
  const [run, setRun] = useState<RunState>(EMPTY);
  const [starting, setStarting] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const lastSeq = useRef(0);

  const start = useCallback(async (body: StartBody) => {
    setStarting(true);
    lastSeq.current = 0;
    try {
      const created = await api.startRun(body);
      setRun({
        id: created.id,
        status: "queued",
        events: [],
        result: null,
        error: null,
        startedAt: Date.now(),
      });
      setElapsed(0);
    } catch (e) {
      const err = e as ApiError;
      setRun({
        ...EMPTY,
        status: "error",
        error: { code: err.code ?? "failed", message: err.message ?? String(e) },
      });
    } finally {
      setStarting(false);
    }
  }, []);

  const restore = useCallback((next: RunState) => setRun(next), []);
  const reset = useCallback(() => {
    lastSeq.current = 0;
    setRun(EMPTY);
    setElapsed(0);
  }, []);

  // ---- follow the run
  useEffect(() => {
    if (!run.id || (run.status !== "queued" && run.status !== "running")) return;
    let cancelled = false;
    let timer = 0;
    const tick = async () => {
      try {
        const next = await api.run(run.id as string, lastSeq.current);
        if (cancelled) return;
        setRun((prev) => {
          if (!prev.id) return prev;
          const merged = [...prev.events, ...next.events];
          lastSeq.current = merged.length ? merged[merged.length - 1].seq : lastSeq.current;
          return {
            id: next.id,
            status: next.status,
            events: merged,
            result: next.result ?? prev.result,
            error: next.error ?? prev.error,
            startedAt: prev.startedAt,
          };
        });
        if (next.status === "queued" || next.status === "running") {
          timer = window.setTimeout(tick, 320);
        }
      } catch {
        timer = window.setTimeout(tick, 1400);
      }
    };
    timer = window.setTimeout(tick, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [run.id, run.status]);

  // ---- a clock while it runs, so the bar can say how long it has been
  useEffect(() => {
    if (run.status !== "queued" && run.status !== "running") return;
    const t = window.setInterval(() => {
      setElapsed((Date.now() - (run.startedAt ?? Date.now())) / 1000);
    }, 200);
    return () => window.clearInterval(t);
  }, [run.status, run.startedAt]);

  const running = run.status === "queued" || run.status === "running";
  return { run, start, reset, restore, running, starting, elapsed };
}

export type RunView = {
  shapes: Shape[];
  attempts: Attempt[];
  sandbox: string | null;
  log: { text: string; tone?: string }[];
  planned: number;
  lastAttempt: Attempt | null;
};

/** The event stream, read into the pieces the page draws. */
export function readEvents(events: RunEvent[]): RunView {
  const shapes: Shape[] = [];
  const attempts: Attempt[] = [];
  const log: { text: string; tone?: string }[] = [];
  let sandbox: string | null = null;

  for (const ev of events) {
    if (ev.type === "plan") {
      shapes.push(...((ev.shapes as Shape[]) ?? []));
    } else if (ev.type === "attempt") {
      const a = ev.attempt as Attempt;
      attempts.push(a);
      log.push({
        text: `${a.shape.padEnd(13)} seed ${String(a.seed).padEnd(2)} ${a.size.padEnd(16)} ${
          a.status === "fail" ? "FAIL" : a.status
        }`,
        tone: a.status === "fail" ? "bad" : a.status === "pass" ? "ok" : undefined,
      });
    } else if (ev.type === "start") {
      const problem = ev.problem as { id?: string; name?: string } | undefined;
      log.push({ text: `compiling the submission for ${problem?.id ?? "the problem"}` });
    } else if (ev.type === "search_start") {
      log.push({ text: "searching the plan..." });
    } else if (ev.type === "sandbox") {
      sandbox = `${String(ev.backend)}${ev.jail ? " (jailed)" : " (no jail)"}`;
    } else if (ev.type === "minimising") {
      log.push({ text: "minimising the first input that failed..." });
    } else if (ev.type === "minimise_step") {
      log.push({ text: `  ${String(ev.before)} tokens -> ${String(ev.after)} tokens` });
    } else if (ev.type === "timing_start") {
      log.push({ text: "timing: the same solution, alone, at large sizes..." });
    } else if (ev.type === "timing") {
      const t = ev.timing as { verdict: string };
      log.push({ text: `timing verdict: ${t.verdict}` });
    } else if (ev.type === "finished") {
      log.push({ text: `finished: ${String(ev.status)}` });
    }
  }

  return {
    shapes,
    attempts,
    sandbox,
    log,
    planned: shapes.reduce((n, s) => n + s.seeds.length, 0),
    lastAttempt: attempts.length ? attempts[attempts.length - 1] : null,
  };
}
