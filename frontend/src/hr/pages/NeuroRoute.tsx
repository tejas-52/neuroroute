// NeuroRoute live: the showcase of the AI engine behind every HR feature. A request enters on the left, NeuroRoute
// (the circle) classifies it, scores its complexity, picks the smallest model that should cope, checks its confidence and
// escalates to a larger model only when the check is weak. Every step shown is read from a recorded trace (a replay of a
// real run in this organisation) or from a run started on this page. Nothing here is a canned animation.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { StackedShare } from "../../components/charts";
import ExecutionGraph from "../../components/ExecutionGraph";
import { Icon } from "../../components/icons";
import { Badge, Button, CountText, Segmented, SimBanner } from "../../components/ui";
import { ROLE_COLOR, ROLE_HINT, ROLE_SHORT, alpha, ms, usdAuto } from "../../theme";
import type { QueryResponse } from "../../types";
import { http, qs, V1 } from "../api";
import { clean } from "../ai";
import { Check, ErrorState, Loading, Panel, SampleBadge, Select, SimpleTable, TextArea, fmtDateTime, toast, useAction, useApi, useMe } from "../kit";
import { go, useRoute } from "../router";

// ---------------------------------------------------------------- server shapes
export type Row = {
  id: number; at: string; feature: string; feature_label: string; question: string; status: string; mode: string;
  complexity: number | null; severity: string | null; drivers: string[]; first_role: string | null; final_role: string | null;
  route: string[]; steps: { role: string; check: boolean }[]; reasons: string[]; decisions: { action: string; confidence: number; reason: string }[];
  escalations: number; confidence: number | null; cost_usd: number; fixed_estimate_usd: number | null; latency_ms: number;
  budget_usd: number | null; budget_ms?: number | null; simulated: boolean;
};
export type Detail = { row: Row; trace: QueryResponse };
export type Overview = {
  days: number; simulated: boolean; provider_mode: string; note: string | null;
  totals: { requests: number; cost_usd: number; fixed_cost_usd: number; saved_usd: number; saved_pct: number | null; escalations: number;
    escalated_requests: number; avg_confidence: number | null; low_confidence: number; avg_latency_ms: number | null };
  measured: { pairs: number; adaptive_usd: number; fixed_usd: number; saved_pct: number | null; adaptive_latency_ms: number | null; fixed_latency_ms: number | null };
  by_severity: ({ severity: string; total: number } & Record<string, number | string>)[];
  by_feature: { feature: string; label: string; requests: number }[];
  first_choice: Record<string, number>;
  models: Record<string, { name: string; tier: number; price_in_per_m: number; price_out_per_m: number }>;
  presets: { label: string; question: string }[];
  judge_script?: { label: string; question: string }[];
  leaderboard?: { role: string; final_answers: number; calls: number; cost_usd: number; cost_share: number | null; avg_confidence: number | null; avg_latency_ms: number | null }[];
  heatmap?: { feature: string; label: string; simple: number; moderate: number; complex: number; total: number; avg_complexity: number | null; large_share: number | null }[];
  thresholds?: { conf_high: number; conf_low: number; tier_t1: number; tier_t2: number } | null;
  first_at?: string | null; last_at?: string | null;
  method: string;
};
export type ReqList = { items: Row[]; total: number; latest_id: number | null };
export type RunOut = { adaptive: Detail; fixed?: Detail };

