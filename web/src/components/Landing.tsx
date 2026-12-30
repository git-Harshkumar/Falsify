import { useEffect, useState } from "react";
import type { Example, Health } from "../types";
import { api } from "../api";
import { navigate } from "../App";
import CandidateField from "./hero/CandidateField";
import Reveal from "./Reveal";
import DiffIO from "./DiffIO";
import { KindBadge } from "./parts";
import { readEvents, useRunner } from "../hooks/useRunner";

// This is the real output of the CLI on solutions/kth_distinct_class_only.cpp,
// a real LeetCode submission: class only, no main, nothing added by hand.
const PROOF = {
  verdict: "WRONG ANSWER",
  kind: "wrong_answer",
  found: "random_tiny, seed 1",
  minimised: "6 tokens -> 4 tokens in 12 oracle-checked evaluations",
  input: "2 1 qszd tioc",
  expected: "qszd",
  got: "tioc",
  wrapper: "no main() in the file - generated a wrapper around Solution::kthDistinct",
};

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
    <div className="landing">
      <section className="hero">
        <div className="hero-copy">
          <Reveal>
            <div className="eyebrow">counterexample finder</div>
          </Reveal>
          <Reveal delay={60}>
            <h1>
              Find the input
              <br />
              that breaks
              <br />
              the <em>solution</em>.
            </h1>
          </Reveal>
          <Reveal delay={120}>
            <p className="lede">
              Paste the class you submitted. The tool derives a search plan from the problem's
              limits, hunts for a test it fails, then <b>minimises</b> that test until nothing
              smaller still fails. Every test is checked against a brute-force oracle, so the
              accusation comes with proof.
            </p>
          </Reveal>
          <Reveal delay={180}>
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
          </Reveal>
          <Reveal delay={240}>
            <div className="facts">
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
          </Reveal>
        </div>

        <Reveal delay={140} className="hero-proof">
          <div className="proof" aria-label="a real result">
            <div className="proof-head">
              <span>real run &middot; Kth Distinct String in an Array</span>
              <span className="mono">kth_distinct</span>
            </div>

            <CandidateField input={PROOF.input} />

            <div className="proof-body">
              <div className="verdict-line">
                <KindBadge verdict="fail" kind={PROOF.kind} />
                <span className="why">found by {PROOF.found}</span>
              </div>
              <div className="mini-line">{PROOF.minimised}</div>
              <div className="input-label">smallest input that still breaks it</div>
              <pre className="codeblock">{PROOF.input}</pre>
              <DiffIO expected={PROOF.expected} got={PROOF.got} />
              <div className="notice">
                <span className="mono dim2">wrapper</span>
                <span>{PROOF.wrapper}</span>
              </div>
            </div>
            <div className="proof-foot">
              <span>no key, no model, no network</span>
              <span>judged in a sandbox</span>
            </div>
          </div>
        </Reveal>
      </section>

      <section className="versus">
        <Reveal>
          <div className="section-title">
            <h2>What a judge tells you, and what this tells you</h2>
            <span>same submission, more of the answer</span>
          </div>
        </Reveal>
        <div className="versus-table">
          <div className="versus-row head">
            <span />
            <span className="mono">a judge</span>
            <span className="mono">counterexample</span>
          </div>
          {VERSUS.map((row, i) => (
            <Reveal key={row.label} delay={i * 70} className="versus-row-wrap">
              <div className="versus-row">
                <span className="versus-label">{row.label}</span>
                <span className="versus-old">{row.leetcode}</span>
                <span className="versus-new">{row.here}</span>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="try-section">
        <Reveal>
          <div className="section-title">
            <h2>Try it here, on a submission with a real bug</h2>
            <span>no install, no key, nothing to set up</span>
          </div>
        </Reveal>
        <Reveal delay={80}>
          <TryPanel health={health} />
        </Reveal>
      </section>

      <section id="how">
        <Reveal>
          <div className="section-title">
            <h2>What it does, in order</h2>
            <span>the same pipeline the CLI runs</span>
          </div>
        </Reveal>
        <div className="cols3">
          <Reveal delay={0} className="col">
            <span className="n">01</span>
            <h3>The plan comes from the constraints</h3>
            <p>
              Declared limits decide the shapes: tiny inputs first, then the degenerate sizes, the
              all-equal case, sorted, reverse sorted, and the largest input the oracle can still
              afford. Nothing is typed in by hand, so a new problem gets a sensible plan for free.
            </p>
          </Reveal>
          <Reveal delay={90} className="col">
            <span className="n">02</span>
            <h3>Minimise, don't hand-wave</h3>
            <p>
              The first failing input is rarely the useful one. It is shrunk greedily while the
              disagreement survives, and every candidate is re-checked against the oracle, so the
              input you get back is the smallest one that still proves the bug.
            </p>
          </Reveal>
          <Reveal delay={180} className="col">
            <span className="n">03</span>
            <h3>Timing is a separate verdict</h3>
            <p>
              A correct solution can still be too slow. After the search finds nothing, the
              solution runs alone at growing sizes and the growth is fitted. The report says
              measured or predicted, and never calls a timing verdict a wrong answer.
            </p>
          </Reveal>
        </div>
      </section>

      <section>
        <Reveal>
          <div className="section-title">
            <h2>The submission runs unmodified</h2>
            <span>class Solution, no main</span>
          </div>
        </Reveal>
        <div className="cols3">
          <Reveal className="col" delay={0}>
            <h3>It writes the wrapper, not you</h3>
            <p>
              A LeetCode submission is a bare class with one method. The tool reads the signature,
              maps each parameter onto the problem's input format, and generates the wrapper. If
              the signature cannot be matched it refuses by name instead of guessing.
            </p>
          </Reveal>
          <Reveal className="col" delay={90}>
            <h3>One pipeline, two front doors</h3>
            <p>
              This site calls the same Python the command line calls. The report text you can open
              under every result is the CLI's own output, not a second rendering that could drift.
            </p>
          </Reveal>
          <Reveal className="col" delay={180}>
            <h3>Strangers' code runs in a jail</h3>
            <p>
              {health?.execution.ready
                ? `This server runs submissions in ${health.execution.backend}${
                    health.execution.jail
                      ? ": no network, read-only root, memory and pid caps, wall-clock kill."
                      : " with no isolation. That is a development setting, not a deployment."
                  }`
                : "This server has no sandbox, so it refuses to execute anything at all."}
            </p>
          </Reveal>
        </div>
      </section>
    </div>
  );
}
