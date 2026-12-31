import { useEffect, useState } from "react";
import type { Example, Health } from "../types";
import { api } from "../api";
import { navigate } from "../App";
import CinematicHero from "./cinematic/Hero";
import PlateScene from "./cinematic/PlateScene";

import DiffIO from "./DiffIO";
import { KindBadge } from "./parts";
import { readEvents, useRunner } from "../hooks/useRunner";

// This is the real output of the CLI on solutions/kth_distinct_class_only.cpp,
// a real LeetCode submission: class only, no main, nothing added by hand.

const CARDS = [
  { id: "search-card", step: "01 / Search", title: "Find a wrong answer", src: "/media/falsify-card-search.jpg", subject: "50% 48%", action: "Search the cases" },
  { id: "minimise-card", step: "02 / Minimise", title: "Shrink the failure", src: "/media/falsify-card-minimise.jpg", subject: "50% 45%", action: "Minimise the input" },
  { id: "verify-card", step: "03 / Verify", title: "Check it with an oracle", src: "/media/falsify-card-verify.jpg", subject: "50% 48%", action: "Verify the result" },
];

const VERSUS: { label: string; leetcode: string; here: string }[] = [
  {
    label: "The failing test",
    leetcode: "a hidden test number",
    here: "the input itself, minimised until nothing smaller still fails",
  },
  {
    label: "Why it is wrong",
    leetcode: "\u201cWrong Answer\u201d",
    here: "expected against got, with a brute-force oracle agreeing on both",
  },
  {
    label: "Too slow",
    leetcode: "\u201cTime Limit Exceeded\u201d",
    here: "the measured growth, a fitted exponent, the time at the limit",
  },
  {
    label: "What you paste",
    leetcode: "a full program with main()",
    here: "the class you actually submitted, unmodified",
  },
];

/** The whole file is long; show a readable head of it and say so, rather than
 *  slicing a line in half. */
function snippet(code: string, lines = 13): string {
  const all = code.replace(/\s+$/, "").split("\n");
  if (all.length <= lines) return all.join("\n");
  return `${all.slice(0, lines).join("\n")}\n  // ... ${all.length - lines} more lines`;
}

