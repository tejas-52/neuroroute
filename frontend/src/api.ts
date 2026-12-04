import type { AppConfig, Benchmark, DeskDoc, DeskDocChunks, DeskId, DeskInfo, DeskMe, Metrics, QueryResponse, TraceRow } from "./types";

async function get<T>(path: string, headers?: Record<string, string>): Promise<T> {
  const r = await fetch(path, { headers });
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
  return r.json() as Promise<T>;
}

export const api = {
  config: () => get<AppConfig>("/api/config"),
  health: () => get<{ provider_mode: string; fallback_reasons: string[] }>("/api/health"),
  metrics: () => get<Metrics>("/api/metrics"),
  traces: (limit = 100) => get<TraceRow[]>(`/api/traces?limit=${limit}`),
  trace: (id: string) => get<QueryResponse>(`/api/traces/${encodeURIComponent(id)}`),
  benchmark: () => get<Benchmark>("/api/benchmark/latest"),
  chartUrl: (runId: string, name: string) => `/api/benchmark/${runId}/charts/${name}`,
  async query(body: { query: string; mode: string; budget?: { max_usd?: number; max_tokens?: number; max_ms?: number } }): Promise<QueryResponse> {
    const r = await fetch("/api/query", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 300)}`);
    return r.json();
  },
};

// Department desks. The persona header stands in for SSO in this demo.
const who = (persona: string) => ({ "X-NR-Persona": persona });
async function send<T>(method: string, path: string, persona: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method, headers: { "Content-Type": "application/json", ...who(persona) }, body: body ? JSON.stringify(body) : undefined });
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
  me: (desk: DeskId, persona: string) => get<DeskMe>(`/api/desks/${desk}/me`, who(persona)),
  docs: (desk: DeskId, persona: string) => get<DeskDoc[]>(`/api/desks/${desk}/documents`, who(persona)),
  doc: (desk: DeskId, persona: string, id: string) => send<DeskDocChunks>("GET", `/api/desks/${desk}/documents/${encodeURIComponent(id)}`, persona),
  ask: (desk: DeskId, persona: string, query: string, mode: "adaptive" | "fixed" = "adaptive") =>
    send<QueryResponse>("POST", `/api/desks/${desk}/ask`, persona, { query, mode }),
  upload: (desk: DeskId, persona: string, body: { filename: string; content_base64: string; title: string; access: string }) =>
    send<DeskDoc>("POST", `/api/desks/${desk}/documents`, persona, body),
  remove: (desk: DeskId, persona: string, id: string) => send<void>("DELETE", `/api/desks/${desk}/documents/${encodeURIComponent(id)}`, persona),
};
