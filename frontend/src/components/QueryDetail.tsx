import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { QueryResponse } from "../types";
import { GRID, INK2, ROLE_COLOR, ms, num, pct, usd } from "../theme";
import GraphView from "./GraphView";
import { Badge, Card, SimBanner, StatusPill, Table } from "./ui";

function Meter({ label, used, max, fmt }: { label: string; used: number; max: number; fmt: (x: number) => string }) {
  const share = max ? Math.min(used / max, 1) : 0;
  return (
    <div>
      <div className="flex justify-between text-xs"><span className="text-ink2">{label}</span><span className="num">{fmt(used)} / {fmt(max)}</span></div>
      <div className="mt-1 h-2 rounded-full bg-stone-100">
        <div className="h-2 rounded-full" style={{ width: `${Math.max(share * 100, 1)}%`, background: share > 0.85 ? "#dc3c3d" : "#257de0" }} />
      </div>
    </div>
  );
}

export default function QueryDetail({ r }: { r: QueryResponse }) {
  const cd = r.confidence_detail;
  const signals = cd ? Object.entries(cd.signals).map(([k, v]) => ({ name: k.replace("_", " "), value: v, weight: cd.weights_used[k] ?? 0 })) : [];
  const ro = r.routing;
  return (
    <div className="space-y-4">
      <SimBanner simulated={r.simulated} what="This answer's model output, tokens and latency" />
      <Card title="Answer" right={<div className="flex items-center gap-2"><StatusPill status={r.status} />
        <Badge tone={r.provider_mode === "mock" ? "sim" : "real"}>{r.provider_mode}</Badge><Badge>{r.mode}</Badge></div>}>
        <p className="whitespace-pre-wrap text-sm leading-relaxed">{r.answer ?? <i className="text-ink2">no answer</i>}</p>
        {r.citations.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-1.5">
            {r.citations.map((c) => (
              <span key={c.source_id} title={c.title ?? ""} className={`rounded border px-1.5 py-0.5 text-[11px] ${c.data_status === "MOCK_SYNTHETIC" ? "border-amber-300 bg-amber-50 text-amber-900" : "border-line bg-stone-50 text-ink"}`}>
                {c.source_id} · {c.data_status}{c.score != null ? ` · ${c.score.toFixed(2)}` : ""}
              </span>
            ))}
          </div>
        )}
        {r.notes.length > 0 && <ul className="mt-3 list-disc pl-5 text-xs text-ink2">{r.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
      </Card>

      <div className="grid gap-4 md:grid-cols-4">
        <Card title="Confidence"><div className="num text-2xl font-semibold">{num(r.confidence)}</div>
          <div className="text-xs text-ink2">raw {num(cd?.raw_score)} · {cd?.calibrated ? "calibrated" : "uncalibrated"}</div></Card>
        <Card title="Complexity"><div className="num text-2xl font-semibold">{num(r.complexity)}</div>
          <div className="text-xs text-ink2">{ro.severity ?? ""} · {ro.drivers?.join(", ")}</div></Card>
        <Card title="Cost"><div className="num text-2xl font-semibold">{usd(r.usage.cost_usd, 6)}</div>
          <div className="text-xs text-ink2">fixed pipeline est. {usd(ro.fixed_estimate_usd, 6)}</div></Card>
        <Card title="Latency"><div className="num text-2xl font-semibold">{ms(r.usage.latency_ms)}</div>
          <div className="text-xs text-ink2">{r.usage.model_calls} model calls · {r.usage.escalations} escalations</div></Card>
      </div>

      <Card title="Execution graph" subtitle={`Path: ${(ro.executed_path ?? []).join(" → ")}`}>
        <GraphView nodes={r.graph.nodes} simulated={r.simulated} />
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Why this route" subtitle={`first model: ${ro.selected_role ?? "–"} (${ro.selected_model ?? "–"}) · final: ${ro.final_role ?? "–"}`}>
          <ul className="list-disc space-y-1 pl-5 text-xs">
            {ro.classification && <li>task <b>{ro.classification.primary_task}</b>, data needed <b>{ro.classification.data_need}</b>
              {ro.classification.risk_flags.length > 0 && <> , risk: {ro.classification.risk_flags.join(", ")}</>}</li>}
            {(ro.reasons ?? []).map((x, i) => <li key={i}>{x}</li>)}
          </ul>
          {(ro.decisions ?? []).length > 0 && (
            <div className="mt-3"><div className="mb-1 text-xs font-semibold">Confidence decisions</div>
              <Table head={["step", "confidence", "action", "reason"]} rows={(ro.decisions ?? []).map((d) => [d.node_id, num(d.confidence), d.action, d.reason])} /></div>
          )}
        </Card>
        <Card title="Confidence signals" subtitle="each signal 0–1; bar labels show its weight. Missing signals are left out, not counted as 0.">
          {signals.length ? (
            <ResponsiveContainer width="100%" height={Math.max(140, signals.length * 30)}>
              <BarChart data={signals} layout="vertical" margin={{ left: 20, right: 20 }}>
                <CartesianGrid horizontal={false} stroke={GRID} />
                <XAxis type="number" domain={[0, 1]} tick={{ fontSize: 11, fill: INK2 }} />
                <YAxis type="category" dataKey="name" width={110} tick={{ fontSize: 11, fill: INK2 }} />
                <Tooltip formatter={(v, _n, p) => [`${Number(v).toFixed(2)} (weight ${p.payload.weight})`, "signal"]} />
                <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={14}>
                  {signals.map((_, i) => <Cell key={i} fill="#257de0" />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : <p className="text-xs text-ink2">No confidence was computed.</p>}
        </Card>
      </div>

      <Card title="Model calls">
        <Table head={["node", "role", "model", "in tok", "out tok", "cost", "latency", "ok"]} rows={r.model_calls.map((c) => [
          c.node_id, <span><span className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: ROLE_COLOR[c.role] }} />{c.role}</span>,
          c.model_id, c.input_tokens, c.output_tokens, usd(c.cost_usd, 6), `${ms(c.latency_ms)}${c.latency_simulated ? " (sim)" : ""}`, c.ok ? "✓" : `✕ ${c.error ?? ""}`,
        ])} />
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Tool and data calls">
          {r.tool_calls.length ? <Table head={["node", "tool", "ok", "detail"]} rows={r.tool_calls.map((t) => [
            t.node_id, t.tool, t.ok ? "✓" : "✕", <code className="block max-w-md truncate text-[11px]" title={JSON.stringify(t.detail)}>{t.error ?? JSON.stringify(t.detail)}</code>,
          ])} /> : <p className="text-xs text-ink2">No tools or data sources were needed.</p>}
        </Card>
        <Card title="Budget">
          {r.budget ? <div className="space-y-3">
            <Meter label="USD" used={r.budget.spent_usd} max={r.budget.max_usd} fmt={(x) => usd(x, 5)} />
            <Meter label="tokens" used={r.budget.spent_tokens} max={r.budget.max_tokens} fmt={(x) => x.toFixed(0)} />
            <Meter label="time" used={r.budget.elapsed_ms} max={r.budget.max_ms} fmt={ms} />
            {r.budget.exhausted_reason && <p className="text-xs text-red-700">Budget exhausted: {r.budget.exhausted_reason}</p>}
            <p className="text-xs text-ink2">Share of budget used: {pct(r.budget.spent_usd / r.budget.max_usd)}</p>
          </div> : <p className="text-xs text-ink2">No budget data.</p>}
        </Card>
      </div>
    </div>
  );
}