export const API = `${V1}/ai/showcase`;
export const SEV_LABEL: Record<string, string> = { simple: "Simple", moderate: "Moderate", complex: "Complex" };
export const pct0 = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(x * 100)}%`);
export const reduced = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------- the story of one request
export type Stage = "input" | "classify" | "complexity" | "plan" | "data" | "model" | "check" | "confidence" | "decision" | "answer";
export type Beat = { stage: Stage; title: string; detail: string; role?: string; from?: string; to?: string; tone?: "good" | "warn" | "crit"; checker?: boolean; hold?: number };
export const RING: { key: Stage; label: string }[] = [
  { key: "classify", label: "Classify" }, { key: "complexity", label: "Complexity" }, { key: "plan", label: "Plan" }, { key: "data", label: "Data" },
  { key: "model", label: "Model" }, { key: "check", label: "Check" }, { key: "confidence", label: "Confidence" }, { key: "decision", label: "Decision" },
];
const TASK_WORD: Record<string, string> = { enterprise_data: "company data", factual: "fact lookup", reasoning: "reasoning", math: "calculation", summarization: "summary", document: "document", coding: "code" };
const DATA_WORD: Record<string, string> = { sql: "records", rag: "policy documents", both: "records and policies", none: "no company data" };
const ACTION_WORD: Record<string, string> = { accept: "Accept", verify: "Double-check", escalate: "Escalate", stop: "Stop and flag" };

export function beatsOf(t: QueryResponse): Beat[] {
  const nodes = t.graph?.nodes ?? {};
  const ro = t.routing ?? {};
  const path = ro.executed_path ?? Object.keys(nodes);
  const calls = new Map((t.model_calls ?? []).map((c) => [c.node_id, c]));
  const decisions = new Map((ro.decisions ?? []).map((d) => [d.node_id, d]));
  const out: Beat[] = [{ stage: "input", title: "A question arrives", detail: t.query }];
  let current: string | undefined;
  for (const id of path) {
    const n = nodes[id];
    if (!n) continue;
    const o = (n.output ?? {}) as Record<string, unknown>;
    if (n.kind === "classify") {
      const m = /task=(\w+); data=(\w+)/.exec(String(o.summary ?? ""));
      out.push({ stage: "classify", title: "What kind of question is it?", detail: m ? `Type: ${TASK_WORD[m[1]] ?? m[1].replace(/_/g, " ")}. Needs: ${DATA_WORD[m[2]] ?? m[2]}.` : String(o.summary ?? "Classified") });
    } else if (n.kind === "complexity") {
      const score = Number(o.score ?? t.complexity ?? 0);
      const drivers = ((o.drivers as string[]) ?? ro.drivers ?? []).slice(0, 3).map((d) => d.replace(/\s*\(\+[\d.]+\)/, "").replace(/_/g, " "));
      out.push({ stage: "complexity", title: `Complexity ${score.toFixed(2)}: ${SEV_LABEL[ro.severity ?? ""]?.toLowerCase() ?? "scored"}`, detail: drivers.length ? `Raised by: ${drivers.join(", ")}.` : "Nothing makes it hard." });
      if (t.mode === "fixed") out.push({ stage: "plan", title: "Fixed pipeline: always Large", detail: "No routing: every question goes to the largest model, then a checker, whatever its complexity.", role: "t3" });
      else if (ro.selected_role) {
        out.push({ stage: "plan", title: `Start on the ${ROLE_SHORT[ro.selected_role] ?? ro.selected_role} model`, detail: (ro.reasons ?? []).join("; then ") || ROLE_HINT[ro.selected_role] || "", role: ro.selected_role, tone: (ro.reasons ?? []).some((x) => /budget/.test(x)) ? "warn" : undefined });
      }
    } else if (n.kind === "sql") {
      out.push({ stage: "data", title: "Look up records", detail: o.template === "hr_own_records" ? "Read the asker's own HR records (nobody else's)." : `Ran a ${String(o.template ?? "database")} lookup.` });
    } else if (n.kind === "retrieve") {
      const docs = (o.documents as { id: string }[] | undefined) ?? [];
      out.push({ stage: "data", title: "Search policies", detail: docs.length ? `Found ${docs.length} relevant passages (${[...new Set(docs.map((d) => d.id))].slice(0, 3).join(", ")}).` : "Searched the policy library." });
    } else if (n.kind === "tool") {
      out.push({ stage: "data", title: `Use a tool: ${String(n.params.tool ?? "tool")}`, detail: "Exact work is done by code, not guessed by a model." });
    } else if (n.kind === "model") {
      const role = String(n.params.role ?? calls.get(id)?.role ?? "t1");
      const c = calls.get(id);
      current = role;
      out.push({ stage: "model", title: `${ROLE_SHORT[role] ?? role} model answers`, detail: `${String(n.params.model ?? c?.model_id ?? "")}${c ? ` · ${usdAuto(c.cost_usd)} · ${ms(c.latency_ms)}` : ""}`, role, hold: 1.3 });
    } else if (n.kind === "verify") {
      const c = calls.get(id);
      const role = c?.role ?? String(n.params.role ?? "verifier");
      out.push({ stage: "check", title: `${ROLE_SHORT[role] ?? role} model double-checks`, detail: `Verdict: ${String(o.verdict ?? "done")}${c ? ` · ${usdAuto(c.cost_usd)}` : ""}`, role, checker: true, tone: o.verdict === "FAIL" ? "warn" : undefined, hold: 1.2 });
    } else if (n.kind === "confidence") {
      const d = decisions.get(id);
      const conf = Number(d?.confidence ?? o.confidence ?? 0);
      out.push({ stage: "confidence", title: `Confidence ${conf.toFixed(2)}`, detail: "Agreement, evidence and the checker's verdict, combined into one score." });
      if (d) {
        const tone = d.action === "accept" ? "good" : d.action === "verify" ? undefined : "warn";
        out.push({ stage: "decision", title: ACTION_WORD[d.action] ?? d.action, detail: d.reason, tone, hold: d.action === "escalate" ? 1.3 : 1 });
      }
    } else if (n.kind === "escalate") {
      const from = String(n.params.from ?? current ?? ""), to = String(n.params.to ?? "");
      out.push({ stage: "decision", title: `Escalate: ${ROLE_SHORT[from] ?? from} → ${ROLE_SHORT[to] ?? to}`, detail: "The check was weak, so the question moves to a larger model.", from, to, tone: "warn", hold: 1.5 });
    }
  }
  const final = t.routing?.final_role ?? current;
  const low = t.status === "low_confidence";
  out.push({
    stage: "answer", role: final ?? undefined, tone: low ? "warn" : t.status === "ok" ? "good" : "crit",
    title: low ? "Answer sent with a caution" : t.status === "ok" ? "Answer delivered" : "No answer",
    detail: `${usdAuto(t.usage?.cost_usd)} · ${ms(t.usage?.latency_ms)} · confidence ${t.confidence != null ? t.confidence.toFixed(2) : "–"}${t.routing?.fixed_estimate_usd ? ` · fixed pipeline estimate ${usdAuto(t.routing.fixed_estimate_usd)}` : ""}`,
    hold: 1.6,
  });
  return out;
}

// ---------------------------------------------------------------- page
export default function NeuroRoutePage() {
  const { me } = useMe();
  const ov = useApi<Overview>(`${API}/overview`);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [live, setLive] = useState(true);
  const [histKey, setHistKey] = useState(0);
  const [flash, setFlash] = useState<string | null>(null);
  const latest = useRef<number | null>(null);
  const stageRef = useRef<HTMLDivElement>(null);

  const play = useCallback(async (id: number, scroll = false) => {
    const d = await http.get<Detail>(`${API}/requests/${id}`).catch(() => null);
    if (d) { setDetail(d); if (scroll) stageRef.current?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" }); }
  }, []);
  const reloadOv = ov.reload;
  const refresh = useCallback(() => { reloadOv(); setHistKey((k) => k + 1); }, [reloadOv]);

  // First load: replay the request named in the link (?play=<id>, e.g. from an HR Assistant answer),
  // otherwise the most recent one.
  const asked = Number(useRoute().query.get("play")) || null;
  useEffect(() => {
    http.get<ReqList>(`${API}/requests?limit=10`).then((r) => {
      latest.current = r.latest_id;
      const first = r.items.find((x) => x.mode !== "fixed") ?? r.items[0];
      if (asked) play(asked, true);
      else if (first) play(first.id);
    }).catch(() => undefined);
  }, [play, asked]);

  // Live: pick up AI requests made anywhere in the HR system and play the newest.
  useEffect(() => {
    if (!live) return;
    const tick = () => {
      if (document.hidden || latest.current == null) return;
      http.get<ReqList>(`${API}/requests${qs({ after_id: latest.current, limit: 5 })}`).then((r) => {
        if (!r.items.length) return;
        latest.current = r.items[0].id;
        setFlash(`New request: ${r.items[0].feature_label}`);
        play(r.items[0].id);
        refresh();
      }).catch(() => undefined);
    };
    const h = window.setInterval(tick, 3000);
    return () => window.clearInterval(h);
  }, [live, play, refresh]);

  const onRun = useCallback((r: RunOut) => {
    latest.current = Math.max(latest.current ?? 0, r.fixed?.row.id ?? 0, r.adaptive.row.id);
    setDetail(r.adaptive);
    setFlash(null);
    stageRef.current?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
    refresh();
  }, [refresh]);

  const escalationReplay = useCallback(async () => {
    const r = await http.get<ReqList>(`${API}/requests?escalated=true&limit=1`).catch(() => null);
    if (r?.items[0]) play(r.items[0].id, true);
    else setFlash("No escalations recorded yet. Try the 'Calculation + policy' question below.");
  }, [play]);

  if (ov.error) return <ErrorState error={ov.error} onRetry={ov.reload} />;
  const o = ov.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-4">
        <div className="min-w-0 max-w-3xl flex-1">
          <div className="flex items-center gap-2">
            <span className={`h-1.5 w-1.5 rounded-full ${live ? "nr-live-dot bg-good" : "bg-ink3"}`} />
            <Label>{live ? "AI engine · live" : "AI engine · paused"}</Label>
            {me.organization.is_sample && <SampleBadge />}
          </div>
          <h1 className="mt-1.5 text-[28px] font-semibold leading-tight tracking-[-0.025em] text-ink">NeuroRoute live</h1>
          <p className="mt-1 text-[14px] leading-relaxed text-ink2">The AI engine behind every HR feature. For each request it scores how hard the question is, starts on the smallest model that should cope, checks how sure it is, and moves to a larger model only when the check is weak.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button kind="primary" icon="play" onClick={() => go("/mission")}>Mission Control</Button>
          <Button icon="layers" onClick={() => go("/showcase")}>Full-screen showcase</Button>
          <Button icon="flag" onClick={escalationReplay}>Replay an escalation</Button>
          <Button icon="chart" onClick={() => go("#benchmark")}>Benchmark</Button>
          <Button kind="ghost" icon="external" onClick={() => go("#how")}>Engine console</Button>
        </div>
      </div>
      {o ? <Savings o={o} /> : <Loading rows={2} />}
      <div ref={stageRef} className="scroll-mt-4">
        <Panel pad={false}
          title={<span className="flex items-center gap-2">How NeuroRoute handled this request
            {detail && <Badge tone={detail.row.mode === "fixed" ? "neutral" : "accent"}>{detail.row.mode === "fixed" ? "Fixed pipeline run" : "NeuroRoute run"}</Badge>}</span>}
          sub={detail ? <>Replay of recorded request #{detail.row.id} · {detail.row.feature_label} · {fmtDateTime(detail.row.at)}{detail.row.budget_usd && detail.row.budget_usd < 0.02 ? ` · budget ${usdAuto(detail.row.budget_usd)}` : ""}</> : "Waiting for a request"}
          right={<div className="flex items-center gap-2">
            {flash && <span className="nr-fade text-xs text-s1-ink">{flash}</span>}
            <button onClick={() => setLive((v) => !v)} aria-pressed={live}
              className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-xs ${live ? "border-good/40 text-good" : "border-line text-ink2"}`}
              title="Play new AI requests from anywhere in the HR system as they happen">
              <span className={`h-1.5 w-1.5 rounded-full ${live ? "bg-good nr-live-dot" : "bg-ink3"}`} />{live ? "Live" : "Live off"}
            </button>
          </div>}>
          <div className="nr-dotgrid">
          {detail ? <Stage key={`${detail.row.id}`} d={detail} models={o?.models ?? {}} /> :
            <div className="px-4 py-16 text-center text-[13px] text-ink2">No AI requests recorded yet. Ask a question below, or use any AI feature in the HR system and it will appear here.</div>}
          </div>
        </Panel>
      </div>
      {o && <SimBanner simulated={o.simulated} what="Costs and response times on this page" />}
      <div className="grid gap-4 xl:grid-cols-5">
        <TryIt o={o} onRun={onRun} className="xl:col-span-3" />
        {o && <ComplexityPanel o={o} className="xl:col-span-2" />}
      </div>
      <History o={o} reloadKey={histKey} playing={detail?.row.id ?? null} onPlay={(id) => play(id, true)} />
    </div>
  );
}

