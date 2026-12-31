import { useEffect, useState } from "react";
import { api } from "./api";
import type { Health } from "./types";
import Landing from "./components/Landing";
import Workbench from "./components/Workbench";
import Share from "./components/Share";

export function navigate(to: string) {
  window.history.pushState({}, "", to);
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo(0, 0);
}

function usePathname() {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  return path;
}

function SandboxPill({ health }: { health: Health | null }) {
  if (!health) {
    return (
      <span className="pill">
        <span className="dot" /> checking sandbox
      </span>
    );
  }
  const exec = health.execution;
  const tone = !exec.ready ? "bad" : exec.jail ? "ok" : "warn";
  const label = !exec.ready
    ? "execution refused"
    : exec.jail
      ? `sandbox: ${exec.backend}`
      : "sandbox: none";
  return (
    <span className="pill" title={exec.ready ? exec.backend ?? "" : exec.reasons.join(" ")}>
      <span className={`dot ${tone}`} /> {label}
    </span>
  );
}

export default function App() {
  const path = usePathname();
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    let alive = true;
    api.health().then((h) => alive && setHealth(h)).catch(() => alive && setHealth(null));
    return () => {
      alive = false;
    };
  }, []);

  const shareMatch = path.match(/^\/r\/([A-Za-z0-9]+)\/?$/);
  const view = shareMatch ? "share" : path.startsWith("/workbench") ? "workbench" : "landing";

  useEffect(() => {
    const isLanding = view === "landing";
    document.documentElement.classList.toggle("landing-route", isLanding);
    document.body.classList.toggle("landing-route", isLanding);
  }, [view]);

  return (
    <div className={`shell ${view === "landing" ? "landing-shell" : ""}`}>
      <div className="topbar">
        <a className="brand" href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }}>
          <span className="glyph">&#9608;</span>
          <span>counterexample</span>
          <span className="ver">v{health?.version ?? "1.2"}</span>
        </a>
        <nav className="topnav">
          <a
            href="/workbench"
            className={view === "workbench" ? "active" : ""}
            onClick={(e) => { e.preventDefault(); navigate("/workbench"); }}
          >
            Workbench
          </a>
          <a href="/#how" onClick={(e) => { e.preventDefault(); navigate("/"); setTimeout(() => document.getElementById("how")?.scrollIntoView({ behavior: "smooth" }), 60); }}>
            How it works
          </a>
          <a href="/api/docs" target="_blank" rel="noreferrer">API</a>
        </nav>
        <div className="topright">
          <SandboxPill health={health} />
          <a
            className="btn primary sm"
            href="/workbench"
            onClick={(e) => { e.preventDefault(); navigate("/workbench"); }}
          >
            Open workbench
          </a>
        </div>
      </div>

      {view === "landing" && <Landing health={health} />}
      {view === "workbench" && <Workbench health={health} />}
      {view === "share" && shareMatch && <Share slug={shareMatch[1]} />}
    </div>
  );
}
