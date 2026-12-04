// Colour follows meaning. Model size is ordinal (small -> large), so the three sizes share one
// slate-blue ramp that gets brighter with size; code and checker models get their own muted hues.
// The saturated accent blue is reserved for interaction and for "NeuroRoute" in comparisons.
export const ROLE_COLOR: Record<string, string> = {
  t1: "#5A7BA3", t2: "#8CA6C9", t3: "#C6D5EA", code: "#5FA89E", verifier: "#A38BC9", None: "#4B5563", null: "#4B5563",
};
export const ROLE_LABEL: Record<string, string> = {
  t1: "Small model", t2: "Medium model", t3: "Large model", code: "Code model", verifier: "Checker model", None: "none", null: "none",
};
/** Short name for tight spaces (graph nodes, chips). */
export const ROLE_SHORT: Record<string, string> = { t1: "Small", t2: "Medium", t3: "Large", code: "Code", verifier: "Checker" };
/** One-line plain-language description of each model role, for tooltips and legends. */
export const ROLE_HINT: Record<string, string> = {
  t1: "fastest and cheapest; handles simple questions",
  t2: "mid-sized; handles most questions",
  t3: "most capable and most expensive; for hard questions",
  code: "specialised for writing and testing code",
  verifier: "a second model that double-checks an answer",
};
export const ROLE_ORDER = ["t1", "code", "t2", "t3", "verifier", "None"];
export const VARIANT_COLOR: Record<string, string> = {
  fixed: "#6B7685", adaptive: "#4F8CFF", adaptive_untuned: "#5FA89E", adaptive_learned: "#A38BC9",
};
export const VARIANT_LABEL: Record<string, string> = {
  fixed: "Fixed pipeline (always largest)", adaptive: "NeuroRoute", adaptive_untuned: "NeuroRoute, untuned rules", adaptive_learned: "NeuroRoute, learned router",
};
export const VARIANT_SHORT: Record<string, string> = { fixed: "Fixed", adaptive: "NeuroRoute", adaptive_untuned: "Untuned", adaptive_learned: "Learned" };
export const SERIES = ["#4F8CFF", "#8CA6C9", "#5FA89E", "#A38BC9", "#D99A36", "#6B7685"];
export const ACCENT = "#4F8CFF";
export const INK = "#E8EDF4";
export const INK2 = "#929EAD";
export const INK3 = "#6F7B8B";
export const GRID = "#1F2833";
export const LINE = "#27313D";
export const GOOD = "#22A06B";
export const WARN = "#D99A36";
export const CRIT = "#E15B64";
export const STATUS_COLOR: Record<string, string> = {
  ok: GOOD, low_confidence: WARN, budget_exhausted: WARN, error: CRIT, not_implemented: "#6B7685",
};

/** Plain-language names for answer statuses. */
export const STATUS_LABEL: Record<string, string> = {
  ok: "Answered", low_confidence: "Not sure", budget_exhausted: "Hit spending cap", error: "Failed", not_implemented: "Not supported",
};
/** Confidence score (0-1) in words. */
export const confWord = (c: number | null | undefined) =>
  c == null ? "unknown" : c >= 0.85 ? "high" : c >= 0.55 ? "medium" : "low";

export const usd = (x: number | null | undefined, digits = 5) => (x == null ? "–" : `$${x.toFixed(digits)}`);
export const pct = (x: number | null | undefined, digits = 1) => (x == null ? "–" : `${(x * 100).toFixed(digits)}%`);
export const ms = (x: number | null | undefined) => (x == null ? "–" : x >= 1000 ? `${(x / 1000).toFixed(2)} s` : `${x.toFixed(0)} ms`);
export const num = (x: number | null | undefined, digits = 2) => (x == null ? "–" : x.toFixed(digits));

/** What data a question needed, in words. */
export const DATA_NEED_LABEL: Record<string, string> = {
  sql: "company records", rag: "company documents", both: "records and documents", none: "no company data",
};
/** What the confidence check decided, in words. */
export const ACTION_LABEL: Record<string, string> = {
  accept: "accepted", verify: "double-checked", escalate: "passed to a bigger model", stop: "stopped (limit reached)",
};
/** Labelled difficulty tiers of the test set, in words. */
export const TIER_LABEL: Record<string, string> = { "1": "easy", "2": "medium", "3": "hard", "4": "multi-step" };

/** Compact counts: 950, 12.4k, 3.1M. */
export const compact = (x: number | null | undefined) =>
  x == null ? "–" : Math.abs(x) >= 1e6 ? `${(x / 1e6).toFixed(1)}M` : Math.abs(x) >= 1e4 ? `${(x / 1e3).toFixed(1)}k` : Math.round(x).toLocaleString("en-US");
/** USD with enough significant digits for sub-cent values. */
export const usdAuto = (x: number | null | undefined) => {
  if (x == null) return "–";
  const a = Math.abs(x);
  return a === 0 ? "$0" : a >= 1 ? `$${x.toFixed(2)}` : a >= 0.01 ? `$${x.toFixed(4)}` : a >= 0.0001 ? `$${x.toFixed(5)}` : `$${x.toFixed(6)}`;
};
/** Signed percentage change, e.g. "−78%" / "+12%". */
export const signedPct = (x: number | null | undefined, digits = 0) =>
  x == null ? "–" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(digits)}%`;
