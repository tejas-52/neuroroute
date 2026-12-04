import { api } from "../api";
import { GroupedBars, HBars } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, Stat, Table, useLoad } from "../components/ui";
import { ROLE_COLOR, VARIANT_COLOR, VARIANT_LABEL, ms, usd } from "../theme";

export default function Cost() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const c = m.data?.cost;
  const s = b.data?.summary;
  const variants = s ? Object.keys(s) : [];
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} />
      {s && (
        <div className="grid gap-4 md:grid-cols-2">
          <Card title="Benchmark: cost per 1,000 questions" right={<Badge tone={b.data!.meta.simulated ? "sim" : "real"}>{b.data!.meta.simulated ? "SIMULATED" : "real"}</Badge>}>
            <HBars data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, value: s[v].avg_cost_usd * 1000, color: VARIANT_COLOR[v] }))} fmt={(v) => `$${v.toFixed(3)}`} />
          </Card>
          <Card title="Benchmark: cost per question by complexity tier" subtitle="A spends the same on every question; B spends on the hard ones">
            <GroupedBars data={Object.keys(s.fixed.by_tier).map((t) => ({ name: `tier ${t}`, fixed: s.fixed.by_tier[t].avg_cost_usd * 1000, adaptive: (s.adaptive.by_tier[t]?.avg_cost_usd ?? 0) * 1000 }))}
              series={[{ key: "fixed", label: VARIANT_LABEL.fixed, color: VARIANT_COLOR.fixed }, { key: "adaptive", label: VARIANT_LABEL.adaptive, color: VARIANT_COLOR.adaptive }]}
              fmt={(v) => `$${v.toFixed(2)}`} />
            <p className="text-xs text-ink2">USD per 1,000 questions.</p>
          </Card>
        </div>
      )}
      {c && Object.keys(c.by_model).length ? (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <Stat label="live spend" value={usd(m.data!.overview.total_cost_usd, 5)} />
            <Stat label="fixed pipeline, same requests (estimate)" value={usd(c.fixed_pipeline_estimate_usd, 5)} />
            <Stat label="estimated saving" value={`${c.savings_vs_fixed_pct.toFixed(0)}%`} hint={c.note} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Live: spend by model role">
              <HBars data={Object.entries(c.by_model).map(([k, v]) => ({ name: k, value: v.cost_usd, color: ROLE_COLOR[k] }))} fmt={(v) => `$${v.toFixed(5)}`} />
            </Card>
            <Card title="Live: per-model usage">
              <Table head={["role", "calls", "in tokens", "out tokens", "cost", "avg latency", "failures"]}
                rows={Object.entries(c.by_model).map(([k, v]) => [k, v.calls, v.input_tokens, v.output_tokens, usd(v.cost_usd, 5), ms(v.avg_latency_ms), v.failures])} />
            </Card>
          </div>
        </>
      ) : <Card><Empty>No live model calls yet.</Empty></Card>}
    </div>
  );
}
