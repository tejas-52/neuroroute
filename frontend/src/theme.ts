// Reference categorical palette (validated, fixed order, never cycled). Colour follows the entity.
export const ROLE_COLOR: Record<string, string> = {
  t1: "#257de0", t2: "#f47230", t3: "#00b894", code: "#f2a600", verifier: "#6a4ce2", None: "#9c9c9c", null: "#9c9c9c",
};
export const ROLE_LABEL: Record<string, string> = {
  t1: "Small model", t2: "Medium model", t3: "Large model", code: "Code model", verifier: "Checker model", None: "none", null: "none",
};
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
  fixed: "#257de0", adaptive: "#f47230", adaptive_untuned: "#00b894", adaptive_learned: "#6a4ce2",
};
export const VARIANT_LABEL: Record<string, string> = {
  fixed: "Fixed pipeline (always largest)", adaptive: "NeuroRoute", adaptive_untuned: "NeuroRoute, untuned rules", adaptive_learned: "NeuroRoute, learned router",
};
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
export const INK = "#191919";
export const INK2 = "#666666";
export const GRID = "#e6e6e6";
export const STATUS_COLOR: Record<string, string> = {
  ok: "#0aac23", low_confidence: "#fbb315", budget_exhausted: "#f18a59", error: "#dc3c3d", not_implemented: "#9c9c9c",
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
