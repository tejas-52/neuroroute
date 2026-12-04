import { api } from "../api";
import { GroupedBars, HBars } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, Stat, Table, useLoad } from "../components/ui";
import { TIER_LABEL, ROLE_COLOR, ROLE_LABEL, VARIANT_COLOR, VARIANT_LABEL, ms, usd } from "../theme";

export default function Cost() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const c = m.data?.cost;
  const s = b.data?.summary;
  const variants = s ? Object.keys(s) : [];
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} onRetry={m.reload} what="Couldn't load the numbers" />
      {s && (
        <div className="grid gap-4 md:grid-cols-2">
          <Card title="Test set: cost per 1,000 questions" right={<Badge tone={b.data!.meta.simulated ? "sim" : "real"}>{b.data!.meta.simulated ? "SIMULATED" : "real"}</Badge>}>
            <HBars data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, value: s[v].avg_cost_usd * 1000, color: VARIANT_COLOR[v] }))} fmt={(v) => `$${v.toFixed(3)}`} />
          </Card>
          <Card title="Test set: cost by question difficulty" subtitle="The fixed pipeline spends the same on every question; NeuroRoute spends on the hard ones.">
            <GroupedBars data={Object.keys(s.fixed.by_tier).map((t) => ({ name: TIER_LABEL[t] ?? `level ${t}`, fixed: s.fixed.by_tier[t].avg_cost_usd * 1000, adaptive: (s.adaptive.by_tier[t]?.avg_cost_usd ?? 0) * 1000 }))}
              series={[{ key: "fixed", label: VARIANT_LABEL.fixed, color: VARIANT_COLOR.fixed }, { key: "adaptive", label: VARIANT_LABEL.adaptive, color: VARIANT_COLOR.adaptive }]}
              fmt={(v) => `$${v.toFixed(2)}`} />
            <p className="text-xs text-ink2">USD per 1,000 questions.</p>
          </Card>
        </div>
      )}
      {c && Object.keys(c.by_model).length ? (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <Stat label="Spent on this server" value={usd(m.data!.overview.total_cost_usd, 5)} />
            <Stat label="Largest model, same questions (estimate)" value={usd(c.fixed_pipeline_estimate_usd, 5)} />
            <Stat label="Estimated saving" value={`${c.savings_vs_fixed_pct.toFixed(0)}%`} hint={c.note} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="On this server: spend by model size">
              <HBars data={Object.entries(c.by_model).map(([k, v]) => ({ name: ROLE_LABEL[k] ?? k, value: v.cost_usd, color: ROLE_COLOR[k] }))} fmt={(v) => `$${v.toFixed(5)}`} />
            </Card>
            <Card title="On this server: usage by model size">
              <Table head={["model", "calls", "tokens in", "tokens out", "cost", "avg time", "failures"]}
                rows={Object.entries(c.by_model).map(([k, v]) => [ROLE_LABEL[k] ?? k, v.calls, v.input_tokens, v.output_tokens, usd(v.cost_usd, 5), ms(v.avg_latency_ms), v.failures])} />
            </Card>
          </div>
        </>
      ) : m.data ? <Card><Empty action={{ label: "Ask a question", href: "#playground" }}>No questions asked on this server yet.</Empty></Card> : null}
    </div>
  );
}
