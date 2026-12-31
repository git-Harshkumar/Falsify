import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { Fix, Harden, Hint, RunResult } from "../types";
import type { RunState, RunView } from "../hooks/useRunner";
import { KindBadge, CopyLink, ReportBlock, TimingTable } from "./parts";
import Coverage from "./Coverage";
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
  docked = false,
}: {
  run: RunState;
  view: RunView;
  running: boolean;
  elapsed: number;
  code: string;
  language: string;
  /** Docked under the results panel: the panel above already carries the verdict and the
   *  counterexample, so the band keeps only what the panel does not - the actions, the
   *  three buttons and their answers, the plan and the report. */
  docked?: boolean;
}) {
  const [planOpen, setPlanOpen] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [hint, setHint] = useState<Hint | null>(null);
  const [fix, setFix] = useState<Fix | null>(null);
  const [asking, setAsking] = useState<"hint" | "fix" | "harden" | null>(null);
  const [harden, setHarden] = useState<Harden | null>(null);
  const [adviceError, setAdviceError] = useState<string | null>(null);

  useEffect(() => {
    if (running) setPlanOpen(true);
  }, [running]);

  // a new run starts with nothing asked
  useEffect(() => {
    setHint(null);
    setFix(null);
    setAdviceError(null);
  }, [run.id]);

  async function askHint() {
    if (!run.id || asking) return;
    setAsking("hint");
    setAdviceError(null);
    try {
      setHint(await api.hint(run.id));
    } catch (e) {
      const err = e as ApiError;
      setAdviceError(err.message ?? String(e));
    } finally {
      setAsking(null);
    }
  }

  async function askFix() {
    if (!run.id || asking) return;
    setAsking("fix");
    setAdviceError(null);
    try {
      setFix(await api.fix(run.id));
    } catch (e) {
      const err = e as ApiError;
      setAdviceError(err.message ?? String(e));
    } finally {
      setAsking(null);
    }
  }

  async function askHarden() {
    if (!run.id || asking) return;
    setAsking("harden");
    setAdviceError(null);
    setHarden({ status: "running", round: 1, rounds: 5 });
    try {
      // Several model calls. The endpoint answers when it is over, so the round is read
      // from the run while it works: a long hardening run is visible, not a spinner.
      const first = await api.harden(run.id);
      setHarden(first);
      if (first.status === "running") {
        for (let i = 0; i < 300; i += 1) {
          await new Promise((r) => setTimeout(r, 1500));
          const live = await api.run(run.id).catch(() => null);
          const state = (live as { harden?: Harden } | null)?.harden;
          if (state) {
            setHarden(state);
            if (state.status !== "running") return;
          }
        }
      }
    } catch (e) {
      const err = e as ApiError;
      setHarden({ status: "refused", reason: err.message ?? String(e), rounds: 5 });
    } finally {
      setAsking(null);
    }
  }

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
      <div className={`vb-band running ${failed ? "hit" : ""} ${docked ? "docked" : ""}`}>
        <div className={`vb-head ${docked ? "actions-only" : ""}`}>
          {!docked && (
            <>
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
            </>
          )}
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
    <div className={`vb-band done ${pass ? "pass" : "fail"} ${docked ? "docked" : ""}`}>
      <div className={`vb-head ${docked ? "actions-only" : ""}`} key={run.status}>
        {!docked && (
          <>
            <KindBadge verdict={d.verdict} kind={d.kind} size="lg" />
            <span className="vb-meta mono">
              {d.tests_run} oracle-checked tests
              {found ? ` \u00b7 ${found}` : ""}
              {result.elapsed_s ? ` \u00b7 ${result.elapsed_s}s` : ""}
            </span>
          </>
        )}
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

      {docked ? (
        pass ? (
          <div className="vb-body">
            <div className="vb-side">
              <TimingTable detail={d} />
            </div>
          </div>
        ) : null
      ) : pass ? (
        <div className="vb-body">
          <div className="vb-main">
            <div className="mini-line">
              ran <b>{d.tests_run}</b> generated tests and oracle-checked every one of them
            </div>
            <Coverage detail={d} />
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

      {!pass && run.id && (
        <div className="advice">
          <div className="advice-actions">
            <button className="btn sm" type="button" onClick={askHint}
                    disabled={asking !== null || hint !== null}>
              {asking === "hint" ? (
                <>
                  <span className="spin" /> asking
                </>
              ) : hint ? (
                "hint shown"
              ) : (
                "Why does this fail?"
              )}
            </button>
            <button className="btn sm" type="button" onClick={askFix}
                    disabled={asking !== null || fix !== null}>
              {asking === "fix" ? (
                <>
                  <span className="spin" /> writing and running a fix
                </>
              ) : fix ? (
                fix.status === "verified" ? "fix verified" : "no verified fix"
              ) : (
                "Write a corrected solution"
              )}
            </button>
            <button className="btn sm" type="button" onClick={askHarden}
                    disabled={asking !== null || (harden !== null && harden.status !== "refused")}>
              {asking === "harden" ? (
                <>
                  <span className="spin" /> hardening, round {harden?.round ?? 1} of{" "}
                  {harden?.rounds ?? 5}
                </>
              ) : harden?.status === "survived" ? (
                "hardened"
              ) : harden?.status === "refused" ? (
                "did not survive"
              ) : (
                "Harden it"
              )}
            </button>
            <span className="dim2 advice-cost">
              a hint and a fix are one model call each; hardening is up to five, and nothing
              runs until you press it. A fix is run against this suite before it is shown;
              that re-run is free.
            </span>
          </div>

          {adviceError && (
            <div className="error-box">
              <span className="t">NOT AVAILABLE</span>
              {adviceError}
            </div>
          )}

          {hint && (
            <div className="explain">
              <div className="h">
                a hint{" "}
                <span className="dim2">
                  from the model, not checked against anything
                  {hint.cached ? " · cached" : ""}
                </span>
              </div>
              <div style={{ whiteSpace: "pre-wrap" }}>{hint.text}</div>
            </div>
          )}

          {fix && fix.status === "verified" && (
            <div className="explain">
              <div className="h">
                a corrected solution{" "}
                <span className="verified-badge">verified on this suite</span>
              </div>
              <pre className="vb-code mono">{fix.code.trim()}</pre>
              <div className="dim2" style={{ marginTop: 6 }}>
                {fix.note} &middot; written on attempt {fix.attempts} &middot; {fix.provider}
                {fix.cached ? " · cached" : ""}
              </div>
            </div>
          )}

          {harden && harden.status === "running" && (
            <div className="explain">
              <div className="h">
                hardening, round {harden.round ?? 1} of {harden.rounds ?? 5}
              </div>
              <div className="dim2">
                attacking the current program with the declared bounds, the
                answer-preserving rewrites and more seeds than a normal run, then asking
                for a better answer when something breaks it.
              </div>
            </div>
          )}

          {harden && harden.status === "survived" && (
            <div className="explain">
              <div className="h">
                survived everything we could throw at it{" "}
                <span className="verified-badge">
                  {harden.rounds === 1 ? "first attempt" : `${harden.rounds} rounds`}
                </span>
              </div>
              <pre className="vb-code mono">{(harden.code ?? "").trim()}</pre>
              <div className="dim2" style={{ marginTop: 6 }}>
                not a proof of correctness - nothing here can establish that. What it
                survived: {harden.coverage?.tests_run ?? 0} oracle-checked tests,{" "}
                {harden.coverage?.bounds?.tried ?? 0} inputs built at the declared bounds
                {(harden.coverage?.bounds?.skipped?.length ?? 0) > 0
                  ? ` (${harden.coverage?.bounds?.skipped?.length} the layout could not express)`
                  : ""}
                ,{" "}
                {harden.coverage?.rewrites?.tried ?? 0} answer-preserving rewrites, timed up
                to{" "}
                {(harden.coverage?.timing?.checked_up_to ?? []).filter(Boolean).join(", ") ||
                  "no size"}
                {harden.coverage?.timing?.limit_ms
                  ? ` against a ${harden.coverage.timing.limit_ms} ms limit`
                  : ""}
                . Started from {harden.starting_from ?? "the submission"}.
              </div>
            </div>
          )}

          {harden && harden.status === "refused" && (
            <div className="error-box">
              <span className="t">DID NOT SURVIVE</span>
              {harden.reason}
              <div className="dim2" style={{ marginTop: 6 }}>
                {harden.rounds ?? 5} rounds were tried and the last answer was still wrong.
                Nothing is shown: the last attempt is not a solution we would hand you.
              </div>
            </div>
          )}

          {fix && fix.status === "refused" && (
            <div className="error-box">
              <span className="t">NO VERIFIED FIX</span>
              {fix.reason}
              <div className="dim2" style={{ marginTop: 6 }}>
                nothing is shown unverified: {fix.attempts.length} attempt
                {fix.attempts.length === 1 ? "" : "s"} were run against this suite and none
                cleared it.
              </div>
            </div>
          )}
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
