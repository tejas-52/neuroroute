import { api } from "../api";
import { StackedShare } from "../components/charts";
import { Card, Empty, ErrorBox, PanelSkeleton, SectionTitle, SourceTag, Table, useLoad } from "../components/ui";
import { ROLE_COLOR, ROLE_HINT, ROLE_LABEL, ROLE_ORDER, VARIANT_LABEL, compact, ms, pct, usdAuto } from "../theme";
import type { QueryResponse } from "../types";
import { ago } from "./Executions";
import { PathChain } from "./Overview";

/** Selection history: one cell per request (oldest → newest), coloured by the model that answered. */
function SelectionStrip({ roles }: { roles: { role: string | null; escalated: boolean }[] }) {
  const last = roles.slice(-120);
  return (
    <div>
      <div className="flex h-6 gap-px overflow-hidden rounded-sm" role="img" aria-label={`Final model for the last ${last.length} requests`}>
        {last.map((r, i) => (
          <span key={i} className="relative min-w-[2px] flex-1" style={{ background: ROLE_COLOR[r.role ?? "None"] }} title={`#${roles.length - last.length + i + 1}: ${ROLE_LABEL[r.role ?? "None"]}${r.escalated ? " (escalated)" : ""}`}>
            {r.escalated && <span className="absolute inset-x-0 top-0 h-1 bg-warn" />}
          </span>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-[10px] text-ink3"><span>older</span><span>amber tick = escalated</span><span>newest</span></div>
    </div>
  );
}

export default function Routing() {
  const cfg = useLoad(api.configCached);
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  // routing reasons live on each run; open the latest few to show why models were chosen
  const why = useLoad(async () => {
    const t = await api.traces(10);
    return (await Promise.all(t.filter((x) => x.mode === "adaptive").slice(0, 6).map((x) => api.trace(x.request_id).catch(() => null)))).filter(Boolean) as QueryResponse[];
  });
  const r = m.data?.routing, c = m.data?.cost;
  const series = m.data?.series ?? [];
  const sim = m.data ? m.data.overview.simulated_requests > 0 : undefined;
  const models = cfg.data ? Object.entries(cfg.data.models).sort((a, z) => ROLE_ORDER.indexOf(a[0]) - ROLE_ORDER.indexOf(z[0])) : [];
  const nFirst = r ? Object.values(r.selected_role).reduce((a, x) => a + x, 0) : 0;
  const nFinal = r ? Object.values(r.final_role).reduce((a, x) => a + x, 0) : 0;
  const variants = b.data ? Object.keys(b.data.summary) : [];

  return (
    <div className="space-y-4">
      <ErrorBox error={m.error ?? cfg.error} onRetry={() => { m.reload(); cfg.reload(); }} what="Couldn't load the numbers" />
      <Card title="Model registry" subtitle="Models NeuroRoute can route to, with list prices and how this server has used them." pad={false}
        right={<><SourceTag source="config" />{m.data && <SourceTag source="server" simulated={sim} />}</>}>
        {!cfg.data ? <div className="p-4"><PanelSkeleton rows={5} /></div> : (
          <Table align={[undefined, undefined, "r", "r", "r", "r", "r", "r", "r"]}
            head={["Model", "Model id", "Price in / out per 1M", "First pick", "Final answer", "Calls", "Avg latency", "Spend", "Failures"]}
            rows={models.map(([role, mm]) => {
              const u = c?.by_model[role];
              return [
                <span className="inline-flex items-center gap-2" title={ROLE_HINT[role]}><span className="h-3.5 w-[3px] rounded-sm" style={{ background: ROLE_COLOR[role] }} /><span><span className="block text-ink">{ROLE_LABEL[role] ?? role}</span><span className="block text-[11px] text-ink2">{mm.display_name}{mm.optional ? " · optional" : ""}</span></span></span>,
                <span className="mono text-ink2">{mm.model_id ?? <span className="text-ink3">not configured</span>}</span>,
                <span className="num">${mm.price_in_per_m.toFixed(2)} / ${mm.price_out_per_m.toFixed(2)}</span>,
                r ? pct((r.selected_role[role] ?? 0) / Math.max(1, nFirst), 0) : "–",
                r ? pct((r.final_role[role] ?? 0) / Math.max(1, nFinal), 0) : "–",
                u ? compact(u.calls) : <span className="text-ink3">0</span>, u ? ms(u.avg_latency_ms) : "–", u ? usdAuto(u.cost_usd) : "–",
                u ? (u.failures ? <span className="text-crit">{u.failures}</span> : <span className="text-ink3">0</span>) : "–",
              ];
            })} />
        )}
      </Card>

      {r && series.length > 0 ? (
        <>
          <div className="grid gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <Card title="Selection history" subtitle={`Which model gave the final answer, for the last ${Math.min(120, series.length)} requests.`} right={<SourceTag source="server" simulated={sim} />}>
              <SelectionStrip roles={series.map((s) => ({ role: s.role, escalated: s.escalated }))} />
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-ink2">
                {ROLE_ORDER.filter((k) => series.some((s) => (s.role ?? "None") === k)).map((k) => <span key={k} className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-[2px]" style={{ background: ROLE_COLOR[k] }} />{ROLE_LABEL[k]}</span>)}
              </div>
            </Card>
            <Card title="Data and tools used" subtitle="Steps the planner added before the model ran." right={<SourceTag source="server" simulated={sim} />} pad={false}>
              <Table dense align={[undefined, "r", "r"]} head={["Step", "Requests", "Share"]} rows={Object.entries(r.tool_usage).sort((a, z) => z[1] - a[1]).map(([k, v]) => [
                <span className="mono">{k}</span>, v, pct(v / Math.max(1, nFirst), 0)])} />
            </Card>
          </div>

          <Card title="Why it chose" subtitle="Routing reasons from the latest NeuroRoute requests, as recorded by the planner and the confidence checks." right={<SourceTag source="server" simulated={sim} />} pad={false}>
            {!why.data ? <div className="p-4"><PanelSkeleton rows={4} /></div> : why.data.length ? (
              <Table head={["Request", "Path", "Reasons", ""]} onRow={(i) => { window.location.hash = `#executions/${why.data![i].request_id}`; }}
                rows={why.data.map((q) => [
                  <span className="block max-w-[16rem] truncate" title={q.query}>{q.query}</span>,
                  <PathChain path={(q.routing.executed_path ?? []).join(" → ")} />,
                  <ul className="space-y-0.5 text-[11.5px] text-ink2">{[...(q.routing.reasons ?? []), ...(q.routing.decisions ?? []).map((d) => d.reason)].slice(0, 3).map((x, i) => <li key={i} className="mono">{x}</li>)}</ul>,
                  <span className="whitespace-nowrap text-ink3">{ago(q.created_at)}</span>,
                ])} />
            ) : <Empty>No NeuroRoute requests yet.</Empty>}
          </Card>
        </>
      ) : m.data ? <Card><Empty action={{ label: "Ask a question", href: "#playground" }} icon="layers">No requests on this server yet.</Empty></Card> : null}

      {b.data && (
        <>
          <SectionTitle right={<SourceTag source="test" simulated={b.data.meta.simulated} />}>On the test set</SectionTitle>
          <Card title="Which model gave the final answer" subtitle="NeuroRoute spreads questions across model sizes; the fixed pipeline always uses the largest.">
            <StackedShare labelWidth={170} data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, ...b.data!.summary[v].final_role_mix }))}
              series={ROLE_ORDER.filter((k) => variants.some((v) => b.data!.summary[v].final_role_mix[k])).map((k) => ({ key: k, label: ROLE_LABEL[k], color: ROLE_COLOR[k] }))} />
          </Card>
        </>
      )}
    </div>
  );
}
