// AI Intelligence: the admin view of NeuroRoute, the engine that serves every AI feature in the background.
import { useState } from "react";
import { HBars } from "../../components/charts";
import QueryDetail from "../../components/QueryDetail";
import { Badge, Button } from "../../components/ui";
import type { QueryResponse } from "../../types";
import { http, V1 } from "../api";
import PolicyAssistant from "../PolicyAssistant";
import { AiNote, DataTable, ErrorState, Kpi, Loading, Modal, PageHeader, Panel, Pill, Select, Tabs, fmtDateTime, label, useAction, useApi, useMe } from "../kit";
import { go, setQuery, useRoute } from "../router";

type Console = {
  engine: { name: string; provider_mode: string; simulated: boolean; fallback_reasons: string[]; available: boolean; note: string | null };
  totals: { requests: number; engine_requests: number; cost_usd: number; avg_latency_ms: number | null; escalations: number; low_confidence: number; errors: number };
  by_feature: { feature: string; requests: number; cost_usd: number; escalations: number; avg_confidence: number | null }[];
  models: { role: string; calls: number }[];
  by_day: { date: string; requests: number }[];
  guardrails: string[];
};
type Req = { id: number; at: string; user: string | null; feature: string; question: string; status: string; confidence: number | null; cost_usd: number; latency_ms: number;
  models: string | null; escalations: number; provider_mode: string; has_trace: boolean };
type ReqDetail = { id: number; at: string; feature: string; question: string; answer: string | null; status: string; provider_mode: string; trace: QueryResponse | null };
type Signal = { id: string; severity: "info" | "watch" | "action"; title: string; detail: string; link: string | null };
type Insights = { scope: string; signals: Signal[]; method: string; advisory: string };

