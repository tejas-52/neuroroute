import type { AppConfig, Benchmark, DeskDoc, DeskDocChunks, DeskId, DeskInfo, DeskMe, Metrics, QueryResponse, TraceRow } from "./types";

async function get<T>(path: string, headers?: Record<string, string>): Promise<T> {
  const r = await fetch(path, { headers });
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
  return r.json() as Promise<T>;
}

let cfgPromise: Promise<AppConfig> | null = null;
export const api = {
  config: () => get<AppConfig>("/api/config"),
  /** Config rarely changes; share one request across components. */
  configCached: () => (cfgPromise ??= get<AppConfig>("/api/config").catch((e) => { cfgPromise = null; throw e; })),
  health: () => get<{ provider_mode: string; fallback_reasons: string[] }>("/api/health"),
  metrics: () => get<Metrics>("/api/metrics"),
  traces: (limit = 100) => get<TraceRow[]>(`/api/traces?limit=${limit}`),
  trace: (id: string) => get<QueryResponse>(`/api/traces/${encodeURIComponent(id)}`),
  benchmark: () => get<Benchmark>("/api/benchmark/latest"),
  chartUrl: (runId: string, name: string) => `/api/benchmark/${runId}/charts/${name}`,
  async query(body: { query: string; mode: string; budget?: { max_usd?: number; max_tokens?: number; max_ms?: number } }): Promise<QueryResponse> {
    const csrf = decodeURIComponent(document.cookie.match(/(?:^|; )shr_csrf=([^;]+)/)?.[1] ?? "");
    const r = await fetch("/api/query", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 300)}`);
    return r.json();
  },
};

// Department desks. The persona header stands in for SSO in this demo. When the server sets
// NR_PERSONA_SECRET, a persona needs a signed token: we ask once for the demo passcode and keep the token.
const tokens: Record<string, string> = JSON.parse(sessionStorage.getItem("nr-persona-tokens") ?? "{}");
const who = (persona: string) => ({ "X-NR-Persona": tokens[persona] ?? persona });
async function signIn(persona: string): Promise<boolean> {
  const passcode = window.prompt(`Demo passcode for ${persona}`) ?? "";
  if (!passcode) return false;
  const r = await fetch("/api/desks/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ persona, passcode }) });
  if (!r.ok) return false;
  tokens[persona] = (await r.json()).token;
  sessionStorage.setItem("nr-persona-tokens", JSON.stringify(tokens));
  return true;
}
async function deskFetch(method: string, path: string, persona: string, body?: unknown): Promise<Response> {
  const go = () => fetch(path, { method, headers: { "Content-Type": "application/json", ...who(persona) }, body: body ? JSON.stringify(body) : undefined });
  let r = await go();
  if (r.status === 401 && (await r.clone().text()).includes("sign in") && (await signIn(persona))) r = await go();
  return r;
}
async function send<T>(method: string, path: string, persona: string, body?: unknown): Promise<T> {
  const r = await deskFetch(method, path, persona, body);
  if (!r.ok) {
    const t = await r.text();
    let msg = t;
    try { msg = JSON.parse(t).detail ?? t; } catch { /* plain text */ }
    throw new Error(`${r.status}: ${String(msg).slice(0, 300)}`);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}
export const desks = {
  all: () => get<Record<DeskId, DeskInfo>>("/api/desks"),
  me: (desk: DeskId, persona: string) => send<DeskMe>("GET", `/api/desks/${desk}/me`, persona),
  docs: (desk: DeskId, persona: string) => send<DeskDoc[]>("GET", `/api/desks/${desk}/documents`, persona),
  doc: (desk: DeskId, persona: string, id: string) => send<DeskDocChunks>("GET", `/api/desks/${desk}/documents/${encodeURIComponent(id)}`, persona),
  ask: (desk: DeskId, persona: string, query: string, mode: "adaptive" | "fixed" = "adaptive") =>
    send<QueryResponse>("POST", `/api/desks/${desk}/ask`, persona, { query, mode }),
  upload: (desk: DeskId, persona: string, body: { filename: string; content_base64: string; title: string; access: string }) =>
    send<DeskDoc>("POST", `/api/desks/${desk}/documents`, persona, body),
  remove: (desk: DeskId, persona: string, id: string) => send<void>("DELETE", `/api/desks/${desk}/documents/${encodeURIComponent(id)}`, persona),
};
