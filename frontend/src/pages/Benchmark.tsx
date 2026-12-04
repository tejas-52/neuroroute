import { useState, type ReactNode } from "react";
import { api } from "../api";
import { CostQuality, GroupedBars, HBars, Reliability } from "../components/charts";
import { Card, Empty, ErrorBox, PanelSkeleton, Segmented, SimBanner, SourceTag, Table, Term, useLoad } from "../components/ui";
import { TIER_LABEL, VARIANT_COLOR, alpha, VARIANT_LABEL, VARIANT_SHORT, compact, ms, num, pct, usdAuto } from "../theme";
import type { BenchSummary } from "../types";
import { Verdict } from "./Overview";

type Row = { label: ReactNode; get: (s: BenchSummary) => number | null; fmt: (x: number | null) => string; lower?: boolean; ci?: [number, number]; unit: "pts" | "pct" | "abs" };

/** Change from fixed to NeuroRoute, coloured only when it is outside noise (or when there is no interval, by direction). */
function Delta({ a, b, unit, lower, ci }: { a: number | null; b: number | null; unit: Row["unit"]; lower?: boolean; ci?: [number, number] }) {
  if (a == null || b == null) return <span className="text-ink3">–</span>;
  const d = unit === "pts" ? (b - a) * 100 : unit === "pct" ? (a ? ((b - a) / a) * 100 : 0) : b - a;
  const txt = unit === "pts" ? `${d >= 0 ? "+" : "−"}${Math.abs(d).toFixed(1)} pts` : unit === "pct" ? `${d >= 0 ? "+" : "−"}${Math.abs(d).toFixed(0)}%` : `${d >= 0 ? "+" : "−"}${Math.abs(d).toFixed(3)}`;
  const noise = ci ? ci[0] <= 0 && ci[1] >= 0 : false;
  const better = lower ? d < 0 : d > 0;
  const cls = noise || Math.abs(d) < 1e-9 ? "text-ink2" : better ? "text-good" : "text-crit";
  return <span className={`num ${cls}`}>{txt}</span>;
}

