import { api } from "../api";
import { BandSeries, GroupedBars, StackedColumns } from "../components/charts";
import { Icon } from "../components/icons";
import { Card, Empty, ErrorBox, KpiStrip, PanelSkeleton, SectionTitle, SimBanner, SourceTag, Stat, StatusPill, Table, TweenNum, useLoad } from "../components/ui";
import { ACCENT, ROLE_COLOR, ROLE_LABEL, ROLE_ORDER, WARN, compact, ms, pct, usdAuto } from "../theme";
import { ago } from "./Executions";

/** The test-set headline in one plain sentence, worded from the numbers (including ties and losses). */
export function Verdict({ cost, lo, hi, pts, speed }: { cost: number; lo: number; hi: number; pts: number; speed: number }) {
  const cheaper = cost < 0 ? `${Math.abs(cost).toFixed(0)}% cheaper` : `${cost.toFixed(0)}% more expensive`;
  const faster = speed < 0 ? `${Math.abs(speed).toFixed(0)}% faster at the median` : `${speed.toFixed(0)}% slower at the median`;
  const quality = lo <= 0 && hi >= 0 ? "with no measurable difference in task success"
    : pts > 0 ? `and ${pts.toFixed(1)} points better on task success` : `but ${Math.abs(pts).toFixed(1)} points worse on task success`;
  return <>NeuroRoute is <b className="font-medium text-ink">{cheaper}</b> and <b className="font-medium text-ink">{faster}</b> than always using the largest model, {quality}.</>;
}

/** Group a per-request series into n buckets for "over time" bars. */
function buckets<T>(arr: T[], n: number) {
  const size = Math.max(1, Math.ceil(arr.length / n));
  const out: { from: number; to: number; items: T[] }[] = [];
  for (let i = 0; i < arr.length; i += size) out.push({ from: i + 1, to: Math.min(arr.length, i + size), items: arr.slice(i, i + size) });
  return out;
}

/** An executed path as compact step tokens. */
export function PathChain({ path }: { path: string }) {
  const parts = path.split(" → ").filter((p) => p !== "classify" && p !== "complexity" && p !== "final");
  return (
    <span className="flex flex-wrap items-center gap-1">
      {parts.map((p, i) => {
        const role = p.startsWith("model_") ? p.slice(6).replace(/_\d+$/, "") : null;
        const esc = p.startsWith("escalate");
        return (
          <span key={i} className="inline-flex items-center gap-1">
            {i > 0 && <span className="text-ink3">›</span>}
            <span className={`mono inline-flex items-center gap-1 rounded border px-1 text-[10.5px] ${esc ? "border-warn/40 text-warn-ink" : "border-line text-ink2"}`}>
              {role && <span className="h-2 w-[3px] rounded-sm" style={{ background: ROLE_COLOR[role] }} />}
              {role ? (ROLE_LABEL[role] ?? role).replace(" model", "") : p.replace(/_\d+$/, "").replace("_fallback", "")}
            </span>
          </span>
        );
      })}
    </span>
  );
}

