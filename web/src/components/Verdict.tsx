import { useEffect, useState } from "react";
import type { RunResult } from "../types";
import type { RunState, RunView } from "../hooks/useRunner";
import { KindBadge, CopyLink, ReportBlock, TimingTable } from "./parts";
import DiffIO from "./DiffIO";
import PlanRows from "./PlanRows";

// The band above the workbench. One place owns the run: while it searches it is
// a progress strip, and when it lands it becomes the loudest thing on the page.
// The plan folds into a single line behind the verdict.

function norm(text: string): string {
  return (text ?? "").trim();
}

export default function Verdict({
  run,
  view,
  running,
  elapsed,
  code,
  language,
}: {
  run: RunState;
  view: RunView;
  running: boolean;
  elapsed: number;
  code: string;
  language: string;
}) {
  const [planOpen, setPlanOpen] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);

  useEffect(() => {
    if (running) setPlanOpen(true);
  }, [running]);

  useEffect(() => {
    if (run.status === "done") {
      setPlanOpen(false);
      setDetailsOpen(false);
    }
  }, [run.status]);

  if (run.status === "idle") return null;

  const result: RunResult | null = run.result;
  const d = result?.detail ?? null;
  const slug = (result?.share_url ?? "").split("/").pop() ?? "";
  const failed = view.attempts.some((a) => a.status === "fail");
  const active = view.lastAttempt?.shape ?? null;

  const meter = (
    <div className="vb-meter" aria-hidden="true">
      {Array.from({ length: Math.max(view.planned, view.attempts.length, 1) }, (_, i) => {
        const a = view.attempts[i];
        const cls = a ? (a.status === "fail" ? "fail" : a.status) : i === view.attempts.length && running ? "live" : "";
        return <span key={i} className={`seg ${cls}`} />;
      })}
    </div>
  );

  if (!running && !result) {
    return (
      <div className="vb-band error">
        <div className="vb-head">
          <span className="vb-state-label mono">{run.status === "timeout" ? "TIMED OUT" : "RUN FAILED"}</span>
          <span className="vb-meta mono">{run.error?.message ?? "the run did not produce a result"}</span>
        </div>
      </div>
    );
  }

  if (running) {
    const label = run.status === "queued" ? "QUEUED" : failed ? "STOPPING" : "SEARCHING";
    return (
      <div className={`vb-band running ${failed ? "hit" : ""}`}>
        <div className="vb-head">
          <span className="vb-state">
            <span className="vb-pulse" aria-hidden="true" />
            <span className="vb-state-label mono">{label}</span>
          </span>
          <span className="vb-meta mono">
            {active ? `${active} \u00b7 ` : ""}
            {view.attempts.length}
            {view.planned ? ` of ${view.planned}` : ""} tests
            {elapsed ? ` \u00b7 ${elapsed.toFixed(1)}s` : ""}
          </span>
          <div className="vb-actions">
            <button className="btn sm ghost" type="button" onClick={() => setPlanOpen((v) => !v)}>
              {planOpen ? "Hide plan" : "Show plan"}
            </button>
          </div>
        </div>
        {meter}
        {planOpen && view.shapes.length > 0 && (
          <div className="vb-plan">
            <PlanRows shapes={view.shapes} attempts={view.attempts} active={active} running />
          </div>
        )}
        {planOpen && view.shapes.length === 0 && (
          <div className="vb-plan empty-plan mono">building the plan from the problem's limits...</div>
        )}
        {view.log.length > 0 && (
          <div className="vb-log mono">
            {view.sandbox && <span className="ln dim2">sandbox: {view.sandbox}</span>}
            {view.log.slice(-4).map((l, i) => (
              <span key={i} className={`ln ${l.tone ?? ""}`}>
                {l.text}
              </span>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (!d || !result) return null;

  const pass = d.verdict === "pass";
  const found = d.found_by ? `found by ${d.found_by.shape} seed ${d.found_by.seed}` : "";

  return (
    <div className={`vb-band done ${pass ? "pass" : "fail"}`}>
      <div className="vb-head" key={run.status}>
        <KindBadge verdict={d.verdict} kind={d.kind} size="lg" />
        <span className="vb-meta mono">
          {d.tests_run} oracle-checked tests
          {found ? ` \u00b7 ${found}` : ""}
          {result.elapsed_s ? ` \u00b7 ${result.elapsed_s}s` : ""}
        </span>
        <div className="vb-actions">
          {slug && <CopyLink slug={slug} compact />}
          {slug && (
            <a className="btn sm ghost" href={`/r/${slug}`} target="_blank" rel="noreferrer">
              Share page
            </a>
          )}
          <button
            className={`btn sm ghost ${detailsOpen ? "on" : ""}`}
            type="button"
            onClick={() => setDetailsOpen((v) => !v)}
            aria-expanded={detailsOpen}
          >
            {detailsOpen ? "Hide detail" : "Full detail"}
          </button>
        </div>
      </div>

      {pass ? (
        <div className="vb-body">
          <div className="vb-main">
            <div className="mini-line">
              ran <b>{d.tests_run}</b> generated tests and oracle-checked every one of them
            </div>
            <div className="explain">
              <div className="h">this is evidence, not proof</div>
              <div>
                The suite is finite and it shares the oracle's blind spots. A bug the brute force
                also has, it cannot see.
              </div>
            </div>
          </div>
          <div className="vb-side">
            <TimingTable detail={d} />
          </div>
        </div>
      ) : (
        <div className="vb-body">
          <div className="vb-main">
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
          </div>
          <div className="vb-side">
            <DiffIO expected={d.expected} got={d.got} />
          </div>
        </div>
      )}

      <div className="vb-foot">
        <button
          className={`vb-planfold ${planOpen ? "open" : ""}`}
          type="button"
          onClick={() => setPlanOpen((v) => !v)}
          aria-expanded={planOpen}
        >
          <span className="chev" aria-hidden="true">
            &#9656;
          </span>
          <span className="mono">search plan</span>
          <span className="dim2">
            {view.shapes.length} shapes &middot; {d.tests_run} tests
            {d.rejected.length ? ` \u00b7 ${d.rejected.length} rejected` : ""}
            {found ? ` \u00b7 ${found}` : ""}
          </span>
        </button>
      </div>

      {planOpen && (
        <div className="vb-plan">
          <PlanRows shapes={view.shapes} attempts={view.attempts} active={null} running={false} />
          {view.log.length > 0 && (
            <div className="vb-log mono">
              {view.sandbox && <span className="ln dim2">sandbox: {view.sandbox}</span>}
              {view.log.slice(-6).map((l, i) => (
                <span key={i} className={`ln ${l.tone ?? ""}`}>
                  {l.text}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {detailsOpen && (
        <div className="vb-detail">
          {d.explanation ? (
            <div className="explain">
              <div className="h">what it disproves</div>
              <div style={{ whiteSpace: "pre-wrap" }}>{d.explanation}</div>
            </div>
          ) : null}

          <TimingTable detail={d} />

          {d.wrapper?.generated && (
            <div className="notice">
              <span className="mono dim2">wrapper</span>
              <span>
                no <b>main()</b> in the file &mdash; generated a wrapper around{" "}
                <b>{d.wrapper.entry}</b>. It reads stdin as {d.wrapper.reads}.
                {d.wrapper.assumption ? ` ${d.wrapper.assumption}` : ""}
              </span>
            </div>
          )}

          {d.rejected.length > 0 && (
            <div className="notice">
              <span className="mono dim2">validator</span>
              <span>
                {d.rejected.length} generated input(s) were rejected and never used:{" "}
                {d.rejected[0].shape} seed {d.rejected[0].seed}: {d.rejected[0].reason}
              </span>
            </div>
          )}

          {slug && (
            <div className="vb-share">
              <CopyLink slug={slug} />
            </div>
          )}

          <ReportBlock summary="the report the CLI prints" text={result.report_text} />
          {code ? (
            <ReportBlock summary={`the submission that was judged (${language})`} text={code} />
          ) : null}
        </div>
      )}
    </div>
  );
}