// ---------------------------------------------------------------- savings strip
type Bench = { meta: { run_id: string; simulated: boolean; n_items: number; provider_mode: string };
  comparison: { cost_change_pct: number; p50_latency_change_pct: number; task_success_change_pts: number };
  paired_bootstrap: { task_success_diff: [number, number, number] } };

/** The measured result, first: the held-out benchmark, fixed pipeline vs NeuroRoute on the same questions. */
function BenchStrip() {
  const b = useApi<Bench>("/api/benchmark/latest");
  const d = b.data;
  if (!d) return null;
  const c = d.comparison, ci = d.paired_bootstrap.task_success_diff;
  const pts = (x: number) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(1)}`;
  const pct = (x: number) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(Math.round(x))}%`;
  const date = d.meta.run_id.replace(/^(\d{4})(\d{2})(\d{2}).*/, "$3.$2.$1");
  return (
    <div className="mb-3 grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-2 xl:grid-cols-[1.4fr_1fr_1fr_1fr_auto]">
      <div className="bg-panel px-5 py-4">
        <div className="flex items-center gap-2"><span className={`h-1.5 w-1.5 rounded-full ${d.meta.simulated ? "bg-warn" : "bg-good"}`} />
          <Label className="text-ink2">Measured · {d.meta.simulated ? "simulated models" : "real models"}</Label></div>
        <div className="mt-2 text-[15px] font-semibold leading-snug text-ink">NeuroRoute vs the fixed pipeline</div>
        <div className="mt-1 text-[11.5px] text-ink3">{d.meta.n_items} held-out questions, same questions both ways · run {date}</div>
      </div>
      <Metric label="Cost per question" value={pct(c.cost_change_pct)} tone="good" hint="vs largest model + checker" />
      <Metric label="Typical response time" value={pct(c.p50_latency_change_pct)} tone="good" hint="median, end to end" />
      <Metric label="Task success" value={`${pts(c.task_success_change_pts)} pts`} tone={ci[1] > 0 ? "good" : ci[2] < 0 ? "warn" : undefined}
        hint={`95% CI ${pts(ci[1] * 100)} to ${pts(ci[2] * 100)}`} />
      <div className="flex flex-col justify-center gap-2 bg-panel px-4 py-3">
        <button onClick={() => go("/mission")} className="inline-flex items-center gap-1.5 rounded-md bg-ink px-3 py-1.5 text-[12px] font-medium text-page hover:opacity-90"><Icon name="play" size={11} />Watch the run</button>
        <button onClick={() => go("#benchmark")} className="text-[12px] text-ink2 hover:text-ink">Full report</button>
      </div>
    </div>
  );
}

const Label = ({ children, className = "" }: { children: ReactNode; className?: string }) =>
  <span className={`mono text-[10.5px] uppercase tracking-[0.08em] text-ink3 ${className}`}>{children}</span>;

function Metric({ label, value, tone, hint }: { label: string; value: string; tone?: "good" | "warn"; hint?: string }) {
  return (
    <div className="bg-panel px-5 py-4">
      <Label>{label}</Label>
      <div className={`num mt-2 text-[30px] font-semibold leading-none tracking-[-0.02em] ${tone === "good" ? "text-good" : tone === "warn" ? "text-warn-ink" : "text-ink"}`}>{value}</div>
      {hint && <div className="num mt-2 text-[11px] text-ink3">{hint}</div>}
    </div>
  );
}