export default function Overview() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const recent = useLoad(() => api.traces(8));
  const o = m.data?.overview;
  const series = m.data?.series ?? [];
  const sim = o ? o.simulated_requests > 0 : undefined;
  const r = m.data?.routing;
  const roles = ROLE_ORDER.filter((k) => r && ((r.selected_role[k] ?? 0) + (r.final_role[k] ?? 0)) > 0);
  const tail = series.slice(-40);
  const bk = buckets(series, 12);
  const totalPaths = r ? r.top_paths.reduce((a, [, n]) => a + n, 0) : 0;
  const cmp = b.data?.comparison, ci = b.data?.paired_bootstrap;

  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} onRetry={m.reload} what="Couldn't load the live numbers" />
      {b.data && cmp && ci && (
        <a href="#benchmark" className="group flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-line bg-panel px-4 py-2.5 text-[13px] text-ink2 transition-colors hover:border-line-hover">
          <span className="hidden text-[11px] font-medium uppercase tracking-[0.08em] text-ink3 sm:inline">Benchmark</span>
          <span className="min-w-0 basis-full sm:basis-0 sm:flex-1"><Verdict cost={cmp.cost_change_pct} pts={cmp.task_success_change_pts} lo={ci.task_success_diff[1] * 100} hi={ci.task_success_diff[2] * 100} speed={cmp.p50_latency_change_pct} /></span>
          <SourceTag source="test" simulated={b.data.meta.simulated} />
          <Icon name="chevron" size={13} className="text-ink3 group-hover:text-ink" />
        </a>
      )}

      {!m.data && !m.error && <PanelSkeleton height={64} />}
      {o && o.total_requests > 0 && (
        <>
          <SectionTitle right={<SourceTag source="server" simulated={sim} />}>Traffic on this server</SectionTitle>
          <SimBanner simulated={!!sim} what={`${o.simulated_requests} of ${o.total_requests} requests`} />
          <KpiStrip cols={8}>
            <Stat label="Total requests" value={<TweenNum value={o.total_requests} fmt={(x) => compact(x)} />} hint={`${compact(o.total_tokens)} tokens`} />
            <Stat label="Successful" value={pct(o.success_rate)} hint={`${compact(o.successful_requests)} answered`} tone={o.success_rate >= 0.95 ? "good" : o.success_rate < 0.8 ? "warn" : undefined} />
            <Stat label="Avg latency" value={ms(o.avg_latency_ms)} spark={tail.map((s) => s.latency_ms)} hint="last 40" />
            <Stat label="P50 / P95" value={<span>{ms(o.p50_latency_ms)}<span className="text-ink3"> / </span>{ms(o.p95_latency_ms)}</span>} help="Median and 95th-percentile response time: half of requests are faster than P50; only 5% are slower than P95." />
            <Stat label="Avg cost / request" value={usdAuto(o.avg_cost_usd)} spark={tail.map((s) => s.cost_usd)} hint={`total ${usdAuto(o.total_cost_usd)}`} />
            <Stat label="Tokens" value={compact(o.total_tokens)} hint={`${compact(o.input_tokens)} in · ${compact(o.output_tokens)} out`} />
            <Stat label="Escalation rate" value={pct(o.escalation_rate)} help="How often the first model wasn't confident enough and a bigger model took over." tone={o.escalation_rate > 0.25 ? "warn" : undefined} hint="passed to a bigger model" />
            <Stat label="Avg confidence" value={pct(o.avg_confidence, 0)} spark={tail.map((s) => s.confidence ?? NaN)} hint="last 40" />
          </KpiStrip>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <Card title="Latency per request" subtitle="Each dot is one request; lines show the rolling median and slowest 5%." right={<SourceTag source="server" simulated={sim} />}>
              <BandSeries data={series.map((s) => s.latency_ms)} unit="request latency" fmt={(v) => (v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${v.toFixed(0)}ms`)} />
            </Card>
            <Card title="Model distribution" subtitle="First model picked vs the model that gave the final answer." right={<SourceTag source="server" simulated={sim} />}>
              {r && <GroupedBars height={200} data={roles.map((k) => ({ name: (ROLE_LABEL[k] ?? k).replace(" model", ""), first: r.selected_role[k] ?? 0, final: r.final_role[k] ?? 0 }))}
                series={[{ key: "first", label: "first pick", color: "var(--color-r-t1)" }, { key: "final", label: "final answer", color: ACCENT }]} />}
            </Card>
          </div>

          <div className="grid gap-4 xl:grid-cols-2">
            <Card title="Final model over time" subtitle={`Requests grouped into ${bk.length} equal batches, oldest first.`}>
              <StackedColumns data={bk.map((g) => ({ name: `${g.from}–${g.to}`, ...Object.fromEntries(ROLE_ORDER.map((k) => [k, g.items.filter((s) => (s.role ?? "None") === k).length])) }))}
                series={ROLE_ORDER.filter((k) => series.some((s) => (s.role ?? "None") === k)).map((k) => ({ key: k, label: ROLE_LABEL[k] ?? k, color: ROLE_COLOR[k] }))} />
            </Card>
            <Card title="Escalation frequency" subtitle="Share of requests in each batch that were passed to a bigger model.">
              <StackedColumns data={bk.map((g) => ({ name: `${g.from}–${g.to}`, escalated: g.items.filter((s) => s.escalated).length, kept: g.items.filter((s) => !s.escalated).length }))}
                series={[{ key: "escalated", label: "escalated", color: WARN }, { key: "kept", label: "answered by first model", color: "var(--color-node)" }]} />
            </Card>
          </div>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <Card title="Routing decisions" subtitle="Most common execution paths (classify and complexity run every time and are left out)." pad={false}>
              {r && <Table dense head={["Path", "Requests", "Share"]} align={[undefined, "r", "r"]} rows={r.top_paths.map(([p, n]) => [
                <PathChain path={p} />, n,
                <span className="inline-flex items-center justify-end gap-2"><span className="hidden h-1 w-16 rounded-full bg-sunken sm:block"><span className="block h-1 rounded-full bg-s1" style={{ width: `${(n / Math.max(1, totalPaths)) * 100}%` }} /></span>{pct(n / Math.max(1, totalPaths), 0)}</span>,
              ])} />}
            </Card>
            <Card title="Recent executions" right={<a href="#executions" className="inline-flex items-center gap-1 text-xs text-s1 hover:underline">All executions <Icon name="chevron" size={11} /></a>} pad={false}>
              {recent.data?.length ? <Table dense head={["Question", "Result", "Cost", "Latency"]} align={[undefined, undefined, "r", "r"]}
                onRow={(i) => { window.location.hash = `#executions/${recent.data![i].request_id}`; }}
                rows={recent.data.map((t) => [
                  <span className="block max-w-[16rem] truncate" title={`${t.query} · ${ago(t.created_at)}`}>{t.query}</span>,
                  <span className="inline-flex items-center gap-2"><StatusPill status={t.status} />{t.escalations > 0 && <span className="text-[11px] text-warn" title="escalated">↑{t.escalations}</span>}</span>, usdAuto(t.cost_usd), ms(t.latency_ms),
                ])} /> : recent.data ? <Empty>No requests yet.</Empty> : <div className="p-4"><PanelSkeleton rows={4} /></div>}
            </Card>
          </div>
        </>
      )}
      {o && o.total_requests === 0 && <Card><Empty action={{ label: "Ask a question", href: "#playground" }} icon="overview">No traffic on this server yet. Ask a question and the dashboard fills in.</Empty></Card>}
    </div>
  );
}
