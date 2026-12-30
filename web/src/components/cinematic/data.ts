// Every number the film states, in one place. All of it is the real output of
// the bundled example: solutions/kth_distinct_class_only.cpp on problem
// kth_distinct, found by shape random_tiny seed 1.
export const HERO = {
  problem: "Kth Distinct String in an Array",
  problemId: "kth_distinct",
  shape: "random_tiny",
  seed: 1,
  candidates: 1700,
  survivors: 14,
  input: "2 1 qszd tioc",
  expected: "qszd",
  got: "tioc",
  firstDiff: 1,
  tokensBefore: 6,
  tokensAfter: 4,
  evaluations: 12,
  verdict: "WRONG ANSWER",
  version: "1.2.0",
} as const;

export type CalloutId = "input" | "expected" | "diff" | "minimised" | "verdict";

export interface CalloutSpec {
  id: CalloutId;
  // where the panel sits, in fractions of the hero box, and which edge the
  // leader line leaves from
  slot: { x: number; y: number };
  side: "left" | "right";
  label: string;
  value: string;
  tone?: "accent" | "fail" | "dim";
  // when the panel snaps in, seconds
  at: number;
}

export const CALLOUTS: CalloutSpec[] = [
  { id: "input",     slot: { x: 0.042, y: 0.225 }, side: "right", label: "SMALLEST INPUT",  value: HERO.input,        tone: "accent", at: 11.45 },
  { id: "diff",      slot: { x: 0.058, y: 0.33 }, side: "right", label: "FIRST DIFFERENCE", value: `character ${HERO.firstDiff}`, tone: "dim", at: 11.95 },
  { id: "expected",  slot: { x: 0.742, y: 0.215 }, side: "left",  label: "EXPECTED / GOT",  value: `${HERO.expected} / ${HERO.got}`, tone: "fail", at: 12.35 },
  { id: "minimised", slot: { x: 0.768, y: 0.335 }, side: "left",  label: "MINIMISED",       value: `${HERO.tokensBefore} tokens → ${HERO.tokensAfter}`, tone: "accent", at: 12.75 },
  { id: "verdict",   slot: { x: 0.042, y: 0.435 }, side: "right", label: "VERDICT",         value: HERO.verdict,      tone: "fail", at: 13.2 },
];
