import type { Attempt, Shape } from "../types";

// The search plan, drawn as something that is happening: a shape runs, its
// tests fill in one at a time, and the moment one fails the row stops being a
// row and becomes the answer.

export default function PlanRows({
  shapes,
  attempts,
  active,
  running,
}: {
  shapes: Shape[];
  attempts: Attempt[];
  active: string | null;
  running: boolean;
}) {
  return (
    <div className="plan">
      {shapes.map((shape, i) => {
        const marks = attempts.filter((a) => a.shape === shape.name);
        const failed = marks.some((a) => a.status === "fail");
        const done = marks.length >= shape.seeds.length;
        const isActive = active === shape.name && running;
        const cls = failed ? "failed" : isActive ? "active" : done ? "done" : "";
        return (
          <div className={`plan-row ${cls}`} key={shape.name}>
            <span className="plan-idx mono">{String(i + 1).padStart(2, "0")}</span>
            <span className="plan-name">
              <span className="nm mono">{shape.name}</span>
              <span className="why">{shape.why}</span>
            </span>
            <span className="plan-marks" aria-hidden="true">
              {shape.seeds.map((_, si) => {
                const a = marks[si];
                return (
                  <span key={si} className={`mk ${a ? a.status : ""} ${isActive && si === marks.length ? "live" : ""}`} />
                );
              })}
            </span>
            <span className="plan-count mono">
              {failed ? "FAIL" : `${marks.length}/${shape.seeds.length}`}
            </span>
          </div>
        );
      })}
    </div>
  );
}
