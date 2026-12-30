import { useRef, useState } from "react";

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
const MOD = isMac ? "\u2318" : "Ctrl";

// A plain textarea with a line-number gutter: no editor dependency, no build
// step, and it accepts a paste exactly as it came out of LeetCode. The run
// affordance lives in the corner so the keyboard shortcut is discoverable
// without a toolbar.
export default function CodeEditor({
  value,
  onChange,
  onRun,
  running,
}: {
  value: string;
  onChange: (next: string) => void;
  onRun?: () => void;
  running?: boolean;
}) {
  const gutter = useRef<HTMLDivElement>(null);
  const [focused, setFocused] = useState(false);
  const lines = Math.max(value.split("\n").length, 1);

  return (
    <div className={`editor-wrap ${focused ? "focused" : ""}`}>
      <div className="gutter" ref={gutter} aria-hidden="true">
        {Array.from({ length: lines }, (_, i) => (
          <div key={i}>{i + 1}</div>
        ))}
      </div>
      <textarea
        className="editor"
        value={value}
        spellCheck={false}
        aria-label="your submission"
        placeholder={"// paste the class Solution you submitted\n// no main() needed: the tool writes the wrapper"}
        onChange={(e) => onChange(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        onScroll={(e) => {
          if (gutter.current) gutter.current.scrollTop = e.currentTarget.scrollTop;
        }}
        onKeyDown={(e) => {
          if (e.key === "Tab") {
            e.preventDefault();
            const el = e.currentTarget;
            const start = el.selectionStart;
            const end = el.selectionEnd;
            const next = `${value.slice(0, start)}    ${value.slice(end)}`;
            onChange(next);
            requestAnimationFrame(() => {
              el.selectionStart = el.selectionEnd = start + 4;
            });
            return;
          }
          if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
            e.preventDefault();
            onRun?.();
          }
        }}
      />
      <button
        className={`editor-run ${running ? "busy" : ""}`}
        type="button"
        onClick={onRun}
        disabled={running || !value.trim()}
        tabIndex={-1}
        aria-label="run this submission"
      >
        {running ? (
          <>
            <span className="spin" /> running
          </>
        ) : (
          <>
            <span className="mono">{MOD}&#8629;</span> run
          </>
        )}
      </button>
    </div>
  );
}
