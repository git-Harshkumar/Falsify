import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type {
  CustomJob,
  CustomStep,
  Health,
  ParsedPaste,
  Problem,
  Sample,
  StatementRuns,
} from "../types";

/** One paste, or the fields if you want them, in the same three-column frame as the
 *  workbench.
 *
 *  Paste mode is the default because a whole problem is what people have: the prose,
 *  the examples, the constraints. `Read the paste` asks the server what it found and
 *  shows it - the statement, the constraints, and every sample both as pasted and as
 *  the token form the checker binds against - before anything is generated or cached.
 *  A reading that is wrong is visible there, and an unreadable paste shows the server's
 *  own reason instead of a generic failure.
 */
export default function NewProblem({
  health,
  onCancel,
  onReady,
}: {
  health: Health | null;
  onCancel: () => void;
  onReady: (problem: Problem) => void;
}) {
  const [limits, setLimits] = useState<StatementRuns | null>(health?.statement_runs ?? null);
  const [mode, setMode] = useState<"paste" | "fields">("paste");
  const [pasteText, setPasteText] = useState("");
  const [parsed, setParsed] = useState<ParsedPaste | null>(null);
  const [parsedFor, setParsedFor] = useState("");
  const [reading, setReading] = useState(false);
  const [statement, setStatement] = useState("");
  const [samples, setSamples] = useState<Sample[]>([{ input: "", output: "" }]);
  const [job, setJob] = useState<CustomJob | null>(null);
  const [steps, setSteps] = useState<CustomStep[]>([]);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const lastSeq = useRef(0);
  const handedOver = useRef(false);

  const caps = limits?.caps ?? health?.statement_runs.caps ?? null;
  const enabled = limits ? limits.enabled : (health?.statement_runs.enabled ?? false);
  const reason = limits ? limits.reason : (health?.statement_runs.reason ?? "");
  const generating = job ? ["queued", "generating"].includes(job.status) : false;
  const bytes = new TextEncoder().encode(mode === "paste" ? pasteText : statement).length;
  const readIsCurrent = parsed !== null && parsedFor === pasteText;

  useEffect(() => {
    let alive = true;
    api
      .customLimits()
      .then((l) => alive && setLimits(l))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  // ---- poll the generation until it settles
  useEffect(() => {
    if (!job || !["queued", "generating"].includes(job.status)) return;
    let cancelled = false;
    let timer = 0;
    const tick = async () => {
      try {
        const next = await api.customJob(job.id, lastSeq.current);
        if (cancelled) return;
        setSteps((prev) => {
          const merged = [...prev, ...next.steps];
          lastSeq.current = merged.length ? merged[merged.length - 1].seq : lastSeq.current;
          return merged;
        });
        setJob((prev) => (prev ? { ...prev, ...next, steps: [] } : next));
        if (["queued", "generating"].includes(next.status)) {
          timer = window.setTimeout(tick, 400);
        }
      } catch {
        timer = window.setTimeout(tick, 1500);
      }
    };
    timer = window.setTimeout(tick, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [job?.id, job?.status]);

  // ---- hand the finished problem back to the workbench, once
  useEffect(() => {
    if (handedOver.current || !job || job.status !== "ready" || !job.problem) return;
    handedOver.current = true;
    const problem = job.problem;
    window.setTimeout(() => onReady(problem), 700);
  }, [job?.status, job?.problem?.id]);

  const everySampleHasInput = samples.length > 0 && samples.every((s) => s.input.trim() !== "");
  const canRead = enabled && !busy && !generating && pasteText.trim() !== "";
  const canBuild =
    enabled &&
    !busy &&
    !generating &&
    (mode === "paste"
      ? readIsCurrent
      : statement.trim() !== "" && everySampleHasInput);

  function update(index: number, key: keyof Sample, value: string) {
    setSamples((prev) => prev.map((s, i) => (i === index ? { ...s, [key]: value } : s)));
  }

  function changePaste(value: string) {
    setPasteText(value);
    // A reading belongs to the text it was made from: change the text and it is gone,
    // so a stale reading can never be the thing that gets built.
    if (parsed) setParsed(null);
    if (error) setError(null);
  }

  async function readPaste() {
    if (!canRead) return;
    setError(null);
    setReading(true);
    try {
      const reading = await api.parsePaste(pasteText);
      setParsed(reading);
      setParsedFor(pasteText);
    } catch (e) {
      const err = e as ApiError;
      setParsed(null);
      setError({ code: err.code ?? "paste_unreadable", message: err.message ?? String(e) });
    } finally {
      setReading(false);
    }
  }

  async function submit() {
    if (!canBuild) return;
    setError(null);
    setSteps([]);
    setJob(null);
    lastSeq.current = 0;
    handedOver.current = false;
    setBusy(true);
    try {
      const created = await api.createCustom(
        mode === "paste" ? { paste: pasteText } : { statement, samples },
      );
      setJob({
        id: created.id,
        status: created.status as CustomJob["status"],
        created_at: Date.now() / 1000,
        finished_at: null,
        cache: (created.cache as CustomJob["cache"]) ?? null,
        provider_calls: 0,
        steps: [],
        problem: created.problem,
        error: null,
      });
      api.customLimits().then(setLimits).catch(() => undefined);
    } catch (e) {
      const err = e as ApiError;
      setError({ code: err.code ?? "failed", message: err.message ?? String(e) });
    } finally {
      setBusy(false);
    }
  }

  const statusText = job
    ? job.status === "generating"
      ? "generating"
      : job.status === "ready"
        ? job.cache === "hit"
          ? "from cache"
          : "ready"
        : job.status
    : parsed
      ? "read, not built"
      : "not started";

  return (
    <div className="composer">
      <div className="pane">
        <div className="pane-head">
          <span>new problem</span>
          <span>
            {caps ? `${bytes} / ${caps.statement_bytes} bytes` : `${bytes} bytes`}
          </span>
        </div>
        <div className="pane-body">
          {!enabled && (
            <div className="banner">
              <b>generation unavailable</b>
              <span>{reason || "this server cannot build a test suite right now."}</span>
            </div>
          )}

          <div className="modes" role="tablist">
            <button
              role="tab"
              aria-selected={mode === "paste"}
              className={`mode-btn${mode === "paste" ? " on" : ""}`}
              onClick={() => setMode("paste")}
            >
              paste the problem
            </button>
            <button
              role="tab"
              aria-selected={mode === "fields"}
              className={`mode-btn${mode === "fields" ? " on" : ""}`}
              onClick={() => setMode("fields")}
            >
              fill the fields
            </button>
          </div>

          {mode === "paste" ? (
            <>
              <label className="cfield">
                <span className="h">
                  the whole problem{" "}
                  <span className="dim2">
                    statement, examples and constraints, the way the site shows them
                  </span>
                </span>
                <textarea
                  className="ta statement paste"
                  value={pasteText}
                  spellCheck={false}
                  placeholder={
                    "Example 1:\n\nInput: nums = [2,7,11,15], target = 9\n" +
                    "Output: [0,1]\n\nConstraints:\n\n2 <= nums.length <= 104\n\n" +
                    "Paste it all in one go: the examples are read out of it, and the\n" +
                    "display form is converted into the input the checker binds against."
                  }
                  onChange={(e) => changePaste(e.target.value)}
                />
              </label>
              <div className="composer-actions">
                <button className="btn sm" onClick={readPaste} disabled={!canRead}>
                  {reading ? (
                    <>
                      <span className="spin" /> reading
                    </>
                  ) : (
                    "Read the paste"
                  )}
                </button>
                <button className="btn primary" onClick={submit} disabled={!canBuild}>
                  {generating ? (
                    <>
                      <span className="spin" /> generating
                    </>
                  ) : (
                    "Generate problem"
                  )}
                </button>
                <button className="btn sm ghost" onClick={onCancel} disabled={generating}>
                  Cancel
                </button>
              </div>
              {!readIsCurrent && pasteText.trim() !== "" && (
                <div className="cap-line dim2">
                  read the paste first: nothing is generated until you have seen what it
                  found.
                </div>
              )}
            </>
          ) : (
            <>
              <label className="cfield">
                <span className="h">statement</span>
                <textarea
                  className="ta statement"
                  value={statement}
                  spellCheck={false}
                  placeholder={
                    "Paste the problem: what to compute, the input format, the constraints.\n\n" +
                    "The constraints are what the search plan is derived from, so they matter."
                  }
                  onChange={(e) => setStatement(e.target.value)}
                />
              </label>

              <div className="cfield">
                <span className="h">
                  samples{" "}
                  <span className="dim2">the yardstick the generated oracle is checked against</span>
                </span>
                {samples.map((sample, i) => (
                  <div className="sample-edit" key={i}>
                    <div className="h">
                      <span>sample {i + 1}</span>
                      {samples.length > 1 && (
                        <button
                          className="mini-btn"
                          onClick={() => setSamples((prev) => prev.filter((_, j) => j !== i))}
                        >
                          remove
                        </button>
                      )}
                    </div>
                    <div className="io2">
                      <label>
                        <span className="lab">input</span>
                        <textarea
                          className="ta"
                          value={sample.input}
                          spellCheck={false}
                          placeholder="6 2&#10;d b c b c a"
                          onChange={(e) => update(i, "input", e.target.value)}
                        />
                      </label>
                      <label>
                        <span className="lab">expected output</span>
                        <textarea
                          className="ta"
                          value={sample.output}
                          spellCheck={false}
                          placeholder="a"
                          onChange={(e) => update(i, "output", e.target.value)}
                        />
                      </label>
                    </div>
                  </div>
                ))}
                <button
                  className="btn sm ghost"
                  disabled={!!caps && samples.length >= caps.samples}
                  onClick={() => setSamples((prev) => [...prev, { input: "", output: "" }])}
                >
                  + add sample
                </button>
              </div>

              <div className="composer-actions">
                <button className="btn primary" onClick={submit} disabled={!canBuild}>
                  {generating ? (
                    <>
                      <span className="spin" /> generating
                    </>
                  ) : (
                    "Generate problem"
                  )}
                </button>
                <button className="btn sm ghost" onClick={onCancel} disabled={generating}>
                  Cancel
                </button>
              </div>
              {!everySampleHasInput && samples.length > 0 && (
                <div className="cap-line dim2">
                  every sample needs an input. The expected output may be empty, but it must
                  be there.
                </div>
              )}
            </>
          )}

          {caps && limits && (
            <div className="cap-line">
              <div>
                <b>{caps.per_hour}</b> new problem{caps.per_hour === 1 ? "" : "s"} per hour,{" "}
                <b>{caps.per_day}</b> per day, statement up to <b>{caps.statement_bytes}</b> bytes,
                up to <b>{caps.samples}</b> samples. Used today:{" "}
                <b>
                  {limits.usage.today} / {caps.per_day}
                </b>
                .
              </div>
              <div>
                The same statement and samples are generated once and reused, so a repeat
                is free and never reaches the model.
              </div>
              {limits.provider === "stub" && (
                <div className="dim2">
                  provider: recorded replies (JUDGE_PROVIDER=stub) - this deployment is a
                  test fixture, not a model.
                </div>
              )}
              {limits.provider === "gemini" && (
                <div className="dim2">provider: {limits.model} - one generation, then cached.</div>
              )}
            </div>
          )}

          {error && (
            <div className="error-box">
              <span className="t">{error.code.replace(/_/g, " ").toUpperCase()}</span>
              {error.message}
            </div>
          )}
        </div>
      </div>

      <div className="pane">
        <div className="pane-head">
          <span>{parsed && !job ? "what the paste says" : "generation"}</span>
          <span>
            {generating && <span className="spin" />} {statusText}
          </span>
        </div>
        <div className="pane-body">
          {parsed && !job && (
            <div className="parse">
              <div className="parse-block">
                <div className="h">statement</div>
                <pre className="parse-pre">{parsed.statement}</pre>
              </div>
              <div className="parse-block">
                <div className="h">
                  constraints{" "}
                  <span className="dim2">
                    {parsed.constraints.length
                      ? `${parsed.constraints.length} found`
                      : "none found"}
                  </span>
                </div>
                {parsed.constraints.length ? (
                  <ul className="parse-list">
                    {parsed.constraints.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                ) : (
                  <div className="dim2">
                    no Constraints: block in the paste. The search plan is derived from
                    these bounds, so a problem without them gets a generic plan.
                  </div>
                )}
              </div>
              <div className="parse-block">
                <div className="h">
                  samples{" "}
                  <span className="dim2">
                    {parsed.samples.length} found, as pasted and as the checker reads them
                  </span>
                </div>
                {parsed.samples.map((sample, i) => (
                  <div className="parse-sample" key={i}>
                    <div className="h">
                      <span>{sample.where}</span>
                    </div>
                    <div className="parse-cols">
                      <div>
                        <span className="lab">pasted</span>
                        <pre className="parse-pre">{sample.raw_input}</pre>
                        <span className="lab">answer as pasted</span>
                        <pre className="parse-pre">{sample.raw_output}</pre>
                      </div>
                      <div>
                        <span className="lab">input tokens</span>
                        <pre className="parse-pre">{sample.input.replace(/\n+$/, "")}</pre>
                        <span className="lab">expected output</span>
                        <pre className="parse-pre">{sample.output}</pre>
                      </div>
                    </div>
                    {sample.explanation && (
                      <div className="dim2 parse-why">
                        {sample.explanation.replace(/\s+/g, " ").slice(0, 220)}
                      </div>
                    )}
                  </div>
                ))}
              </div>
              <div className="parse-block">
                <div className="h">
                  input format <span className="dim2">appended to the statement</span>
                </div>
                <ul className="parse-list">
                  {parsed.layout.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              </div>
              {parsed.notes.length > 0 && (
                <div className="dim2">{parsed.notes.join(" ")}</div>
              )}
              <div className="dim2">
                If that reading is wrong, change the paste or switch to the fields. Nothing
                has been generated or cached yet.
              </div>
            </div>
          )}

          {!parsed && steps.length === 0 && !job && (
            <div className="steps">
              <div className="step">
                <span className="mk" />
                <span className="t">
                  paste the problem whole: the statement, the examples, the constraints
                </span>
              </div>
              <div className="step">
                <span className="mk" />
                <span className="t">
                  read it: every example is shown as pasted and as the input the checker
                  binds against
                </span>
              </div>
              <div className="step">
                <span className="mk" />
                <span className="t">
                  a model writes the suite: gen.py, validator.py, brute.py, meta.json
                </span>
              </div>
              <div className="step">
                <span className="mk" />
                <span className="t">
                  the seven-rule self-check runs it against your samples
                </span>
              </div>
              <div className="step">
                <span className="mk" />
                <span className="t">only a suite that passes is kept, and it is cached</span>
              </div>
            </div>
          )}

          {steps.length > 0 && (
            <div className="steps">
              {steps.map((step) => {
                if (step.kind === "attempt") {
                  return (
                    <div className="step attempt" key={step.seq}>
                      <span className="mk" />
                      <span className="t">{step.text}</span>
                    </div>
                  );
                }
                const tone =
                  step.ok === true ? "ok" : step.ok === false ? "fail" : undefined;
                return (
                  <div className={`step ${tone ?? ""}`} key={step.seq}>
                    <span className={`mk ${step.ok === true ? "pass" : step.ok === false ? "fail" : ""}`} />
                    <span>
                      <span className="t">{step.text}</span>
                      {step.detail && <span className="d">{step.detail}</span>}
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          {job?.cache === "hit" && job.status === "ready" && (
            <div className="notice">
              <b>cache hit</b>
              <span>
                this statement and these samples were generated before, so nothing was
                sent to the model.
              </span>
            </div>
          )}

          {job?.error && (
            <div className="error-box">
              <span className="t">{job.error.code.replace(/_/g, " ").toUpperCase()}</span>
              {job.error.message}
              {(job.error.history ?? []).length > 0 && (
                <div className="dim2" style={{ marginTop: 8 }}>
                  {(job.error.history ?? []).map((line, i) => (
                    <div key={i}>{line}</div>
                  ))}
                </div>
              )}
            </div>
          )}

          {job?.status === "ready" && job.problem && (
            <div className="notice">
              <div>
                <b>{job.problem.name}</b>
                <div className="dim2" style={{ marginTop: 4 }}>
                  {job.problem.id} · {job.problem.limits} · opening it in the workbench
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
