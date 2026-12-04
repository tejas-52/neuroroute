import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { api } from "../api";
import { ACTION_LABEL, CRIT, DATA_NEED_LABEL, GOOD, ROLE_COLOR, ROLE_LABEL, ROLE_SHORT, WARN, alpha, compact, ms, usdAuto } from "../theme";
import type { GraphNode, ModelCall, QueryResponse, ToolCall } from "../types";
import { Icon, type IconName } from "./icons";
import { Badge, KV, Meter, Segmented, useLoad } from "./ui";

// ------------------------------------------------------------------------------------------------
// The execution graph: NeuroRoute's signature view. Every run is drawn on the same fixed lanes
// (Input → Classify → Complexity → Plan → Data & tools → Model → Check → Confidence → Decision →
// Answer), so people learn the layout once and differences between runs stand out. Each confidence
// decision that sends the work back (a double-check or a bigger model) starts a new "pass" row.
// The run is replayed in recorded order; replay pacing is for reading, recorded durations are in
// the inspector.
// ------------------------------------------------------------------------------------------------

const COLS = ["Input", "Classify", "Complexity", "Plan", "Data & tools", "Model", "Check", "Confidence", "Decision", "Answer"];
type Status = "pending" | "running" | "done" | "skipped" | "failed" | "ghost";

interface Step {
  id: string; kind: string; col: number; pass: number; slot: number; title: string; sub?: string; icon: IconName;
  short?: string; status: Status; runtime: boolean; synthetic: boolean; role?: string; reason?: string;
  decision?: { confidence: number; action: string; reason: string }; node?: GraphNode; call?: ModelCall; tool?: ToolCall;
  recordedMs?: number | null;
}
interface Edge { from: string; to: string; kind: "flow" | "escalate" | "loop" | "skip" }
interface Model { steps: Step[]; edges: Edge[]; passes: number; seq: Step[] }

const TOOL_ICON: Record<string, IconName> = { calculator: "calc", code_exec: "code", web_search: "globe" };
const TOOL_TITLE: Record<string, string> = { calculator: "Calculator", code_exec: "Run tests", web_search: "Web search" };
const GHOST: Record<string, { title: string; icon: IconName; col: number }> = {
  sql: { title: "Records (SQL)", icon: "db", col: 4 }, retrieve: { title: "Documents", icon: "search", col: 4 },
  tool: { title: "Tools", icon: "calc", col: 4 }, verify: { title: "Checker", icon: "shield", col: 6 },
};
const DECISION_STYLE: Record<string, { icon: IconName; color: string; title: string }> = {
  accept: { icon: "check", color: GOOD, title: "Accept" }, verify: { icon: "shield", color: "var(--color-s1)", title: "Re-check" },
  escalate: { icon: "up", color: WARN, title: "Escalate" }, stop: { icon: "stop", color: CRIT, title: "Stop" },
};

const roleOfNode = (n: GraphNode): string | undefined =>
  n.kind === "model" ? (n.params?.role as string | undefined) : n.kind === "verify" ? ((n.params?.role as string | undefined) ?? "verifier") : undefined;