const FEATURE: Record<string, string> = { policy_qa: "Policy questions", feedback_summary: "Interview feedback summaries", candidate_search: "Candidate skill search", workforce_insight: "Workforce insight summaries" };
const ROLE: Record<string, string> = { t1: "Small model", t2: "Medium model", t3: "Large model", verifier: "Checker model" };
const usd = (n: number) => (n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(2)}`);

export default function AiIntelligence() {
  const { me } = useMe();
  const route = useRoute();
  const tabs = [{ key: "overview", label: "Overview" }, { key: "requests", label: "Requests" }, { key: "insights", label: "Workforce insights" }, { key: "try", label: "Policy assistant" }];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : "overview";
  return (
    <div>
      <PageHeader title="AI Intelligence" sample={me.organization.is_sample}
        sub="How NeuroRoute serves this HR system: which features use AI, what it costs, how sure it was, and the rules it works under. AI here only advises; people decide."
        actions={<Button icon="chart" onClick={() => go("#how")}>Open the engine console</Button>} />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === "overview" ? null : v)} tabs={tabs} />
      {tab === "overview" && <Overview />}
      {tab === "requests" && <Requests />}
      {tab === "insights" && <WorkforceInsights />}
      {tab === "try" && <PolicyAssistant />}
    </div>
  );
}

function Overview() {
  const [days, setDays] = useState("30");
  const r = useApi<Console>(`${V1}/ai/console?days=${days}`);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading rows={8} />;
  const c = r.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-panel px-4 py-3">
        <span className="text-[13px] font-medium">{c.engine.name}</span>
        <Badge tone={c.engine.available ? "real" : "crit"}>{c.engine.available ? "Running" : "Unavailable"}</Badge>
        {c.engine.simulated ? <Badge tone="sim">Demo mode: simulated models</Badge> : <Badge tone="real">Live models</Badge>}
        {c.engine.note && <span className="text-xs text-ink2">{c.engine.note}</span>}
        {c.engine.fallback_reasons.length > 0 && <span className="text-xs text-warn-ink">{c.engine.fallback_reasons.join("; ")}</span>}
        <Select className="ml-auto !h-8 !w-36" value={days} onChange={setDays} options={[{ value: "7", label: "Last 7 days" }, { value: "30", label: "Last 30 days" }, { value: "90", label: "Last 90 days" }]} />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi icon="sparkle" label="AI requests" value={c.totals.requests} hint={`${c.totals.engine_requests} went to the engine`} />
        <Kpi label="Model cost" value={usd(c.totals.cost_usd)} hint={c.engine.simulated ? "Estimated (demo mode)" : "Billed by the provider"} />
        <Kpi label="Average time" value={c.totals.avg_latency_ms !== null ? `${(c.totals.avg_latency_ms / 1000).toFixed(1)} s` : "–"} hint={c.engine.simulated ? "Simulated" : undefined} />
        <Kpi label="Escalations" value={c.totals.escalations} hint="Retried on a larger model after a weak check" />
        <Kpi label="Unsure answers" value={c.totals.low_confidence} hint={`${c.totals.errors} errors`} tone={c.totals.low_confidence ? "warn" : undefined} />
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="By feature" className="xl:col-span-2" pad={false}>
          <table className="w-full text-[13px]">
            <thead><tr className="border-b border-line2 text-left text-xs text-ink2"><th className="px-4 py-2 font-medium">Feature</th><th className="px-3 py-2 text-right font-medium">Requests</th><th className="px-3 py-2 text-right font-medium">Escalations</th><th className="px-3 py-2 text-right font-medium">Avg confidence</th><th className="px-4 py-2 text-right font-medium">Cost</th></tr></thead>
            <tbody>{c.by_feature.map((f) => (
              <tr key={f.feature} className="border-b border-line2 last:border-0">
                <td className="px-4 py-2">{FEATURE[f.feature] ?? label(f.feature)}</td>
                <td className="num px-3 py-2 text-right">{f.requests}</td>
                <td className="num px-3 py-2 text-right">{f.escalations}</td>
                <td className="num px-3 py-2 text-right">{f.avg_confidence !== null ? `${Math.round(f.avg_confidence * 100)}%` : "–"}</td>
                <td className="num px-4 py-2 text-right">{usd(f.cost_usd)}</td>
              </tr>))}
              {c.by_feature.length === 0 && <tr><td colSpan={5} className="px-4 py-6 text-center text-ink2">No AI requests in this period.</td></tr>}
            </tbody>
          </table>
        </Panel>
        <Panel title="Model calls by size" sub="NeuroRoute starts small and moves up only when a check fails.">
          {c.models.length ? <HBars data={c.models.map((m) => ({ name: ROLE[m.role] ?? m.role, value: m.calls }))} labelWidth={110} /> : <p className="text-[13px] text-ink2">No model calls yet.</p>}
        </Panel>
      </div>
      <Panel title="Guardrails" sub="Enforced in code, not by prompting.">
        <ul className="space-y-1.5 text-[13px]">{c.guardrails.map((g) => <li key={g} className="flex gap-2"><span className="text-good">✓</span><span>{g}</span></li>)}</ul>
        <p className="mt-3 text-xs text-ink2">For routing decisions, benchmark results against a fixed pipeline and the execution graph of each run, open the <a className="text-s1 hover:underline" href="#how">engine console</a> or its <a className="text-s1 hover:underline" href="#benchmark">benchmark page</a>.</p>
      </Panel>
    </div>
  );
}

function Requests() {
  const [feature, setFeature] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  return (
    <>
      <DataTable<Req> path={`${V1}/ai/requests`} params={{ feature }} rowKey={(x) => x.id} onRow={(x) => setOpen(x.id)} searchPlaceholder={null}
        toolbar={<Select className="!h-8 !w-56" value={feature} onChange={setFeature} placeholder="All features" options={Object.entries(FEATURE).map(([value, l]) => ({ value, label: l }))} />}
        empty="No AI requests yet."
        columns={[
          { key: "a", label: "When", render: (x) => <span className="text-xs">{fmtDateTime(x.at)}</span> },
          { key: "u", label: "Asked by", render: (x) => x.user ?? "–" },
          { key: "f", label: "Feature", render: (x) => <span className="text-xs">{FEATURE[x.feature] ?? label(x.feature)}</span> },
          { key: "q", label: "Question", render: (x) => <span className="line-clamp-2 max-w-md">{x.question}</span> },
          { key: "m", label: "Models", render: (x) => <span className="text-xs text-ink2">{x.provider_mode === "local" ? "None (local search)" : (x.models ?? "").split(",").map((m) => ROLE[m.trim()] ?? m).join(" → ")}</span> },
          { key: "c", label: "Confidence", align: "r", render: (x) => <span className="num">{x.confidence !== null ? `${Math.round(x.confidence * 100)}%` : "–"}</span> },
          { key: "$", label: "Cost", align: "r", render: (x) => <span className="num text-xs">{usd(x.cost_usd)}</span> },
          { key: "s", label: "Result", render: (x) => <div className="flex items-center gap-1"><Pill status={x.status} />{x.escalations > 0 && <Badge tone="warn">escalated</Badge>}</div> },
        ]} />
      {open && <RequestModal id={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function RequestModal({ id, onClose }: { id: number; onClose: () => void }) {
  const r = useApi<ReqDetail>(`${V1}/ai/requests/${id}`);
  const d = r.data;
  return (
    <Modal open wide onClose={onClose} title={d ? FEATURE[d.feature] ?? label(d.feature) : "Request"} sub={d ? fmtDateTime(d.at) : undefined}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {!d ? <Loading /> : <div className="space-y-3">
        <div><div className="text-xs text-ink2">Question</div><p className="text-[13px]">{d.question}</p></div>
        <div><div className="text-xs text-ink2">Answer shown to the user</div><p className="whitespace-pre-wrap text-[13px]">{d.answer ?? "–"}</p></div>
        {d.trace ? <QueryDetail r={d.trace} compact /> : <p className="text-[13px] text-ink2">No engine run for this request (answered by local search).</p>}
      </div>}
    </Modal>
  );
}

function WorkforceInsights() {
  const r = useApi<Insights>(`${V1}/ai/workforce-insights`);
  const [narr, setNarr] = useState<{ answer: string | null; advisory: string; simulated: boolean; confidence_level: string | null } | null>(null);
  const { busy, run } = useAction();
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  const tone = { action: "crit", watch: "warn", info: "neutral" } as const;
  return (
    <div className="space-y-4">
      <Panel title="Signals" sub={r.data.method} right={<Button icon="sparkle" disabled={busy || !r.data.signals.length}
        onClick={async () => { const x = await run(() => http.post<typeof narr>(`${V1}/ai/workforce-insights/narrative`, {})); if (x) setNarr(x); }}>{busy ? "Writing…" : "Summarise with AI"}</Button>}>
        {r.data.signals.length === 0 ? <p className="text-[13px] text-ink2">Nothing needs attention right now.</p> : (
          <div className="space-y-2">{r.data.signals.map((s) => (
            <div key={s.id} className="flex items-start gap-3 rounded-md border border-line2 p-3">
              <Badge tone={tone[s.severity]}>{s.severity === "action" ? "Act" : s.severity === "watch" ? "Watch" : "Info"}</Badge>
              <div className="min-w-0 flex-1"><div className="text-[13px] font-medium">{s.title}</div><div className="text-xs text-ink2">{s.detail}</div></div>
              {s.link && <a href={s.link} className="text-xs text-s1 hover:underline">Open</a>}
            </div>))}</div>
        )}
        <p className="mt-2 text-[11px] text-ink2">Signals are computed by fixed rules from the records. They are prompts to look, not conclusions about people.</p>
      </Panel>
      {narr && (
        <Panel title="AI summary">
          <p className="whitespace-pre-wrap text-[13px] leading-relaxed">{(narr.answer ?? "").replace(/^Based on the evidence:\s*/i, "").replace(/\n*Note: the sources include MOCK_SYNTHETIC[\s\S]*$/, "")}</p>
          <AiNote text={narr.advisory} simulated={narr.simulated} />
        </Panel>
      )}
    </div>
  );
}
