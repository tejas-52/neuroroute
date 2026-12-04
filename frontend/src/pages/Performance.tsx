import { api } from "../api";
import { GroupedBars, HBars, Reliability, SeriesLine } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, Table, useLoad } from "../components/ui";
import { VARIANT_COLOR, VARIANT_LABEL, ms, num, pct } from "../theme";

export default function Performance() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const s = b.data?.summary;
  const variants = s ? Object.keys(s) : [];
  const tag = b.data && <Badge tone={b.data.meta.simulated ? "sim" : "real"}>{b.data.meta.simulated ? "SIMULATED" : "real"}</Badge>;
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} />
      {s && (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Benchmark: p50 latency" right={tag}>
              <HBars data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, value: s[v].p50_latency_ms, color: VARIANT_COLOR[v] }))} fmt={(v) => `${v.toFixed(0)} ms`} />
            </Card>
            <Card title="Benchmark: p95 latency" right={tag}>
              <HBars data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, value: s[v].p95_latency_ms, color: VARIANT_COLOR[v] }))} fmt={(v) => `${v.toFixed(0)} ms`} />
            </Card>
          </div>
          <Card title="Benchmark: accuracy by complexity tier" right={tag}>
            <GroupedBars data={Object.keys(s.fixed.by_tier).map((t) => ({ name: `tier ${t} (n=${s.fixed.by_tier[t].n})`, ...Object.fromEntries(variants.map((v) => [v, (s[v].by_tier[t]?.accuracy ?? 0) * 100])) }))}
              series={variants.map((v) => ({ key: v, label: VARIANT_LABEL[v] ?? v, color: VARIANT_COLOR[v] }))} fmt={(v) => `${v.toFixed(0)}%`} domain={[0, 100]} />
          </Card>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Benchmark: confidence reliability (NeuroRoute)" subtitle={`ECE ${num(s.adaptive.ece, 3)} · Brier ${num(s.adaptive.brier, 3)}. Points on the dashed line are perfectly calibrated; hover a point for how many answers it holds.`} right={tag}>
              <Reliability bins={s.adaptive.reliability} color={VARIANT_COLOR.adaptive} />
            </Card>
            <Card title="Benchmark: all metrics" right={tag}>
              <Table head={["metric", ...variants.map((v) => VARIANT_LABEL[v] ?? v)]} rows={[
                ["task success", ...variants.map((v) => pct(s[v].task_success_rate))],
                ["accuracy", ...variants.map((v) => pct(s[v].accuracy))],
                ["model calls / q", ...variants.map((v) => num(s[v].avg_model_calls))],
                ["tokens / q", ...variants.map((v) => (s[v].avg_input_tokens + s[v].avg_output_tokens).toFixed(0))],
                ["escalation rate", ...variants.map((v) => pct(s[v].escalation_rate))],
                ["ECE", ...variants.map((v) => num(s[v].ece, 3))],
                ["p50 / p95", ...variants.map((v) => `${ms(s[v].p50_latency_ms)} / ${ms(s[v].p95_latency_ms)}`)],
              ]} />
            </Card>
          </div>
        </>
      )}
      {m.data && m.data.series.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Card title="Live: latency per request"><SeriesLine data={m.data.series} dataKey="latency_ms" color="#257de0" fmt={(v) => v.toFixed(0)} label="latency (ms)" /></Card>
          <Card title="Live: confidence per request"><SeriesLine data={m.data.series} dataKey="confidence" color="#6a4ce2" fmt={(v) => v.toFixed(2)} label="confidence" /></Card>
        </div>
      ) : <Card><Empty>No live requests yet.</Empty></Card>}
    </div>
  );
}
