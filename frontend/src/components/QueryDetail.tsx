import type { QueryResponse } from "../types";
import { ROLE_COLOR, ROLE_HINT, ROLE_LABEL, compact, confWord, ms, usdAuto } from "../theme";
import ExecutionGraph from "./ExecutionGraph";
import PlainSteps from "./PlainSteps";
import { Badge, Card, KpiStrip, SimBanner, SourceTag, Stat, StatusPill, Table } from "./ui";

/** Where a source came from, in words. */
const SOURCE_LABEL: Record<string, string> = {
  MOCK_SYNTHETIC: "made-up demo data", PENDING_RETRIEVAL: "not yet verified", PUBLICLY_REPORTED: "public source",
  OFFICIAL_FILING: "official filing", NOT_APPLICABLE: "", UNKNOWN: "source unknown",
};

export function cleanAnswer(r: QueryResponse) {
  return (r.answer ?? "").split("\n\nNote: the sources include MOCK_SYNTHETIC")[0];
}

/** Compact run metrics: confidence, difficulty, cost vs largest model, time, calls, tokens. */
export function RunStats({ r }: { r: QueryResponse }) {
  const ro = r.routing;
  const saved = ro.fixed_estimate_usd ? 1 - r.usage.cost_usd / ro.fixed_estimate_usd : null;
  return (
    <KpiStrip cols={6}>
      <Stat label="Confidence" value={r.confidence != null ? `${Math.round(r.confidence * 100)}%` : "–"} hint={`${confWord(r.confidence)}${r.confidence_detail?.calibrated ? " · calibrated" : ""}`}
        tone={r.confidence == null ? undefined : r.confidence >= 0.85 ? "good" : r.confidence >= 0.55 ? undefined : "warn"}
        help="How sure NeuroRoute is that this answer is right, from independent checks. Calibrated means 80% should be right about 80% of the time." />
      <Stat label="Difficulty" value={r.complexity != null ? `${Math.round(r.complexity * 100)}/100` : "–"} hint={ro.severity ?? undefined} />
      <Stat label="Cost" value={usdAuto(r.usage.cost_usd)} hint={ro.fixed_estimate_usd != null ? `largest model ~${usdAuto(ro.fixed_estimate_usd)}` : undefined}
        delta={saved != null && r.mode === "adaptive" ? { text: `${saved >= 0 ? "−" : "+"}${Math.abs(saved * 100).toFixed(Math.abs(saved) > 0.99 ? 1 : 0)}%`, good: saved >= 0 } : undefined} />
      <Stat label="Response time" value={ms(r.usage.latency_ms)} hint={r.simulated ? "simulated" : undefined} />
      <Stat label="Model calls" value={r.usage.model_calls} hint={`${r.usage.escalations} escalation${r.usage.escalations === 1 ? "" : "s"}`} tone={r.usage.escalations ? "warn" : undefined} />
      <Stat label="Tokens" value={compact(r.usage.input_tokens + r.usage.output_tokens)} hint={`${compact(r.usage.input_tokens)} in · ${compact(r.usage.output_tokens)} out`} />
    </KpiStrip>
  );
}

export function AnswerBody({ r }: { r: QueryResponse }) {
  const answer = cleanAnswer(r);
  const synthetic = (r.answer ?? "").includes("MOCK_SYNTHETIC");
  const notes = r.notes.filter((n) => !n.startsWith("SIMULATED"));
  return (
    <>
      <p className="whitespace-pre-wrap text-[13.5px] leading-relaxed text-ink">{answer || <i className="text-ink2">No answer.</i>}</p>
      {r.citations.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-ink2">Sources</span>
          {r.citations.map((c) => (
            <span key={c.source_id} title={`${c.title ?? c.source_id}${c.score != null ? ` · match score ${c.score.toFixed(2)}` : ""}${c.data_status ? ` · ${c.data_status}` : ""}`}
              className={`rounded border px-1.5 py-px text-[11px] ${c.data_status === "MOCK_SYNTHETIC" ? "border-warn/30 bg-warn/[0.06] text-warn-ink2" : "border-line bg-raised text-ink"}`}>
              <span className="mono">{c.source_id}</span>{c.title ? ` · ${c.title.length > 34 ? c.title.slice(0, 34) + "…" : c.title}` : ""}{SOURCE_LABEL[c.data_status] ? ` · ${SOURCE_LABEL[c.data_status]}` : ""}
            </span>
          ))}
        </div>
      )}
      {synthetic && <p className="mt-2 text-[11px] text-ink2">Sources marked “made-up demo data” are invented for this demo, not real company information.</p>}
      {notes.length > 0 && <ul className="mt-3 list-disc space-y-0.5 pl-5 text-xs text-ink2">{notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
    </>
  );
}

export default function QueryDetail({ r, compact: isCompact = false }: { r: QueryResponse; compact?: boolean }) {
  return (
    <div className="space-y-3">
      {!isCompact && <SimBanner simulated={r.simulated} what="This answer's wording, token counts and timing" />}
      {!isCompact && (
        <Card title="Answer" right={<><StatusPill status={r.status} /><Badge tone={r.mode === "adaptive" ? "accent" : "neutral"}>{r.mode === "adaptive" ? "NeuroRoute" : "Fixed pipeline"}</Badge><SourceTag source="run" simulated={r.simulated} /></>}>
          <AnswerBody r={r} />
          <div className="mt-3 border-t border-line2 pt-2.5"><PlainSteps r={r} /></div>
        </Card>
      )}
      <RunStats r={r} />
      <Card title="Execution graph" subtitle="Each box is one step of this run. Select a step to see why it ran and what it produced." right={<SourceTag source="replay" simulated={r.simulated} />}>
        <ExecutionGraph r={r} />
      </Card>
      <div className="grid gap-3 2xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card title="Model calls" subtitle="Tokens are the units models read (in) and write (out) and are billed by." pad={false}>
          <Table dense nowrap align={[undefined, undefined, undefined, "r", "r", "r", "r"]}
            head={["Step", "Size", "Model", "Tokens in", "Tokens out", "Cost", "Time"]}
            rows={r.model_calls.map((c) => [
              <span className="mono text-ink2">{c.node_id}</span>,
              <span title={ROLE_HINT[c.role]} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-[3px] rounded-sm" style={{ background: ROLE_COLOR[c.role] }} />{ROLE_LABEL[c.role] ?? c.role}{!c.ok && <span className="text-crit"> · failed</span>}</span>,
              <span className="mono text-ink2">{c.model_id}</span>, compact(c.input_tokens), compact(c.output_tokens), usdAuto(c.cost_usd),
              <>{ms(c.latency_ms)}{c.latency_simulated && <span className="text-ink3"> sim</span>}</>,
            ])} />
          {r.model_calls.length === 0 && <p className="px-4 py-3 text-xs text-ink2">No model was called.</p>}
        </Card>
        <Card title="Data and tools" pad={false}>
          {r.tool_calls.length ? <Table dense head={["Step", "Tool", "Result", "Detail"]} rows={r.tool_calls.map((t) => [
            <span className="mono text-ink2">{t.node_id}</span>, t.tool, t.ok ? <span className="text-good">ok</span> : <span className="text-crit">failed</span>,
            <code className="mono block max-w-md truncate text-[11px] text-ink2" title={JSON.stringify(t.detail)}>{t.error ?? JSON.stringify(t.detail)}</code>,
          ])} /> : <p className="px-4 py-3 text-xs text-ink2">No tools or data sources were needed.</p>}
        </Card>
      </div>
    </div>
  );
}
