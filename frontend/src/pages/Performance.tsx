import { api } from "../api";
import { GroupedBars, HBars, Reliability, SeriesLine } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, Table, useLoad } from "../components/ui";
import { TIER_LABEL, VARIANT_COLOR, VARIANT_LABEL, ms, num, pct } from "../theme";

export default function Performance() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const s = b.data?.summary;
  const variants = s ? Object.keys(s) : [];
  const tag = b.data && <Badge tone={b.data.meta.simulated ? "sim" : "real"}>{b.data.meta.simulated ? "SIMULATED" : "real"}</Badge>;
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} onRetry={m.reload} what="Couldn't load the numbers" />
      {s && (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Typical response time (median)" subtitle="Half of questions were answered faster than this." right={tag}>
              <HBars data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, value: s[v].p50_latency_ms, color: VARIANT_COLOR[v] }))} fmt={(v) => `${v.toFixed(0)} ms`} />
            </Card>
            <Card title="Slowest 5% of questions (p95)" subtitle="95% of questions were answered faster than this." right={tag}>
              <HBars data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, value: s[v].p95_latency_ms, color: VARIANT_COLOR[v] }))} fmt={(v) => `${v.toFixed(0)} ms`} />
            </Card>
          </div>
          <Card title="Share answered correctly, by difficulty" right={tag}>
            <GroupedBars data={Object.keys(s.fixed.by_tier).map((t) => ({ name: `${TIER_LABEL[t] ?? `level ${t}`} (${s.fixed.by_tier[t].n} q)`, ...Object.fromEntries(variants.map((v) => [v, (s[v].by_tier[t]?.accuracy ?? 0) * 100])) }))}
              series={variants.map((v) => ({ key: v, label: VARIANT_LABEL[v] ?? v, color: VARIANT_COLOR[v] }))} fmt={(v) => `${v.toFixed(0)}%`} domain={[0, 100]} />
          </Card>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Can NeuroRoute's confidence be trusted?" subtitle={`When it says "80% sure", is it right about 80% of the time? Points on the dashed line mean yes. Confidence error (ECE) ${num(s.adaptive.ece, 3)}, lower is better; Brier ${num(s.adaptive.brier, 3)}.`} right={tag}>
              <Reliability bins={s.adaptive.reliability} color={VARIANT_COLOR.adaptive} />
            </Card>
            <Card title="All test-set numbers" right={tag}>
              <Table head={["metric", ...variants.map((v) => VARIANT_LABEL[v] ?? v)]} rows={[
                ["task success (correct and complete)", ...variants.map((v) => pct(s[v].task_success_rate))],
                ["accuracy", ...variants.map((v) => pct(s[v].accuracy))],
                ["model calls per question", ...variants.map((v) => num(s[v].avg_model_calls))],
                ["tokens per question", ...variants.map((v) => (s[v].avg_input_tokens + s[v].avg_output_tokens).toFixed(0))],
                ["passed to a bigger model", ...variants.map((v) => pct(s[v].escalation_rate))],
                ["confidence error (ECE, lower is better)", ...variants.map((v) => num(s[v].ece, 3))],
                ["typical / slowest 5% time", ...variants.map((v) => `${ms(s[v].p50_latency_ms)} / ${ms(s[v].p95_latency_ms)}`)],
              ]} />
            </Card>
          </div>
        </>
      )}
      {m.data && m.data.series.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Card title="On this server: response time per question"><SeriesLine data={m.data.series} dataKey="latency_ms" color="#257de0" fmt={(v) => v.toFixed(0)} label="latency (ms)" /></Card>
          <Card title="On this server: confidence per question"><SeriesLine data={m.data.series} dataKey="confidence" color="#6a4ce2" fmt={(v) => v.toFixed(2)} label="confidence" /></Card>
        </div>
      ) : m.data ? <Card><Empty action={{ label: "Ask a question", href: "#playground" }}>No questions asked on this server yet.</Empty></Card> : null}
    </div>
  );
}
