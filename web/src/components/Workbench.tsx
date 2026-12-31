import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, PointerEvent as ReactPointerEvent, KeyboardEvent as ReactKeyboardEvent } from "react";
import { api, ApiError } from "../api";
import type { Example, Health, Problem } from "../types";
import { readEvents, useRunner, type RunState } from "../hooks/useRunner";
import Markdown from "./Markdown";
import Verdict from "./Verdict";
import CodeEditor from "./CodeEditor";
import NewProblem from "./NewProblem";
import PlanRows from "./PlanRows";
import ResultsPanel from "./ResultsPanel";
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

type DescTab = "description" | "editorial" | "solutions" | "submissions";

const DESC_TABS: { id: DescTab; label: string }[] = [
  { id: "description", label: "Description" },
  { id: "editorial", label: "Editorial" },
  { id: "solutions", label: "Solutions" },
  { id: "submissions", label: "Submissions" },
];

function clamp(value: number, lo: number, hi: number) {
  return Math.min(Math.max(value, lo), Math.max(lo, hi));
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
  const [descTab, setDescTab] = useState<DescTab>("description");
  const [railOpen, setRailOpen] = useState(() => window.innerWidth > 1023);
  // the two splits: the description's width, and how much of the right column the
  // results get. null means "the default from the stylesheet".
  const [descW, setDescW] = useState<number | null>(null);
  const [resH, setResH] = useState<number | null>(null);
  const scrolled = useRef(false);
  const autoRan = useRef(false);
  const seenRun = useRef<string | null>(null);
  const bandRef = useRef<HTMLDivElement | null>(null);
  const mainRef = useRef<HTMLDivElement | null>(null);
  const descRef = useRef<HTMLElement | null>(null);
  const rightRef = useRef<HTMLDivElement | null>(null);
  const resultsRef = useRef<HTMLDivElement | null>(null);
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

  // ---- the problem rail is a drawer on a narrow screen: never leave it open over the page
  useEffect(() => {
    const onResize = () => {
      if (window.innerWidth <= 1023) setRailOpen(false);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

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
        () => bandRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }),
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
    setDescTab("description");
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

  function restoreRun(h: HistoryItem) {
    restore(h.state);
    setProblemId(h.problemId);
    setCode(h.code);
    setLanguage(h.language);
    draftFor.current = h.problemId;
    writeDraft(h.problemId, { code: h.code, language: h.language });
  }

  // ---- the two drag handles. A pointer drag sets a pixel width; the keyboard can nudge
  // the same value, and a double click goes back to the stylesheet's default.
  function dragDesc(e: ReactPointerEvent) {
    const box = mainRef.current?.getBoundingClientRect();
    if (!box) return;
    e.preventDefault();
    const move = (ev: PointerEvent) => setDescW(clamp(ev.clientX - box.left, 320, box.width - 420));
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      document.body.classList.remove("split-x");
    };
    document.body.classList.add("split-x");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  function dragResults(e: ReactPointerEvent) {
    const box = rightRef.current?.getBoundingClientRect();
    if (!box) return;
    e.preventDefault();
    const move = (ev: PointerEvent) =>
      setResH(clamp(box.bottom - ev.clientY, 140, box.height - 200));
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      document.body.classList.remove("split-y");
    };
    document.body.classList.add("split-y");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  function nudgeDesc(e: ReactKeyboardEvent) {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const box = mainRef.current?.getBoundingClientRect();
    const now = descRef.current?.getBoundingClientRect().width ?? 0;
    if (!box) return;
    setDescW(clamp(now + (e.key === "ArrowRight" ? 24 : -24), 320, box.width - 420));
  }

  function nudgeResults(e: ReactKeyboardEvent) {
    if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
    e.preventDefault();
    const box = rightRef.current?.getBoundingClientRect();
    const now = resultsRef.current?.getBoundingClientRect().height ?? 0;
    if (!box) return;
    setResH(clamp(now + (e.key === "ArrowUp" ? 24 : -24), 140, box.height - 200));
  }

  const mainStyle = descW ? ({ "--desc-w": `${descW}px` } as CSSProperties) : undefined;
  const rightStyle = resH ? ({ "--res-h": `${resH}px` } as CSSProperties) : undefined;

  return (
    <div className="wb">
      <div className="wb-bar">
        <button
          className="rail-toggle"
          type="button"
          onClick={() => setRailOpen((v) => !v)}
          aria-expanded={railOpen}
          aria-label={railOpen ? "hide the problem list" : "show the problem list"}
        >
          <span className="rail-toggle-bars" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          <span className="mono">problems</span>
        </button>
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
          <label className="check mono">
            <input type="checkbox" checked={minimise} onChange={(e) => setMinimise(e.target.checked)} />
            <span>minimise</span>
          </label>
          <label className="check mono">
            <input type="checkbox" checked={timing} onChange={(e) => setTiming(e.target.checked)} />
            <span>timing</span>
          </label>
          <button
            className={`btn sm ghost ${composing ? "on" : ""}`}
            type="button"
            onClick={openComposer}
            title="paste a statement and its samples, and have a suite generated for it"
          >
            + new problem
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

      {error && (
        <div className="error-box">
          <span className="t">{error.code.replace(/_/g, " ").toUpperCase()}</span>
          {error.message}
        </div>
      )}

      <div className="wb-body">
        <aside className={`wb-rail ${railOpen ? "open" : ""}`} aria-label="problems">
          <div className="rail-head">
            <span>problems</span>
            <span className="mono">{problems.length}</span>
          </div>
          <div className="rail-list">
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
          <div className="rail-foot mono dim2">
            {MOD} + Enter runs &middot; results stay in this tab
          </div>
        </aside>
        {railOpen && <div className="rail-scrim" onClick={() => setRailOpen(false)} aria-hidden="true" />}

        {composing ? (
          <div className="wb-compose">
            <NewProblem health={health} onCancel={() => setComposing(false)} onReady={onCustomReady} />
          </div>
        ) : (
          <div className="wb-main" ref={mainRef} style={mainStyle}>
            <section className="wb-desc" ref={descRef}>
              <div className="panel-tabs" role="tablist" aria-label="problem">
                {DESC_TABS.map((t) => (
                  <button
                    key={t.id}
                    role="tab"
                    aria-selected={descTab === t.id}
                    className={`ptab ${descTab === t.id ? "on" : ""}`}
                    onClick={() => setDescTab(t.id)}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              <div className="desc-body">
                {descTab === "description" && (
                  <>
                    {problem ? (
                      <Markdown text={problem.statement} />
                    ) : (
                      <div className="empty">loading</div>
                    )}
                    {problem && problem.samples.length > 0 && (
                      <div className="samples">
                        {problem.samples.slice(0, 3).map((s, i) => (
                          <Sample key={i} index={i + 1} input={s.input} output={s.output} />
                        ))}
                      </div>
                    )}
                  </>
                )}

                {descTab === "editorial" && (
                  <div className="editorial">
                    <div className="input-label">what the judge does to this problem</div>
                    <div className="facts-grid">
                      <div className="fact-row">
                        <span className="k mono">limits</span>
                        <span className="v mono">{problem?.limits ?? "\u2014"}</span>
                      </div>
                      <div className="fact-row">
                        <span className="k mono">time limit</span>
                        <span className="v mono">{problem ? `${problem.time_limit_ms} ms per run` : "\u2014"}</span>
                      </div>
                      <div className="fact-row">
                        <span className="k mono">oracle bound</span>
                        <span className="v mono">{problem ? `n \u2264 ${problem.oracle_max_n}` : "\u2014"}</span>
                      </div>
                      <div className="fact-row">
                        <span className="k mono">input file</span>
                        <span className="v mono">{problem?.multi_test ? "several cases" : "one case"}</span>
                      </div>
                    </div>
                    <p className="dim">
                      The suite is built from the limits, not from the samples: every shape in the
                      plan runs at the sizes the limits allow, and each answer is checked against a
                      brute-force oracle. A shape the declared bounds cannot express is rejected and
                      shown as such.
                    </p>
                    {view.shapes.length > 0 ? (
                      <div className="editorial-plan">
                        <div className="input-label">
                          search plan &middot; {view.shapes.length} shapes, {view.planned} tests
                        </div>
                        <PlanRows shapes={view.shapes} attempts={view.attempts} active={null} running={running} />
                      </div>
                    ) : (
                      <div className="dim2 mono small">the plan appears here once a run starts</div>
                    )}
                  </div>
                )}

                {descTab === "solutions" && (
                  <div className="sol-list">
                    {examples.length === 0 && (
                      <div className="empty">this problem ships no example solutions</div>
                    )}
                    {examples.map((ex) => {
                      const loaded =
                        code === ex.code && language === (ex.language === "python" ? "python" : "cpp");
                      return (
                        <div key={ex.label} className={`sol ${loaded ? "on" : ""}`}>
                          <div className="sol-head">
                            <span className="mono sol-name">{ex.label}</span>
                            <span className="mono dim2 sol-meta">
                              {ex.language === "python" ? "Python 3" : "C++17"} &middot;{" "}
                              {ex.code.split("\n").length} lines
                            </span>
                            <button
                              className="btn sm ghost"
                              type="button"
                              onClick={() => {
                                setCode(ex.code);
                                setLanguage(ex.language === "python" ? "python" : "cpp");
                              }}
                            >
                              {loaded ? "in the editor" : "load"}
                            </button>
                          </div>
                          <pre className="sol-code mono">{ex.code}</pre>
                        </div>
                      );
                    })}
                  </div>
                )}

                {descTab === "submissions" && (
                  <div className="subs">
                    {history.length === 0 && (
                      <div className="empty">runs you finish land here, for this session</div>
                    )}
                    {history.map((h) => (
                      <button
                        key={h.id}
                        className={`sub ${run.id === h.id ? "on" : ""}`}
                        onClick={() => restoreRun(h)}
                      >
                        <span className={`dot ${h.verdict === "pass" ? "ok" : "bad"}`} />
                        <span className="sub-main">
                          <span className="sub-name">{h.problemName}</span>
                          <span className="mono dim2 sub-meta">
                            {new Date(h.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                            {" \u00b7 "}
                            {h.tests} tests &middot; {h.language === "cpp" ? "C++" : "Python"}
                          </span>
                        </span>
                        <span className={`mono sub-verdict ${h.verdict}`}>
                          {h.verdict === "pass" ? "pass" : "fail"}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </section>

            <div
              className="gutter-v"
              role="separator"
              aria-orientation="vertical"
              aria-label="resize the description"
              tabIndex={0}
              onPointerDown={dragDesc}
              onKeyDown={nudgeDesc}
              onDoubleClick={() => setDescW(null)}
              title="drag to resize, double click to reset"
            />

            <div className="wb-right" ref={rightRef} style={rightStyle}>
              <section className="editor-pane">
                <div className="editor-head">
                  <span className="label">submission</span>
                  <span className="mono dim2 editor-lang">
                    {language === "cpp" ? "C++17" : "Python 3"}
                  </span>
                  <div className="editor-tools">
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
                <CodeEditor value={code} onChange={setCode} onRun={() => void startRun()} running={running} />
              </section>

              <div
                className="gutter-h"
                role="separator"
                aria-orientation="horizontal"
                aria-label="resize the results"
                tabIndex={0}
                onPointerDown={dragResults}
                onKeyDown={nudgeResults}
                onDoubleClick={() => setResH(null)}
                title="drag to resize, double click to reset"
              />

              <div ref={resultsRef} className={`results-col ${run.status === "idle" ? "idle" : ""}`}>
                <ResultsPanel
                  run={run}
                  view={view}
                  result={run.result}
                  problem={problem}
                  running={running}
                  elapsed={elapsed}
                />
                <div ref={bandRef} className="wb-band-slot">
                  <Verdict
                    run={run}
                    view={view}
                    running={running}
                    elapsed={elapsed}
                    code={code}
                    language={language === "cpp" ? "C++" : "Python"}
                    docked
                  />
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      <Reveal className="wb-foot">
        <span className="mono dim2">
          {health
            ? `sandbox: ${health.execution.backend ?? "none"}${health.execution.jail ? " (jailed)" : ""}`
            : "checking sandbox"}
        </span>
        <span className="mono dim2">
          {MOD} + Enter runs &middot; results stay in this tab for the session
        </span>
      </Reveal>
    </div>
  );
}
