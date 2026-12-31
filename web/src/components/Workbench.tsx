import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type { Example, Health, Problem } from "../types";
import { readEvents, useRunner, type RunState } from "../hooks/useRunner";
import Markdown from "./Markdown";
import Verdict from "./Verdict";
import CodeEditor from "./CodeEditor";
import NewProblem from "./NewProblem";
import Reveal from "./Reveal";

function params() {
  return new URLSearchParams(window.location.search);
}

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
const MOD = isMac ? "\u2318" : "Ctrl";

type HistoryItem = {
  id: string;
  problemId: string;
  problemName: string;
  code: string;
  language: "cpp" | "python";
  verdict: "pass" | "fail";
  tests: number;
  at: number;
  state: RunState;
};

function Sample({ index, input, output }: { index: number; input: string; output: string }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(`${input}\n${output}`);
      setCopied(true);
    } catch {
      setCopied(false);
    }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(false), 1400);
  }

  return (
    <div className="sample">
      <div className="sample-head">
        <span className="h">sample {index}</span>
        <button className={`sample-copy ${copied ? "on" : ""}`} type="button" onClick={copy}>
          {copied ? "copied" : "copy"}
        </button>
      </div>
      <div className="io2">
        <pre title="input">{input}</pre>
        <pre title="expected output">{output}</pre>
      </div>
    </div>
  );
}

type Draft = { code: string; language: "cpp" | "python" };

// One editor per problem, kept for the tab. Looking at another problem and coming back
// must not lose what was typed, and switching must never carry one problem's code into
// another's submission panel.
const DRAFTS = "counterexample.drafts.v1";

