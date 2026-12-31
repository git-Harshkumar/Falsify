import { useEffect, useState } from "react";
import type { Attempt, Problem, RunResult } from "../types";
import type { RunState, RunView } from "../hooks/useRunner";
import { KindBadge } from "./parts";
import Coverage from "./Coverage";
import DiffIO from "./DiffIO";

// The results half of the workbench: a verdict you can read without scrolling,
// a chip for every case the judge ran, and two tabs under it. "Testcase" is the
// input that actually ran and the two outputs; "Test Result" is the verdict
// itself - the smallest input that breaks it, or what the suite cleared.

function norm(text: string): string {
  return (text ?? "").trim();
}

type Tab = "case" | "result";

export default function ResultsPanel({
  run,
  view,
  result,
  problem,
  running,
  elapsed,
}: {
  run: RunState;
  view: RunView;
  result: RunResult | null;
  problem: Problem | null;
  running: boolean;
  elapsed: number;
}) {
  const [tab, setTab] = useState<Tab>("case");
  const [picked, setPicked] = useState<number | null>(null);

  // a new run starts with nothing picked, and lands on its verdict
  useEffect(() => {
    setPicked(null);
  }, [run.id]);
  useEffect(() => {
    if (run.status === "done") setTab("result");
  }, [run.status, run.id]);

  const attempts = view.attempts;
  const failAt = attempts.findIndex((a) => a.status === "fail");
  const auto = failAt >= 0 ? failAt : attempts.length - 1;
  const index = picked !== null && picked < attempts.length ? picked : auto;
  const attempt: Attempt | null = index >= 0 && index < attempts.length ? attempts[index] : null;

  const d = result?.detail ?? null;
  const passed = attempts.filter((a) => a.status === "pass").length;
  const failed = attempts.filter((a) => a.status === "fail").length;
  const rejected = attempts.filter((a) => a.status === "rejected").length;

  const counts = running
    ? `${attempts.length}${view.planned ? ` of ${view.planned}` : ""} tests`
    : attempts.length
      ? [
          `${passed} pass`,
          failed ? `${failed} fail` : "",
          rejected ? `${rejected} rejected` : "",
        ]
          .filter(Boolean)
          .join(" \u00b7 ")
      : "";

  const status = running ? (
    <span className="vb-state">
      <span className="vb-pulse" aria-hidden="true" />
      <span className="vb-state-label mono">
        {run.status === "queued" ? "QUEUED" : failed ? "STOPPING" : "SEARCHING"}
      </span>
      {elapsed > 0 && <span className="mono dim2">{elapsed.toFixed(1)}s</span>}
    </span>
  ) : d ? (
    <KindBadge verdict={d.verdict} kind={d.kind} />
  ) : run.status === "error" || run.status === "timeout" ? (
    <span className="verdict fail">
      <span className="verdict-dot" aria-hidden="true" />
      RUN FAILED
    </span>
  ) : (
    <span className="mono dim2">not run yet</span>
  );

  const sample = problem?.samples?.[0] ?? null;

  const caseBody = attempt ? (
    <div className="case-body">
      <div className="case-meta mono">
        <span className="input-label">input</span>
        <span className="dim2">
          case {index + 1} of {attempts.length}
        </span>
        <span className="dim2">
          {attempt.shape} &middot; seed {attempt.seed} &middot; {attempt.size}
        </span>
        <span className={`verdict ${attempt.status === "pass" ? "pass" : attempt.status === "rejected" ? "warn" : "fail"}`}>
          {attempt.status}
        </span>
      </div>
      {attempt.status === "rejected" ? (
        <div className="explain">
          <div className="h">rejected before it ran</div>
          <div>{attempt.note || "the validator would not accept this input"}</div>
        </div>
      ) : (
        <>
          <pre className="case-input mono">{norm(attempt.input) || "(empty)"}</pre>
          <DiffIO expected={attempt.expected} got={attempt.got} />
          {attempt.note ? <div className="case-note mono dim2">{attempt.note}</div> : null}
        </>
      )}
    </div>
  ) : (
    <div className="case-body">
      <div className="input-label">testcase</div>
      <pre className="case-input mono">
        {sample ? norm(sample.input) : "run the submission and the input the judge built appears here"}
      </pre>
      {sample && <DiffIO expected={sample.output} got={sample.output} />}
      <div className="case-note mono dim2">
        {sample
          ? "the first sample. The judge builds its own inputs from the declared limits, not from these."
          : "this problem has no bundled samples."}
      </div>
    </div>
  );

  const resultBody = d ? (
    <div className="result-body">
      <div className="result-line mono">
        {d.tests_run} oracle-checked tests
        {d.found_by ? ` \u00b7 found by ${d.found_by.shape} seed ${d.found_by.seed}` : ""}
        {result?.elapsed_s ? ` \u00b7 ${result.elapsed_s}s` : ""}
      </div>
      {d.verdict === "pass" ? (
        <>
          <Coverage detail={d} />
          <div className="explain">
            <div className="h">this is evidence, not proof</div>
            <div>
              The suite is finite and it shares the oracle's blind spots. A bug the brute force
              also has, it cannot see.
            </div>
          </div>
        </>
      ) : (
        <>
          <div className="input-label">smallest input that still breaks it</div>
          <pre className="vb-code mono">{norm(d.counterexample)}</pre>
          <div className="mini-line">
            {d.minimised ? (
              <>
                minimised <b>{d.minimised.start_tokens}</b> &rarr; <b>{d.minimised.end_tokens}</b>{" "}
                tokens in {d.minimised.evaluations} oracle-checked evaluations
              </>
            ) : (
              "not minimised for this run"
            )}
          </div>
        </>
      )}
    </div>
  ) : running ? (
    <div className="result-body">
      <div className="empty sm">searching. The verdict lands here.</div>
    </div>
  ) : (
    <div className="result-body">
      <div className="empty sm">nothing has run yet.</div>
    </div>
  );

  return (
    <div className="results-panel">
      <div className="results-head">
        <div className="panel-tabs" role="tablist" aria-label="results">
          <button
            role="tab"
            aria-selected={tab === "case"}
            className={`ptab ${tab === "case" ? "on" : ""}`}
            onClick={() => setTab("case")}
          >
            Testcase
          </button>
          <button
            role="tab"
            aria-selected={tab === "result"}
            className={`ptab ${tab === "result" ? "on" : ""}`}
            onClick={() => setTab("result")}
          >
            Test Result
          </button>
        </div>
        <div className="results-status">
          {counts && <span className="chip-count mono dim2">{counts}</span>}
          {status}
        </div>
      </div>

      {(attempts.length > 0 || running) && (
        <div className="case-strip">
          <div className="chips">
            {attempts.map((a, i) => (
              <button
                key={i}
                type="button"
                className={`chip ${a.status} ${i === index ? "on" : ""}`}
                onClick={() => setPicked(i)}
                title={`${a.shape} \u00b7 seed ${a.seed} \u00b7 ${a.size} \u00b7 ${a.status}${
                  a.note ? `\n${a.note}` : ""
                }`}
                aria-label={`case ${i + 1}: ${a.status}`}
              >
                {i + 1}
              </button>
            ))}
            {running && <span className="chip live" aria-hidden="true" />}
          </div>
        </div>
      )}

      <div className="results-body">{tab === "case" ? caseBody : resultBody}</div>
    </div>
  );
}