function Savings({ o }: { o: Overview }) {
  const t = o.totals, m = o.measured;
  const est = o.simulated ? "Estimated, demo mode" : "From provider prices";
  return (
    <div>
      <BenchStrip />
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
        <Tile label={`AI requests (${o.days} days)`} value={String(t.requests)} hint={`${t.escalated_requests} escalated · ${t.low_confidence} flagged unsure`} />
        <Tile label="NeuroRoute spent" value={usdAuto(t.cost_usd)} hint={est} />
        <Tile label="Fixed pipeline (est.)" value={usdAuto(t.fixed_cost_usd)} hint="Largest model on every request (planning estimate)" muted />
        <Tile label="Estimate vs fixed" value={pct0(t.saved_pct)} hint={`${usdAuto(t.saved_usd)} less, before any check runs`} muted />
        <Tile label="Saved on this page" value={m.pairs ? pct0(m.saved_pct) : "–"} tone={m.pairs ? "good" : undefined}
          hint={m.pairs ? `${m.pairs} question${m.pairs === 1 ? "" : "s"} run both ways · ${usdAuto(m.adaptive_usd)} vs ${usdAuto(m.fixed_usd)}` : "Run a question with “compare” below"} />
        <Tile label="Average confidence" value={t.avg_confidence != null ? t.avg_confidence.toFixed(2) : "–"} hint={t.avg_latency_ms != null ? `Average time ${ms(t.avg_latency_ms)}` : undefined} />
      </div>
      <details className="mt-2 text-xs text-ink2">
        <summary className="cursor-pointer select-none text-ink3 hover:text-ink2">How savings are worked out</summary>
        <p className="mt-1 max-w-4xl">{o.method}</p>
      </details>
    </div>
  );
}

function Tile({ label, value, hint, tone, muted }: { label: string; value: string; hint?: ReactNode; tone?: "good"; muted?: boolean }) {
  return (
    <div className="min-w-0 bg-panel px-4 py-3.5">
      <div className="truncate"><Label>{label}</Label></div>
      <div className={`num mt-2 text-[24px] font-semibold leading-none tracking-[-0.02em] ${tone === "good" ? "text-good" : muted ? "text-ink2" : "text-ink"}`}><CountText text={value} /></div>
      {hint && <div className="mt-1.5 line-clamp-2 text-[11px] leading-snug text-ink3" title={typeof hint === "string" ? hint : undefined}>{hint}</div>}
    </div>
  );
}

// ---------------------------------------------------------------- the centrepiece
const W = 1100, H = 440, CX = 420, CY = 220, R = 74, RING_R = 94;
const TIERS = ["t1", "t2", "t3", "verifier"] as const;
const TX = 690, TW = 200, TH = 62;
const tierY = (i: number) => 38 + i * 96;
const OUT = { x: 934, y: 140, w: 158, h: 160 };
const IN = { x: 16, y: 140, w: 200, h: 160 };
const SPEEDS = { "1": 1, "2": 0.5 } as const;

function polar(deg: number, r: number) { const a = (deg * Math.PI) / 180; return [CX + r * Math.cos(a), CY + r * Math.sin(a)] as const; }
function arc(a0: number, a1: number, r: number) {
  const [x0, y0] = polar(a0, r), [x1, y1] = polar(a1, r);
  return `M ${x0} ${y0} A ${r} ${r} 0 0 1 ${x1} ${y1}`;
}
const tierIndex = (role?: string) => { const i = TIERS.indexOf((role ?? "") as (typeof TIERS)[number]); return i < 0 ? -1 : i; };
const tierCenterY = (role?: string) => tierY(Math.max(0, tierIndex(role))) + TH / 2;
// Beams leave straight between the Data and Model labels, then fan out to the tiers.
const FAN = CX + RING_R + 66;
const beam = (role?: string) => { const y = tierCenterY(role); return `M ${CX + R + 4} ${CY} L ${FAN} ${CY} C ${FAN + 60} ${CY}, ${TX - 60} ${y}, ${TX} ${y}`; };
const escalation = (from?: string, to?: string) => {
  const y0 = tierCenterY(from), y1 = tierCenterY(to), x = TX + TW;
  return `M ${x} ${y0} C ${x + 34} ${y0}, ${x + 34} ${y1}, ${x + 4} ${y1}`;
};

