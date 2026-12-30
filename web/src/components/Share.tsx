import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { SharedResult } from "../types";
import ResultCard from "./ResultCard";

export default function Share({ slug }: { slug: string }) {
  const [data, setData] = useState<SharedResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api
      .result(slug)
      .then((r) => alive && setData(r))
      .catch((e: ApiError) =>
        alive &&
        setError(
          e.status === 404
            ? "This result is not here. Shared results are kept for a day, and the link only works while the server that made it keeps its data."
            : e.message,
        ),
      );
    return () => {
      alive = false;
    };
  }, [slug]);

  return (
    <div className="share-page">
      {error && (
        <div className="error-box">
          <span className="t">NOT FOUND</span>
          {error}
        </div>
      )}
      {!data && !error && <div className="empty">loading result</div>}
      {data && (
        <>
          <div className="share-meta">
            <span className="pill mono">{data.slug}</span>
            <span className="mono dim2" style={{ fontSize: 12 }}>
              {new Date(data.created_at * 1000).toLocaleString()}
            </span>
          </div>
          <h1>{data.result.detail.problem.name}</h1>
          <div className="mono dim" style={{ fontSize: 12, marginBottom: 18 }}>
            {data.result.detail.problem.limits_text} &middot; {data.language}
          </div>
          <div className="proof">
            <ResultCard
              result={data.result}
              slug={data.slug}
              code={data.code}
              language={data.language === "cpp" ? "C++" : "Python"}
            />
          </div>
        </>
      )}
    </div>
  );
}
