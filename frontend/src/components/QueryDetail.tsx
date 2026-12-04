import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { QueryResponse } from "../types";
import { ACTION_LABEL, GRID, INK2, ROLE_COLOR, ROLE_HINT, ROLE_LABEL, confWord, ms, num, pct, usd } from "../theme";
import GraphView from "./GraphView";
import PlainSteps from "./PlainSteps";
import { Badge, Card, SimBanner, StatusPill, Table, Term } from "./ui";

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

/** Where a source came from, in words. */
const SOURCE_LABEL: Record<string, string> = {
  MOCK_SYNTHETIC: "made-up demo data", PENDING_RETRIEVAL: "not yet verified", PUBLICLY_REPORTED: "public source",
  OFFICIAL_FILING: "official filing", NOT_APPLICABLE: "", UNKNOWN: "source unknown",
};

export default function QueryDetail({ r, compact = false }: { r: QueryResponse; compact?: boolean }) {
  const answer = (r.answer ?? "").split("\n\nNote: the sources include MOCK_SYNTHETIC")[0];
  const synthetic = (r.answer ?? "").includes("MOCK_SYNTHETIC");
  const cd = r.confidence_detail;
  const signals = cd ? Object.entries(cd.signals).map(([k, v]) => ({ name: k.replace("_", " "), value: v, weight: cd.weights_used[k] ?? 0 })) : [];
  const ro = r.routing;
  return (
    <div className="space-y-4">
      {!compact && <SimBanner simulated={r.simulated} what="This answer's wording, token counts and timing" />}
      {!compact && <Card title="Answer" right={<div className="flex items-center gap-2"><StatusPill status={r.status} />
        <Badge tone={r.provider_mode === "mock" ? "sim" : "real"}>{r.provider_mode === "mock" ? "simulated model" : "real model"}</Badge><Badge>{r.mode === "adaptive" ? "smart routing" : "always largest"}</Badge></div>}>
        <p className="whitespace-pre-wrap text-sm leading-relaxed">{answer || <i className="text-ink2">no answer</i>}</p>
        {r.citations.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-1.5">
            {r.citations.map((c) => (
              <span key={c.source_id} title={`${c.title ?? c.source_id}${c.score != null ? ` · match score ${c.score.toFixed(2)}` : ""} · ${c.data_status}`} className={`rounded border px-1.5 py-0.5 text-[11px] ${c.data_status === "MOCK_SYNTHETIC" ? "border-amber-300 bg-amber-50 text-amber-900" : "border-line bg-stone-50 text-ink"}`}>
                {c.title ? (c.title.length > 34 ? c.title.slice(0, 34) + "…" : c.title) : c.source_id}{SOURCE_LABEL[c.data_status] ? ` · ${SOURCE_LABEL[c.data_status]}` : ""}
              </span>
            ))}
          </div>
        )}
        {synthetic && <p className="mt-2 text-[11px] text-ink2">Sources marked “made-up demo data” are invented for this demo, not real company information.</p>}
        {r.notes.filter((n) => !n.startsWith("SIMULATED")).length > 0 && <ul className="mt-3 list-disc pl-5 text-xs text-ink2">{r.notes.filter((n) => !n.startsWith("SIMULATED")).map((n, i) => <li key={i}>{n}</li>)}</ul>}
        <div className="mt-3 border-t border-line pt-2"><PlainSteps r={r} /></div>
      </Card>}

      <div className="grid gap-4 md:grid-cols-4">
        <Card title="How sure"><div className="num text-2xl font-semibold">{r.confidence != null ? `${Math.round(r.confidence * 100)}%` : "–"} <span className="text-sm font-normal text-ink2">{confWord(r.confidence)}</span></div>
          <div className="text-xs text-ink2"><Term help="Raw score from the signals before calibration. Calibration adjusts it so that, say, 80% means right about 80% of the time.">raw {num(cd?.raw_score)}</Term> · {cd?.calibrated ? "calibrated" : "not calibrated"}</div></Card>
        <Card title="Difficulty"><div className="num text-2xl font-semibold">{r.complexity != null ? `${Math.round(r.complexity * 100)}/100` : "–"}</div>
          <div className="text-xs text-ink2">{ro.severity ?? ""}{ro.drivers?.length ? ` · ${ro.drivers.join(", ")}` : ""}</div></Card>
        <Card title="Cost"><div className="num text-2xl font-semibold">{usd(r.usage.cost_usd, 6)}</div>
          <div className="text-xs text-ink2">largest model would cost ~{usd(ro.fixed_estimate_usd, 6)}</div></Card>
        <Card title="Response time"><div className="num text-2xl font-semibold">{ms(r.usage.latency_ms)}</div>
          <div className="text-xs text-ink2">{r.usage.model_calls} model call{r.usage.model_calls === 1 ? "" : "s"} · {r.usage.escalations} passed up</div></Card>
      </div>

      <Card title="Steps taken" subtitle={`Each box is one step. Path: ${(ro.executed_path ?? []).join(" → ")}`}>
        <GraphView nodes={r.graph.nodes} simulated={r.simulated} />
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Why this route" subtitle={`Started with the ${(ROLE_LABEL[ro.selected_role ?? ""] ?? ro.selected_role ?? "–").toLowerCase()} (${ro.selected_model ?? "–"}), finished with the ${(ROLE_LABEL[ro.final_role ?? ""] ?? ro.final_role ?? "–").toLowerCase()}`}>
          <ul className="list-disc space-y-1 pl-5 text-xs">
            {ro.classification && <li>task <b>{ro.classification.primary_task}</b>, data needed <b>{ro.classification.data_need}</b>
              {ro.classification.risk_flags.length > 0 && <> , risk: {ro.classification.risk_flags.join(", ")}</>}</li>}
            {(ro.reasons ?? []).map((x, i) => <li key={i}>{x}</li>)}
          </ul>
          {(ro.decisions ?? []).length > 0 && (
            <div className="mt-3"><div className="mb-1 text-xs font-semibold">Confidence decisions</div>
              <Table head={["step", "confidence", "decision", "reason"]} rows={(ro.decisions ?? []).map((d) => [d.node_id, num(d.confidence), ACTION_LABEL[d.action] ?? d.action, d.reason])} /></div>
          )}
        </Card>
        <Card title="What the confidence is based on" subtitle="Each check scores 0 to 1; hover a bar for how much it counts. Checks that didn't apply are left out, not counted as 0.">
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

      <Card title="AI model calls" subtitle="Tokens are the pieces of text a model reads (in) and writes (out); price is per token.">
        <Table head={["step", "model size", "model", "tokens in", "tokens out", "cost", "time", "ok"]} rows={r.model_calls.map((c) => [
          c.node_id, <span title={ROLE_HINT[c.role]}><span className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: ROLE_COLOR[c.role] }} />{ROLE_LABEL[c.role] ?? c.role}</span>,
          c.model_id, c.input_tokens, c.output_tokens, usd(c.cost_usd, 6), `${ms(c.latency_ms)}${c.latency_simulated ? " (sim)" : ""}`, c.ok ? "✓" : `✕ ${c.error ?? ""}`,
        ])} />
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Data and tools used">
          {r.tool_calls.length ? <Table head={["node", "tool", "ok", "detail"]} rows={r.tool_calls.map((t) => [
            t.node_id, t.tool, t.ok ? "✓" : "✕", <code className="block max-w-md truncate text-[11px]" title={JSON.stringify(t.detail)}>{t.error ?? JSON.stringify(t.detail)}</code>,
          ])} /> : <p className="text-xs text-ink2">No tools or data sources were needed.</p>}
        </Card>
        <Card title="Spending limits for this question">
          {r.budget ? <div className="space-y-3">
            <Meter label="money (USD)" used={r.budget.spent_usd} max={r.budget.max_usd} fmt={(x) => usd(x, 5)} />
            <Meter label="tokens" used={r.budget.spent_tokens} max={r.budget.max_tokens} fmt={(x) => x.toFixed(0)} />
            <Meter label="time" used={r.budget.elapsed_ms} max={r.budget.max_ms} fmt={ms} />
            {r.budget.exhausted_reason && <p className="text-xs text-red-700">Budget exhausted: {r.budget.exhausted_reason}</p>}
            <p className="text-xs text-ink2">Used {pct(r.budget.spent_usd / r.budget.max_usd)} of the money limit.</p>
          </div> : <p className="text-xs text-ink2">No budget data.</p>}
        </Card>
      </div>
    </div>
  );
}