function Stage({ d, models }: { d: Detail; models: Overview["models"] }) {
  const beats = useMemo(() => beatsOf(d.trace), [d]);
  const [i, setI] = useState(() => (reduced() ? beats.length - 1 : 0));
  const [playing, setPlaying] = useState(!reduced());
  const [speed, setSpeed] = useState<keyof typeof SPEEDS>("1");
  const [showGraph, setShowGraph] = useState(false);

  useEffect(() => {
    if (!playing) return;
    if (i >= beats.length - 1) { setPlaying(false); return; }
    const h = window.setTimeout(() => setI((x) => x + 1), 1050 * (beats[i].hold ?? 1) * SPEEDS[speed]);
    return () => window.clearTimeout(h);
  }, [i, playing, beats, speed]);

  const replay = () => { setI(0); setPlaying(!reduced()); if (reduced()) setI(beats.length - 1); };
  const b = beats[i];
  const seen = beats.slice(0, i + 1);
  const visitedStages = new Set(seen.map((x) => x.stage));
  const usedRoles = new Set(seen.filter((x) => x.stage === "model" || x.stage === "check").map((x) => x.role));
  const activeRole = b.stage === "model" || b.stage === "check" || b.stage === "plan" ? b.role : b.stage === "decision" && b.to ? b.to : undefined;
  const escal = seen.filter((x) => x.from && x.to);
  const lastModel = [...seen].reverse().find((x) => x.stage === "model");
  const done = b.stage === "answer";
  const ringIdx = RING.findIndex((s) => s.key === b.stage);
  const toneColor = (tone?: string) => (tone === "good" ? "var(--color-good)" : tone === "warn" ? "var(--color-warn)" : tone === "crit" ? "var(--color-crit)" : "var(--color-s1)");
  const answer = clean(d.trace.answer).replace(/\*\*/g, "");

  return (
    <div>
      <div className="hidden overflow-hidden md:block">
        <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img"
          aria-label={`Animated route of request ${d.row.id}: ${beats.map((x) => x.title).join(", then ")}`}>
          <defs>
            <marker id="nr-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 0 L8 4 L0 8 z" fill="var(--color-warn)" />
            </marker>
          </defs>

          {/* input → NeuroRoute */}
          <line x1={IN.x + IN.w} y1={CY} x2={CX - R - 4} y2={CY} stroke="var(--color-line)" strokeWidth={1.5} />
          {i >= 1 && <line key={`in-${d.row.id}`} x1={IN.x + IN.w} y1={CY} x2={CX - R - 4} y2={CY} pathLength={1} className="nr-draw" stroke="var(--color-s1)" strokeWidth={2} />}

          {/* faint beams to every tier, so the choice is visible */}
          {TIERS.map((r) => <path key={r} d={beam(r)} fill="none" stroke="var(--color-line2)" strokeWidth={1} strokeDasharray="3 5" />)}
          {seen.map((x, k) => (x.stage === "model" || x.stage === "check") && (
            <path key={`b${k}`} d={beam(x.role)} fill="none" pathLength={1} className="nr-draw-slow"
              stroke={x.checker ? "var(--color-violet)" : ROLE_COLOR[x.role ?? "t1"]} strokeWidth={k === i ? 3 : 2}
              opacity={k === i ? 1 : 0.55} />
          ))}
          {/* the active path: moving dashes plus a pulse that keeps travelling while this step runs */}
          {(b.stage === "model" || b.stage === "check") && (
            <path key={`flow-${i}`} d={beam(b.role)} fill="none" className="nr-flow" strokeLinecap="round"
              stroke={b.checker ? "var(--color-violet)" : ROLE_COLOR[b.role ?? "t1"]} strokeWidth={1.5} opacity={0.9} />
          )}
          {(b.stage === "model" || b.stage === "check") && !reduced() && (
            <circle key={`pulse-${i}`} r={5} fill={b.checker ? "var(--color-violet)" : ROLE_COLOR[b.role ?? "t1"]}>
              <animateMotion dur={`${1.1 * SPEEDS[speed]}s`} repeatCount="indefinite" path={beam(b.role)} />
            </circle>
          )}

          {/* escalation arrows between tiers */}
          {escal.map((x, k) => (
            <path key={`e${k}`} d={escalation(x.from, x.to)} fill="none" stroke="var(--color-warn)" strokeWidth={2.5} markerEnd="url(#nr-arrow)" pathLength={1} className="nr-draw-slow" />
          ))}

          {/* final tier → output */}
          {done && (() => {
            const out = `M ${lastModel && tierIndex(b.role) >= 0 ? TX + TW : CX + R} ${lastModel && tierIndex(b.role) >= 0 ? tierCenterY(b.role) : CY} L ${OUT.x} ${OUT.y + OUT.h / 2}`;
            return <>
              <path key={`o-${d.row.id}`} d={out} fill="none" pathLength={1} className="nr-draw" stroke={toneColor(b.tone)} strokeWidth={2} />
              {!reduced() && (
                <circle key={`op-${d.row.id}`} r={5} fill={toneColor(b.tone)}>
                  <animateMotion dur={`${0.6 * SPEEDS[speed]}s`} repeatCount="1" fill="freeze" path={out} />
                </circle>
              )}
            </>;
          })()}

          {/* stage ring */}
          <circle cx={CX} cy={CY} r={RING_R} fill="none" stroke="var(--color-line2)" strokeWidth={10} />
          {RING.map((s, k) => {
            const a0 = -180 + k * 45 + 3, a1 = a0 + 39;
            const on = visitedStages.has(s.key), cur = k === ringIdx;
            const [lx, ly] = polar(a0 + 19.5, RING_R + 26);
            return (
              <g key={s.key}>
                <path d={arc(a0, a1, RING_R)} fill="none" strokeWidth={10} strokeLinecap="round"
                  stroke={cur ? toneColor(b.tone) : on ? alpha("var(--color-s1)", 55) : "transparent"} className={cur ? "nr-ring-cur" : undefined} />
                <text x={lx} y={ly + 3} textAnchor={lx < CX - 8 ? "end" : lx > CX + 8 ? "start" : "middle"} fontSize={11}
                  fill={cur ? "var(--color-ink)" : on ? "var(--color-ink2)" : "var(--color-ink3)"} fontWeight={cur ? 600 : 400}>{s.label}</text>
              </g>
            );
          })}

          {/* NeuroRoute core */}
          <circle cx={CX} cy={CY} r={R} fill="var(--color-panel)" stroke={done ? toneColor(b.tone) : "var(--color-s1)"} strokeWidth={2} />
          <circle cx={CX} cy={CY} r={R - 8} fill={alpha("var(--color-s1)", 7)} />
          <foreignObject x={CX - R + 8} y={CY - 52} width={(R - 8) * 2} height={104}>
            <div className="flex h-full flex-col items-center justify-center text-center leading-tight">
              <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-s1-ink">NeuroRoute</div>
              <div key={i} className="nr-fade mt-1 text-[13px] font-semibold text-ink">{coreLabel(b)}</div>
              <div className="mt-0.5 text-[10.5px] text-ink2">{coreSub(b, d)}</div>
            </div>
          </foreignObject>

          {/* input card */}
          <foreignObject x={IN.x} y={IN.y} width={IN.w} height={IN.h}>
            <div className={`flex h-full flex-col rounded-lg border bg-panel p-3 ${i === 0 ? "border-s1" : "border-line"}`}>
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink3"><Icon name="input" size={11} />Input · {d.row.feature_label}</div>
              <div className="mt-1.5 line-clamp-5 text-[12px] leading-snug text-ink">{d.trace.query}</div>
            </div>
          </foreignObject>

          {/* model tiers */}
          {TIERS.map((r, k) => {
            const m = models[r];
            const cur = activeRole === r, used = usedRoles.has(r);
            return (
              <foreignObject key={r} x={TX} y={tierY(k)} width={TW} height={TH}>
                <div className={`flex h-full items-center gap-2.5 rounded-lg border px-3 transition-[opacity,colors] duration-300 ${cur || used ? "" : done ? "opacity-35" : "opacity-60"}`}
                  style={{ borderColor: cur || used ? ROLE_COLOR[r] : "var(--color-line)", background: cur ? alpha(ROLE_COLOR[r], 16) : "var(--color-panel)", borderWidth: cur ? 2 : 1 }}>
                  <span className="h-6 w-1.5 shrink-0 rounded-full" style={{ background: ROLE_COLOR[r] }} />
                  <div className="min-w-0">
                    <div className="text-[12px] font-semibold text-ink">{ROLE_SHORT[r]}{r === "verifier" ? "" : " model"}</div>
                    <div className="truncate text-[10.5px] text-ink2">{m?.name ?? "–"}</div>
                    {m && <div className="num text-[10px] text-ink3">${m.price_in_per_m} / ${m.price_out_per_m} per M tokens{done && !used ? " · not needed" : ""}</div>}
                  </div>
                </div>
              </foreignObject>
            );
          })}

          {/* output card */}
          <foreignObject x={OUT.x} y={OUT.y} width={OUT.w} height={OUT.h}>
            <div className={`flex h-full flex-col rounded-lg border bg-panel p-3 transition-opacity duration-300 ${done ? "" : "opacity-40"}`}
              style={{ borderColor: done ? toneColor(b.tone) : "var(--color-line)" }}>
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink3"><Icon name="check" size={11} />Output</div>
              {done ? <>
                <div className="mt-1.5 line-clamp-3 text-[11.5px] leading-snug text-ink">{answer || "–"}</div>
                <div className="mt-auto space-y-0.5 pt-1 text-[10.5px] text-ink2">
                  <div className="num">{usdAuto(d.trace.usage?.cost_usd)} · {ms(d.trace.usage?.latency_ms)}</div>
                  <div>Confidence <span className="num text-ink">{d.trace.confidence?.toFixed(2) ?? "–"}</span></div>
                </div>
              </> : <div className="mt-2 text-[11px] text-ink3">Waiting for the answer…</div>}
            </div>
          </foreignObject>
        </svg>
      </div>

      {/* narration: always shown, and the only view on small screens */}
      <div className="border-t border-line2 px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1" aria-live="polite">
            <div className="flex items-center gap-2 text-[13px] font-medium text-ink">
              <span className="num rounded bg-raised px-1.5 text-[11px] text-ink2">{i + 1}/{beats.length}</span>
              <span style={{ color: b.tone ? toneColor(b.tone) : undefined }}>{b.title}</span>
            </div>
            <div className="mt-0.5 truncate text-xs text-ink2" title={b.detail}>{b.detail}</div>
          </div>
          <Segmented label="Speed" size="sm" value={speed} onChange={setSpeed} options={[{ value: "1", label: "1×" }, { value: "2", label: "2×" }]} />
          <Button icon={playing ? "pause" : "play"} onClick={() => { if (i >= beats.length - 1) replay(); else setPlaying((p) => !p); }}>{playing ? "Pause" : i >= beats.length - 1 ? "Replay" : "Play"}</Button>
          <Button icon="replay" kind="ghost" onClick={replay} title="Replay from the start" />
        </div>
        <ol className="mt-2.5 flex flex-wrap gap-1" aria-label="Steps of this request">
          {beats.map((x, k) => (
            <li key={k}>
              <button onClick={() => { setI(k); setPlaying(false); }} title={`${x.title}: ${x.detail}`}
                className={`whitespace-nowrap rounded-md border px-2 py-0.5 text-[11px] transition-colors ${k === i ? "border-s1 bg-s1/10 text-ink" : k < i ? "border-line text-ink2" : "border-line2 text-ink3"}`}
                style={x.tone === "warn" && k <= i ? { borderColor: "var(--color-warn)" } : undefined}>
                {x.from && x.to ? `${ROLE_SHORT[x.from]} → ${ROLE_SHORT[x.to]}` : x.stage === "model" || x.stage === "check" ? `${ROLE_SHORT[x.role ?? ""] ?? x.role}${x.checker ? " check" : ""}` : RING.find((s) => s.key === x.stage)?.label ?? (x.stage === "input" ? "Input" : "Answer")}
              </button>
            </li>
          ))}
        </ol>
        <button className="mt-1 inline-flex items-center gap-1 text-xs text-s1-ink hover:underline" onClick={() => setShowGraph((v) => !v)}>
          <Icon name={showGraph ? "down" : "chevron"} size={11} />{showGraph ? "Hide" : "Show"} the full execution graph (every node, with timings)
        </button>
      </div>
      {showGraph && <div className="border-t border-line2 p-3"><ExecutionGraph r={d.trace} /></div>}
    </div>
  );
}

