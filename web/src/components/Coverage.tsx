import type { Detail } from "../types";

/**
 * What the suite could not express, in the pass verdict itself.
 *
 * The generator samples the sizes it chose; the statement declares a maximum. Where the
 * declared-bound inputs or the answer-preserving rewrites could not be built, the pass has
 * to say so next to itself, because "no counterexample found" over a suite that never went
 * there is a narrower claim than it looks.
 */
export function coverageSentence(d: Detail): string | null {
  const built = d.bounds?.tried ?? 0;
  const skipped = d.bounds?.skipped ?? [];
  const rewrites = d.adversarial?.tried ?? 0;
  const rewritesSkipped = d.adversarial?.skipped ?? [];
  if (built === 0 && skipped.length === 0 && rewrites === 0 && rewritesSkipped.length === 0) {
    return null;
  }
  const bounds =
    skipped.length === 0
      ? `${built} inputs built at the declared bounds, every declared maximum among them`
      : built === 0
        ? `none of the declared-bound inputs could be built, so nothing here tests the sizes the statement declares (${skipped
            .slice(0, 2)
            .map((s) => `${s.input}: ${s.why}`)
            .join("; ")}${skipped.length > 2 ? `; and ${skipped.length - 2} more` : ""})`
        : `${built} inputs built at the declared bounds, ${skipped.length} the layout could not express`;
  const rewrite =
    rewritesSkipped.length > 0
      ? `${rewrites} answer-preserving rewrites tried, ${rewritesSkipped.length} skipped`
      : rewrites > 0
        ? `${rewrites} answer-preserving rewrites, none skipped`
        : "no answer-preserving rewrite ran - this layout has none that keeps the answer";
  return `${bounds}; ${rewrite}.`;
}

export default function Coverage({ detail }: { detail: Detail }) {
  const sentence = coverageSentence(detail);
  if (!sentence) return null;
  return (
    <div className="explain">
      <div className="h">what this suite could not express</div>
      <div>{sentence}</div>
    </div>
  );
}