function TryPanel({ health }: { health: Health | null }) {
  const [example, setExample] = useState<Example | null>(null);
  const { run, start, running, elapsed } = useRunner();
  const view = readEvents(run.events);
  const ready = health?.execution.ready ?? false;

  useEffect(() => {
    let alive = true;
    api
      .examples("kth_distinct")
      .then((list) => {
        if (!alive) return;
        setExample(list.find((e) => /wrong/i.test(e.label)) ?? list[0] ?? null);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  const d = run.result?.detail ?? null;

  function go() {
    if (!example) return;
    void start({
      problem_id: "kth_distinct",
      language: example.language,
      code: example.code,
      options: { minimise: true, timing: false },
    });
  }

  return (
    <div className="try">
      <div className="try-code">
        <div className="try-head">
          <span className="mono">the submission</span>
          <span className="mono dim2">
            {example ? example.label : "loading"} &middot; {example?.language === "python" ? "Python" : "C++"}
          </span>
        </div>
        <pre className="codeblock try-pre mono">{snippet(example?.code ?? "")}</pre>
      </div>

      <div className="try-run">
        <div className="try-head">
          <span className="mono">what the judge says</span>
          <span className="mono dim2">runs on this server</span>
        </div>

        <div className={`try-body ${d ? "done" : running ? "running" : "idle"}`}>
          {!d && !running && (
            <>
              <p className="try-lede">
                This is a real LeetCode submission with a real bug in it. Run it: the tool derives
                a plan, searches, minimises, and prints the smallest input that breaks it. No
                install, no key, a few seconds.
              </p>
              <button
                className="btn primary"
                onClick={go}
                disabled={!ready || !example}
                title={ready ? "" : health?.execution.reasons.join(" ")}
              >
                Run this submission
              </button>
              {!ready && health && (
                <div className="try-blocked mono">
                  execution refused: {health.execution.reasons[0] ?? "no sandbox on this server"}
                </div>
              )}
            </>
          )}

          {!d && running && (
            <div className="try-progress">
              <div className="try-progress-top mono">
                <span className="spin" /> {view.lastAttempt?.shape ?? "starting"} &middot;{" "}
                {view.attempts.length}
                {view.planned ? ` of ${view.planned}` : ""} tests
                {elapsed ? ` \u00b7 ${elapsed.toFixed(1)}s` : ""}
              </div>
              <div className="vb-meter">
                {Array.from({ length: Math.max(view.planned, view.attempts.length, 1) }, (_, i) => {
                  const a = view.attempts[i];
                  const cls = a
                    ? a.status === "fail"
                      ? "fail"
                      : a.status
                    : i === view.attempts.length
                      ? "live"
                      : "";
                  return <span key={i} className={`seg ${cls}`} />;
                })}
              </div>
              {view.log.length > 0 && (
                <div className="vb-log mono">
                  {view.log.slice(-2).map((l, i) => (
                    <span key={i} className={`ln ${l.tone ?? ""}`}>
                      {l.text}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {d && run.result && (
            <div className="try-result">
              <div className="try-result-head">
                <KindBadge verdict={d.verdict} kind={d.kind} />
                <span className="mono dim2">
                  {d.tests_run} tests
                  {d.found_by ? ` \u00b7 ${d.found_by.shape} seed ${d.found_by.seed}` : ""}
                </span>
              </div>
              {d.verdict === "fail" ? (
                <>
                  <div className="input-label">smallest input that still breaks it</div>
                  <pre className="vb-code mono">{d.counterexample.trim()}</pre>
                  <DiffIO expected={d.expected} got={d.got} />
                </>
              ) : (
                <div className="mini-line">
                  ran {d.tests_run} generated tests, oracle-checked every one of them
                </div>
              )}
              <button
                className="btn sm ghost try-open"
                onClick={() => navigate("/workbench?problem=kth_distinct&run=1")}
              >
                Open it in the workbench
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
export default function Landing({ health }: { health: Health | null }) {
  return (
    <>
      <CinematicHero />

      <section className="try-band" id="try" aria-label="Try counterexample on a submission with a real bug">
        <div className="wrap">
          <div className="ghead">
            <h2 className="h3 anton">Try it on<span className="l2"><span className="cond">a real</span> bug</span></h2>
            <p className="band-note">No install, no key, nothing to set up. This runs the same pipeline the CLI runs.</p>
          </div>
          <TryPanel health={health} />
        </div>
      </section>

      <section className="vs-band" id="versus" aria-label="What a judge tells you, and what counterexample tells you">
        <div className="wrap">
          <div className="ghead">
            <h2 className="h3 anton">What a judge<span className="l2">tells you</span></h2>
            <p className="band-note">Same submission, more of the answer.</p>
          </div>
          <div className="vs-table">
            <div className="vs-row vs-head">
              <span />
              <span className="mono">a judge</span>
              <span className="mono">counterexample</span>
            </div>
            {VERSUS.map((row) => (
              <div className="vs-row" key={row.label}>
                <span className="vs-label">{row.label}</span>
                <span className="vs-old">{row.leetcode}</span>
                <span className="vs-new">{row.here}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

<section className="about" id="about" aria-label="About counterexample">
        <PlateScene
          className="about-scene"
          src="/media/falsify-about-classroom.jpg"
          focus="center 45%"
          subject="50% 46%"
          glow="rgba(140,150,255,.24)"
          alt="An astronaut standing in front of a lit window while others watch"
        />
        <div className="wrap">
          <div className="toprow">
            <h2 className="h2 anton">Hello!<br />I'm<span className="orb orb-long cond">counterexample</span></h2>
            <p className="p">A wrong answer is a clue. counterexample tests the class you submitted and finds the input it gets wrong.</p>
          </div>
          <div className="botrow">
            <div className="col">
              <p className="p">Search the edge cases from the problem constraints.</p>
              <p className="p">Keep the first case that breaks the solution.</p>
            </div>
            <div className="col r">
              <p className="p">Shrink it until nothing smaller still fails.</p>
              <p className="p">Check every step against an oracle.</p>
            </div>
          </div>
        </div>
      </section>

      <section className="grid-sec" id="grid" aria-label="How counterexample finds a counterexample">
        <div className="wrap">
          <div className="ghead">
            <h2 className="h3 anton">Three steps to<span className="l2"><span className="cond">one</span> proof</span></h2>
            <a className="seeall anton" href="/workbench" onClick={(e) => { e.preventDefault(); navigate("/workbench"); }}>
              <div className="row"><span className="see">Try</span><span className="stk"><span>your</span><span>code</span></span></div>
              <div className="bar" />
            </a>
          </div>
          <div className="cards">
            {CARDS.map((card) => (
              <div key={card.id} className="card liquid-glass" id={card.id}>
                <div className="vid">
                  <PlateScene
                    src={card.src}
                    focus="center 42%"
                    subject={card.subject}
                    glow="rgba(120,180,255,.22)"
                    motes={false}
                    alt={`${card.title}: an astronaut floating against a pale blue sky`}
                  />
                  <div className="ov liquid-glass">
                    <div><small>{card.step}</small><b>{card.title}</b></div>
                    <a className="go" href="/workbench" onClick={(e) => { e.preventDefault(); navigate("/workbench"); }} aria-label={card.action}><svg><use href="#arrow" /></svg></a>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="cta" id="cta" aria-label="Start testing your solution">
        <PlateScene
          className="cta-scene"
          src="/media/falsify-cta-robot.jpg"
          focus="center 50%"
          subject="24% 48%"
          glow="rgba(120,255,140,.22)"
          alt="A signal robot standing in a coral reef, watching for a counterexample"
        />
        <div className="ctatext">
          <div className="ctab anton">
            <span className="gb cond">Go smaller</span>
            <span className="join">Find the bug.</span>
            Shrink the failing input.<br />Prove it against the oracle.<br />
            <a className="cta-link" href="/workbench" onClick={(e) => { e.preventDefault(); navigate("/workbench"); }}>Open the workbench.</a>
          </div>
        </div>
        <div className="csoc" aria-label="Page shortcuts">
          <a className="sbtn liquid-glass" href="#grid" aria-label="See the three counterexample steps"><svg><use href="#search" /></svg></a>
          <a className="sbtn liquid-glass" href="#about" aria-label="About counterexample"><svg><use href="#reduce" /></svg></a>
          <a className="sbtn liquid-glass" href="/workbench" onClick={(e) => { e.preventDefault(); navigate("/workbench"); }} aria-label="Open the workbench"><svg><use href="#terminal" /></svg></a>
        </div>
      </section>

      <div className="texture" aria-hidden="true" />
    </>
  );
}
