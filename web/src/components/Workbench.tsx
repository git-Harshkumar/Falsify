import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type { Attempt, Example, Health, Problem, Run, Shape } from "../types";
import Markdown from "./Markdown";
import ResultCard from "./ResultCard";
import CodeEditor from "./CodeEditor";

type RunState = {
  id: string;
  status: Run["status"];
  events: Run["events"];
  result: Run["result"];
  error: Run["error"];
};

function params() {
  return new URLSearchParams(window.location.search);
}

export default function Workbench({ health }: { health: Health | null }) {
  const [problems, setProblems] = useState<Problem[]>([]);
  const [problemId, setProblemId] = useState<string>(params().get("problem") ?? "");
  const [examples, setExamples] = useState<Example[]>([]);
  const [language, setLanguage] = useState<"cpp" | "python">(
    params().get("language") === "python" ? "python" : "cpp",
  );
  const [code, setCode] = useState("");
  const [minimise, setMinimise] = useState(true);
  const [timing, setTiming] = useState(true);
  const [run, setRun] = useState<RunState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const lastSeq = useRef(0);
  const resultRef = useRef<HTMLDivElement | null>(null);
  const scrolled = useRef(false);
  const autoRan = useRef(false);

  const problem = problems.find((p) => p.id === problemId) ?? null;
  const running = run ? ["queued", "running"].includes(run.status) : false;

  // ---- load the catalog once
  useEffect(() => {
    let alive = true;
    api
      .problems()
      .then((list) => {
        if (!alive) return;
        setProblems(list);
        if (!params().get("problem") && list.length) {
          const first = list.find((p) => p.id === "kth_distinct") ?? list[0];
          setProblemId(first.id);
        }
      })
      .catch((e: ApiError) => alive && setError({ code: e.code, message: e.message }));
    return () => {
      alive = false;
    };
  }, []);

  // ---- examples for the selected problem
  useEffect(() => {
    if (!problemId) return;
    let alive = true;
    api
      .examples(problemId)
      .then((list) => {
        if (!alive) return;
        setExamples(list);
        const want = params().get("example");
        const pick =
          (want && list.find((e) => e.label.toLowerCase().includes(want.toLowerCase()))) ||
          list[0];
        if (pick) {
          setCode(pick.code);
          setLanguage(pick.language === "python" ? "python" : "cpp");
        }
      })
      .catch(() => alive && setExamples([]));
    return () => {
      alive = false;
    };
  }, [problemId]);

  // ---- poll a run until it settles
  useEffect(() => {
    if (!run || !["queued", "running"].includes(run.status)) return;
    let cancelled = false;
    let timer = 0;
    const tick = async () => {
      try {
        const next = await api.run(run.id, lastSeq.current);
        if (cancelled) return;
        setRun((prev) => {
          if (!prev) return prev;
          const merged = [...prev.events, ...next.events];
          lastSeq.current = merged.length ? merged[merged.length - 1].seq : lastSeq.current;
          return {
            id: next.id,
            status: next.status,
            events: merged,
            result: next.result ?? prev.result,
            error: next.error ?? prev.error,
          };
        });
        if (["queued", "running"].includes(next.status)) {
          timer = window.setTimeout(tick, 350);
        }
      } catch {
        timer = window.setTimeout(tick, 1500);
      }
    };
    timer = window.setTimeout(tick, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [run?.id, run?.status]);

  async function startRun() {
    if (!problemId || !code.trim() || running) return;
    setError(null);
    setBusy(true);
    lastSeq.current = 0;
    try {
      const created = await api.startRun({
        problem_id: problemId,
        language,
        code,
        options: { minimise, timing },
      });
      setRun({ id: created.id, status: "queued", events: [], result: null, error: null });
    } catch (e) {
      const err = e as ApiError;
      setError({ code: err.code ?? "failed", message: err.message ?? String(e) });
    } finally {
      setBusy(false);
    }
  }

  // ---- bring the result into view once, when it lands
  useEffect(() => {
    if (run?.result && !scrolled.current) {
      scrolled.current = true;
      window.setTimeout(
        () => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }),
        220,
      );
    }
    if (!run) scrolled.current = false;
  }, [run?.result, run]);

  // ---- deep link: ?run=1 starts the run once the example is in the editor
  useEffect(() => {
    if (autoRan.current) return;
    if (!code || !problemId || !health) return;
    if (params().get("run") === "1") {
      autoRan.current = true;
      void startRun();
    }
  }, [code, problemId, health]);

  const shapes: Shape[] = [];
  const attempts: Attempt[] = [];
  const log: { text: string; tone?: string }[] = [];
  let sandboxLine: string | null = null;
  for (const ev of run?.events ?? []) {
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
    } else if (ev.type === "sandbox") {
      sandboxLine = `sandbox: ${String(ev.backend)} (${String(ev.detail)})`;
    } else if (ev.type === "search_start") {
      log.push({ text: "running:" });
    } else if (ev.type === "minimising") {
      log.push({ text: "minimising..." });
    } else if (ev.type === "minimise_step") {
      log.push({ text: `  ${ev.before} tokens -> ${ev.after} tokens` });
    } else if (ev.type === "timing_start") {
      log.push({ text: "timing: the same solution, alone, at large sizes..." });
    } else if (ev.type === "timing") {
      const t = ev.timing as { verdict: string };
      log.push({ text: `timing verdict: ${t.verdict}` });
    } else if (ev.type === "finished") {
      log.push({ text: `finished: ${String(ev.status)}` });
    }
  }
  const activeShape = running && attempts.length ? attempts[attempts.length - 1].shape : null;
  const attemptsFor = (name: string) => attempts.filter((a) => a.shape === name);
  const ready = health?.execution.ready ?? false;

  return (
    <div className="wb">
      <div className="wb-bar">
        <div className="wb-title">
          <span className="t">{problem?.name ?? "Loading problems..."}</span>
          <span className="s">
            {problem ? `${problem.id} \u00b7 ${problem.limits}` : ""}
          </span>
        </div>
        <div className="wb-actions">
          {examples.length > 0 && (
            <div className="seg" title="load one of the bundled solutions">
              {examples.map((ex) => (
                <button
                  key={ex.label}
                  onClick={() => {
                    setCode(ex.code);
                    setLanguage(ex.language === "python" ? "python" : "cpp");
                  }}
                >
                  {ex.label}
                </button>
              ))}
            </div>
          )}
          <div className="seg">
            <button className={language === "cpp" ? "on" : ""} onClick={() => setLanguage("cpp")}>
              C++
            </button>
            <button
              className={language === "python" ? "on" : ""}
              onClick={() => setLanguage("python")}
            >
              Python
            </button>
          </div>
          <label className="mono dim" style={{ fontSize: 12, display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={minimise} onChange={(e) => setMinimise(e.target.checked)} />
            minimise
          </label>
          <label className="mono dim" style={{ fontSize: 12, display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={timing} onChange={(e) => setTiming(e.target.checked)} />
            timing
          </label>
          <button className="btn primary" onClick={startRun} disabled={!ready || running || busy || !code}>
            {running ? (
              <>
                <span className="spin" /> running
              </>
            ) : (
              "Run"
            )}
          </button>
        </div>
      </div>

      {!ready && health && (
        <div className="banner">
          <b>execution refused</b>
          <span>
            {health.execution.reasons.join(" ") ||
              "this server has no sandbox for running submitted code, so it will not run any."}
          </span>
        </div>
      )}

      <div className="wb-grid">
        <div className="pane">
          <div className="pane-head">
            <span>problems</span>
            <span>{problems.length}</span>
          </div>
          <div className="pane-body flush">
            <div className="problem-list">
              {problems.map((p) => (
                <button
                  key={p.id}
                  className={`problem-item ${p.id === problemId ? "on" : ""}`}
                  onClick={() => {
                    setProblemId(p.id);
                    setRun(null);
                    setError(null);
                  }}
                >
                  <span className="pn">{p.name}</span>
                  <span className="pl">{p.limits}</span>
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="pane">
          <div className="pane-head">
            <span>statement</span>
            <span>{problem?.samples.length ?? 0} samples</span>
          </div>
          <div className="pane-body">
            {problem ? <Markdown text={problem.statement} /> : <div className="empty">loading</div>}
            {problem && problem.samples.length > 0 && (
              <div className="samples">
                {problem.samples.slice(0, 3).map((s, i) => (
                  <div className="sample" key={i}>
                    <div className="h">sample {i + 1}</div>
                    <div className="io2">
                      <pre>{s.input}</pre>
                      <pre>{s.output}</pre>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="pane">
          <div className="pane-head">
            <span>submission</span>
            <span>{language === "cpp" ? "C++17" : "Python 3"}</span>
          </div>
          <CodeEditor value={code} onChange={setCode} />
          <div className="runpanel">
            <div className="pane-head" style={{ borderTop: "1px solid var(--line)" }}>
              <span>search plan</span>
              <span>
                {attempts.length}
                {shapes.length ? ` / ${shapes.reduce((n, s) => n + s.seeds.length, 0)}` : ""} tests
              </span>
            </div>
            <div className="runpanel-scroll">
              {shapes.length === 0 && !run && (
                <div className="empty">
                  Hit run. The plan is derived from the problem's limits, then each test is
                  oracle-checked.
                </div>
              )}
              {shapes.map((shape, i) => {
                const marks = attemptsFor(shape.name);
                return (
                  <div className={`plan-row ${activeShape === shape.name ? "active" : ""}`} key={shape.name}>
                    <span className="idx">{String(i + 1).padStart(2, "0")}</span>
                    <span>
                      <span className="nm">{shape.name}</span>
                      <span className="why"> {shape.why}</span>
                    </span>
                    <span className="marks">
                      {shape.seeds.map((_, si) => {
                        const a = marks[si];
                        return <span key={si} className={`mk ${a ? a.status : ""}`} />;
                      })}
                    </span>
                  </div>
                );
              })}
              {log.length > 0 && (
                <div className="log">
                  {sandboxLine && <span className="ln dim2">{sandboxLine}</span>}
                  {log.map((l, i) => (
                    <span key={i} className={`ln ${l.tone ?? ""}`}>
                      {l.text}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {error && (
        <div className="error-box">
          <span className="t">{error.code.replace(/_/g, " ").toUpperCase()}</span>
          {error.message}
        </div>
      )}
      {run?.error && (
        <div className="error-box">
          <span className="t">{run.error.code.replace(/_/g, " ").toUpperCase()}</span>
          {run.error.message}
        </div>
      )}
      {run?.result && (
        <div ref={resultRef} style={{ borderTop: "1px solid var(--line)", background: "var(--panel)", scrollMarginTop: 60 }}>
          <ResultCard
            result={run.result}
            slug={(run.result.share_url ?? "").split("/").pop() ?? ""}
            code={code}
            language={language === "cpp" ? "C++" : "Python"}
          />
        </div>
      )}
    </div>
  );
}