export function coreLabel(b: Beat): string {
  switch (b.stage) {
    case "input": return "Question in";
    case "classify": return "Classifying";
    case "complexity": return b.title.replace("Complexity ", "");
    case "plan": return `Route → ${ROLE_SHORT[b.role ?? ""] ?? "model"}`;
    case "data": return b.title;
    case "model": return `${ROLE_SHORT[b.role ?? ""] ?? ""} answering`;
    case "check": return "Double-checking";
    case "confidence": return b.title;
    case "decision": return b.title;
    case "answer": return b.tone === "good" ? "Done" : b.title;
  }
}
function coreSub(b: Beat, d: Detail): string {
  if (b.stage === "complexity") return "complexity score";
  if (b.stage === "answer") return `${usdAuto(d.trace.usage?.cost_usd)} · ${ms(d.trace.usage?.latency_ms)}`;
  if (b.stage === "decision") return "decision";
  if (b.stage === "confidence") return "how sure";
  return RING.find((s) => s.key === b.stage)?.label ?? "";
}

// ---------------------------------------------------------------- try it: presets, budget slider, compare
export const BUDGETS = [0.0003, 0.0005, 0.001, 0.002, 0.005, 0.01, 0];
type Tried = { at: number; budget: number; row: Row; fixed?: Row };

