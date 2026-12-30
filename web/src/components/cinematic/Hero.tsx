import { useEffect, useRef, useState } from "react";
import type { Health } from "../../types";
import { navigate } from "../../App";
import { CALLOUTS, HERO, type CalloutId } from "./data";
import type { Film, FrameState } from "./scene";
import "./hero.css";

/* Where the leader lines start when there is no 3D at all: the static poster
   uses the same slots, so the fallback is the settled frame, not a blank box. */
const STATIC_ANCHORS: Record<CalloutId, [number, number]> = {
  input: [0.395, 0.365],
  expected: [0.605, 0.39],
  diff: [0.523, 0.505],
  minimised: [0.5, 0.31],
  verdict: [0.435, 0.635],
};


/* The information layer is DOM, not pixels in the glass: real text stays sharp
   at any DPR, is selectable, and survives the phone. The code panel carries the
   same weight as the shard does in the 3D. */
const CODE: { n: number; hit?: boolean; parts: [string, string][] }[] = [
  { n: 1, parts: [["class ", "kw"], ["Solution", "ty"], [" {", "pu"]] },
  {
    n: 2,
    parts: [["  string ", "ty"], ["kthDistinct", "fn"], ["(", "pu"], ["vector<string>& ", "ty"], ["a", "id"], [", ", "pu"], ["int ", "ty"], ["k", "id"], [") {", "pu"]],
  },
  { n: 3, parts: [["    map<string,int> ", "ty"], ["c", "id"], [";", "pu"]] },
  { n: 4, parts: [["    for ", "kw"], ["(", "pu"], ["auto", "kw"], ["& ", "pu"], ["s", "id"], [" : ", "pu"], ["a", "id"], [") ", "pu"], ["c", "id"], ["[", "pu"], ["s", "id"], ["]++;", "pu"]] },
  { n: 5, parts: [["    for ", "kw"], ["(", "pu"], ["auto", "kw"], ["& ", "pu"], ["s", "id"], [" : ", "pu"], ["a", "id"], [")", "pu"]] },
  {
    n: 6,
    hit: true,
    parts: [["      if ", "kw"], ["(", "pu"], ["c", "id"], ["[", "pu"], ["s", "id"], ["] == ", "pu"], ["1", "li"], [" && ", "pu"], ["--k == ", "pu"], ["0", "li"], [") ", "pu"], ["return ", "kw"], ["s", "id"], [";", "pu"]],
  },
  { n: 7, parts: [["    return ", "kw"], ['""', "li"], [";", "pu"]] },
  { n: 8, parts: [["  }", "pu"]] },
  { n: 9, parts: [["};", "pu"]] },
];