function build(r: QueryResponse): Model {
  const nodes = r.graph.nodes;
  const path = r.routing.executed_path ?? [];
  const order = [...path.filter((id) => nodes[id]), ...Object.keys(nodes).filter((id) => !path.includes(id))];
  const decisions = r.routing.decisions ?? [];
  const calls = Object.fromEntries(r.model_calls.map((c) => [c.node_id, c]));
  const tools = Object.fromEntries(r.tool_calls.map((t) => [t.node_id, t]));
  const cls = r.routing.classification;
  const steps: Step[] = [];
  const slots: Record<string, number> = {};
  const push = (s: Omit<Step, "slot">) => {
    const k = `${s.pass}:${s.col}`;
    slots[k] = (slots[k] ?? 0);
    steps.push({ ...s, slot: slots[k]++ });
  };
  const dur = (n: GraphNode) => (n.started_ms != null && n.ended_ms != null ? n.ended_ms - n.started_ms : null);
  const st = (n: GraphNode): Status => (n.status === "pending" ? "pending" : n.status);

  push({ id: "@input", kind: "input", col: 0, pass: 0, title: "Question", short: "Input", sub: `${r.query.length} chars`, icon: "input", status: "done", runtime: false, synthetic: true });
  const cn = nodes.classify, xn = nodes.complexity;
  push({ id: "classify", kind: "classify", col: 1, pass: 0, title: "Classify", sub: cls ? `${cls.primary_task} · ${cls.data_need}` : undefined, icon: "tag",
    status: cn ? st(cn) : "done", runtime: false, synthetic: !cn, reason: cn?.reason, node: cn, recordedMs: cn ? dur(cn) : null });
  push({ id: "complexity", kind: "complexity", col: 2, pass: 0, title: "Complexity", sub: r.complexity != null ? `${Math.round(r.complexity * 100)}/100${r.routing.severity ? ` · ${r.routing.severity}` : ""}` : undefined,
    icon: "ruler", status: xn ? st(xn) : "done", runtime: false, synthetic: !xn, reason: xn?.reason, node: xn, recordedMs: xn ? dur(xn) : null });
  const first = r.routing.selected_role;
  push({ id: "@plan", kind: "plan", col: 3, pass: 0, title: "Plan", sub: first ? `start: ${ROLE_SHORT[first] ?? first}` : undefined, icon: "plan",
    status: "done", runtime: false, synthetic: true, reason: (r.routing.reasons ?? []).join("; ") || undefined, recordedMs: r.routing.planning_ms ?? null });

  let pass = 0;
  let finalNode: GraphNode | undefined;
  let dIdx = 0;
  for (const id of order) {
    const n = nodes[id];
    if (!n || n.kind === "classify" || n.kind === "complexity") continue;
    if (n.kind === "final") { finalNode = n; continue; }
    const tool = (n.params?.tool as string | undefined) ?? undefined;
    const col = n.kind === "sql" || n.kind === "retrieve" || (n.kind === "tool" && tool !== "code_exec") ? 4
      : n.kind === "model" ? 5 : n.kind === "verify" || n.kind === "tool" ? 6 : n.kind === "confidence" ? 7 : n.kind === "escalate" ? 8 : 6;
    const role = roleOfNode(n);
    const call = calls[id], tc = tools[id];
    let title = n.kind, sub: string | undefined, icon: IconName = "dot", short: string | undefined;
    if (n.kind === "sql") { title = "Records (SQL)"; icon = "db"; short = "SQL"; sub = tc ? (tc.ok ? String(tc.detail.template ?? "query").replace(/_/g, " ") : "no match") : undefined; }
    else if (n.kind === "retrieve") { title = "Documents"; icon = "search"; sub = tc ? `${String(tc.detail.hits ?? 0)} passages` : undefined; }
    else if (n.kind === "tool") { title = TOOL_TITLE[tool ?? ""] ?? tool ?? "Tool"; icon = TOOL_ICON[tool ?? ""] ?? "calc"; sub = tc ? (tc.ok ? "ok" : "failed") : undefined; }
    else if (n.kind === "model") { title = ROLE_LABEL[role ?? ""] ?? "Model"; icon = "model"; short = ROLE_SHORT[role ?? ""]; sub = call?.model_id ?? (n.params?.model as string | undefined); }
    else if (n.kind === "verify") { title = "Checker"; icon = "shield"; sub = call ? (ROLE_SHORT[call.role] ? `${ROLE_SHORT[call.role]} · ${call.model_id}` : call.model_id) : undefined; }
    else if (n.kind === "confidence") { title = "Confidence"; icon = "gauge"; }
    else if (n.kind === "escalate") { title = "Escalate"; icon = "up"; const to = n.params?.to as string | undefined; sub = to ? `to ${ROLE_SHORT[to] ?? to}` : undefined; }
    let decision: Step["decision"];
    if (n.kind === "confidence") {
      decision = decisions.find((d) => d.node_id === id) ?? (decisions[dIdx] && !decisions.some((d) => d.node_id) ? decisions[dIdx] : undefined);
      dIdx++;
      if (decision) sub = `${Math.round(decision.confidence * 100)}%`;
    }
    if (n.kind === "escalate") {
      const prev = steps.filter((s) => s.kind === "confidence").at(-1);
      decision = prev?.decision;
    }
    push({ id, kind: n.kind, col, pass, title, short, sub, icon, status: st(n), runtime: n.inserted_at_runtime, synthetic: false, role, reason: n.reason ?? undefined,
      node: n, call, tool: tc, decision, recordedMs: dur(n) });
    if (n.kind === "confidence" && decision) {
      if (decision.action !== "escalate") {
        const ds = DECISION_STYLE[decision.action] ?? DECISION_STYLE.accept;
        push({ id: `@decision:${id}`, kind: "decision", col: 8, pass, title: ds.title, sub: `at ${Math.round(decision.confidence * 100)}%`, icon: ds.icon,
          status: n.status === "done" ? "done" : st(n), runtime: false, synthetic: true, decision, reason: decision.reason });
      }
      if (decision.action === "verify") pass++;
    }
    if (n.kind === "escalate") pass++;
  }
  // components the planner left out, with its reason, so "not selected" is visible too
  const skipped = r.graph.skipped ?? {};
  for (const [kind, g] of Object.entries(GHOST)) {
    if (!skipped[kind]) continue;
    if (steps.some((s) => s.pass === 0 && (s.kind === kind || (kind === "tool" && s.kind === "tool" && s.col === 4)))) continue;
    if (kind === "verify" && steps.some((s) => s.pass === 0 && s.col === 6)) continue;
    push({ id: `@skip:${kind}`, kind: "ghost", col: g.col, pass: 0, title: g.title, short: kind === "sql" ? "SQL" : undefined, sub: "not used", icon: g.icon, status: "ghost", runtime: false, synthetic: true, reason: skipped[kind] });
  }
  const lastPass = Math.max(...steps.map((s) => s.pass));
  push({ id: finalNode?.id ?? "@final", kind: "final", col: 9, pass: lastPass, title: "Answer", sub: r.status === "ok" ? `${Math.round((r.confidence ?? 0) * 100)}% sure` : r.status.replace("_", " "),
    icon: "flag", status: finalNode ? st(finalNode) : "done", runtime: false, synthetic: !finalNode, reason: finalNode?.reason, node: finalNode, recordedMs: finalNode ? dur(finalNode) : null });

  // edges follow the lanes: within a pass, each occupied column feeds the next; passes chain through the decision
  const edges: Edge[] = [];
  for (let p = 0; p <= lastPass; p++) {
    const inPass = steps.filter((s) => s.pass === p && s.kind !== "final");
    const cols = [...new Set(inPass.filter((s) => s.status !== "ghost").map((s) => s.col))].sort((a, b) => a - b);
    for (let i = 0; i + 1 < cols.length; i++) {
      const a = inPass.filter((s) => s.col === cols[i] && s.status !== "ghost"), b = inPass.filter((s) => s.col === cols[i + 1] && s.status !== "ghost");
      a.forEach((x) => b.forEach((y) => edges.push({ from: x.id, to: y.id, kind: "flow" })));
    }
    inPass.filter((s) => s.status === "ghost").forEach((g) => {
      const src = inPass.filter((s) => s.status !== "ghost" && s.col < g.col).sort((a, b) => b.col - a.col)[0];
      if (src) edges.push({ from: src.id, to: g.id, kind: "skip" });
    });
    if (p > 0) {
      const prevEnd = steps.filter((s) => s.pass === p - 1 && s.col === 8)[0] ?? steps.filter((s) => s.pass === p - 1).sort((a, b) => b.col - a.col)[0];
      const start = inPass.filter((s) => s.status !== "ghost").sort((a, b) => a.col - b.col)[0];
      if (prevEnd && start) edges.push({ from: prevEnd.id, to: start.id, kind: prevEnd.kind === "escalate" ? "escalate" : "loop" });
    }
  }
  const fin = steps.find((s) => s.kind === "final")!;
  const tail = steps.filter((s) => s.pass === lastPass && s.kind !== "final" && s.status !== "ghost").sort((a, b) => b.col - a.col)[0];
  if (tail) edges.push({ from: tail.id, to: fin.id, kind: "flow" });

  const seq = steps.filter((s) => s.status !== "ghost").sort((a, b) => a.pass - b.pass || a.col - b.col || a.slot - b.slot);
  return { steps, edges, passes: lastPass + 1, seq };
}

