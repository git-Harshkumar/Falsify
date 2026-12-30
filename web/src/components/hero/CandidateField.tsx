import { useEffect, useRef, useState, type CSSProperties } from "react";
import { createField, FIELD_TIMELINE, type FieldHandle } from "./field";

// The band at the top of the proof card. The WebGL canvas is the picture; the
// readout around it is plain DOM so the numbers stay crisp and selectable, and
// it is updated from the render loop directly - never through React state, so a
// 60 Hz animation does not re-render the page.
export default function CandidateField({
  total,
  input,
}: {
  total?: number;
  input: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const count = useRef<HTMLSpanElement>(null);
  const ring = useRef<HTMLDivElement>(null);
  const stateEl = useRef<HTMLSpanElement>(null);
  const [phase, setPhase] = useState<"boot" | "live" | "flat">("boot");
  const [locked, setLocked] = useState(false);

  useEffect(() => {
    const canvasEl = canvas.current;
    const boxEl = box.current;
    if (!canvasEl || !boxEl) return;

    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let lastPhase = "";
    let lastCount = -1;

    const field: FieldHandle | null = createField(canvasEl, {
      total,
      still,
      onFrame: (s) => {
        if (count.current && s.remaining !== lastCount) {
          lastCount = s.remaining;
          count.current.textContent = s.remaining.toLocaleString("en-US");
        }
        const next = s.locked ? "locked" : s.t > FIELD_TIMELINE.T_CONVERGE ? "narrowing" : "searching";
        if (stateEl.current && next !== lastPhase) {
          lastPhase = next;
          stateEl.current.textContent = next;
          setLocked(s.locked);
        }
        if (ring.current) {
          const on = s.locked;
          ring.current.style.transform = `translate(${Math.round(s.lockX)}px, ${Math.round(s.lockY)}px)`;
          ring.current.style.opacity = on ? "1" : "0";
        }
      },
    });

    if (!field) {
      setPhase("flat");
      return;
    }
    setPhase("live");

    // animate only while the band is on screen and the tab is visible
    let visible = true;
    let hidden = document.hidden;
    const sync = () => {
      if (visible && !hidden && !still) field.resume();
      else field.pause();
    };

    const io = new IntersectionObserver(
      (entries) => {
        visible = entries[0]?.isIntersecting ?? true;
        sync();
      },
      { threshold: 0.05 },
    );
    io.observe(boxEl);

    const onVisibility = () => {
      hidden = document.hidden;
      sync();
    };
    document.addEventListener("visibilitychange", onVisibility);

    const onMove = (e: PointerEvent) => {
      const rect = boxEl.getBoundingClientRect();
      field.setPointer(
        ((e.clientX - rect.left) / rect.width - 0.5) * 2,
        ((e.clientY - rect.top) / rect.height - 0.5) * 2,
      );
    };
    const onLeave = () => field.setPointer(0, 0);
    boxEl.addEventListener("pointermove", onMove);
    boxEl.addEventListener("pointerleave", onLeave);

    field.start();

    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
      boxEl.removeEventListener("pointermove", onMove);
      boxEl.removeEventListener("pointerleave", onLeave);
      field.dispose();
    };
  }, [total]);

  return (
    <div className={`field ${phase === "flat" ? "flat" : ""}`} ref={box} aria-hidden="true">
      <canvas className="field-canvas" ref={canvas} />
      {phase === "flat" && (
        <div className="field-static">
          {Array.from({ length: 96 }, (_, i) => (
            <span key={i} style={{ "--i": i } as CSSProperties} />
          ))}
        </div>
      )}
      <div className="field-hud">
        <div className="field-hud-row">
          <span className="field-k">candidates</span>
          <span className="field-count mono" ref={count}>
            {total ?? "1,716"}
          </span>
          <span className="field-arrow">&rarr;</span>
          <span className={`field-one mono ${locked ? "on" : ""}`}>1</span>
        </div>
        <div className="field-hud-row right">
          <span className="field-state mono" ref={stateEl}>
            searching
          </span>
        </div>
      </div>
      <div className="field-lock" ref={ring}>
        <span className="field-lock-tag mono">{input}</span>
      </div>
    </div>
  );
}
