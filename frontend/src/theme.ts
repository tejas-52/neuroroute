// Reference categorical palette (validated, fixed order, never cycled). Colour follows the entity.
export const ROLE_COLOR: Record<string, string> = {
  t1: "#257de0", t2: "#f47230", t3: "#00b894", code: "#f2a600", verifier: "#6a4ce2", None: "#9c9c9c", null: "#9c9c9c",
};
export const ROLE_LABEL: Record<string, string> = {
  t1: "t1 small", t2: "t2 medium", t3: "t3 large", code: "code", verifier: "verifier", None: "none", null: "none",
};
export const ROLE_ORDER = ["t1", "code", "t2", "t3", "verifier", "None"];
export const VARIANT_COLOR: Record<string, string> = {
  fixed: "#257de0", adaptive: "#f47230", adaptive_untuned: "#00b894", adaptive_learned: "#6a4ce2",
};
export const VARIANT_LABEL: Record<string, string> = {
  fixed: "A: fixed pipeline", adaptive: "B: NeuroRoute", adaptive_untuned: "B: untuned rules", adaptive_learned: "B: learned router",
};
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
export const INK = "#191919";
export const INK2 = "#666666";
export const GRID = "#e6e6e6";
export const STATUS_COLOR: Record<string, string> = {
  ok: "#0aac23", low_confidence: "#fbb315", budget_exhausted: "#f18a59", error: "#dc3c3d", not_implemented: "#9c9c9c",
};

export const usd = (x: number | null | undefined, digits = 5) => (x == null ? "–" : `$${x.toFixed(digits)}`);
export const pct = (x: number | null | undefined, digits = 1) => (x == null ? "–" : `${(x * 100).toFixed(digits)}%`);
export const ms = (x: number | null | undefined) => (x == null ? "–" : x >= 1000 ? `${(x / 1000).toFixed(2)} s` : `${x.toFixed(0)} ms`);
export const num = (x: number | null | undefined, digits = 2) => (x == null ? "–" : x.toFixed(digits));