function TryIt({ o, onRun, className = "" }: { o: Overview | null; onRun: (r: RunOut) => void; className?: string }) {
  const [q, setQ] = useState("");
  const [bi, setBi] = useState(BUDGETS.length - 1);
  const [compare, setCompare] = useState(true);
  const [tried, setTried] = useState<Tried[]>([]);
  const [last, setLast] = useState<RunOut | null>(null);
  const { busy, run } = useAction();
  const lastQ = useRef<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const budget = BUDGETS[bi];
  // an optional image: NeuroRoute adds a vision step that reads it before the answering model runs
  const [img, setImg] = useState<{ mime: string; data: string; name: string; url: string } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const pickImage = (f: File | undefined) => {
    if (!f) return;
    if (!/^image\/(png|jpeg|webp|gif)$/.test(f.type)) { toast("Use a PNG, JPEG, WebP or GIF image.", "crit"); return; }
    if (f.size > 4_000_000) { toast("Images up to 4 MB, please.", "crit"); return; }
    const r = new FileReader();
    r.onload = () => { const url = String(r.result); setImg({ mime: f.type, data: url.split(",")[1] ?? "", name: f.name, url }); };
    r.readAsDataURL(f);
  };

  const go_ = useCallback(async (question: string, b: number, cmp: boolean) => {
    const image = img ? { kind: "image", mime: img.mime, data: img.data, name: img.name } : null;
    const r = await run(() => http.post<RunOut>(`${API}/run`, { question, max_usd: b || null, compare_fixed: cmp, image }));
    if (!r) return;
    lastQ.current = question;
    setLast(r);
    setTried((xs) => [{ at: Date.now(), budget: b, row: r.adaptive.row, fixed: r.fixed?.row }, ...xs].slice(0, 8));
    onRun(r);
  }, [run, onRun, img]);

  // Moving the budget slider re-runs the same question at the new cap, so the re-routing shows on the spot.
  const onBudget = (v: number) => {
    setBi(v);
    window.clearTimeout(timer.current);
    if (lastQ.current && lastQ.current === q.trim()) timer.current = window.setTimeout(() => go_(lastQ.current!, BUDGETS[v], false), 650);
  };
  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <Panel className={className} title="Try it" sub="Ask a question and watch the route. Data access is yours: policies you can read and your own records.">
      <div className="space-y-3">
        <div className="flex flex-wrap gap-1.5">
          {(o?.presets ?? []).map((p) => (
            <button key={p.label} onClick={() => setQ(p.question)} title={p.question}
              className={`rounded-full border px-2.5 py-1 text-xs transition-colors ${q === p.question ? "border-s1 text-ink" : "border-line text-ink2 hover:border-line-hover hover:text-ink"}`}>{p.label}</button>
          ))}
        </div>
        <TextArea value={q} onChange={(e) => setQ(e.target.value)} placeholder={img ? "Ask about the image, e.g. What does this payslip show as net pay?" : "Ask an HR question, or pick an example above"} rows={3} />
        <div className="flex flex-wrap items-center gap-2">
          <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp,image/gif" className="hidden" onChange={(e) => { pickImage(e.target.files?.[0]); e.target.value = ""; }} />
          {img ? (
            <span className="inline-flex items-center gap-2 rounded-lg border border-line bg-sunken py-1 pl-1 pr-2 text-xs text-ink2">
              <img src={img.url} alt="" className="h-8 w-8 rounded object-cover" />
              <span className="max-w-[180px] truncate">{img.name}</span>
              <span className="text-ink3">· read by the vision model first</span>
              <button type="button" onClick={() => setImg(null)} aria-label="Remove image" className="text-ink3 hover:text-ink"><Icon name="x" size={11} /></button>
            </span>
          ) : (
            <button type="button" onClick={() => fileRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-md border border-dashed border-line px-2.5 py-1 text-xs text-ink2 hover:border-s1/50 hover:text-ink">
              <Icon name="image" size={12} />Attach an image
            </button>
          )}
        </div>
        <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
          <label className="block">
            <div className="flex items-center justify-between text-xs text-ink2">
              <span>Cost cap per question</span>
              <span className="num font-medium text-ink">{budget ? usdAuto(budget) : "No cap ($0.02 default)"}</span>
            </div>
            <input type="range" min={0} max={BUDGETS.length - 1} step={1} value={bi} onChange={(e) => onBudget(Number(e.target.value))}
              className="mt-1.5 w-full accent-[var(--color-s1)]" aria-label="Cost cap per question" />
            <div className="flex justify-between text-[10px] text-ink3"><span>Tight</span><span>Generous</span></div>
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <Check checked={compare} onChange={setCompare}>Also run the fixed pipeline</Check>
            <Button kind="primary" icon="play" disabled={busy || q.trim().length < 3} onClick={() => go_(q.trim(), budget, compare)}>{busy ? "Running…" : "Run"}</Button>
          </div>
        </div>
        <p className="text-[11px] text-ink2">A lower cap makes NeuroRoute plan a cheaper route (a smaller model, or no second check). After a run, moving the slider re-runs the same question at the new cap.</p>
        {last?.fixed && <Compare a={last.adaptive.row} f={last.fixed.row} />}
        {tried.length > 0 && (
          <div>
            <div className="mb-1 text-xs font-medium text-ink2">Your runs on this page</div>
            <div className="overflow-x-auto"><table className="w-full table-fixed text-[12px]">
              <colgroup><col className="w-[70px]" /><col /><col className="w-[72px]" /><col className="w-[76px]" /><col className="w-[30%]" /></colgroup>
              <thead><tr className="text-left text-[11px] text-ink3"><th className="py-1 font-normal">Cap</th><th className="py-1 font-normal">Route</th><th className="py-1 text-right font-normal">Cost</th><th className="py-1 text-right font-normal">Confidence</th><th className="py-1 text-right font-normal">Question</th></tr></thead>
              <tbody>{tried.map((t) => (
                <tr key={t.at} className="border-t border-line2">
                  <td className="num py-1">{t.budget ? usdAuto(t.budget) : "none"}</td>
                  <td className="overflow-hidden py-1"><Route steps={t.row.steps} esc={t.row.escalations} /></td>
                  <td className="num py-1 text-right">{usdAuto(t.row.cost_usd)}</td>
                  <td className="num py-1 text-right">{t.row.confidence?.toFixed(2) ?? "–"}</td>
                  <td className="max-w-[160px] truncate py-1 pl-3 text-right text-ink2" title={t.row.question}>{t.row.question}</td>
                </tr>
              ))}</tbody>
            </table></div>
          </div>
        )}
      </div>
    </Panel>
  );
}

function Compare({ a, f }: { a: Row; f: Row }) {
  const saved = f.cost_usd > 0 ? 1 - a.cost_usd / f.cost_usd : null;
  const col = (r: Row, name: string, accent: boolean) => (
    <div className={`rounded-md border p-3 ${accent ? "border-s1/50" : "border-line"}`}>
      <div className="text-xs font-medium text-ink">{name}</div>
      <div className="mt-1.5"><Route steps={r.steps} esc={r.escalations} /></div>
      <dl className="mt-2 grid grid-cols-3 gap-1 text-[11px]">
        <div><dt className="text-ink3">Cost</dt><dd className="num text-ink">{usdAuto(r.cost_usd)}</dd></div>
        <div><dt className="text-ink3">Time</dt><dd className="num text-ink">{ms(r.latency_ms)}</dd></div>
        <div><dt className="text-ink3">Confidence</dt><dd className="num text-ink">{r.confidence?.toFixed(2) ?? "–"}</dd></div>
      </dl>
    </div>
  );
  return (
    <div className="nr-fade">
      <div className="mb-1 flex items-center gap-2 text-xs font-medium text-ink2">Same question, both ways
        {saved != null && <Badge tone={saved > 0 ? "real" : "warn"}>{saved > 0 ? `${Math.round(saved * 100)}% cheaper with NeuroRoute` : "Fixed was cheaper this time"}</Badge>}
      </div>
      <div className="grid gap-2 sm:grid-cols-2">{col(a, "NeuroRoute", true)}{col(f, "Fixed pipeline", false)}</div>
      <p className="mt-1 text-[11px] text-ink2">Compare the answers, not only the cost: open both in the history below. One question is an example, not a benchmark; the benchmark page has the measured result over many questions.</p>
    </div>
  );
}