export default function Benchmark() {
  const b = useLoad(api.benchmark);
  const [show, setShow] = useState<"main" | "all">("main");
  if (b.error) return <Card><Empty icon="chart">No benchmark results yet. They appear here after the benchmark has been run (<code className="mono">make bench</code>).</Empty></Card>;
  if (!b.data) return <div className="space-y-4"><PanelSkeleton rows={8} /><PanelSkeleton height={220} /></div>;
  const { meta, summary: s, comparison: cmp, paired_bootstrap: ci } = b.data;
  const variants = show === "main" ? ["fixed", "adaptive"].filter((v) => s[v]) : Object.keys(s);
  const sim = meta.simulated;
  const tsci: [number, number] = [ci.task_success_diff[1] * 100, ci.task_success_diff[2] * 100];
  const acci: [number, number] | undefined = ci.accuracy_diff ? [ci.accuracy_diff[1] * 100, ci.accuracy_diff[2] * 100] : undefined;
  const rows: Row[] = [
    { label: <Term help="Answer is correct and complete, as judged by the scorer.">Task success</Term>, get: (x) => x.task_success_rate, fmt: (v) => pct(v), unit: "pts", ci: tsci },
    { label: "Quality (accuracy)", get: (x) => x.accuracy, fmt: (v) => pct(v), unit: "pts", ci: acci },
    { label: "Cost per question", get: (x) => x.avg_cost_usd, fmt: usdAuto, unit: "pct", lower: true },
    { label: "Latency P50", get: (x) => x.p50_latency_ms, fmt: ms, unit: "pct", lower: true },
    { label: "Latency P95", get: (x) => x.p95_latency_ms, fmt: ms, unit: "pct", lower: true },
    { label: "Tokens per question", get: (x) => x.avg_input_tokens + x.avg_output_tokens, fmt: (v) => compact(v), unit: "pct", lower: true },
    { label: "Model calls per question", get: (x) => x.avg_model_calls, fmt: (v) => num(v), unit: "pct", lower: true },
    { label: "Escalation rate", get: (x) => x.escalation_rate, fmt: (v) => pct(v), unit: "pts", lower: true },
    { label: <Term help="Expected calibration error: the average gap between stated confidence and real accuracy. Lower is better.">Confidence error (ECE)</Term>, get: (x) => x.ece, fmt: (v) => num(v, 3), unit: "abs", lower: true },
  ];
  const tiers = Object.keys(s.fixed.by_tier);
  return (
    <div className="space-y-4">
      <Card title="Fixed pipeline vs NeuroRoute"
        subtitle={<>Run <span className="mono">{meta.run_id}</span> · {meta.n_items} held-out {meta.split} questions · paired comparison with 95% bootstrap intervals</>}
        right={<><Segmented size="sm" label="Variants" value={show} onChange={setShow} options={[{ value: "main", label: "Fixed vs NeuroRoute" }, { value: "all", label: "All variants" }]} /><SourceTag source="test" simulated={sim} /></>} pad={false}>
        <div className="border-b border-line2 px-4 py-3 text-[13px] text-ink2">
          <Verdict cost={cmp.cost_change_pct} pts={cmp.task_success_change_pts} lo={tsci[0]} hi={tsci[1]} speed={cmp.p50_latency_change_pct} />
          {cmp.p95_latency_change_pct > 5 && <> The slowest 5% take <b className="font-medium text-ink">{cmp.p95_latency_change_pct.toFixed(0)}% longer</b>, because escalated questions call two models.</>}
        </div>
        <Table align={[undefined, ...variants.map(() => "r" as const), "r", "r"]}
          head={["Metric", ...variants.map((v) => <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-[2px]" style={{ background: VARIANT_COLOR[v] }} />{VARIANT_SHORT[v] ?? v}</span>), "Change vs fixed", "95% interval"]}
          rows={rows.map((row) => [
            <span className="text-ink2">{row.label}</span>,
            ...variants.map((v) => <span className={v === "adaptive" ? "text-ink" : "text-ink2"}>{row.fmt(row.get(s[v]))}</span>),
            <Delta a={row.get(s.fixed)} b={row.get(s.adaptive)} unit={row.unit} lower={row.lower} ci={row.ci} />,
            row.ci ? <span className={`num ${row.ci[0] <= 0 && row.ci[1] >= 0 ? "text-ink2" : "text-ink"}`} title={row.ci[0] <= 0 && row.ci[1] >= 0 ? "Includes zero: the difference could be chance" : undefined}>{row.ci[0].toFixed(1)} to {row.ci[1].toFixed(1)} pts{row.ci[0] <= 0 && row.ci[1] >= 0 ? " · not significant" : ""}</span> : <span className="text-ink3">–</span>,
          ])} />
        <div className="border-t border-line2 px-4 py-2.5 text-[11px] text-ink2">Green or red only when a change is in NeuroRoute's favour or against it; grey when the interval includes zero. Cost and latency intervals are not computed by this benchmark, so none are shown.</div>
      </Card>
      <SimBanner simulated={sim} what="Benchmark costs, tokens and latencies" />

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Task success by difficulty" subtitle="Share of questions answered correctly and completely, per labelled difficulty." right={<SourceTag source="test" simulated={sim} />}>
          <GroupedBars domain={[0, 100]} fmt={(v) => `${v.toFixed(0)}%`}
            data={tiers.map((t) => ({ name: `${TIER_LABEL[t] ?? t} (${s.fixed.by_tier[t].n})`, ...Object.fromEntries(variants.map((v) => [v, (s[v].by_tier[t]?.task_success_rate ?? 0) * 100])) }))}
            series={variants.map((v) => ({ key: v, label: VARIANT_LABEL[v] ?? v, color: VARIANT_COLOR[v] }))} />
        </Card>
        <Card title="Cost by difficulty" subtitle="USD per 1,000 questions. The fixed pipeline spends the same on every question." right={<SourceTag source="test" simulated={sim} />}>
          <GroupedBars fmt={(v) => `$${v.toFixed(2)}`}
            data={tiers.map((t) => ({ name: TIER_LABEL[t] ?? t, ...Object.fromEntries(variants.map((v) => [v, (s[v].by_tier[t]?.avg_cost_usd ?? 0) * 1000])) }))}
            series={variants.map((v) => ({ key: v, label: VARIANT_LABEL[v] ?? v, color: VARIANT_COLOR[v] }))} />
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="Cost vs task success" subtitle="Lower right is better." right={<SourceTag source="test" simulated={sim} />}>
          <CostQuality points={Object.keys(s).map((v) => ({ name: VARIANT_SHORT[v] ?? v, cost: s[v].avg_cost_usd * 1000, success: +(s[v].task_success_rate * 100).toFixed(1), color: VARIANT_COLOR[v] }))} />
        </Card>
        <Card title="Latency" subtitle="Median and slowest 5%." right={<SourceTag source="test" simulated={sim} />}>
          <HBars labelWidth={112} fmt={(v) => (v >= 1000 ? `${(v / 1000).toFixed(2)}s` : `${v.toFixed(0)}ms`)}
            data={variants.flatMap((v) => [{ name: `${VARIANT_SHORT[v]} P50`, value: s[v].p50_latency_ms, color: VARIANT_COLOR[v] }, { name: `${VARIANT_SHORT[v]} P95`, value: s[v].p95_latency_ms, color: alpha(VARIANT_COLOR[v], 60) }])} />
        </Card>
        <Card title="Can the confidence be trusted?" subtitle={`Points on the dashed line mean stated confidence matches accuracy. ECE ${num(s.adaptive.ece, 3)}, Brier ${num(s.adaptive.brier, 3)}.`} right={<SourceTag source="test" simulated={sim} />}>
          <Reliability bins={s.adaptive.reliability} color={VARIANT_COLOR.adaptive} />
        </Card>
      </div>

      <Card title="Routing quality" subtitle="How well NeuroRoute sized the first model, against the difficulty labels." right={<SourceTag source="test" simulated={sim} />} pad={false}>
        <Table align={[undefined, "r"]} head={["Measure", "NeuroRoute"]} rows={[
          ["Picked the right size first", pct(s.adaptive.routing_accuracy)],
          ["Started too small (a bigger model can still take over)", pct(s.adaptive.under_provisioned_rate)],
          ["Started bigger than needed", pct(s.adaptive.over_provisioned_rate)],
          ["Escalations that were unnecessary (first answer was already right)", pct(s.adaptive.unnecessary_escalation_rate)],
          ["Searched documents", `${pct(s.adaptive.retrieval_rate)} (fixed: ${pct(s.fixed.retrieval_rate)})`],
        ].map(([a, b2]) => [<span className="text-ink2">{a}</span>, b2])} />
      </Card>
      <ErrorBox error={null} />
    </div>
  );
}
