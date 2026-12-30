import { useRef } from "react";

// A plain textarea with a line-number gutter: no editor dependency, no build
// step, and it accepts a paste exactly as it came out of LeetCode.
export default function CodeEditor({
  value,
  onChange,
}: {
  value: string;
  onChange: (next: string) => void;
}) {
  const gutter = useRef<HTMLDivElement>(null);
  const lines = Math.max(value.split("\n").length, 1);

  return (
    <div className="editor-wrap">
      <div className="gutter" ref={gutter}>
        {Array.from({ length: lines }, (_, i) => (
          <div key={i}>{i + 1}</div>
        ))}
      </div>
      <textarea
        className="editor"
        value={value}
        spellCheck={false}
        placeholder={"// paste the class Solution you submitted\n// no main() needed: the tool writes the wrapper"}
        onChange={(e) => onChange(e.target.value)}
        onScroll={(e) => {
          if (gutter.current) gutter.current.scrollTop = e.currentTarget.scrollTop;
        }}
        onKeyDown={(e) => {
          if (e.key !== "Tab") return;
          e.preventDefault();
          const el = e.currentTarget;
          const start = el.selectionStart;
          const end = el.selectionEnd;
          const next = `${value.slice(0, start)}    ${value.slice(end)}`;
          onChange(next);
          requestAnimationFrame(() => {
            el.selectionStart = el.selectionEnd = start + 4;
          });
        }}
      />
    </div>
  );
}