/** Replay pacing: model calls take longer in proportion to their latency; everything else is a short beat. */
function weights(seq: Step[]) {
  const lat = seq.map((s) => s.call?.latency_ms ?? 0);
  const maxLat = Math.max(1, ...lat);
  return seq.map((s) => (s.call ? 520 + 900 * (s.call.latency_ms / maxLat) : s.kind === "input" ? 200 : 300));
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

const reducedMotion = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// ------------------------------------------------------------------------------------------------
export default function ExecutionGraph({ r, limited = false, autoPlay = true, compactHeight = false }: {
  r: QueryResponse; limited?: boolean; autoPlay?: boolean; compactHeight?: boolean;
}) {
  const model = useMemo(() => build(r), [r]);
  const w = useMemo(() => weights(model.seq), [model]);
  const starts = useMemo(() => w.reduce<number[]>((a, _x, i) => (a.push(i ? a[i - 1] + w[i - 1] : 0), a), []), [w]);
  const total = w.reduce((a, b) => a + b, 0);
  const [t, setT] = useState(() => (autoPlay && !reducedMotion() ? 0 : total));
  const [playing, setPlaying] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const armed = useRef(false);
  const [boxW, setBoxW] = useState(1000);
  useLayoutEffect(() => {
    if (!root.current) return;
    const ro = new ResizeObserver(([e]) => setBoxW(e.contentRect.width));
    ro.observe(root.current);
    return () => ro.disconnect();
  }, []);
  const asList = boxW < 820; // too narrow for ten lanes: show the same steps as a list
  const [speed, setSpeed] = useState<"1" | "2">("1");
  const [sel, setSel] = useState<string | null>(null);
  const cfg = useLoad(api.configCached);

  // restart replay when the run changes
  // restart replay when the run changes; it starts once the graph is on screen
  useEffect(() => {
    const play = autoPlay && !reducedMotion();
    setT(play ? 0 : total); setPlaying(false); setSel(null);
    armed.current = play;
    const el = root.current;
    if (!play || !el) return;
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting && armed.current) { armed.current = false; setPlaying(true); io.disconnect(); }
    }, { threshold: 0.35 });
    io.observe(el);
    return () => io.disconnect();
  }, [r, total, autoPlay]);

  useEffect(() => {
    if (!playing) return;
    let raf = 0, last = performance.now();
    const tick = (now: number) => {
      const dt = (now - last) * Number(speed);
      last = now;
      setT((x) => {
        const nx = Math.min(x + dt, total);
        if (nx >= total) setPlaying(false);
        return nx;
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, total]);

  const finished = t >= total;
  const live = (s: Step): Status => {
    if (s.status === "ghost") return finished ? "ghost" : "ghost";
    if (finished) return s.status;
    const i = model.seq.indexOf(s);
    if (i < 0) return s.status;
    if (t >= starts[i] + w[i]) return s.status;
    if (t >= starts[i]) return "running";
    return "pending";
  };
  const doneIds = new Set(model.seq.filter((s) => { const v = live(s); return v !== "pending" && v !== "running"; }).map((s) => s.id));
  const current = model.seq.find((s) => live(s) === "running");
  const lastDecision = [...model.steps].reverse().find((s) => s.col === 8) ?? model.steps.find((s) => s.kind === "final");
  const selected = model.steps.find((s) => s.id === sel) ?? (finished ? lastDecision : current) ?? null;

  // budget and confidence as of the replay position
  const spent = model.seq.filter((s) => doneIds.has(s.id) && s.call).reduce((a, s) => ({
    usd: a.usd + s.call!.cost_usd, tok: a.tok + s.call!.input_tokens + s.call!.output_tokens, ms: a.ms + s.call!.latency_ms,
  }), { usd: 0, tok: 0, ms: 0 });
  const confPoints = model.steps.filter((s) => s.kind === "confidence" && s.decision).map((s) => ({ s, shown: doneIds.has(s.id) }));

  const onKey = (e: KeyboardEvent) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const list = model.seq;
    const i = Math.max(0, list.findIndex((s) => s.id === (selected?.id ?? "")));
    const ni = e.key === "ArrowRight" ? Math.min(list.length - 1, i + 1) : Math.max(0, i - 1);
    setSel(list[ni].id);
    document.getElementById(`gn-${cssId(list[ni].id)}`)?.focus();
    e.preventDefault();
  };

  const escalations = model.steps.filter((s) => s.kind === "escalate").length;
  const sim = r.simulated;
  return (
    <div ref={root} className="space-y-3">
      {/* toolbar */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1">
          <button onClick={() => { armed.current = false; if (finished) setT(0); setPlaying(!playing || finished); }}
            className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line bg-raised px-2.5 text-xs text-ink hover:border-line-hover"
            aria-label={playing ? "Pause replay" : finished ? "Replay the run" : "Play replay"}>
            <Icon name={playing ? "pause" : finished ? "replay" : "play"} size={12} />{playing ? "Pause" : finished ? "Replay" : "Play"}
          </button>
          <Segmented size="sm" label="Replay speed" value={speed} onChange={setSpeed} options={[{ value: "1", label: "1×" }, { value: "2", label: "2×" }]} />
        </div>
        <input type="range" min={0} max={Math.round(total)} value={Math.round(t)} aria-label="Replay position"
          onChange={(e) => { armed.current = false; setPlaying(false); setT(Number(e.target.value)); }}
          className="h-1 min-w-24 flex-1 cursor-pointer accent-s1" />
        <span className="num w-16 text-right text-[11px] text-ink2">{model.seq.filter((s) => doneIds.has(s.id)).length}/{model.seq.length} steps</span>
        <span className="sr-only" aria-live="polite">{current ? `Running: ${current.title}` : finished ? "Replay finished" : ""}</span>
      </div>

      {/* canvas (tablet and up) */}
      {!asList && <div onKeyDown={onKey}>
        <Canvas model={model} live={live} doneIds={doneIds} selected={selected?.id ?? null} onSelect={(id) => { setSel(id); }} compactHeight={compactHeight} />
      </div>}
      {/* list (phones and narrow panels) */}
      {asList && <ol className="space-y-1">
        {model.seq.map((s) => <MobileRow key={s.id} s={s} state={live(s)} open={selected?.id === s.id} onOpen={() => setSel(selected?.id === s.id ? null : s.id)} r={r} limited={limited} />)}
      </ol>}

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink2">
        <LegendDot color="var(--color-s1)" label="executed path" />
        <LegendDot color={WARN} label="escalation" />
        <LegendDot color="var(--color-mute)" label="not used (dashed)" dashed />
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-[3px] rounded-sm" style={{ background: ROLE_COLOR.t1 }} /><span className="h-3 w-[3px] rounded-sm" style={{ background: ROLE_COLOR.t2 }} /><span className="h-3 w-[3px] rounded-sm" style={{ background: ROLE_COLOR.t3 }} />model size (small → large)</span>
        <span className="ml-auto">{model.passes > 1 ? `${model.passes} passes · ${escalations} escalation${escalations === 1 ? "" : "s"}` : "1 pass · no escalation"}{sim ? " · replay paced for reading; model timings simulated" : " · replay paced for reading"}</span>
      </div>

      {/* inspector + budget/confidence */}
      <div className={`grid gap-3 ${asList ? "" : "lg:grid-cols-[minmax(0,1fr)_340px]"}`}>
        <div className={asList ? "hidden" : ""}>{selected ? <Inspector s={selected} r={r} limited={limited} /> : <div className="rounded-md border border-dashed border-line px-4 py-6 text-center text-xs text-ink2">Select a step to see why it ran and what it produced.</div>}</div>
        <div className="space-y-3">
          {r.budget && !limited && (
            <div className="rounded-md border border-line bg-panel p-3">
              <div className="mb-2 flex items-center justify-between text-xs"><span className="font-medium text-ink">Budget used</span>{sim && <Badge tone="sim">simulated</Badge>}</div>
              <div className="space-y-2">
                <Meter label="Cost" used={finished ? r.budget.spent_usd : spent.usd} max={r.budget.max_usd} fmt={usdAuto} />
                <Meter label="Tokens" used={finished ? r.budget.spent_tokens : spent.tok} max={r.budget.max_tokens} fmt={compact} />
                <Meter label="Model time" used={finished ? r.usage.latency_ms : spent.ms} max={r.budget.max_ms} fmt={ms} />
              </div>
              {r.budget.exhausted_reason && <p className="mt-2 text-[11px] text-crit">Stopped: {r.budget.exhausted_reason}</p>}
            </div>
          )}
          {limited && (
            <div className="rounded-md border border-line bg-panel p-3 text-xs">
              <div className="mb-1.5 flex items-center justify-between"><span className="font-medium text-ink">Cost of this run</span>{sim && <Badge tone="sim">simulated</Badge>}</div>
              <KV rows={[["NeuroRoute", usdAuto(r.usage.cost_usd)], ["Largest model (est.)", usdAuto(r.routing.fixed_estimate_usd)], ["Model calls", r.usage.model_calls]]} />
            </div>
          )}
          <ConfidenceTrace points={confPoints} high={cfg.data?.confidence_thresholds.high} low={cfg.data?.confidence_thresholds.low} />
        </div>
      </div>
    </div>
  );
}

const cssId = (id: string) => id.replace(/[^a-zA-Z0-9_-]/g, "_");

function LegendDot({ color, label, dashed }: { color: string; label: string; dashed?: boolean }) {
  return <span className="inline-flex items-center gap-1.5"><svg width="18" height="6" aria-hidden><line x1="0" y1="3" x2="18" y2="3" stroke={color} strokeWidth="1.5" strokeDasharray={dashed ? "3 3" : undefined} /></svg>{label}</span>;
}

// ------------------------------------------------------------------------------------------------ canvas
function Canvas({ model, live, doneIds, selected, onSelect, compactHeight }: {
  model: Model; live: (s: Step) => Status; doneIds: Set<string>; selected: string | null; onSelect: (id: string) => void; compactHeight: boolean;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const colW = Math.max(100, Math.floor((width || 1100) / COLS.length));
  const nodeW = colW - 10, nodeH = 50, gapY = 10, padTop = 30, passGap = 26;
  // rows per pass = max stack in any column of that pass
  const rowsPer = Array.from({ length: model.passes }, (_, p) => Math.max(1, ...model.steps.filter((s) => s.pass === p).map((s) => s.slot + 1)));
  const passY: number[] = [];
  rowsPer.forEach((_n, p) => passY.push(p === 0 ? padTop : passY[p - 1] + rowsPer[p - 1] * (nodeH + gapY) + passGap));
  const height = passY[model.passes - 1] + rowsPer[model.passes - 1] * (nodeH + gapY) + 4;
  const pos = (s: Step) => ({ x: s.col * colW + 5, y: passY[s.pass] + s.slot * (nodeH + gapY) });
  const byId = Object.fromEntries(model.steps.map((s) => [s.id, s]));
  const totalW = COLS.length * colW;
  return (
    <div ref={ref} className="relative overflow-x-auto rounded-md border border-line bg-sunken" style={{ minHeight: compactHeight ? 0 : 160 }}>
      <div className="relative" style={{ width: totalW, height }}>
        {/* lane guides */}
        {COLS.map((c, i) => (
          <div key={c} className="absolute top-0 bottom-0 border-l border-line2" style={{ left: i * colW, width: colW }}>
            <div className="truncate px-2 pt-2 text-[10px] font-medium uppercase tracking-[0.08em] text-ink3">{c}</div>
          </div>
        ))}
        {passY.slice(1).map((y, i) => (
          <div key={i} className="absolute left-0 right-0 border-t border-dashed border-line" style={{ top: y - passGap / 2 - 1 }}>
            <span className="absolute -top-2 bg-sunken px-1.5 text-[10px] text-ink3" style={{ left: 5 * colW + 4 }}>
              Pass {i + 2}{(() => { const e = model.steps.find((s) => s.pass === i && s.kind === "escalate"); const to = e?.node?.params?.to as string | undefined; return to ? ` · escalated to ${ROLE_LABEL[to]?.toLowerCase() ?? to}` : " · double-check"; })()}
            </span>
          </div>
        ))}
        <svg className="pointer-events-none absolute inset-0" width={totalW} height={height} aria-hidden>
          {model.edges.map((e) => {
            const a = byId[e.from], b = byId[e.to];
            if (!a || !b) return null;
            const pa = pos(a), pb = pos(b);
            let x1 = pa.x + nodeW, y1 = pa.y + nodeH / 2, x2 = pb.x, y2 = pb.y + nodeH / 2;
            let d: string;
            if (b.col <= a.col) { // loop back to a new pass: leave from the bottom, enter from the top-left
              x1 = pa.x + nodeW / 2; y1 = pa.y + nodeH; x2 = pb.x + nodeW / 2; y2 = pb.y;
              const mid = (y1 + y2) / 2;
              d = `M${x1},${y1} C${x1},${mid} ${x2},${mid} ${x2},${y2}`;
            } else {
              const dx = Math.max(16, (x2 - x1) / 2);
              d = `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
            }
            const traversed = doneIds.has(b.id) || live(b) === "running";
            const running = live(b) === "running";
            const base = e.kind === "skip" ? "var(--color-ghost)" : e.kind === "escalate" ? "var(--color-esc-dim)" : "var(--color-edge)";
            const lit = e.kind === "escalate" ? WARN : "var(--color-s1)";
            return (
              <g key={`${e.from}->${e.to}`}>
                <path d={d} fill="none" stroke={base} strokeWidth={1} strokeDasharray={e.kind === "skip" ? "3 4" : undefined} />
                {/* the traversed edge draws itself from source to target, so the direction of the run is visible */}
                {traversed && e.kind !== "skip" && <path d={d} pathLength={1} fill="none" stroke={lit} strokeOpacity={0.9} strokeWidth={1.5} className="nr-draw" />}
                {running && e.kind !== "skip" && <path d={d} fill="none" stroke="var(--color-flow)" strokeWidth={1.5} className="nr-flow" />}
              </g>
            );
          })}
        </svg>
        {model.steps.map((s) => {
          const p = pos(s);
          return <NodeCard key={s.id} s={s} state={live(s)} x={p.x} y={p.y} w={nodeW} h={nodeH} selected={selected === s.id} onSelect={() => onSelect(s.id)} />;
        })}
      </div>
    </div>
  );
}

function stateIcon(state: Status, s: Step): { icon: IconName; color: string } | null {
  if (state === "failed") return { icon: "x", color: CRIT };
  if (state === "running") return null;
  if (state === "done" && s.kind === "decision") return { icon: DECISION_STYLE[s.decision?.action ?? "accept"]?.icon ?? "check", color: DECISION_STYLE[s.decision?.action ?? "accept"]?.color ?? GOOD };
  if (state === "done" && s.kind === "escalate") return { icon: "up", color: WARN };
  if (state === "done") return { icon: "check", color: GOOD };
  return null;
}

function NodeCard({ s, state, x, y, w, h, selected, onSelect }: { s: Step; state: Status; x: number; y: number; w: number; h: number; selected: boolean; onSelect: () => void }) {
  const ghost = state === "ghost", pending = state === "pending", skipped = state === "skipped";
  const si = stateIcon(state, s);
  const border = state === "failed" ? CRIT : state === "running" ? "var(--color-s1)" : s.kind === "escalate" && !pending ? alpha(WARN, 60) : ghost || skipped ? "var(--color-ghost)" : pending ? "var(--color-node-pending)" : "var(--color-node)";
  const label = `${s.title}${s.sub ? `, ${s.sub}` : ""}, ${ghost ? "not used" : state}${s.runtime ? ", added during the run" : ""}`;
  return (
    <button id={`gn-${cssId(s.id)}`} onClick={onSelect} aria-label={label} aria-pressed={selected}
      className={`absolute flex flex-col justify-center overflow-hidden rounded-md border text-left transition-[border-color,opacity,background-color] duration-200 ${state === "running" ? "nr-running" : ""} ${state === "done" && s.kind === "escalate" ? "nr-ping-warn" : ""} ${state === "done" && s.kind === "decision" && s.decision?.action === "escalate" ? "nr-ping-warn" : ""} ${state === "done" && s.kind === "final" ? "nr-ping-good" : ""} ${selected ? "ring-1 ring-s1 ring-offset-1 ring-offset-sunken" : ""} ${ghost ? "bg-sunken" : "bg-panel hover:bg-raised"}`}
      style={{ left: x, top: y, width: w, height: h, borderColor: border, borderStyle: ghost || skipped ? "dashed" : "solid", opacity: pending ? 0.5 : ghost ? 0.7 : skipped ? 0.6 : 1 }}>
      {s.role && <span className="absolute left-0 top-0 bottom-0 w-[3px]" style={{ background: ROLE_COLOR[s.role] ?? "var(--color-r-none)" }} />}
      <span className="flex items-center gap-1 pl-2.5 pr-5">
        <span className={`min-w-0 flex-1 truncate text-[12px] font-medium ${ghost || pending ? "text-ink3" : "text-ink"}`}>{s.short ?? s.title}</span>
      </span>
      <span className="absolute right-1.5 top-1.5 flex h-3 w-3 items-center justify-center">
        {si && <span key={`${state}-${si.icon}`} className="nr-pop inline-flex"><Icon name={si.icon} size={11} strokeWidth={2.2} style={{ color: si.color }} /></span>}
        {state === "running" && <span className="h-2.5 w-2.5 animate-spin rounded-full border border-s1/30 border-t-s1" />}
      </span>
      <span className="mt-0.5 flex items-center gap-1 pl-2.5 pr-1.5">
        <span className={`mono min-w-0 flex-1 truncate text-[10.5px] ${ghost ? "text-ink3" : "text-ink2"}`}>{s.sub ?? " "}</span>
        {s.runtime && <span className="shrink-0 rounded-sm bg-warn/15 px-1 text-[9px] font-medium text-warn-ink" title="Added while the run was in progress">added</span>}
      </span>
    </button>
  );
}

// ------------------------------------------------------------------------------------------------ inspector
function Inspector({ s, r, limited }: { s: Step; r: QueryResponse; limited: boolean }) {
  return (
    <div className="nr-fade rounded-md border border-line bg-panel">
      <div className="flex items-center gap-2 border-b border-line2 px-3 py-2">
        <Icon name={s.icon} size={13} className="text-ink2" />
        <span className="text-[13px] font-medium text-ink">{s.title}</span>
        <span className="mono text-[11px] text-ink3">{s.id.startsWith("@") ? "" : s.id}</span>
        <span className="ml-auto flex items-center gap-1.5">
          {s.runtime && <Badge tone="warn">added during run</Badge>}
          {s.synthetic && s.kind !== "ghost" && <Badge title="Drawn from the run's routing record; not a separate step in the execution graph">derived</Badge>}
          <Badge tone={s.status === "failed" ? "crit" : s.status === "done" ? "real" : "neutral"}>{s.status === "ghost" ? "not used" : s.status}</Badge>
        </span>
      </div>
      <div className="space-y-3 p-3 text-xs">
        <InspectorBody s={s} r={r} limited={limited} />
      </div>
    </div>
  );
}

function Why({ children }: { children: ReactNode }) {
  return <p className="text-ink"><span className="text-ink2">Why: </span>{children}</p>;
}

function InspectorBody({ s, r, limited }: { s: Step; r: QueryResponse; limited: boolean }) {
  const ro = r.routing;
  const recorded = s.recordedMs != null ? <span className="num">{s.recordedMs.toFixed(2)} ms <span className="text-ink3">(engine time, recorded)</span></span> : "–";
  switch (s.kind) {
    case "input":
      return <><p className="text-[13px] leading-relaxed text-ink">“{r.query}”</p><KV rows={[["Mode", r.mode === "adaptive" ? "NeuroRoute (adaptive)" : "Fixed pipeline"], ["Models", r.provider_mode === "mock" ? "simulated" : "real"]]} /></>;
    case "classify": {
      const c = ro.classification;
      return <>
        {s.reason && <Why>{s.reason}</Why>}
        {c ? <KV rows={[["Task", c.primary_task], ["Data needed", `${DATA_NEED_LABEL[c.data_need] ?? c.data_need} (${c.data_need})`], ["Company question", c.is_enterprise ? "yes" : "no"], ["Risk flags", c.risk_flags.length ? c.risk_flags.join(", ") : "none"]]} /> : <p className="text-ink2">No classification recorded.</p>}
        {c && Object.keys(c.evidence ?? {}).length > 0 && <div><div className="mb-1 text-ink2">Evidence</div>{Object.entries(c.evidence).map(([k, v]) => <div key={k} className="mono text-[11px] text-ink2"><span className="text-ink">{k}</span>: {v.slice(0, 4).join(", ")}</div>)}</div>}
      </>;
    }
    case "complexity":
      return <>{s.reason && <Why>{s.reason}</Why>}<KV rows={[["Score", r.complexity != null ? `${Math.round(r.complexity * 100)}/100` : "–"], ["Severity", ro.severity ?? "–"], ["Drivers", ro.drivers?.length ? ro.drivers.join(", ") : "–"]]} /></>;
    case "plan":
      return <>
        <p className="text-ink2">The planner picked the starting model and the data steps from the classification and complexity.</p>
        <KV rows={[
          ["Starts with", ro.selected_role ? `${ROLE_LABEL[ro.selected_role] ?? ro.selected_role}${ro.selected_model ? ` · ${ro.selected_model}` : ""}` : "–"],
          ["Finished with", ro.final_role ? ROLE_LABEL[ro.final_role] ?? ro.final_role : "–"],
          ["Estimated cost", usdAuto(ro.estimated_cost_usd)], ["Largest model (est.)", usdAuto(ro.fixed_estimate_usd)],
          ["Planning time", ro.planning_ms != null ? `${ro.planning_ms.toFixed(2)} ms` : "–"],
        ]} />
        {(ro.reasons ?? []).length > 0 && <ul className="list-disc space-y-0.5 pl-4 text-ink">{ro.reasons!.map((x, i) => <li key={i}>{x}</li>)}</ul>}
        {Object.keys(r.graph.skipped ?? {}).length > 0 && <div><div className="mb-1 text-ink2">Left out</div><ul className="space-y-0.5">{Object.entries(r.graph.skipped!).map(([k, v]) => <li key={k}><span className="mono text-ink">{k}</span> <span className="text-ink2">— {v}</span></li>)}</ul></div>}
      </>;
    case "ghost":
      return <><p className="text-ink">Not used in this run.</p>{s.reason && <Why>{s.reason}</Why>}</>;
    case "decision": case "confidence": case "escalate": {
      const d = s.decision;
      const cd = r.confidence_detail;
      return <>
        {s.reason && s.kind !== "decision" && <Why>{s.reason}</Why>}
        {d && <KV rows={[["Confidence", `${(d.confidence * 100).toFixed(0)}%`], ["Decision", ACTION_LABEL[d.action] ?? d.action], ["Rule", <span className="mono text-[11px]">{d.reason}</span>]]} />}
        {s.kind === "escalate" && <KV rows={[["From", ROLE_LABEL[String(s.node?.params?.from)] ?? String(s.node?.params?.from)], ["To", ROLE_LABEL[String(s.node?.params?.to)] ?? String(s.node?.params?.to)]]} />}
        {s.kind === "confidence" && cd && s.id === [...Object.values(r.graph.nodes)].filter((n) => n.kind === "confidence").at(-1)?.id && (
          <div>
            <div className="mb-1 text-ink2">Signals behind the final score {cd.calibrated ? "(calibrated)" : ""}</div>
            <div className="space-y-1">
              {Object.entries(cd.signals).map(([k, v]) => (
                <div key={k} className="grid grid-cols-[110px_1fr_36px] items-center gap-2">
                  <span className="truncate text-ink2">{k.replace(/_/g, " ")}</span>
                  <span className="h-1 rounded-full bg-sunken"><span className="block h-1 rounded-full bg-s1" style={{ width: `${Math.max(2, v * 100)}%` }} /></span>
                  <span className="num text-right text-ink">{v.toFixed(2)}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        {limited && <p className="text-ink2">Open this question in Ask anything to see every signal.</p>}
      </>;
    }
    case "final":
      return <>
        <p className="line-clamp-6 whitespace-pre-wrap leading-relaxed text-ink">{(r.answer ?? "").split("\n\nNote: the sources include MOCK_SYNTHETIC")[0] || "No answer."}</p>
        <KV rows={[["Status", r.status.replace("_", " ")], ["Confidence", r.confidence != null ? `${Math.round(r.confidence * 100)}%` : "–"], ["Citations", r.citations.length], ["Total cost", usdAuto(r.usage.cost_usd)], ["Model calls", r.usage.model_calls]]} />
      </>;
    default: {
      const c = s.call, t = s.tool;
      return <>
        {s.reason && <Why>{s.reason}</Why>}
        {c && <KV rows={[
          ["Model", <span className="mono">{c.model_id}</span>], ["Size", ROLE_LABEL[c.role] ?? c.role],
          ["Tokens in / out", `${compact(c.input_tokens)} / ${compact(c.output_tokens)}`], ["Cost", usdAuto(c.cost_usd)],
          ["Latency", <>{ms(c.latency_ms)}{c.latency_simulated && <span className="text-ink3"> (simulated)</span>}</>],
          ["Result", c.ok ? "ok" : <span className="text-crit">{c.error ?? "failed"}</span>],
        ]} />}
        {t && <ToolDetail t={t} />}
        {!c && !t && <KV rows={[["Duration", recorded]]} />}
        {c && <KV rows={[["Engine time", recorded]]} />}
        {s.node?.error && <p className="text-crit">Error: {s.node.error}</p>}
        {s.node?.output && (
          <details><summary className="cursor-pointer text-ink2 hover:text-ink">Raw output</summary>
            <pre className="mono mt-1.5 max-h-56 overflow-auto whitespace-pre-wrap rounded border border-line2 bg-sunken p-2 text-[11px] text-ink2">{JSON.stringify(s.node.output, null, 1)}</pre></details>
        )}
        {limited && <p className="text-ink2">Model and tool details are shown when you run a question yourself.</p>}
      </>;
    }
  }
}

function ToolDetail({ t }: { t: ToolCall }) {
  const d = t.detail as Record<string, unknown>;
  const sql = d.sql as string | undefined;
  const chunks = d.chunks as { document_id?: string; section?: string; score?: number }[] | undefined;
  return (
    <div className="space-y-2">
      <KV rows={[["Tool", t.tool], ["Result", t.ok ? "ok" : <span className="text-crit">{t.error ?? "failed"}</span>],
        ...(d.template ? [["Template", <span className="mono">{String(d.template)}</span>] as [string, ReactNode]] : []),
        ...(d.hits != null ? [["Passages found", String(d.hits)] as [string, ReactNode]] : [])]} />
      {sql && <pre className="mono overflow-auto whitespace-pre-wrap rounded border border-line2 bg-sunken p-2 text-[11px] text-ink">{sql}</pre>}
      {chunks && chunks.length > 0 && (
        <ul className="space-y-0.5">{chunks.slice(0, 6).map((c, i) => <li key={i} className="flex justify-between gap-2"><span className="mono truncate text-ink">{c.document_id}{c.section ? ` · ${c.section}` : ""}</span>{c.score != null && <span className="num text-ink2">{Number(c.score).toFixed(2)}</span>}</li>)}</ul>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ confidence trace
function ConfidenceTrace({ points, high, low }: { points: { s: Step; shown: boolean }[]; high?: number; low?: number }) {
  const W = 300, H = 92, padL = 26, padR = 8, padT = 8, padB = 18;
  if (!points.length) return null;
  const x = (i: number) => padL + (points.length === 1 ? (W - padL - padR) / 2 : (i / (points.length - 1)) * (W - padL - padR));
  const y = (v: number) => padT + (1 - v) * (H - padT - padB);
  return (
    <div className="rounded-md border border-line bg-panel p-3">
      <div className="mb-1 flex items-center justify-between text-xs"><span className="font-medium text-ink">Confidence by pass</span><span className="text-[11px] text-ink2">thresholds from config</span></div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`Confidence by pass: ${points.map((p, i) => `pass ${i + 1} ${Math.round((p.s.decision?.confidence ?? 0) * 100)}% ${p.s.decision?.action}`).join(", ")}`}>
        {[0, 0.5, 1].map((v) => <g key={v}><line x1={padL} x2={W - padR} y1={y(v)} y2={y(v)} stroke="var(--color-grid)" /><text x={padL - 4} y={y(v) + 3} textAnchor="end" fontSize="9" fill="var(--color-ink3)">{v * 100}</text></g>)}
        {high != null && <g><line x1={padL} x2={W - padR} y1={y(high)} y2={y(high)} stroke={GOOD} strokeOpacity={0.6} strokeDasharray="3 3" /><text x={W - padR} y={y(high) - 3} textAnchor="end" fontSize="9" fill={GOOD}>accept ≥ {Math.round(high * 100)}</text></g>}
        {low != null && <g><line x1={padL} x2={W - padR} y1={y(low)} y2={y(low)} stroke={WARN} strokeOpacity={0.6} strokeDasharray="3 3" /><text x={W - padR} y={y(low) + 10} textAnchor="end" fontSize="9" fill={WARN}>escalate &lt; {Math.round(low * 100)}</text></g>}
        {points.map((p, i) => i > 0 && p.shown && points[i - 1].shown && (
          <line key={`seg-${p.s.id}`} pathLength={1} className="nr-draw" stroke="var(--color-s1)" strokeWidth="1.5"
            x1={x(i - 1)} y1={y(points[i - 1].s.decision!.confidence)} x2={x(i)} y2={y(p.s.decision!.confidence)} />
        ))}
        {points.map((p, i) => p.shown && (
          <g key={p.s.id} className="nr-fade">
            <circle className="nr-pop" cx={x(i)} cy={y(p.s.decision!.confidence)} r="3.5" fill={DECISION_STYLE[p.s.decision!.action]?.color ?? "var(--color-s1)"} stroke="var(--color-panel)" strokeWidth="1.5" />
            <text x={x(i)} y={H - 4} textAnchor={points.length === 1 ? "middle" : i === 0 ? "start" : i === points.length - 1 ? "end" : "middle"} fontSize="9" fill="var(--color-ink2)">{points.length > 2 ? `P${i + 1}` : `Pass ${i + 1}`} · {Math.round(p.s.decision!.confidence * 100)}%{points.length > 2 ? "" : ` · ${ACTION_LABEL[p.s.decision!.action] ?? p.s.decision!.action}`}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ phones
function MobileRow({ s, state, open, onOpen, r, limited }: { s: Step; state: Status; open: boolean; onOpen: () => void; r: QueryResponse; limited: boolean }) {
  const si = stateIcon(state, s);
  return (
    <li className={`rounded-md border bg-panel ${state === "running" ? "nr-running" : ""}`} style={{ borderColor: state === "failed" ? CRIT : "var(--color-line)", opacity: state === "pending" ? 0.55 : 1 }}>
      <button onClick={onOpen} aria-expanded={open} className="flex w-full items-center gap-2 px-3 py-2 text-left">
        {s.role ? <span className="h-6 w-[3px] shrink-0 rounded-sm" style={{ background: ROLE_COLOR[s.role] }} /> : <span className="w-[3px]" />}
        <Icon name={s.icon} size={13} className="text-ink2" />
        <span className="min-w-0 flex-1">
          <span className="block text-[13px] text-ink">{s.title}<span className="ml-1.5 text-[10px] uppercase tracking-[0.06em] text-ink3">{COLS[s.col]}{s.pass > 0 ? ` · pass ${s.pass + 1}` : ""}</span></span>
          {s.sub && <span className="mono block truncate text-[11px] text-ink2">{s.sub}</span>}
        </span>
        {s.runtime && <Badge tone="warn">added</Badge>}
        {si && <Icon name={si.icon} size={12} strokeWidth={2} style={{ color: si.color }} />}
      </button>
      {open && <div className="space-y-3 border-t border-line2 px-3 py-3 text-xs"><InspectorBody s={s} r={r} limited={limited} /></div>}
    </li>
  );
}

// ------------------------------------------------------------------------------------------------ adapters
interface WalkItem {
  query: string; status: string; simulated: boolean; provider_mode: string; complexity: number | null; severity: string | null; drivers: string[];
  task: string | null; data_need: string | null; selected_role: string | null; selected_model: string | null; final_role: string | null; reasons: string[];
  path: string[]; cost_usd: number; fixed_estimate_usd: number | null; latency_ms: number; model_calls: number; escalations: number;
  confidence: number | null; decisions: { action: string; confidence: number; reason: string }[]; citations: string[]; answer: string;
}

/** The Start-here walkthrough only returns the executed path and decisions; rebuild a run record from them for the graph. */
export function walkToResponse(it: WalkItem): QueryResponse {
  const nodes: Record<string, GraphNode> = {};
  let afterFirstConf = false;
  let prev: string[] = [];
  const confIds: string[] = [];
  for (const id of it.path) {
    const base = id.replace(/_\d+$/, "");
    const pre = ["classify", "complexity", "sql", "retrieve", "verify", "confidence", "escalate", "final"].find((k) => base.startsWith(k));
    const kind = base.startsWith("model_") ? "model" : ["calculator", "web_search", "code_exec"].includes(base) ? "tool" : pre ?? base;
    const params: Record<string, unknown> = kind === "model" ? { role: base.slice(6) } : kind === "tool" ? { tool: base } : kind === "verify" ? { role: "verifier" } : {};
    nodes[id] = { id, kind, params, depends_on: prev, reason: "", status: "done", output: null, error: null, started_ms: null, ended_ms: null,
      inserted_at_runtime: afterFirstConf && kind !== "final" };
    if (kind === "confidence") { afterFirstConf = true; confIds.push(id); }
    prev = [id];
  }
  // escalation target for the inserted model
  it.path.forEach((id, i) => { if (nodes[id].kind === "escalate") { const nx = it.path.slice(i + 1).find((x) => nodes[x].kind === "model"); if (nx) nodes[id].params = { to: nodes[nx].params.role }; } });
  return {
    request_id: "walkthrough", created_at: "", query: it.query, mode: "adaptive", provider_mode: it.provider_mode, status: it.status, answer: it.answer,
    confidence: it.confidence, complexity: it.complexity, citations: it.citations.map((c) => ({ source_id: c, data_status: "" })),
    graph: { nodes }, notes: [], simulated: it.simulated,
    usage: { input_tokens: 0, output_tokens: 0, cost_usd: it.cost_usd, latency_ms: it.latency_ms, model_calls: it.model_calls, tool_calls: 0, escalations: it.escalations },
    routing: {
      selected_role: it.selected_role ?? undefined, selected_model: it.selected_model ?? undefined, final_role: it.final_role ?? undefined, reasons: it.reasons,
      fixed_estimate_usd: it.fixed_estimate_usd ?? undefined, severity: it.severity ?? undefined, drivers: it.drivers, executed_path: it.path,
      classification: it.task ? { primary_task: it.task, data_need: it.data_need ?? "none", is_enterprise: false, risk_flags: [], evidence: {} } : undefined,
      decisions: it.decisions.map((d, i) => ({ ...d, node_id: confIds[i] ?? "" })),
    },
    confidence_detail: null, model_calls: [], tool_calls: [], budget: null,
  };
}
export type { WalkItem };
