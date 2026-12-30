import { useEffect, useRef, useState } from "react";
import { shareUrl } from "../api";
import type { RunResult } from "../types";

export function verdictLabel(verdict: string, kind: string): string {
  if (verdict === "pass") return "NO COUNTEREXAMPLE FOUND";
  switch (kind) {
    case "wrong_answer":
      return "WRONG ANSWER";
    case "runtime_error":
      return "RUNTIME ERROR";
    case "timeout":
      return "TIME LIMIT EXCEEDED";
    case "output_limit":
      return "OUTPUT LIMIT EXCEEDED";
    default:
      return "FAILED";
  }
}

export function KindBadge({
  verdict,
  kind,
  size = "sm",
}: {
  verdict: string;
  kind: string;
  size?: "sm" | "lg";
}) {
  const tone = verdict === "pass" ? "pass" : "fail";
  return (
    <span className={`verdict ${tone} ${size === "lg" ? "lg" : ""}`}>
      <span className="verdict-dot" aria-hidden="true" />
      {verdictLabel(verdict, kind)}
    </span>
  );
}

export function TimingTable({ detail }: { detail: RunResult["detail"] }) {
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
    <div className="timing">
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
        <table className="timing-table mono">
          <tbody>
            {t.points.map((p, i) => (
              <tr key={i}>
                <td className="dim2">n = {p.n}</td>
                <td>{p.status === "ok" ? `${p.ms} ms` : p.status.toUpperCase()}</td>
                <td className="dim2">{p.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export function CopyLink({ slug, compact = false }: { slug: string; compact?: boolean }) {
  const link = shareUrl(slug);
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const input = useRef<HTMLInputElement>(null);
  const timer = useRef<number>(0);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setState("copied");
    } catch {
      setState("failed");
      input.current?.select();
    }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setState("idle"), 1800);
  }

  return (
    <div className={`copylink ${state}`}>
      {!compact && (
        <input
          ref={input}
          className="share mono"
          readOnly
          value={link}
          onFocus={(e) => e.target.select()}
          aria-label="link to this result"
        />
      )}
      <button className={`btn sm copybtn ${state}`} onClick={copy} type="button">
        <span className="copybtn-icon" aria-hidden="true">
          {state === "copied" ? (
            <svg viewBox="0 0 16 16" width="12" height="12">
              <path
                d="M3 8.5 6.2 12 13 4.5"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="square"
              />
            </svg>
          ) : (
            <svg viewBox="0 0 16 16" width="12" height="12">
              <rect x="2.5" y="2.5" width="8" height="8" fill="none" stroke="currentColor" strokeWidth="1.4" />
              <rect x="5.5" y="5.5" width="8" height="8" fill="none" stroke="currentColor" strokeWidth="1.4" />
            </svg>
          )}
        </span>
        {state === "copied" ? "copied" : state === "failed" ? "select and copy" : "Copy link"}
      </button>
    </div>
  );
}

export function ReportBlock({
  summary,
  text,
  mono = true,
}: {
  summary: string;
  text: string;
  mono?: boolean;
}) {
  return (
    <details className="report">
      <summary>{summary}</summary>
      <pre className={`codeblock ${mono ? "mono" : ""}`}>{text}</pre>
    </details>
  );
}
