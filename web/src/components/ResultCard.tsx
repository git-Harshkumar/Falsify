import type { RunResult } from "../types";
import { CopyLink, KindBadge, ReportBlock, TimingTable } from "./parts";
import Coverage from "./Coverage";
import DiffIO from "./DiffIO";

function norm(text: string): string {
  return (text ?? "").trim();
}

export default function ResultCard({
  result,
  slug,
  code,
  language,
}: {
  result: RunResult;
  slug: string;
  code?: string;
  language?: string;
}) {
  const d = result.detail;

  return (
    <div className="result">
      <div className="result-head">
        <KindBadge verdict={d.verdict} kind={d.kind} size="lg" />
        <span className="mono dim2" style={{ fontSize: 11.5 }}>
          {d.tests_run} oracle-checked tests
          {d.found_by ? ` \u00b7 found by ${d.found_by.shape} seed ${d.found_by.seed}` : ""}
          {result.elapsed_s ? ` \u00b7 ${result.elapsed_s}s` : ""}
        </span>
      </div>

      {d.verdict === "fail" && (
        <>
          {d.minimised ? (
            <div className="mini-line">
              minimised <b>{d.minimised.start_tokens}</b> &rarr;{" "}
              <b>{d.minimised.end_tokens}</b> tokens in {d.minimised.evaluations} oracle-checked
              evaluations
            </div>
          ) : (
            <div className="mini-line">not minimised for this run</div>
          )}

          <div className="input-label">smallest input that still breaks it</div>
          <pre className="codeblock">{norm(d.counterexample)}</pre>

          <DiffIO expected={d.expected} got={d.got} />

          {d.explanation ? (
            <div className="explain">
              <div className="h">what it disproves</div>
              <div style={{ whiteSpace: "pre-wrap" }}>{d.explanation}</div>
            </div>
          ) : null}
        </>
      )}

      {d.verdict === "pass" && (
        <>
          <div className="mini-line">
            ran <b>{d.tests_run}</b> generated tests, oracle-checked every one of them
          </div>
          <Coverage detail={d} />
          <div className="explain">
            <div className="h">this is evidence, not proof</div>
            <div>
              The suite is finite and it shares the oracle's blind spots. A bug the brute force also
              has, it cannot see.
            </div>
          </div>
          <TimingTable detail={d} />
        </>
      )}

      {d.wrapper?.generated && (
        <div className="notice">
          <span className="mono dim2">wrapper</span>
          <span>
            no <b>main()</b> in the file &mdash; generated a wrapper around <b>{d.wrapper.entry}</b>.
            It reads stdin as {d.wrapper.reads}.
            {d.wrapper.assumption ? ` ${d.wrapper.assumption}` : ""}
          </span>
        </div>
      )}

      {d.rejected.length > 0 && (
        <div className="notice">
          <span className="mono dim2">validator</span>
          <span>
            {d.rejected.length} generated input(s) were rejected and never used: {d.rejected[0].shape}{" "}
            seed {d.rejected[0].seed}: {d.rejected[0].reason}
          </span>
        </div>
      )}

      <div className="result-actions">
        <CopyLink slug={slug} />
        <a className="btn sm ghost" href={`/r/${slug}`} target="_blank" rel="noreferrer">
          Open share page
        </a>
      </div>

      <ReportBlock summary="the report the CLI prints" text={result.report_text} />

      {code ? (
        <ReportBlock summary={`the submission that was judged (${language})`} text={code} />
      ) : null}
    </div>
  );
}
