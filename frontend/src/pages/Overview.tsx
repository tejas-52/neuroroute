import { api } from "../api";
import { SeriesLine } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, SimBanner, Stat, useLoad } from "../components/ui";
import { ms, num, pct, usd } from "../theme";

export default function Overview() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const o = m.data?.overview;
  const cmp = b.data?.comparison;
  const ci = b.data?.paired_bootstrap;
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} />
      {b.data && cmp && ci && (
        <Card title="Benchmark headline: NeuroRoute (B) vs fixed pipeline (A)"
          subtitle={`${b.data.meta.n_items} held-out ${b.data.meta.split}-split questions · run ${b.data.meta.run_id}`}
          right={<Badge tone={b.data.meta.simulated ? "sim" : "real"}>{b.data.meta.simulated ? "SIMULATED" : "real models"}</Badge>}>
          <div className="grid gap-3 md:grid-cols-4">
            <Stat label="cost per question" value={`${cmp.cost_change_pct.toFixed(0)}%`} hint={`${usd(b.data.summary.fixed.avg_cost_usd, 6)} → ${usd(b.data.summary.adaptive.avg_cost_usd, 6)}`} />
            <Stat label="task success" value={`${cmp.task_success_change_pts >= 0 ? "+" : ""}${cmp.task_success_change_pts.toFixed(1)} pts`}
              hint={`95% CI ${(ci.task_success_diff[1] * 100).toFixed(1)} to ${(ci.task_success_diff[2] * 100).toFixed(1)}`} />
            <Stat label="p50 latency" value={`${cmp.p50_latency_change_pct.toFixed(0)}%`} hint={`p95 ${cmp.p95_latency_change_pct.toFixed(0)}%`} />
            <Stat label="tokens per question" value={`${cmp.tokens_change_pct.toFixed(0)}%`} hint={`ECE ${num(b.data.summary.fixed.ece, 3)} → ${num(b.data.summary.adaptive.ece, 3)}`} />
          </div>
          <p className="mt-3 text-xs text-ink2">A confidence interval that includes 0 means the difference can't be told apart from noise on this sample.</p>
          <div className="mt-2"><SimBanner simulated={b.data.meta.simulated} what="Benchmark numbers" /></div>
        </Card>
      )}
      {!b.data && !b.error && null}
      {b.error && <Card title="Benchmark"><Empty>No benchmark yet. Run <code>python ../scripts/run_benchmark.py</code> from backend/.</Empty></Card>}

      <h2 className="pt-2 text-sm font-semibold text-ink2">Live traffic (requests sent to this server)</h2>
      {o && o.total_requests > 0 ? (
        <>
          <SimBanner simulated={o.simulated_requests > 0} what={`${o.simulated_requests} of ${o.total_requests} requests`} />
          <div className="grid gap-3 md:grid-cols-4">
            <Stat label="requests" value={o.total_requests} hint={`${pct(o.success_rate)} answered with status ok`} />
            <Stat label="avg cost" value={usd(o.avg_cost_usd, 6)} hint={`total ${usd(o.total_cost_usd, 4)}`} />
            <Stat label="latency p50 / p95" value={ms(o.p50_latency_ms)} hint={`p95 ${ms(o.p95_latency_ms)}`} />
            <Stat label="escalation rate" value={pct(o.escalation_rate)} hint={`avg confidence ${num(o.avg_confidence)}`} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Latency per request"><SeriesLine data={m.data!.series} dataKey="latency_ms" color="#257de0" fmt={(v) => `${v.toFixed(0)}`} label="latency (ms)" /></Card>
            <Card title="Cost per request (USD)"><SeriesLine data={m.data!.series} dataKey="cost_usd" color="#f47230" fmt={(v) => v.toFixed(5)} label="cost" /></Card>
          </div>
        </>
      ) : <Card><Empty>No live requests yet. Try the Playground.</Empty></Card>}
    </div>
  );
}
