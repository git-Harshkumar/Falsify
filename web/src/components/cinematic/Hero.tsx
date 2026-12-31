import { navigate } from "../../App";
import PlateScene from "./PlateScene";
import "./hero.css";

function ShortcutStack({ className }: { className: string }) {
  return (
    <div className={className} aria-label="counterexample shortcuts">
      <a className="sbtn liquid-glass" href="#grid" aria-label="See the search, minimise and verify examples" title="Examples"><svg><use href="#search" /></svg></a>
      <a className="sbtn liquid-glass" href="#about" aria-label="Read how counterexample works" title="How it works"><svg><use href="#reduce" /></svg></a>
      <a className="sbtn liquid-glass" href="/workbench" onClick={(e) => { e.preventDefault(); navigate("/workbench"); }} aria-label="Open the counterexample workbench" title="Open the workbench"><svg><use href="#terminal" /></svg></a>
    </div>
  );
}

export default function CinematicHero() {
  return (
    <>
      <svg className="icon-defs" aria-hidden="true" focusable="false">
        <symbol id="search" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="10.8" cy="10.8" r="6.5" /><path d="m16 16 4.2 4.2" /><path d="M8.2 10.8h5.2M10.8 8.2v5.2" /></symbol>
        <symbol id="reduce" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M4 5h16M7 10h10M9 15h6M11 20h2" /><path d="m18 13 2 2 2-2" /></symbol>
        <symbol id="terminal" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m7 8-4 4 4 4M13 16l4-8" /><path d="M3 4h18v16H3z" /></symbol>
        <symbol id="arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14M13 5l7 7-7 7" /></symbol>
      </svg>
      <section id="top" className="hero" aria-label="counterexample finds the smallest input that breaks a solution">
        <PlateScene
          className="hero-scene"
          src="/media/falsify-hero-world.jpg"
          mobileSrc="/media/falsify-hero-mobile.jpg"
          focus="center 52%"
          subject="53% 60%"
          glow="rgba(255,120,180,.3)"
          alt="An astronaut standing in a coral garden on a pink planet world"
        />
        <div className="hero-shade" aria-hidden="true" />
        <div className="wrap">
          <header>
            <a className="logo anton" href="#top">counterexample</a>
            <nav className="liquid-glass" aria-label="Main navigation"><ul>
              <li><a className="anton" href="#top">Home</a></li>
              <li><a className="anton" href="#try">Try it</a></li>
              <li><a className="anton" href="#grid">Steps</a></li>
              <li><a className="anton" href="#versus">Compare</a></li>
              <li><a className="anton" href="/workbench" onClick={(e) => { e.preventDefault(); navigate("/workbench"); }}>Workbench</a></li>
            </ul></nav>
          </header>
          <div className="hero-content">
            <h1 className="h1 anton">
              Find the input<br />that breaks<br />your solution
              <span className="accent cond">prove it wrong</span>
            </h1>
            <div className="socials-m"><ShortcutStack className="shortcut-inner" /></div>
          </div>
          <ShortcutStack className="socials-d" />
        </div>
      </section>
    </>
  );
}