function readDrafts(): Record<string, Draft> {
  try {
    const raw = sessionStorage.getItem(DRAFTS);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function readDraft(id: string): Draft | null {
  const found = readDrafts()[id];
  return found && typeof found.code === "string" ? found : null;
}

function writeDraft(id: string, draft: Draft) {
  if (!id) return;
  try {
    const all = readDrafts();
    all[id] = draft;
    sessionStorage.setItem(DRAFTS, JSON.stringify(all));
  } catch {
    // a full or blocked session store must never stop the editor working
  }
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
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const [composing, setComposing] = useState(false);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const scrolled = useRef(false);
  const autoRan = useRef(false);
  const seenRun = useRef<string | null>(null);
  const bandRef = useRef<HTMLDivElement | null>(null);
  // what the editor last received from a bundled example, so switching to a
  // problem that has none can clear it instead of showing another problem's code
  const exampleCode = useRef("");
  // the problem whose draft has been applied to the editor; until it matches problemId,
  // edits are not saved, so a switch cannot write one problem's code onto another
  const draftFor = useRef<string | null>(null);

  const { run, start, reset, restore, running, starting, elapsed } = useRunner();
  const problem = problems.find((p) => p.id === problemId) ?? null;
  const view = useMemo(() => readEvents(run.events), [run.events]);
  const ready = health?.execution.ready ?? false;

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
        const draft = readDraft(problemId);
        if (draft) {
          // this problem's own code, exactly as it was left
          exampleCode.current = "";
          setCode(draft.code);
          setLanguage(draft.language);
          draftFor.current = problemId;
          return;
        }
        // only a link that names an example loads one; otherwise a problem with no draft
        // starts empty, with the placeholder comments and nothing else
        const want = params().get("example");
        const pick =
          want && list.find((e) => e.label.toLowerCase().includes(want.toLowerCase()));
        if (pick) {
          exampleCode.current = pick.code;
          setCode(pick.code);
          setLanguage(pick.language === "python" ? "python" : "cpp");
        } else {
          setCode("");
          exampleCode.current = "";
        }
        draftFor.current = problemId;
      })
      .catch(() => alive && setExamples([]));
    return () => {
      alive = false;
    };
  }, [problemId]);

  const startRun = useCallback(async () => {
    if (!problemId || !code.trim() || running) return;
    setError(null);
    scrolled.current = false;
    await start({ problem_id: problemId, language, code, options: { minimise, timing } });
  }, [problemId, code, running, start, language, minimise, timing]);

  // ---- keyboard: run from anywhere in the workbench
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        if (!composing) void startRun();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [startRun, composing]);

  // ---- a finished run joins the session history
  useEffect(() => {
    if (run.status !== "done" || !run.result || !run.id) return;
    if (seenRun.current === run.id) return;
    seenRun.current = run.id;
    const d = run.result.detail;
    setHistory((prev) => [
      {
        id: run.id as string,
        problemId,
        problemName: run.result?.detail.problem.name ?? problemId,
        code,
        language,
        verdict: d.verdict,
        tests: d.tests_run,
        at: Date.now(),
        state: run,
      },
      ...prev,
    ].slice(0, 8));
    if (!scrolled.current) {
      scrolled.current = true;
      window.setTimeout(
        () => bandRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }),
        160,
      );
    }
  }, [run, problemId, code, language]);

  // ---- deep link: ?run=1 starts the run once the example is in the editor
  useEffect(() => {
    if (autoRan.current) return;
    if (!code || !problemId || !health) return;
    if (params().get("run") === "1") {
      autoRan.current = true;
      void startRun();
    }
  }, [code, problemId, health, startRun]);

  // every edit belongs to the problem on screen, and only once that problem's own draft
  // has been applied: that is what keeps a switch from copying code across
  useEffect(() => {
    if (!problemId || draftFor.current !== problemId) return;
    writeDraft(problemId, { code, language });
  }, [problemId, code, language]);

  const pickProblem = (id: string) => {
    if (problemId && draftFor.current === problemId) {
      writeDraft(problemId, { code, language });
    }
    setComposing(false);
    setProblemId(id);
    reset();
    setError(null);
  };

  function reloadProblems(): Promise<Problem[]> {
    return api.problems().then((list) => {
      setProblems(list);
      return list;
    });
  }

  function onCustomReady(created: Problem) {
    setComposing(false);
    reset();
    setError(null);
    seenRun.current = null;
    // A problem that has just been made has no submission: the editor starts empty,
    // not with whatever was in it for the previous problem.
    exampleCode.current = "";
    setCode("");
    setLanguage("cpp");
    draftFor.current = created.id;
    reloadProblems()
      .then(() => {
        setProblemId(created.id);
        setExamples([]);
      })
      .catch(() => setProblemId(created.id));
  }

  function openComposer() {
    setComposing(true);
    reset();
    setError(null);
  }

  return (
    <div className="wb">
      <div className="wb-bar">
        <div className="wb-title">
          <span className="t">{composing ? "new problem" : (problem?.name ?? "Loading problems...")}</span>
          <span className="s">
            {composing
              ? "a statement and its samples, turned into a suite"
              : problem
                ? `${problem.id} \u00b7 ${problem.limits}`
                : ""}
          </span>
        </div>
        <div className="wb-actions">
          {!composing && examples.length > 0 && (
            <div className="seg" title="load one of the bundled solutions">
              {examples.map((ex) => (
                <button
                  key={ex.label}
                  className={
                    code === ex.code && language === (ex.language === "python" ? "python" : "cpp")
                      ? "on"
                      : ""
                  }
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
          <label className="check mono">
            <input type="checkbox" checked={minimise} onChange={(e) => setMinimise(e.target.checked)} />
            <span>minimise</span>
          </label>
          <label className="check mono">
            <input type="checkbox" checked={timing} onChange={(e) => setTiming(e.target.checked)} />
            <span>timing</span>
          </label>
          <button
            className={`btn primary runbtn ${running ? "busy" : ""}`}
            onClick={() => void startRun()}
            disabled={!ready || running || starting || !code || composing}
            title={`${MOD} + Enter`}
          >
            {running || starting ? (
              <>
                <span className="spin" />
                <span className="runbtn-label">running</span>
                {elapsed > 0 && <span className="runbtn-clock mono">{elapsed.toFixed(1)}s</span>}
              </>
            ) : (
              <>
                Run
                <span className="kbd">{MOD}&#8629;</span>
              </>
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

      <div ref={bandRef} className="wb-band-slot">
        <Verdict
          run={run}
          view={view}
          running={running}
          elapsed={elapsed}
          code={code}
          language={language === "cpp" ? "C++" : "Python"}
        />
      </div>

      {(error || run.error) && (
        <div className="error-box">
          <span className="t">{((error ?? run.error)?.code ?? "failed").replace(/_/g, " ").toUpperCase()}</span>
          {(error ?? run.error)?.message}
        </div>
      )}

      <div className="wb-grid">
        <aside className="pane">
          <div className="pane-head">
            <span>problems</span>
            <span className="pane-tools">
              <span>{problems.length}</span>
              <button
                className={`mini-btn ${composing ? "on" : ""}`}
                title="paste a statement and its samples, and have a suite generated for it"
                onClick={openComposer}
              >
                + new
              </button>
            </span>
          </div>
          <div className="pane-body flush problems">
            <div className="problem-list">
              {problems.map((p) => (
                <button
                  key={p.id}
                  className={`problem-item ${p.id === problemId && !composing ? "on" : ""}`}
                  onClick={() => pickProblem(p.id)}
                >
                  <span className="pn">
                    {p.name}
                    {p.source === "custom" && <span className="tag">custom</span>}
                  </span>
                  <span className="pl">{p.limits}</span>
                </button>
              ))}
            </div>
          </div>

          {!composing && (
            <>
              <div className="pane-head history-head">
                <span>history</span>
                <span>{history.length ? `${history.length} this session` : "empty"}</span>
              </div>
              <div className="pane-body flush history">
                {history.length === 0 && <div className="empty sm">Runs you finish land here.</div>}
                {history.map((h) => (
                  <button
                    key={h.id}
                    className={`history-item ${run.id === h.id ? "on" : ""}`}
                    onClick={() => {
                      restore(h.state);
                      setProblemId(h.problemId);
                      setCode(h.code);
                      setLanguage(h.language);
                      draftFor.current = h.problemId;
                      writeDraft(h.problemId, { code: h.code, language: h.language });
                    }}
                  >
                    <span className={`dot ${h.verdict === "pass" ? "ok" : "bad"}`} />
                    <span className="hi-main">
                      <span className="hi-name">{h.problemName}</span>
                      <span className="hi-meta mono">
                        {new Date(h.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                        {" \u00b7 "}
                        {h.tests} tests
                      </span>
                    </span>
                    <span className={`hi-verdict mono ${h.verdict}`}>
                      {h.verdict === "pass" ? "pass" : "fail"}
                    </span>
                  </button>
                ))}
              </div>
            </>
          )}
        </aside>

        {composing ? (
          <NewProblem health={health} onCancel={() => setComposing(false)} onReady={onCustomReady} />
        ) : (
          <>
            <section className="pane">
              <div className="pane-head">
                <span>statement</span>
                <span>{problem?.samples.length ?? 0} samples</span>
              </div>
              <div className="pane-body">
                {problem ? <Markdown text={problem.statement} /> : <div className="empty">loading</div>}
                {problem && problem.samples.length > 0 && (
                  <div className="samples">
                    {problem.samples.slice(0, 3).map((s, i) => (
                      <Sample key={i} index={i + 1} input={s.input} output={s.output} />
                    ))}
                  </div>
                )}
              </div>
            </section>

            <section className="pane code-pane">
              <div className="pane-head">
                <span>submission</span>
                <span className="pane-head-right">
                  {language === "cpp" ? "C++17" : "Python 3"}
                  <span className="kbd">{MOD}&#8629;</span>
                </span>
              </div>
              <CodeEditor value={code} onChange={setCode} onRun={() => void startRun()} running={running} />
            </section>
          </>
        )}
      </div>

      <Reveal className="wb-foot">
        <span className="mono dim2">
          {health ? `sandbox: ${health.execution.backend ?? "none"}${health.execution.jail ? " (jailed)" : ""}` : "checking sandbox"}
        </span>
        <span className="mono dim2">
          {MOD} + Enter runs &middot; results stay in this tab for the session
        </span>
      </Reveal>
    </div>
  );
}
