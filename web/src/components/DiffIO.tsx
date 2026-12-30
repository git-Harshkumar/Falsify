// expected vs got, with the first place they part company marked. Two text
// boxes side by side make you hunt for the difference; this points at it.

type Diff = {
  at: number;
  token: number | null;
  tokens: number;
  aHead: string;
  aRest: string;
  bHead: string;
  bRest: string;
};

function diffOf(expected: string, got: string): Diff | null {
  const a = expected.trim();
  const b = got.trim();
  if (a === b) return null;
  const n = Math.min(a.length, b.length);
  let i = 0;
  while (i < n && a[i] === b[i]) i += 1;
  const before = a.slice(0, i);
  const tokens = a.split(/\s+/).filter(Boolean);
  const token = tokens.length > 1 ? before.split(/\s+/).filter(Boolean).length + 1 : null;
  return {
    at: i,
    token,
    tokens: tokens.length,
    aHead: a.slice(0, i),
    aRest: a.slice(i),
    bHead: b.slice(0, i),
    bRest: b.slice(i),
  };
}

export default function DiffIO({ expected, got }: { expected: string; got: string }) {
  const e = (expected ?? "").trim();
  const g = (got ?? "").trim();
  const d = diffOf(e, g);

  const cell = (kind: "exp" | "got", text: string, head: string, rest: string) => (
    <div className={`diffio-cell ${kind}`}>
      <div className="label">{kind === "exp" ? "expected" : "got"}</div>
      <pre className="diffio-val mono">
        {!text && <span className="diffio-empty">(no output)</span>}
        {text && d ? (
          <>
            <span className="diffio-same">{head}</span>
            <span className="diffio-mark">
              <span className="diffio-first">{rest.slice(0, 1)}</span>
              {rest.slice(1)}
            </span>
          </>
        ) : (
          text
        )}
      </pre>
    </div>
  );

  return (
    <div className="diffio">
      {cell("exp", e, d?.aHead ?? "", d?.aRest ?? "")}
      {cell("got", g, d?.bHead ?? "", d?.bRest ?? "")}
      {d && (
        <div className="diffio-note mono">
          first difference at character {d.at + 1}
          {d.token ? ` \u00b7 token ${d.token} of ${d.tokens}` : ""}
        </div>
      )}
    </div>
  );
}
