// Colour follows meaning. Model size is ordinal (small -> large), so the three sizes share one
// slate-blue ramp that gets brighter with size; code and checker models get their own muted hues.
// The saturated accent blue is reserved for interaction and for "NeuroRoute" in comparisons.
// Every colour is a CSS variable, so the light and dark themes swap them without re-rendering.
const v = (name: string) => `var(--color-${name})`;
/** Mix a colour (hex or var) with transparency: alpha(WARN, 60) = 60% WARN. */
export const alpha = (c: string, pct: number) => `color-mix(in srgb, ${c} ${pct}%, transparent)`;
export const ROLE_COLOR: Record<string, string> = {
  t1: v("r-t1"), t2: v("r-t2"), t3: v("r-t3"), code: v("r-code"), verifier: v("violet"), vision: v("good"), audio: v("warn"), None: v("r-none"), null: v("r-none"),
};
export const ROLE_LABEL: Record<string, string> = {
  t1: "Small model", t2: "Medium model", t3: "Large model", code: "Code model", verifier: "Checker model", vision: "Vision model", audio: "Speech-to-text", None: "none", null: "none",
};
/** Short name for tight spaces (graph nodes, chips). */
export const ROLE_SHORT: Record<string, string> = { t1: "Small", t2: "Medium", t3: "Large", code: "Code", verifier: "Checker", vision: "Vision", audio: "Speech" };
/** One-line plain-language description of each model role, for tooltips and legends. */
export const ROLE_HINT: Record<string, string> = {
  t1: "fastest and cheapest; handles simple questions",
  t2: "mid-sized; handles most questions",
  t3: "most capable and most expensive; for hard questions",
  code: "specialised for writing and testing code",
  verifier: "a second model that double-checks an answer",
  vision: "reads attached images and transcribes their text",
  audio: "turns speech into text before routing",
};
export const ROLE_ORDER = ["audio", "vision", "t1", "code", "t2", "t3", "verifier", "None"];
export const VARIANT_COLOR: Record<string, string> = {
  fixed: v("fixed"), adaptive: v("s1"), adaptive_untuned: v("r-code"), adaptive_learned: v("violet"),
};
export const VARIANT_LABEL: Record<string, string> = {
  fixed: "Fixed pipeline (always largest)", adaptive: "NeuroRoute", adaptive_untuned: "NeuroRoute, untuned rules", adaptive_learned: "NeuroRoute, learned router",
};
export const VARIANT_SHORT: Record<string, string> = { fixed: "Fixed", adaptive: "NeuroRoute", adaptive_untuned: "Untuned", adaptive_learned: "Learned" };
export const SERIES = [v("s1"), v("r-t2"), v("r-code"), v("violet"), v("warn"), v("fixed")];
export const ACCENT = v("s1");
export const INK = v("ink");
export const INK2 = v("ink2");
export const INK3 = v("ink3");
export const GRID = v("grid");
export const LINE = v("line");
export const GOOD = v("good");
export const WARN = v("warn");
export const CRIT = v("crit");
export const PANEL = v("panel");
export const MUTE = v("mute");
export const GHOST = v("ghost");
export const EDGE = v("edge");
export const ESC_DIM = v("esc-dim");
export const NODE = v("node");
export const NODE_PENDING = v("node-pending");
export const FLOW = v("flow");
export const FIXED = v("fixed");
export const STATUS_COLOR: Record<string, string> = {
  ok: GOOD, low_confidence: WARN, budget_exhausted: WARN, error: CRIT, not_implemented: FIXED,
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
