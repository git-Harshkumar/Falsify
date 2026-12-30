import type { Health } from "../types";
import { navigate } from "../App";

// This is the real output of the CLI on solutions/kth_distinct_class_only.cpp,
// a real LeetCode submission: class only, no main, nothing added by hand.
const PROOF = {
  verdict: "WRONG ANSWER",
  found: "shape random_tiny, seed 1",
  minimised: "6 tokens -> 4 tokens in 12 oracle-checked evaluations",
  input: "2 1 qszd tioc",
  expected: "qszd",
  got: "tioc",
  wrapper: "no main() in the file - generated a wrapper around Solution::kthDistinct",
};

export default function Landing({ health }: { health: Health | null }) {
  return (
    <div className="landing">
      <section className="hero">
        <div>
          <div className="eyebrow">counterexample finder</div>
          <h1>
            Find the input
            <br />
            that breaks
            <br />
            the <em>solution</em>.
          </h1>
          <p className="lede">
            Paste the class you submitted. The tool derives a search plan from the
            problem's limits, hunts for a test it fails, then <b>minimises</b> that test
            until nothing smaller still fails. Every test is checked against a
            brute-force oracle, so the accusation comes with proof.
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
        </div>

        <div className="proof" aria-label="a real result">
          <div className="proof-head">
            <span>real run &middot; Kth Distinct String in an Array</span>
            <span className="mono">kth_distinct</span>
          </div>
          <div className="proof-body">
            <div className="verdict-line">
              <span className="v">{PROOF.verdict}</span>
              <span className="why">found by {PROOF.found}</span>
            </div>
            <div className="mini-line">{PROOF.minimised}</div>
            <div className="input-label">smallest input that still breaks it</div>
            <pre className="codeblock">{PROOF.input}</pre>
            <div className="io">
              <div>
                <div className="label">expected</div>
                <div className="val exp mono">{PROOF.expected}</div>
              </div>
              <div>
                <div className="label">got</div>
                <div className="val got mono">{PROOF.got}</div>
              </div>
            </div>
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
      </section>

      <section id="how">
        <div className="section-title">
          <h2>What it does, in order</h2>
          <span>the same pipeline the CLI runs</span>
        </div>
        <div className="cols3">
          <div className="col">
            <span className="n">01</span>
            <h3>The plan comes from the constraints</h3>
            <p>
              Declared limits decide the shapes: tiny inputs first, then the degenerate
              sizes, the all-equal case, sorted, reverse sorted, and the largest input the
              oracle can still afford. Nothing is typed in by hand, so a new problem gets a
              sensible plan for free.
            </p>
          </div>
          <div className="col">
            <span className="n">02</span>
            <h3>Minimise, don't hand-wave</h3>
            <p>
              The first failing input is rarely the useful one. It is shrunk greedily while
              the disagreement survives, and every candidate is re-checked against the
              oracle, so the input you get back is the smallest one that still proves the
              bug.
            </p>
          </div>
          <div className="col">
            <span className="n">03</span>
            <h3>Timing is a separate verdict</h3>
            <p>
              A correct solution can still be too slow. After the search finds nothing, the
              solution runs alone at growing sizes and the growth is fitted. The report says
              measured or predicted, and never calls a timing verdict a wrong answer.
            </p>
          </div>
        </div>
      </section>

      <section>
        <div className="section-title">
          <h2>The submission runs unmodified</h2>
          <span>class Solution, no main</span>
        </div>
        <div className="cols3">
          <div className="col">
            <h3>It writes the wrapper, not you</h3>
            <p>
              A LeetCode submission is a bare class with one method. The tool reads the
              signature, maps each parameter onto the problem's input format, and generates
              the wrapper. If the signature cannot be matched it refuses by name instead of
              guessing.
            </p>
          </div>
          <div className="col">
            <h3>One pipeline, two front doors</h3>
            <p>
              This site calls the same Python the command line calls. The report text you
              can open under every result is the CLI's own output, not a second rendering
              that could drift.
            </p>
          </div>
          <div className="col">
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
          </div>
        </div>
      </section>
    </div>
  );
}