function CodePanel({ codeRef }: { codeRef: { current: HTMLDivElement | null } }) {
  return (
    <div className="cin-code" aria-hidden="true" ref={codeRef}>
      <div className="cin-code-head">
        <span>solution.cpp</span>
        <span className="cin-code-tag">c++</span>
      </div>
      <div className="cin-code-body">
        {CODE.map((l) => (
          <div key={l.n} className={`ln${l.hit ? " hit" : ""}`}>
            <b>{l.n}</b>
            <span>
              {l.parts.map(([txt, cls], i) => (
                <span key={i} className={`cin-${cls}`}>
                  {txt}
                </span>
              ))}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

const READOUT: { k: string; v: string; tone?: "ok" | "fail" }[] = [
  { k: "smallest input", v: HERO.input, tone: "ok" },
  { k: "expected", v: HERO.expected, tone: "ok" },
  { k: "got", v: HERO.got, tone: "fail" },
  { k: "first difference", v: `character ${HERO.firstDiff}` },
  { k: "minimised", v: `${HERO.tokensBefore} → ${HERO.tokensAfter} tokens`, tone: "ok" },
  { k: "verdict", v: HERO.verdict, tone: "fail" },
];

export default function CinematicHero({ health }: { health: Health | null }) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const candRef = useRef<HTMLSpanElement | null>(null);
  const phaseRef = useRef<HTMLSpanElement | null>(null);
  const dotRef = useRef<HTMLSpanElement | null>(null);
  const focusRef = useRef<HTMLSpanElement | null>(null);
  const codeRef = useRef<HTMLDivElement | null>(null);
  const panelRefs = useRef<Partial<Record<CalloutId, HTMLDivElement | null>>>({});
  const pathRefs = useRef<Partial<Record<CalloutId, SVGPathElement | null>>>({});
  const tickRefs = useRef<Partial<Record<CalloutId, SVGRectElement | null>>>({});
  const rects = useRef<Partial<Record<CalloutId, DOMRect>>>({});
  const titleRef = useRef<HTMLDivElement | null>(null);
  const cueRef = useRef<HTMLDivElement | null>(null);
  const [mode, setMode] = useState<"loading" | "live" | "static">("loading");

  useEffect(() => {
    const host = hostRef.current;
    const canvas = canvasRef.current;
    if (!host || !canvas) return;

    let film: Film | null = null;
    let cancelled = false;
    let io: IntersectionObserver | null = null;
    let onVis: (() => void) | null = null;
    let onMove: ((e: PointerEvent) => void) | null = null;
    let onResize: (() => void) | null = null;

    const measurePanels = () => {
      const box = host.getBoundingClientRect();
      for (const c of CALLOUTS) {
        const el = panelRefs.current[c.id];
        if (!el) continue;
        const r = el.getBoundingClientRect();
        rects.current[c.id] = new DOMRect(r.left - box.left, r.top - box.top, r.width, r.height);
      }
    };

    const setLine = (id: CalloutId, ax: number, ay: number, p: number) => {
      const path = pathRefs.current[id];
      const rect = rects.current[id];
      const tick = tickRefs.current[id];
      if (!path || !rect) return;
      const spec = CALLOUTS.find((c) => c.id === id)!;
      // the line leaves the panel from the edge that faces the anchor
      const px = spec.side === "right" ? rect.x + rect.width : rect.x;
      const py = rect.y + rect.height / 2;
      const elbow = spec.side === "right" ? px + 26 : px - 26;
      const d = `M ${px.toFixed(1)} ${py.toFixed(1)} L ${elbow.toFixed(1)} ${py.toFixed(1)} L ${elbow.toFixed(1)} ${ay.toFixed(1)} L ${ax.toFixed(1)} ${ay.toFixed(1)}`;
      const len = Math.abs(elbow - px) + Math.abs(ay - py) + Math.abs(ax - elbow);
      path.setAttribute("d", d);
      path.style.strokeDasharray = `${len.toFixed(1)}`;
      path.style.strokeDashoffset = `${(len * (1 - p)).toFixed(1)}`;
      path.style.opacity = p > 0.001 ? "1" : "0";
      if (tick) {
        tick.setAttribute("x", (ax - 2.5).toFixed(1));
        tick.setAttribute("y", (ay - 2.5).toFixed(1));
        tick.style.opacity = p > 0.92 ? "1" : "0";
      }
    };

    const applyFrame = (s: FrameState) => {
      if (candRef.current) candRef.current.textContent = s.candidates.toLocaleString("en-US");
      if (phaseRef.current) phaseRef.current.textContent = s.phase;
      if (dotRef.current) dotRef.current.dataset.phase = s.phase;
      if (focusRef.current) focusRef.current.textContent = `${s.focus.toFixed(2)} m`;
      for (const c of CALLOUTS) {
        const el = panelRefs.current[c.id];
        const frame = s.callouts.find((x) => x.id === c.id);
        const p = frame ? frame.p : 0;
        if (el) {
          el.style.setProperty("--p", p.toFixed(3));
          el.style.opacity = p > 0.02 ? "1" : "0";
          el.style.transform = `translateY(${((1 - p) * 7).toFixed(1)}px)`;
        }
        if (frame) setLine(c.id, frame.x, frame.y, p);
      }
      if (titleRef.current) titleRef.current.dataset.on = s.t > 13.15 ? "1" : "0";
      if (cueRef.current) cueRef.current.style.opacity = s.cue.toFixed(3);
      if (codeRef.current) codeRef.current.style.setProperty("--strike", s.strike.toFixed(3));
    };

    const showStatic = () => {
      setMode("static");
      const box = host.getBoundingClientRect();
      for (const c of CALLOUTS) {
        const el = panelRefs.current[c.id];
        if (el) {
          el.style.setProperty("--p", "1");
          el.style.opacity = "1";
          el.style.transform = "translateY(0)";
        }
        const a = STATIC_ANCHORS[c.id];
        setLine(c.id, a[0] * box.width, a[1] * box.height, 1);
      }
      if (titleRef.current) titleRef.current.dataset.on = "1";
      if (cueRef.current) cueRef.current.style.opacity = "1";
      if (candRef.current) candRef.current.textContent = "1";
      if (phaseRef.current) phaseRef.current.textContent = "locked";
      if (dotRef.current) dotRef.current.dataset.phase = "locked";
      if (focusRef.current) focusRef.current.textContent = "0.78 m";
    };

    const boot = async () => {
      // the canvas renderer is its own chunk, fetched after first paint so the landing
      // never waits on it
      let mod: typeof import("./scene");
      try {
        mod = await import("./scene");
      } catch (err) {
        console.error("hero: chunk failed", err);
        showStatic();
        return;
      }
      if (cancelled) return;
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      let f: Film;
      try {
        f = new mod.Film(canvas, { onFrame: applyFrame });
      } catch (err) {
        console.error("hero: scene failed", err);
        showStatic();
        return;
      }
      film = f;
      try {
        await f.load();
      } catch (err) {
        console.error("hero: world failed", err);
        showStatic();
        f.dispose();
        return;
      }
      if (cancelled) return;
      (window as unknown as { __falsifyHero?: Film }).__falsifyHero = f;
      measurePanels();
      if (reduced) {
        f.showSettled();
        setMode("live");
        return;
      }
      f.start();
      setMode("live");

      io = new IntersectionObserver(
        (entries) => {
          if (entries.some((e) => e.isIntersecting)) f.start();
          else f.pause();
        },
        { threshold: 0.02 },
      );
      io.observe(host);

      onVis = () => {
        if (document.hidden) f.pause();
        else if (host.getBoundingClientRect().bottom > 0) f.start();
      };
      document.addEventListener("visibilitychange", onVis);

      onMove = (e: PointerEvent) => {
        const r = host.getBoundingClientRect();
        f.setPointer(((e.clientX - r.left) / r.width) * 2 - 1, ((e.clientY - r.top) / r.height) * 2 - 1);
      };
      host.addEventListener("pointermove", onMove);

      onResize = () => {
        measurePanels();
        if (f.prefersReduced) f.showSettled();
      };
      window.addEventListener("resize", onResize);
    };

    // one paint first, then the chunk
    const raf = requestAnimationFrame(() => {
      setTimeout(() => {
        if (!cancelled) void boot();
      }, 0);
    });

    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      io?.disconnect();
      if (onVis) document.removeEventListener("visibilitychange", onVis);
      if (onMove) host.removeEventListener("pointermove", onMove);
      if (onResize) window.removeEventListener("resize", onResize);
      film?.dispose();
      delete (window as unknown as { __falsifyHero?: Film }).__falsifyHero;
    };
  }, []);

  return (
    <section
      className="cin-hero"
      ref={hostRef}
      data-mode={mode}
      aria-label="Falsify: the search that finds the input your solution gets wrong"
    >
      <canvas className="cin-canvas" ref={canvasRef} />
      <div className="cin-poster" aria-hidden="true">
        <svg viewBox="0 0 1000 600" preserveAspectRatio="xMidYMid slice">
          <rect x="330" y="200" width="340" height="180" rx="5" fill="none" stroke="#2a3038" strokeWidth="1" />
          <polyline
            points="345,255 420,270 470,247 520,285 585,271 640,305 655,325"
            fill="none"
            stroke="#c9f75d"
            strokeOpacity="0.5"
            strokeWidth="1"
          />
          <rect x="316" y="186" width="368" height="208" fill="none" stroke="#1d2128" strokeWidth="1" strokeDasharray="2 6" />
        </svg>
      </div>

      <div className="cin-hud" aria-hidden="true">
        <span className="cin-bracket tl" />
        <span className="cin-bracket tr" />
        <span className="cin-bracket bl" />
        <span className="cin-bracket br" />

        <div className="cin-top">
          <div className="cin-brand">
            <span className="cin-mark">falsify</span>
            <span className="cin-ver">v{HERO.version}</span>
            <span className="cin-slash">/</span>
            <span className="cin-job">search 01</span>
          </div>
          <div className="cin-problem">
            <span className="cin-dim">problem</span>
            <span>{HERO.problemId}</span>
            <span className="cin-dim">·</span>
            <span>{HERO.problem}</span>
          </div>
        </div>

        <div className="cin-counter">
          <span className="cin-label">candidates</span>
          <span className="cin-num" ref={candRef}>
            {HERO.candidates.toLocaleString("en-US")}
          </span>
          <span className="cin-phase">
            <span className="cin-dot" ref={dotRef} data-phase="searching" />
            <span ref={phaseRef}>searching</span>
          </span>
        </div>

        <div className="cin-rail">
          <div>
            <span className="cin-label">shape</span>
            <span>{HERO.shape}</span>
          </div>
          <div>
            <span className="cin-label">seed</span>
            <span>{HERO.seed}</span>
          </div>
          <div>
            <span className="cin-label">focus</span>
            <span ref={focusRef}>0.00 m</span>
          </div>
          <div>
            <span className="cin-label">oracle</span>
            <span>{HERO.evaluations} evaluations</span>
          </div>
          <div className="cin-rule">
            {Array.from({ length: 24 }).map((_, i) => (
              <span key={i} style={{ height: i % 4 === 0 ? 7 : 3 }} />
            ))}
          </div>
        </div>
      </div>

      <svg className="cin-lines" aria-hidden="true">
        {CALLOUTS.map((c) => (
          <g key={c.id}>
            <path
              ref={(el) => {
                pathRefs.current[c.id] = el;
              }}
            />
            <rect
              className="cin-tick"
              width="5"
              height="5"
              ref={(el) => {
                tickRefs.current[c.id] = el;
              }}
            />
          </g>
        ))}
      </svg>

      <div className="cin-callouts" aria-hidden="true">
        {CALLOUTS.map((c) => (
          <div
            key={c.id}
            className={`cin-panel ${c.side}`}
            data-tone={c.tone ?? "dim"}
            style={{ left: `${c.slot.x * 100}%`, top: `${c.slot.y * 100}%` }}
            ref={(el) => {
              panelRefs.current[c.id] = el;
            }}
          >
            <span className="cin-panel-bracket tl" />
            <span className="cin-panel-bracket tr" />
            <span className="cin-panel-bracket bl" />
            <span className="cin-panel-bracket br" />
            <span className="cin-label">{c.label}</span>
            <span className="cin-value">{c.value}</span>
          </div>
        ))}
      </div>

      <div className="cin-title" ref={titleRef} data-on="0">
        <div className="cin-kicker">
          <span>counterexample finder</span>
          <span className="cin-rule-short" />
        </div>
        <h1>
          Find the input that breaks
          <br />
          the <em>solution</em>.
        </h1>
        <p className="cin-lede">
          Paste the class you submitted. The tool derives a search plan from the problem's limits,
          hunts for a test it fails, then <b>minimises</b> that test until nothing smaller still
          fails. Every test is checked against a brute-force oracle.
        </p>
        <div className="cta-row">
          <button className="btn primary" onClick={() => navigate("/workbench")}>
            Open the workbench
          </button>
          <button
            className="btn"
            onClick={() => navigate("/workbench?problem=kth_distinct&example=wrong&run=1")}
          >
            Run the example that failed
          </button>
        </div>
        <div className="cin-readout">
          {READOUT.map((r) => (
            <div key={r.k}>
              <div className="k">{r.k}</div>
              <div className={`v${r.tone ? " " + r.tone : ""}`}>{r.v}</div>
            </div>
          ))}
        </div>

        <div className="facts cin-facts">
          <div className="fact">
            <div className="n">8</div>
            <div className="k">shapes in the default plan</div>
          </div>
          <div className="fact">
            <div className="n">6 &rarr; 4</div>
            <div className="k">tokens after minimising</div>
          </div>
          <div className="fact">
            <div className="n">2</div>
            <div className="k">languages: C++ and Python</div>
          </div>
          <div className="fact">
            <div className="n">
              {health?.execution.ready ? (health.execution.jail ? "jailed" : "no jail") : "off"}
            </div>
            <div className="k">submission sandbox</div>
          </div>
        </div>
      </div>

      <CodePanel codeRef={codeRef} />

      <div className="cin-cue" ref={cueRef}>
        <span>scroll</span>
        <span className="cin-cue-line" />
      </div>

      <p className="cin-sr">
        A field of {HERO.candidates.toLocaleString("en-US")} candidate inputs is searched down to one.
        For {HERO.problem}, the smallest failing input is {HERO.input}: expected {HERO.expected}, got{" "}
        {HERO.got}, first difference at character {HERO.firstDiff}, minimised from {HERO.tokensBefore}{" "}
        tokens to {HERO.tokensAfter}. Verdict: {HERO.verdict}.
      </p>
    </section>
  );
}
