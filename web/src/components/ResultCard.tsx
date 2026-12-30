import { useState } from "react";
import { shareUrl } from "../api";
import type { RunResult } from "../types";

function norm(text: string): string {
  return (text ?? "").trim();
}

function KindBadge({ verdict, kind }: { verdict: string; kind: string }) {
  if (verdict === "pass") {
    return <span className="verdict pass">NO COUNTEREXAMPLE FOUND</span>;
  }
  const label =
    kind === "wrong_answer"
      ? "WRONG ANSWER"
      : kind === "runtime_error"
        ? "RUNTIME ERROR"
        : kind === "timeout"
          ? "TIME LIMIT EXCEEDED"
          : kind === "output_limit"
            ? "OUTPUT LIMIT EXCEEDED"
            : "FAILED";
  return <span className="verdict fail">{label}</span>;
}

function Timing({ detail }: { detail: RunResult["detail"] }) {
  const t = detail.timing;
  if (!t) return null;
  const tone = t.verdict === "fine" ? "pass" : t.verdict === "skipped" ? "warn" : "fail";
  const label =
    t.verdict === "fine"
      ? "TIMING OK"
      : t.verdict === "measured"
        ? "TOO SLOW (MEASURED)"
        : t.verdict === "predicted"
          ? "TOO SLOW (PREDICTED)"
          : t.verdict === "skipped"
            ? "TIMING NOT MEASURED"
            : "TIMING DID NOT COMPLETE";
  return (
    <div style={{ marginTop: 16 }}>
      <div className="input-label">timing stage &middot; the solution alone, no oracle</div>
      <div className="result-head">
        <span className={`verdict ${tone}`}>{label}</span>
        <span className="mono dim2" style={{ fontSize: 11.5 }}>
          {t.limit_ms} ms per run
          {t.exponent !== null ? ` \u00b7 growth n^${t.exponent.toFixed(2)}` : ""}
        </span>
      </div>
      {t.reason ? (
        <div className="mono dim" style={{ fontSize: 12, marginTop: 8 }}>
          {t.reason}
        </div>
      ) : null}
      {t.points.length > 0 && (
        <table
          className="mono"
          style={{ marginTop: 10, fontSize: 12, borderCollapse: "collapse", width: "100%" }}
        >
          <tbody>
            {t.points.map((p, i) => (
              <tr key={i}>
                <td style={{ color: "var(--dim-2)", padding: "2px 12px 2px 0" }}>n = {p.n}</td>
                <td style={{ padding: "2px 12px 2px 0" }}>
                  {p.status === "ok" ? `${p.ms} ms` : p.status.toUpperCase()}
                </td>
                <td style={{ color: "var(--dim-2)" }}>{p.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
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
  const [copied, setCopied] = useState(false);
  const link = shareUrl(slug);

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="result">
      <div className="result-head">
        <KindBadge verdict={d.verdict} kind={d.kind} />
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
              <b>{d.minimised.end_tokens}</b> tokens in {d.minimised.evaluations}{" "}
              oracle-checked evaluations
            </div>
          ) : (
            <div className="mini-line">not minimised for this run</div>
          )}

          <div className="input-label">smallest input that still breaks it</div>
          <pre className="codeblock">{norm(d.counterexample)}</pre>

          <div className="io">
            <div>
              <div className="label">expected</div>
              <div className="val exp mono">{norm(d.expected) || "(no output)"}</div>
            </div>
            <div>
              <div className="label">got</div>
              <div className="val got mono">{norm(d.got) || "(no output)"}</div>
            </div>
          </div>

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
          <div className="explain">
            <div className="h">this is evidence, not proof</div>
            <div>
              The suite is finite and it shares the oracle's blind spots. A bug the brute
              force also has, it cannot see.
            </div>
          </div>
          <Timing detail={d} />
        </>
      )}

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

      <div className="result-actions">
        <input className="share mono" readOnly value={link} onFocus={(e) => e.target.select()} />
        <button className="btn sm" onClick={copy}>
          {copied ? "copied" : "Copy link"}
        </button>
        <a className="btn sm ghost" href={`/r/${slug}`} target="_blank" rel="noreferrer">
          Open share page
        </a>
      </div>

      <details className="report">
        <summary>the report the CLI prints</summary>
        <pre className="codeblock">{result.report_text}</pre>
      </details>

      {code ? (
        <details className="report">
          <summary>the submission that was judged ({language})</summary>
          <pre className="codeblock">{code}</pre>
        </details>
      ) : null}
    </div>
  );
}