export function Route({ steps, esc }: { steps: { role: string; check: boolean }[]; esc?: number }) {
  if (!steps?.length) return <span className="text-ink3">–</span>;
  return (
    <span className="inline-flex items-center gap-0.5 whitespace-nowrap">
      {steps.map((st, k) => {
        const c = ROLE_COLOR[st.role] ?? "var(--color-ink3)";
        return (
          <span key={k} className="inline-flex items-center gap-0.5">
            {k > 0 && <span className="text-[10px] text-ink3">{st.check ? "✓" : "›"}</span>}
            <span className="rounded px-1.5 py-px text-[10.5px] font-medium text-ink" title={st.check ? `${ROLE_SHORT[st.role] ?? st.role} model checked the answer` : ROLE_HINT[st.role]}
              style={st.check ? { boxShadow: `inset 0 0 0 1px ${alpha(c, 70)}` } : { background: alpha(c, 22), boxShadow: `inset 0 0 0 1px ${alpha(c, 55)}` }}>
              {ROLE_SHORT[st.role] ?? st.role}{st.check ? " check" : ""}</span>
          </span>
        );
      })}
      {!!esc && <span className="ml-1"><Badge tone="warn">escalated</Badge></span>}
    </span>
  );
}

// ---------------------------------------------------------------- complexity → model
function ComplexityPanel({ o, className = "" }: { o: Overview; className?: string }) {
  const roles = ["t1", "t2", "t3", "code"].filter((r) => o.by_severity.some((s) => Number(s[r] ?? 0) > 0));
  const data = o.by_severity.map((s) => ({ ...s, name: `${SEV_LABEL[s.severity] ?? s.severity} (${s.total})` }));
  const fc = Object.entries(o.first_choice).sort((a, b) => b[1] - a[1]);
  return (
    <Panel className={className} title="Harder questions get bigger models" sub="Which model gave the final answer, by how complex NeuroRoute judged the question">
      {data.length ? <StackedShare data={data} series={roles.map((r) => ({ key: r, label: `${ROLE_SHORT[r]} model`, color: ROLE_COLOR[r] }))} labelWidth={110} /> :
        <div className="py-10 text-center text-[13px] text-ink2">No requests yet.</div>}
      {fc.length > 0 && <p className="mt-2 text-xs text-ink2">First choice: {fc.map(([r, n]) => `${ROLE_SHORT[r] ?? r} ${n}`).join(" · ")}. Fixed pipeline: Large on all {o.totals.requests}.</p>}
    </Panel>
  );
}

// ---------------------------------------------------------------- history
function History({ o, reloadKey, playing, onPlay }: { o: Overview | null; reloadKey: number; playing: number | null; onPlay: (id: number) => void }) {
  const [feature, setFeature] = useState("");
  const [severity, setSeverity] = useState("");
  const [esc, setEsc] = useState(false);
  const r = useApi<ReqList>(`${API}/requests${qs({ feature: feature || null, severity: severity || null, escalated: esc ? true : null, limit: 40 })}`, [reloadKey]);
  return (
    <Panel pad={false} title="Request history" sub="Every AI request in the HR system, with the route NeuroRoute chose and why. Click a row to replay it."
      right={<div className="flex flex-wrap items-center gap-2">
        <Select className="!h-8 !w-44" value={feature} onChange={setFeature} placeholder="All features" options={(o?.by_feature ?? []).map((f) => ({ value: f.feature, label: `${f.label} (${f.requests})` }))} />
        <Select className="!h-8 !w-36" value={severity} onChange={setSeverity} placeholder="Any complexity" options={["simple", "moderate", "complex"].map((s) => ({ value: s, label: SEV_LABEL[s] }))} />
        <Check checked={esc} onChange={setEsc}>Escalated only</Check>
      </div>}>
      {r.error ? <div className="p-4"><ErrorState error={r.error} onRetry={r.reload} /></div> : !r.data ? <div className="p-4"><Loading rows={6} /></div> :
        <div className="overflow-x-auto"><SimpleTable rows={r.data.items} rowKey={(x) => x.id} onRow={(x) => onPlay(x.id)} empty="No requests match these filters."
          columns={[
            { key: "at", label: "When", render: (x) => <span className={`whitespace-nowrap text-xs ${x.id === playing ? "font-medium text-s1-ink" : "text-ink2"}`}>{x.id === playing && "▶ "}{fmtDateTime(x.at)}</span> },
            { key: "feature", label: "Feature", render: (x) => <span className="whitespace-nowrap text-xs">{x.feature_label}{x.mode === "fixed" && <span className="ml-1 text-ink3">(fixed)</span>}</span> },
            { key: "q", label: "Question and why", render: (x) => <div className="max-w-[240px]"><span className="block truncate text-xs" title={x.question}>{x.question}</span>
              <span className="block truncate text-[11px] text-ink2" title={[...x.reasons, ...x.decisions.map((d) => d.reason)].join("\n")}>{x.reasons.join("; ") || "–"}</span></div> },
            { key: "cx", label: "Complexity", render: (x) => <span className="whitespace-nowrap text-xs"><span className="num">{x.complexity?.toFixed(2) ?? "–"}</span> <span className="text-ink2">{SEV_LABEL[x.severity ?? ""] ?? ""}</span></span> },
            { key: "route", label: "Route", render: (x) => <Route steps={x.steps} esc={x.escalations} /> },
            { key: "conf", label: "Confidence", align: "r", render: (x) => <span className={`num text-xs ${x.status === "low_confidence" ? "text-warn" : ""}`}>{x.confidence?.toFixed(2) ?? "–"}</span> },
            { key: "cost", label: "Cost", align: "r", render: (x) => <span className="num text-xs">{usdAuto(x.cost_usd)}</span> },
            { key: "lat", label: "Time", align: "r", render: (x) => <span className="num text-xs">{ms(x.latency_ms)}</span> },
          ]} /></div>}
      {r.data && r.data.total > r.data.items.length && <div className="border-t border-line2 px-4 py-2 text-xs text-ink2">Showing the latest {r.data.items.length} of {r.data.total}.</div>}
    </Panel>
  );
}
