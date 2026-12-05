// NeuroRoute showcase: a full-screen view of the AI engine behind the HR system, built for demos and judges.
// Requests flow in, pass through NeuroRoute (complexity score, plan), light up the model it picks, run the confidence
// check, escalate when the check is weak, and come out as an answer. Every animation is driven by a recorded trace
// (a replay of a real run in this organisation) or by a run started here; nothing is a canned loop.
// Savings: "estimated" compares each request with the engine's planning-time estimate of a fixed pipeline, "measured"
// uses questions run both ways. They are never mixed. Simulated models are labelled as simulated.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../components/icons";
import { Badge, Button, CountText, Segmented, TweenNum, useTween } from "../../components/ui";
import { ROLE_COLOR, ROLE_HINT, ROLE_SHORT, alpha, ms, usdAuto } from "../../theme";
import { http, qs } from "../api";
import { clean } from "../ai";
import { Check, ErrorState, Loading, TextArea, fmtDateTime, useAction, useApi } from "../kit";
import { go } from "../router";
import {
  API, BUDGETS, RING, Route, SEV_LABEL, beatsOf, coreLabel, pct0, reduced,
  type Beat, type Detail, type Overview, type ReqList, type Row, type RunOut,
} from "./NeuroRoute";

type Evidence = {
  real: boolean; how_to_get_real: string;
  general: null | { run_id: string; simulated: boolean; n: number; models: Record<string, string | null> | null;
    fixed: Record<string, number | null>; adaptive: Record<string, number | null>; comparison: Record<string, number> | null; ci: number[] | null };
  desks: null | { run_id: string; simulated: boolean; n: number; fixed: Record<string, number | null>; adaptive: Record<string, number | null>; leaks: number };
};

const TIERS = ["t1", "t2", "t3", "verifier"] as const;
const LATENCY_CAPS = [800, 1500, 2500, 4000, 0];
const PER_DAY = 10_000;
const money = (x: number | null | undefined) => (x == null ? "–" : Math.abs(x) >= 100 ? `$${Math.round(x).toLocaleString("en-US")}` : usdAuto(x));
const sleep = (t: number) => new Promise((r) => window.setTimeout(r, t));

// ================================================================ page
export default function ShowcasePage() {
  const ov = useApi<Overview>(`${API}/overview?days=365`);
  const ev = useApi<Evidence>(`${API}/evidence`);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [spotlight, setSpotlight] = useState(false);
  const [race, setRace] = useState<{ a: Detail; f: Detail; key: number } | null>(null);
  const [live, setLive] = useState(true);
  const [histKey, setHistKey] = useState(0);
  const [flash, setFlash] = useState<string | null>(null);
  const [judge, setJudge] = useState<{ step: number; done: boolean[]; running: boolean } | null>(null);
  const latest = useRef<number | null>(null);
  const stageDone = useRef<(() => void) | null>(null);
  const judgeCancel = useRef(false);
  const top = useRef<HTMLDivElement>(null);

  const reloadOv = ov.reload;
  const refresh = useCallback(() => { reloadOv(); setHistKey((k) => k + 1); }, [reloadOv]);
  const show = useCallback((d: Detail, spot = false) => { setSpotlight(spot); setDetail(d); }, []);
  const play = useCallback(async (id: number, opts: { spot?: boolean; scroll?: boolean } = {}) => {
    const d = await http.get<Detail>(`${API}/requests/${id}`).catch(() => null);
    if (!d) return;
    show(d, !!opts.spot);
    if (opts.scroll) top.current?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
  }, [show]);

  useEffect(() => { document.title = "NeuroRoute showcase · SpectoV HR system"; }, []);

  // First load: replay the newest request, and seed the race with the newest question run both ways.
  useEffect(() => {
    http.get<ReqList>(`${API}/requests?limit=60&days=365`).then(async (r) => {
      latest.current = r.latest_id;
      const first = r.items.find((x) => x.mode !== "fixed");
      if (first) play(first.id);
      const pair = findPair(r.items);
      if (pair) {
        const [a, f] = await Promise.all([http.get<Detail>(`${API}/requests/${pair[0].id}`), http.get<Detail>(`${API}/requests/${pair[1].id}`)]).catch(() => [null, null]);
        if (a && f) setRace({ a, f, key: Date.now() });
      }
    }).catch(() => undefined);
  }, [play]);

  // Live: new AI requests made anywhere in the HR system play here as they happen (paused during judge mode).
  useEffect(() => {
    if (!live || judge?.running) return;
    const tick = () => {
      if (document.hidden || latest.current == null) return;
      http.get<ReqList>(`${API}/requests${qs({ after_id: latest.current, limit: 5, days: 365 })}`).then((r) => {
        if (!r.items.length) return;
        latest.current = r.items[0].id;
        const n = r.items.find((x) => x.mode !== "fixed") ?? r.items[0];
        setFlash(`New request: ${n.feature_label}`);
        play(n.id);
        refresh();
      }).catch(() => undefined);
    };
    const h = window.setInterval(tick, 3000);
    return () => window.clearInterval(h);
  }, [live, judge?.running, play, refresh]);

  const onRun = useCallback((r: RunOut, scroll = true) => {
    latest.current = Math.max(latest.current ?? 0, r.fixed?.row.id ?? 0, r.adaptive.row.id);
    show(r.adaptive);
    if (r.fixed) setRace({ a: r.adaptive, f: r.fixed, key: Date.now() });
    setFlash(null);
    if (scroll) top.current?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
    refresh();
  }, [refresh, show]);

  // Judge mode: easy, medium, hard, each run both ways; the next starts when the replay of the last one ends.
  const runJudge = useCallback(async () => {
    const script = ov.data?.judge_script ?? [];
    if (!script.length) return;
    judgeCancel.current = false;
    setJudge({ step: 0, done: script.map(() => false), running: true });
    top.current?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
    for (let k = 0; k < script.length; k++) {
      if (judgeCancel.current) break;
      setJudge((j) => j && { ...j, step: k });
      const r = await http.post<RunOut>(`${API}/run`, { question: script[k].question, compare_fixed: true }).catch(() => null);
      if (!r) { setFlash("A judge-mode run failed. Try again."); break; }
      latest.current = Math.max(latest.current ?? 0, r.fixed?.row.id ?? 0, r.adaptive.row.id);
      const finished = new Promise<void>((res) => { stageDone.current = res; });
      show(r.adaptive);
      if (r.fixed) setRace({ a: r.adaptive, f: r.fixed, key: Date.now() });
      refresh();
      await Promise.race([finished, sleep(reduced() ? 1500 : 30_000)]);
      setJudge((j) => j && { ...j, done: j.done.map((x, i) => (i === k ? true : x)) });
      if (k < script.length - 1) await sleep(reduced() ? 400 : 1600);
    }
    setJudge((j) => j && { ...j, running: false });
  }, [ov.data, refresh, show]);

  const runSpotlight = useCallback(async () => {
    const r = await http.get<ReqList>(`${API}/requests?escalated=true&limit=1&days=365`).catch(() => null);
    if (r?.items[0]) { setFlash(null); play(r.items[0].id, { spot: true, scroll: true }); }
    else setFlash("No escalations recorded yet. Run the 'Calculation + policy' example below, then try again.");
  }, [play]);

  const fullscreen = () => {
    if (document.fullscreenElement) document.exitFullscreen?.(); else document.documentElement.requestFullscreen?.().catch(() => undefined);
  };

  if (ov.error) return <div className="p-6"><ErrorState error={ov.error} onRetry={ov.reload} /></div>;
  const o = ov.data;
  return (
    <div ref={top} className="min-h-screen bg-page">
      {/* top bar */}
      <header className="sticky top-0 z-40 flex h-14 items-center gap-3 border-b border-line bg-panel/95 px-4 backdrop-blur sm:px-6">
        <span className="flex h-7 w-7 items-center justify-center rounded-md bg-s1/15 text-s1"><Icon name="layers" size={15} /></span>
        <div className="min-w-0">
          <div className="truncate text-[15px] font-semibold tracking-[-0.02em] text-ink">NeuroRoute showcase</div>
          <div className="hidden truncate text-[11px] leading-tight text-ink2 sm:block">The adaptive AI engine behind SpectoV HR system, live</div>
        </div>
        {o && (o.simulated ? <Badge tone="sim" title={o.note ?? undefined}>Simulated models</Badge> : <Badge tone="real">Real models</Badge>)}
        <div className="ml-auto flex items-center gap-2">
          {flash && <span className="nr-fade hidden max-w-[320px] truncate text-xs text-s1-ink lg:inline">{flash}</span>}
          <button onClick={() => setLive((v) => !v)} aria-pressed={live}
            className={`inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs ${live ? "border-good/40 text-good" : "border-line text-ink2"}`}
            title="Play new AI requests from anywhere in the HR system as they happen">
            <span className={`h-1.5 w-1.5 rounded-full ${live ? "bg-good nr-live-dot" : "bg-ink3"}`} />{live ? "Live" : "Live off"}
          </button>
          <Button kind="primary" icon="play" disabled={!o || !!judge?.running} onClick={runJudge}>{judge?.running ? "Judge mode running…" : "Judge mode"}</Button>
          <Button icon="flag" onClick={runSpotlight}><span className="hidden md:inline">Escalation spotlight</span><span className="md:hidden">Spotlight</span></Button>
          <button onClick={fullscreen} title="Full screen (F11)" aria-label="Toggle full screen" className="hidden h-8 w-8 items-center justify-center rounded-md border border-line text-ink2 hover:text-ink sm:flex"><Icon name="external" size={14} /></button>
          <button onClick={() => go("/neuroroute")} title="Leave the showcase" aria-label="Leave the showcase" className="flex h-8 w-8 items-center justify-center rounded-md border border-line text-ink2 hover:text-ink"><Icon name="x" size={15} /></button>
        </div>
      </header>

      <main id="main" tabIndex={-1} className="mx-auto max-w-[1680px] space-y-4 px-4 py-4 outline-none sm:px-6">
        {o ? <Counters o={o} /> : <Loading rows={2} />}
        {judge && <JudgeStrip script={o?.judge_script ?? []} judge={judge} onCancel={() => { judgeCancel.current = true; stageDone.current?.(); }} onClose={() => setJudge(null)} />}

        <section className="rounded-xl border border-line bg-panel">
          <div className="flex flex-wrap items-center gap-2 border-b border-line2 px-4 py-2.5">
            <h2 className="text-[14.5px] font-semibold text-ink">How NeuroRoute handles a request</h2>
            {detail && <Badge tone={detail.row.mode === "fixed" ? "neutral" : "accent"}>{detail.row.mode === "fixed" ? "Fixed pipeline run" : "NeuroRoute run"}</Badge>}
            {spotlight && <Badge tone="warn">Escalation spotlight · slow motion</Badge>}
            <span className="ml-auto truncate text-xs text-ink2">{detail ? <>Replay of recorded request #{detail.row.id} · {detail.row.feature_label} · {fmtDateTime(detail.row.at)}</> : "Waiting for a request"}</span>
          </div>
          {detail ? <Stage key={`${detail.row.id}-${spotlight}`} d={detail} o={o} spotlight={spotlight} onDone={() => { stageDone.current?.(); stageDone.current = null; }} /> :
            <div className="px-4 py-24 text-center text-[13px] text-ink2">No AI requests recorded yet. Press Judge mode, or ask a question below.</div>}
        </section>

        <div className="grid gap-4 xl:grid-cols-12">
          <div className="space-y-4 xl:col-span-7">
            <RacePanel race={race} />
            <Controls o={o} onRun={onRun} locked={!!judge?.running} />
          </div>
          <div className="space-y-4 xl:col-span-5">
            {o && <SavingsTicker o={o} />}
            {o && <Leaderboard o={o} />}
          </div>
        </div>

        <div className="grid gap-4 xl:grid-cols-12">
          {o && <Heatmap o={o} className="xl:col-span-7" />}
          <EvidencePanel ev={ev.data} error={!!ev.error} className="xl:col-span-5" />
        </div>

        <History o={o} reloadKey={histKey} playing={detail?.row.id ?? null} onPlay={(id) => play(id, { scroll: true })} />
        {o && <p className="pb-6 text-[11.5px] leading-relaxed text-ink2">{o.method} {o.simulated && "Demo mode: model calls are simulated by a capability simulator, so costs and times are estimates from the model price list."}</p>}
      </main>
    </div>
  );
}

/** Newest fixed-pipeline run logged right after an adaptive run of the same question. */
function findPair(rows: Row[]): [Row, Row] | null {
  const by = new Map(rows.map((r) => [r.id, r]));
  for (const f of rows) {
    const a = by.get(f.id - 1);
    if (f.mode === "fixed" && a && a.mode === "adaptive" && a.question === f.question) return [a, f];
  }
  return null;
}

// ================================================================ live counters
function Counters({ o }: { o: Overview }) {
  const t = o.totals, m = o.measured;
  const finals = Object.fromEntries((o.leaderboard ?? []).map((x) => [x.role, x.final_answers]));
  const small = t.requests ? 1 - (finals.t3 ?? 0) / t.requests : null;
  const escRate = t.requests ? t.escalated_requests / t.requests : null;
  const est = o.simulated ? "estimate, simulated models" : "from provider prices";
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <Counter label="Requests routed" value={String(t.requests)} hint={`${t.escalated_requests} escalated · ${t.low_confidence} flagged unsure`} icon="layers" />
      <Counter label="Answered without the Large model" value={pct0(small)} hint="Efficiency: the fixed pipeline uses Large every time" icon="gauge" tone="good" />
      <Counter label="Saved vs fixed (estimated)" value={pct0(t.saved_pct)} hint={`${usdAuto(t.cost_usd)} spent vs ${usdAuto(t.fixed_cost_usd)} · ${est}`} icon="dollar" tone="good" />
      <Counter label="Saved, measured" value={m.pairs ? pct0(m.saved_pct) : "–"} tone={m.pairs ? "good" : undefined} icon="ruler"
        hint={m.pairs ? `${m.pairs} question${m.pairs === 1 ? "" : "s"} run both ways · ${usdAuto(m.adaptive_usd)} vs ${usdAuto(m.fixed_usd)}` : "Run Judge mode to measure"} />
      <Counter label="Average response time" value={t.avg_latency_ms != null ? ms(t.avg_latency_ms) : "–"} icon="clock"
        hint={m.pairs && m.adaptive_latency_ms != null && m.fixed_latency_ms != null ? `Measured pairs: ${ms(m.adaptive_latency_ms)} vs ${ms(m.fixed_latency_ms)} fixed` : "NeuroRoute requests"} />
      <Counter label="Average confidence" value={t.avg_confidence != null ? t.avg_confidence.toFixed(2) : "–"} icon="shield"
        hint={`Escalation rate ${pct0(escRate)}`} />
    </div>
  );
}

function Counter({ label, value, hint, tone, icon }: { label: string; value: string; hint?: ReactNode; tone?: "good"; icon: Parameters<typeof Icon>[0]["name"] }) {
  return (
    <div className="nr-rise min-w-0 rounded-xl border border-line bg-panel px-4 py-3">
      <div className="flex items-center gap-1.5 text-[12px] font-medium text-ink2"><Icon name={icon} size={12} className="text-ink3" /><span className="truncate">{label}</span></div>
      <div className={`num mt-1.5 text-[28px] font-semibold leading-none tracking-[-0.03em] ${tone === "good" ? "text-good" : "text-ink"}`}><CountText text={value} /></div>
      {hint && <div className="mt-1 line-clamp-2 text-[11px] leading-snug text-ink2">{hint}</div>}
    </div>
  );
}

// ================================================================ judge mode progress
function JudgeStrip({ script, judge, onCancel, onClose }: { script: { label: string; question: string }[]; judge: { step: number; done: boolean[]; running: boolean }; onCancel: () => void; onClose: () => void }) {
  return (
    <div className="nr-fade flex flex-wrap items-center gap-3 rounded-xl border border-s1/40 bg-s1/[0.05] px-4 py-2.5">
      <span className="text-[13px] font-semibold text-ink">Judge mode</span>
      <ol className="flex flex-1 flex-wrap items-center gap-2">
        {script.map((s, k) => {
          const on = judge.running && judge.step === k && !judge.done[k];
          return (
            <li key={k} className="flex items-center gap-2">
              {k > 0 && <span className="h-px w-6 bg-line" />}
              <span title={s.question} className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${judge.done[k] ? "border-good/50 text-good" : on ? "nr-running border-s1 text-ink" : "border-line text-ink2"}`}>
                {judge.done[k] ? <Icon name="check" size={11} /> : <span className="num text-[10px]">{k + 1}</span>}{s.label}
              </span>
            </li>
          );
        })}
      </ol>
      <span className="text-[11.5px] text-ink2">Each question runs through NeuroRoute and through the fixed pipeline.</span>
      {judge.running ? <Button kind="ghost" icon="stop" onClick={onCancel}>Stop</Button> : <Button kind="ghost" icon="x" onClick={onClose}>Close</Button>}
    </div>
  );
}

// ================================================================ the stage
const W = 1400, H = 540, CX = 560, CY = 270, R = 92, RING_R = 116;
const IN = { x: 18, y: CY - 70, w: 250, h: 140 };
const TX = 862, TW = 226, TH = 70;
const tierY = (i: number) => 58 + i * 112;
const GA = { x: 1142, y: 110, w: 20, h: 320 };
const OUT = { x: 1246, y: 186, w: 148, h: 168 };
const tierIndex = (role?: string) => TIERS.indexOf((role ?? "") as (typeof TIERS)[number]);
const tierCY = (role?: string) => tierY(Math.max(0, tierIndex(role))) + TH / 2;
const FAN = CX + RING_R + 60;
const inPath = `M ${IN.x + IN.w} ${CY} C ${IN.x + IN.w + 60} ${CY}, ${CX - R - 60} ${CY}, ${CX - R - 4} ${CY}`;
const beam = (role?: string) => { const y = tierCY(role); return `M ${CX + R + 4} ${CY} L ${FAN} ${CY} C ${FAN + 60} ${CY}, ${TX - 60} ${y}, ${TX} ${y}`; };
const toGauge = (role?: string) => { const y = tierCY(role); return `M ${TX + TW} ${y} C ${TX + TW + 30} ${y}, ${GA.x - 30} ${CY}, ${GA.x - 4} ${CY}`; };
const outPath = `M ${GA.x + GA.w + 4} ${CY} L ${OUT.x} ${CY}`;
const escalation = (from?: string, to?: string) => {
  const y0 = tierCY(from), y1 = tierCY(to), x = TX + TW;
  return `M ${x} ${y0 - 12} C ${x + 26} ${y0 - 12}, ${x + 26} ${y1 + 12}, ${x + 4} ${y1 + 12}`;
};
function polar(deg: number, r: number) { const a = (deg * Math.PI) / 180; return [CX + r * Math.cos(a), CY + r * Math.sin(a)] as const; }
function arc(a0: number, a1: number, r: number) {
  const [x0, y0] = polar(a0, r), [x1, y1] = polar(a1, r);
  return `M ${x0} ${y0} A ${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1} ${y1}`;
}
// complexity dial inside the core: a 240° arc from lower left to lower right
const DIAL0 = 150, DIAL1 = 390, DIAL_R = R - 13;
const dialAngle = (x: number) => DIAL0 + (DIAL1 - DIAL0) * Math.max(0, Math.min(1, x));

/** A few dots travelling along a path, while a stage is active. Off under reduced motion. */
function Particles({ path, color, n = 4, dur = 1.4 }: { path: string; color: string; n?: number; dur?: number }) {
  if (reduced()) return null;
  return (
    <g aria-hidden>
      {Array.from({ length: n }, (_, j) => (
        <circle key={j} r={j === 0 ? 4 : 3} fill={color} opacity={0.95 - j * 0.12} visibility="hidden">
          <set attributeName="visibility" to="visible" begin={`${(j * dur) / n}s`} />
          <animateMotion dur={`${dur}s`} begin={`${(j * dur) / n}s`} repeatCount="indefinite" path={path} keyPoints="0;1" keyTimes="0;1" calcMode="spline" keySplines=".4 0 .6 1" />
        </circle>
      ))}
    </g>
  );
}

function Stage({ d, o, spotlight, onDone }: { d: Detail; o: Overview | null; spotlight: boolean; onDone: () => void }) {
  const beats = useMemo(() => beatsOf(d.trace), [d]);
  const [i, setI] = useState(() => (reduced() ? beats.length - 1 : 0));
  const [playing, setPlaying] = useState(!reduced());
  const [speed, setSpeed] = useState<"0.5" | "1" | "2">(spotlight ? "0.5" : "1");
  const doneRef = useRef(onDone);
  doneRef.current = onDone;
  const factor = speed === "0.5" ? 1.9 : speed === "2" ? 0.5 : 1;

  useEffect(() => {
    if (!playing) return;
    if (i >= beats.length - 1) { setPlaying(false); const h = window.setTimeout(() => doneRef.current(), 1400 * factor); return () => window.clearTimeout(h); }
    const b = beats[i];
    const slow = spotlight && (b.stage === "confidence" || b.stage === "decision") ? 1.6 : 1;
    const h = window.setTimeout(() => setI((x) => x + 1), 1150 * (b.hold ?? 1) * factor * slow);
    return () => window.clearTimeout(h);
  }, [i, playing, beats, factor, spotlight]);
  useEffect(() => { if (reduced()) { const h = window.setTimeout(() => doneRef.current(), 600); return () => window.clearTimeout(h); } }, []);

  const replay = () => { if (reduced()) { setI(beats.length - 1); return; } setI(0); setPlaying(true); };
  const b = beats[i];
  const seen = beats.slice(0, i + 1);
  const visited = new Set(seen.map((x) => x.stage));
  const used = new Set(seen.filter((x) => x.stage === "model" || x.stage === "check").map((x) => x.role));
  const activeRole = b.stage === "model" || b.stage === "check" || b.stage === "plan" ? b.role : b.stage === "decision" && b.to ? b.to : undefined;
  const escal = seen.filter((x) => x.from && x.to);
  const lastModel = [...seen].reverse().find((x) => x.stage === "model" || x.stage === "check");
  const done = b.stage === "answer";
  const ringIdx = RING.findIndex((s) => s.key === b.stage);
  const tone = (t?: string) => (t === "good" ? "var(--color-good)" : t === "warn" ? "var(--color-warn)" : t === "crit" ? "var(--color-crit)" : "var(--color-s1)");
  const answer = clean(d.trace.answer).replace(/\*\*/g, "");
  const score = Number(d.trace.complexity ?? d.row.complexity ?? 0);
  const showScore = visited.has("complexity");
  const th = o?.thresholds ?? { conf_high: 0.85, conf_low: 0.55, tier_t1: 0.3, tier_t2: 0.55 };
  // confidence shown on the gauge: the latest confidence beat so far
  const confBeats = seen.filter((x) => x.stage === "confidence");
  const confNow = confBeats.length ? Number(/([\d.]+)/.exec(confBeats[confBeats.length - 1].title)?.[1] ?? 0) : null;
  const confTone = confNow == null ? undefined : confNow >= th.conf_high ? "good" : confNow < th.conf_low ? "warn" : undefined;
  const lb = Object.fromEntries((o?.leaderboard ?? []).map((x) => [x.role, x]));
  const sim = d.row.simulated;
  const dialTone = d.row.severity === "complex" ? "var(--color-warn)" : d.row.severity === "moderate" ? "var(--color-s1)" : "var(--color-good)";
  const sScore = useTween(showScore ? score : 0, 700, 0);

  return (
    <div>
      <div className="hidden md:block">
        <svg viewBox={`0 32 ${W} ${H - 50}`} className="block h-auto w-full" role="img"
          aria-label={`Animated route of request ${d.row.id}: ${beats.map((x) => x.title).join(", then ")}`}>
          <defs>
            <marker id="sc-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 0 L8 4 L0 8 z" fill="var(--color-warn)" />
            </marker>
            <pattern id="sc-grid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M 28 0 L 0 0 0 28" fill="none" stroke="var(--color-grid)" strokeWidth="0.6" /></pattern>
          </defs>
          <rect width={W} height={H} fill="url(#sc-grid)" opacity={0.55} />

          {/* input → NeuroRoute */}
          <path d={inPath} fill="none" stroke="var(--color-line)" strokeWidth={1.5} />
          {i >= 1 && <path key={`in-${d.row.id}`} d={inPath} fill="none" pathLength={1} className="nr-draw" stroke="var(--color-s1)" strokeWidth={2} />}
          {(b.stage === "input" || b.stage === "classify") && <Particles path={inPath} color="var(--color-s1)" />}

          {/* beams to every model, faint, so the choice is visible */}
          {TIERS.map((r) => <path key={r} d={beam(r)} fill="none" stroke="var(--color-line)" strokeWidth={1} strokeDasharray="3 6" />)}
          {seen.map((x, k) => (x.stage === "model" || x.stage === "check") && (
            <path key={`b${k}`} d={beam(x.role)} fill="none" pathLength={1} className="nr-draw-slow"
              stroke={x.checker ? "var(--color-violet)" : ROLE_COLOR[x.role ?? "t1"]} strokeWidth={k === i ? 3 : 2.2} opacity={k === i ? 1 : 0.8} />
          ))}
          {b.stage === "plan" && b.role && <path d={beam(b.role)} fill="none" stroke={ROLE_COLOR[b.role]} strokeWidth={1.5} strokeDasharray="4 4" className="nr-flow" />}
          {(b.stage === "model" || b.stage === "check") && <Particles key={`p${i}`} path={beam(b.role)} color={b.checker ? "var(--color-violet)" : ROLE_COLOR[b.role ?? "t1"]} dur={1.1} />}

          {/* escalation arrows between tiers */}
          {escal.map((x, k) => (
            <path key={`e${k}`} d={escalation(x.from, x.to)} fill="none" stroke="var(--color-warn)" strokeWidth={2.5} markerEnd="url(#sc-arrow)" pathLength={1} className="nr-draw-slow" />
          ))}
          {b.stage === "decision" && b.from && b.to && <Particles key={`esc${i}`} path={escalation(b.from, b.to)} color="var(--color-warn)" n={3} dur={1} />}

          {/* model → confidence gauge → output */}
          {lastModel && visited.has("confidence") && (
            <path key={`g-${lastModel.role}-${confBeats.length}`} d={toGauge(lastModel.role)} fill="none" pathLength={1} className="nr-draw" stroke={tone(confTone)} strokeWidth={1.8} opacity={0.8} />
          )}
          {b.stage === "confidence" && lastModel && <Particles key={`c${i}`} path={toGauge(lastModel.role)} color={tone(confTone)} n={3} dur={0.9} />}
          <path d={outPath} fill="none" stroke="var(--color-line)" strokeWidth={1.5} />
          {done && <path key={`o-${d.row.id}`} d={outPath} fill="none" pathLength={1} className="nr-draw" stroke={tone(b.tone)} strokeWidth={2.2} />}
          {done && <Particles path={outPath} color={tone(b.tone)} n={3} dur={0.9} />}

          {/* stage ring */}
          <circle cx={CX} cy={CY} r={RING_R} fill="none" stroke="var(--color-line2)" strokeWidth={10} />
          {RING.map((s, k) => {
            const a0 = -180 + k * 45 + 3, a1 = a0 + 39;
            const on = visited.has(s.key), cur = k === ringIdx;
            const [lx, ly] = polar(a0 + 19.5, RING_R + 26);
            return (
              <g key={s.key}>
                <path d={arc(a0, a1, RING_R)} fill="none" strokeWidth={10} strokeLinecap="round"
                  stroke={cur ? tone(b.tone) : on ? alpha("var(--color-s1)", 55) : "transparent"} className={cur ? "nr-ring-cur" : undefined} />
                <text x={lx} y={ly + 4} textAnchor={lx < CX - 8 ? "end" : lx > CX + 8 ? "start" : "middle"} fontSize={12.5}
                  fill={cur ? "var(--color-ink)" : on ? "var(--color-ink2)" : "var(--color-ink3)"} fontWeight={cur ? 600 : 400}>{s.label}</text>
              </g>
            );
          })}

          {/* NeuroRoute core with the complexity dial */}
          <circle cx={CX} cy={CY} r={R} fill="var(--color-panel)" stroke={done ? tone(b.tone) : "var(--color-s1)"} strokeWidth={2} />
          {!reduced() && !done && <circle cx={CX} cy={CY} r={R} fill="none" stroke="var(--color-s1)" strokeWidth={1} opacity={0.5}>
            <animate attributeName="r" values={`${R};${R + 14}`} dur="2.4s" repeatCount="indefinite" />
            <animate attributeName="opacity" values="0.45;0" dur="2.4s" repeatCount="indefinite" />
          </circle>}
          <path d={arc(DIAL0, DIAL1, DIAL_R)} fill="none" stroke="var(--color-line2)" strokeWidth={7} strokeLinecap="round" />
          {sScore > 0.005 && <path d={arc(DIAL0, dialAngle(sScore), DIAL_R)} fill="none" stroke={dialTone} strokeWidth={7} strokeLinecap="round" />}
          {[th.tier_t1, th.tier_t2].map((t, k) => { const [x0, y0] = polar(dialAngle(t), DIAL_R - 7), [x1, y1] = polar(dialAngle(t), DIAL_R + 7); return <line key={k} x1={x0} y1={y0} x2={x1} y2={y1} stroke="var(--color-ink3)" strokeWidth={1.5} />; })}
          {[["S", (th.tier_t1) / 2], ["M", (th.tier_t1 + th.tier_t2) / 2], ["L", (th.tier_t2 + 1) / 2]].map(([l, t]) => { const [x, y] = polar(dialAngle(Number(t)), DIAL_R - 17); return <text key={String(l)} x={x} y={y + 3.5} textAnchor="middle" fontSize={9.5} fill="var(--color-ink3)">{l}</text>; })}
          <foreignObject x={CX - 58} y={CY - 46} width={116} height={92}>
            <div className="flex h-full flex-col items-center justify-center text-center leading-tight">
              <div className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-s1-ink">NeuroRoute</div>
              {showScore ? <>
                <div className="num mt-0.5 text-[26px] font-semibold tracking-[-0.03em] text-ink">{sScore.toFixed(2)}</div>
                <div className="text-[10px] text-ink2">complexity · {SEV_LABEL[d.row.severity ?? ""]?.toLowerCase() ?? "scored"}</div>
              </> : <div key={i} className="nr-fade mt-1 text-[13px] font-semibold text-ink">{coreLabel(b)}</div>}
            </div>
          </foreignObject>

          {/* input card */}
          <foreignObject x={IN.x} y={IN.y} width={IN.w} height={IN.h}>
            <div className={`flex h-full flex-col rounded-lg border bg-panel p-3 transition-colors ${i === 0 ? "border-s1" : "border-line"}`}>
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink3"><Icon name="input" size={11} />Request in · {d.row.feature_label}</div>
              <div className="mt-1.5 line-clamp-5 text-[12.5px] leading-snug text-ink">{d.trace.query}</div>
            </div>
          </foreignObject>
          {/* previous requests waiting above/below the input, so it reads as a stream */}
          {[-1, 1].map((s) => <rect key={s} x={IN.x + 18} y={s < 0 ? IN.y - 26 : IN.y + IN.h + 10} width={IN.w - 36} height={16} rx={5} fill="var(--color-panel)" stroke="var(--color-line2)" opacity={0.7} />)}
          {[-1, 1].map((s) => <rect key={`r${s}`} x={IN.x + 36} y={s < 0 ? IN.y - 46 : IN.y + IN.h + 30} width={IN.w - 72} height={12} rx={4} fill="var(--color-panel)" stroke="var(--color-line2)" opacity={0.4} />)}

          {/* models */}
          {TIERS.map((r, k) => {
            const m = o?.models[r];
            const cur = activeRole === r, wasUsed = used.has(r);
            const picks = lb[r]?.final_answers;
            return (
              <foreignObject key={r} x={TX} y={tierY(k)} width={TW} height={TH}>
                <div className={`flex h-full items-center gap-2.5 rounded-lg border px-3 transition-[background-color,border-color,opacity] duration-300 ${cur ? (b.stage === "decision" ? "nr-ping-warn" : "nr-ping-good") : ""} ${cur || wasUsed ? "" : "opacity-55"}`}
                  style={{ borderColor: cur || wasUsed ? ROLE_COLOR[r] : "var(--color-line)", background: cur ? alpha(ROLE_COLOR[r], 18) : "var(--color-panel)", borderWidth: cur ? 2 : 1 }}>
                  <span className="h-8 w-1.5 shrink-0 rounded-full" style={{ background: ROLE_COLOR[r] }} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px] font-semibold text-ink">{ROLE_SHORT[r]}{r === "verifier" ? "" : " model"}</div>
                    <div className="truncate text-[11px] text-ink2" title={ROLE_HINT[r]}>{m?.name ?? "–"}</div>
                    {m && <div className="num text-[10px] text-ink3">${m.price_in_per_m} / ${m.price_out_per_m} per M tokens</div>}
                  </div>
                  {picks != null && r !== "verifier" && <span className="num shrink-0 text-right text-[10px] leading-tight text-ink3" title="Final answers from this model, all time"><b className="block text-[13px] font-semibold text-ink2">{picks}</b>answers</span>}
                </div>
              </foreignObject>
            );
          })}

          <text x={TX} y={tierY(0) - 12} fontSize={11} fill="var(--color-ink2)">Models{sim ? " · simulated" : ""}</text>
          {/* confidence gauge */}
          <text x={GA.x + GA.w / 2} y={GA.y - 14} textAnchor="middle" fontSize={11} fill="var(--color-ink2)">Confidence</text>
          <rect x={GA.x} y={GA.y} width={GA.w} height={GA.h} rx={5} fill="var(--color-sunken)" stroke="var(--color-line)" />
          <rect x={GA.x + 3} width={GA.w - 6} rx={3} fill={tone(confTone)}
            y={GA.y + GA.h - 3 - (GA.h - 6) * (confNow ?? 0)} height={(GA.h - 6) * (confNow ?? 0)}
            style={{ transition: "y 700ms cubic-bezier(.2,.7,.3,1), height 700ms cubic-bezier(.2,.7,.3,1), fill 300ms" }} />
          {[["accept", th.conf_high], ["escalate", th.conf_low]].map(([l, v]) => {
            const y = GA.y + GA.h - 3 - (GA.h - 6) * Number(v);
            return <g key={String(l)}><line x1={GA.x - 6} x2={GA.x + GA.w + 6} y1={y} y2={y} stroke={l === "accept" ? "var(--color-good)" : "var(--color-warn)"} strokeWidth={1.5} strokeDasharray="3 2" />
              <text x={GA.x + GA.w + 9} y={y - 4} textAnchor="start" fontSize={9.5} fill="var(--color-ink3)">{l === "accept" ? "accept" : "escalate"}</text>
              <text x={GA.x + GA.w + 9} y={y + 8} textAnchor="start" fontSize={9.5} className="num" fill="var(--color-ink3)">{l === "accept" ? `≥ ${Number(v).toFixed(2)}` : `< ${Number(v).toFixed(2)}`}</text></g>;
          })}
          {confNow != null && <text x={GA.x + GA.w / 2} y={GA.y + GA.h + 20} textAnchor="middle" fontSize={14} fontWeight={600} className="num" fill={tone(confTone)}>{confNow.toFixed(2)}</text>}

          {/* output card */}
          <foreignObject x={OUT.x} y={OUT.y} width={OUT.w} height={OUT.h}>
            <div className={`flex h-full flex-col rounded-lg border bg-panel p-3 transition-opacity duration-300 ${done ? (b.tone === "good" ? "nr-ping-good" : "nr-ping-warn") : "opacity-40"}`}
              style={{ borderColor: done ? tone(b.tone) : "var(--color-line)" }}>
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink3"><Icon name="check" size={11} />Answer out</div>
              {done ? <>
                <div className="mt-1.5 line-clamp-3 text-[11.5px] leading-snug text-ink">{answer || "–"}</div>
                <div className="mt-auto space-y-0.5 pt-1 text-[10.5px] text-ink2">
                  <div className="num">{usdAuto(d.trace.usage?.cost_usd)} · {ms(d.trace.usage?.latency_ms)}</div>
                  {d.trace.routing?.fixed_estimate_usd ? <div>Fixed est. <span className="num">{usdAuto(d.trace.routing.fixed_estimate_usd)}</span></div> : null}
                </div>
              </> : <div className="mt-2 text-[11px] text-ink3">Waiting for the answer…</div>}
            </div>
          </foreignObject>
        </svg>
      </div>

      {/* narration: always shown, and the only view on small screens */}
      <div className="border-t border-line2 px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1" aria-live="polite">
            <div className="flex items-center gap-2 text-[15px] font-semibold text-ink">
              <span className="num rounded bg-raised px-1.5 text-[11px] font-medium text-ink2">{i + 1}/{beats.length}</span>
              <span key={i} className="nr-fade" style={{ color: b.tone ? tone(b.tone) : undefined }}>{b.title}</span>
            </div>
            <div className="mt-0.5 truncate text-[13px] text-ink2" title={b.detail}>{b.detail}</div>
          </div>
          <Segmented label="Speed" size="sm" value={speed} onChange={setSpeed} options={[{ value: "0.5", label: "Slow" }, { value: "1", label: "1×" }, { value: "2", label: "2×" }]} />
          <Button icon={playing ? "pause" : "play"} onClick={() => { if (i >= beats.length - 1) replay(); else setPlaying((p) => !p); }}>{playing ? "Pause" : i >= beats.length - 1 ? "Replay" : "Play"}</Button>
        </div>
        <ol className="mt-2.5 flex gap-1 overflow-x-auto pb-1">
          {beats.map((x, k) => (
            <li key={k}>
              <button onClick={() => { setI(k); setPlaying(false); }} title={`${x.title}: ${x.detail}`}
                className={`whitespace-nowrap rounded-md border px-2 py-0.5 text-[11px] transition-colors ${k === i ? "border-s1 bg-s1/10 text-ink" : k < i ? "border-line text-ink2" : "border-line2 text-ink3"}`}
                style={x.tone === "warn" && k <= i ? { borderColor: "var(--color-warn)" } : undefined}>
                {x.from && x.to ? `${ROLE_SHORT[x.from]} → ${ROLE_SHORT[x.to]}` : x.stage === "model" || x.stage === "check" ? `${ROLE_SHORT[x.role ?? ""] ?? x.role}${x.checker ? " check" : ""}` : RING.find((s) => s.key === x.stage)?.label ?? (x.stage === "input" ? "Input" : "Answer")}
              </button>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

// ================================================================ fixed vs adaptive race
type Lane = { name: string; d: Detail; accent: boolean };
function laneSteps(d: Detail) {
  const calls = (d.trace.model_calls ?? []).filter((c) => c.ok);
  const total = d.row.latency_ms || calls.reduce((s, c) => s + c.latency_ms, 0) || 1;
  const modelMs = calls.reduce((s, c) => s + c.latency_ms, 0);
  const overhead = Math.max(0, total - modelMs) / Math.max(1, calls.length);
  let t = 0;
  return { total, steps: calls.map((c, k) => { const s = { role: c.role, check: d.row.steps[k]?.check ?? false, start: t, end: t + c.latency_ms + overhead, cost: c.cost_usd }; t = s.end; return s; }) };
}

function RacePanel({ race }: { race: { a: Detail; f: Detail; key: number } | null }) {
  return (
    <section className="rounded-xl border border-line bg-panel p-4">
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 className="text-[14.5px] font-semibold text-ink">Race: NeuroRoute vs fixed pipeline</h2>
        <span className="text-xs text-ink2">The same question, run both ways. Cost and time tick up at the recorded pace, sped up.</span>
      </div>
      {race ? <Race key={race.key} lanes={[{ name: "NeuroRoute", d: race.a, accent: true }, { name: "Fixed pipeline (always Large + check)", d: race.f, accent: false }]} /> :
        <div className="py-10 text-center text-[13px] text-ink2">No question has been run both ways yet. Press Judge mode, or run a question below with “Also run the fixed pipeline”.</div>}
    </section>
  );
}

function Race({ lanes }: { lanes: Lane[] }) {
  const plans = lanes.map((l) => laneSteps(l.d));
  const maxMs = Math.max(...plans.map((p) => p.total));
  const realDur = 4200; // the slower lane finishes in about 4 s on screen
  const [t, setT] = useState(() => (reduced() ? maxMs : 0));
  const [run, setRun] = useState(0);
  useEffect(() => {
    if (reduced()) { setT(maxMs); return; }
    setT(0);
    let raf = 0;
    const t0 = performance.now() + 400;
    const step = (now: number) => {
      const k = Math.max(0, Math.min(1, (now - t0) / realDur));
      setT(k * maxMs);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [maxMs, run]);
  const [a, f] = lanes.map((l) => l.d.row);
  const finished = t >= maxMs - 1;
  const cheaper = f.cost_usd > 0 ? 1 - a.cost_usd / f.cost_usd : null;
  const faster = f.latency_ms > 0 ? 1 - a.latency_ms / f.latency_ms : null;
  return (
    <div className="mt-3">
      <div className="mb-2 truncate text-[12.5px] text-ink" title={a.question}><span className="text-ink3">Question: </span>{a.question}</div>
      <div className="space-y-3">
        {lanes.map((l, k) => {
          const p = plans[k];
          const now = Math.min(t, p.total);
          const cost = p.steps.reduce((s, st) => s + st.cost * Math.max(0, Math.min(1, (now - st.start) / Math.max(1, st.end - st.start))), 0);
          const over = t >= p.total;
          return (
            <div key={l.name}>
              <div className="mb-1 flex items-center gap-2 text-xs">
                <span className={`font-medium ${l.accent ? "text-s1-ink" : "text-ink"}`}>{l.name}</span>
                {over && <span className="nr-pop inline-flex items-center gap-1 text-good"><Icon name="check" size={11} />done</span>}
                <span className="num ml-auto text-ink">{usdAuto(cost)}</span>
                <span className="num w-[64px] text-right text-ink2">{ms(now)}</span>
              </div>
              <div className="relative h-8 overflow-hidden rounded-md border border-line2 bg-sunken">
                {p.steps.map((st, j) => {
                  const left = (st.start / maxMs) * 100, width = ((st.end - st.start) / maxMs) * 100;
                  const fill = Math.max(0, Math.min(1, (now - st.start) / Math.max(1, st.end - st.start)));
                  const c = st.check ? "var(--color-violet)" : ROLE_COLOR[st.role] ?? "var(--color-ink3)";
                  return (
                    <div key={j} className="absolute inset-y-1" style={{ left: `${left}%`, width: `calc(${width}% - 2px)` }}>
                      <div className="h-full rounded-[4px]" style={{ width: `${fill * 100}%`, background: alpha(c, l.accent ? 55 : 40), boxShadow: `inset 0 0 0 1px ${alpha(c, 80)}` }} />
                      {fill > 0.25 && width > 7 && <span className="absolute inset-0 flex items-center px-2 text-[10.5px] font-medium text-ink">{ROLE_SHORT[st.role] ?? st.role}{st.check ? " check" : ""}</span>}
                    </div>
                  );
                })}
                {!over && t > 0 && <div className="absolute inset-y-0 w-px bg-ink/60" style={{ left: `${(now / maxMs) * 100}%` }} />}
              </div>
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {finished && cheaper != null && <span className="nr-fade"><Badge tone={Math.abs(cheaper) < 0.005 ? "neutral" : cheaper > 0 ? "real" : "warn"}>
          {Math.abs(cheaper) < 0.005 ? "Same cost: both took the same route" : cheaper > 0 ? `${Math.round(cheaper * 100)}% cheaper with NeuroRoute` : "Fixed was cheaper this time"}</Badge></span>}
        {finished && faster != null && <span className="nr-fade"><Badge tone={Math.abs(faster) < 0.005 ? "neutral" : faster > 0 ? "real" : "warn"}>
          {Math.abs(faster) < 0.005 ? "Same time" : faster > 0 ? `${Math.round(faster * 100)}% faster` : `${Math.round(-faster * 100)}% slower`}</Badge></span>}
        {finished && <span className="nr-fade text-[11.5px] text-ink2">Confidence {a.confidence?.toFixed(2) ?? "–"} vs {f.confidence?.toFixed(2) ?? "–"}. One question is an example; the benchmark below covers many.</span>}
        <Button kind="ghost" icon="replay" className="ml-auto" onClick={() => setRun((x) => x + 1)}>Race again</Button>
      </div>
    </div>
  );
}

// ================================================================ money saved ticker + projection
function SavingsTicker({ o }: { o: Overview }) {
  const t = o.totals, m = o.measured;
  const perReq = t.requests ? t.saved_usd / t.requests : 0;
  const month = perReq * PER_DAY * 30;
  const perReqMeasured = m.pairs ? (m.fixed_usd - m.adaptive_usd) / m.pairs : null;
  return (
    <section className="rounded-xl border border-line bg-panel p-4">
      <div className="flex items-baseline gap-2">
        <h2 className="text-[14.5px] font-semibold text-ink">Money saved</h2>
        <span className="text-xs text-ink2">vs sending every request to the fixed pipeline</span>
      </div>
      <div className="mt-3 grid gap-4 sm:grid-cols-2">
        <div>
          <div className="text-[12px] text-ink2">Saved so far (estimated)</div>
          <div className="num mt-1 text-[34px] font-semibold leading-none tracking-[-0.03em] text-good"><TweenNum value={t.saved_usd} fmt={(x) => usdAuto(x)} /></div>
          <div className="mt-1 text-[11px] text-ink2">over {t.requests} requests · {pct0(t.saved_pct)} less · {usdAuto(perReq)} per request</div>
        </div>
        <div>
          <div className="text-[12px] text-ink2">Projection at {PER_DAY.toLocaleString("en-US")} requests a day</div>
          <div className="num mt-1 text-[34px] font-semibold leading-none tracking-[-0.03em] text-ink"><TweenNum value={month} fmt={money} /><span className="ml-1 text-[14px] font-medium text-ink2">/ month</span></div>
          <div className="mt-1 text-[11px] text-ink2">Projection, not a measurement: today's average saving per request × {PER_DAY.toLocaleString("en-US")} × 30 days, same question mix.</div>
        </div>
      </div>
      <div className="mt-3 rounded-md border border-line2 bg-sunken px-3 py-2 text-[11.5px] text-ink2">
        {m.pairs ? <>Measured on {m.pairs} question{m.pairs === 1 ? "" : "s"} run both ways: <b className="font-medium text-ink">{pct0(m.saved_pct)} cheaper</b>, {usdAuto(perReqMeasured)} saved per question
          {perReqMeasured != null && <> (≈ {money(perReqMeasured * PER_DAY * 30)} a month at the same rate, also a projection)</>}.</>
          : "No measured pairs yet: Judge mode runs each question both ways and fills this in."}
        {o.simulated && " Simulated models: costs come from the model price list."}
      </div>
    </section>
  );
}

// ================================================================ model leaderboard (donut)
type LbKey = "final_answers" | "cost_share" | "calls";
function Leaderboard({ o }: { o: Overview }) {
  const [key, setKey] = useState<LbKey>("final_answers");
  const rows = (o.leaderboard ?? []).filter((r) => key !== "final_answers" || r.role !== "verifier");
  const vals = rows.map((r) => Math.max(0, Number(r[key] ?? 0)));
  const total = vals.reduce((s, x) => s + x, 0);
  const rr = 62, C = 2 * Math.PI * rr;
  const [grow, setGrow] = useState(reduced() ? 1 : 0);
  useEffect(() => { if (reduced()) return; setGrow(0); const h = requestAnimationFrame(() => requestAnimationFrame(() => setGrow(1))); return () => cancelAnimationFrame(h); }, [key]);
  let acc = 0;
  const label = key === "final_answers" ? "answers" : key === "calls" ? "calls" : "of cost";
  return (
    <section className="rounded-xl border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-[14.5px] font-semibold text-ink">Model leaderboard</h2>
        <div className="ml-auto"><Segmented size="sm" label="Measure" value={key} onChange={setKey} options={[{ value: "final_answers", label: "Picked" }, { value: "calls", label: "Calls" }, { value: "cost_share", label: "Cost share" }]} /></div>
      </div>
      {!rows.length ? <div className="py-10 text-center text-[13px] text-ink2">No requests yet.</div> :
        <div className="mt-3 flex flex-wrap items-center gap-5">
          <svg viewBox="0 0 160 160" className="h-[150px] w-[150px] shrink-0" role="img" aria-label={`Share by model: ${rows.map((r, k) => `${ROLE_SHORT[r.role] ?? r.role} ${total ? Math.round((vals[k] / total) * 100) : 0}%`).join(", ")}`}>
            <circle cx={80} cy={80} r={rr} fill="none" stroke="var(--color-line2)" strokeWidth={18} />
            {rows.map((r, k) => {
              const frac = total ? vals[k] / total : 0;
              const off = acc; acc += frac;
              return <circle key={r.role} cx={80} cy={80} r={rr} fill="none" stroke={ROLE_COLOR[r.role] ?? "var(--color-ink3)"} strokeWidth={18}
                strokeDasharray={`${Math.max(0, frac * C * grow - 2)} ${C}`} strokeDashoffset={-off * C * grow} transform="rotate(-90 80 80)"
                style={{ transition: "stroke-dasharray 800ms cubic-bezier(.2,.7,.3,1), stroke-dashoffset 800ms cubic-bezier(.2,.7,.3,1)" }} />;
            })}
            <text x={80} y={78} textAnchor="middle" fontSize={22} fontWeight={600} fill="var(--color-ink)" className="num">{key === "cost_share" ? usdAuto(rows.reduce((s, r) => s + r.cost_usd, 0)) : total}</text>
            <text x={80} y={96} textAnchor="middle" fontSize={10.5} fill="var(--color-ink2)">{key === "cost_share" ? "total spent" : label}</text>
          </svg>
          <table className="min-w-0 flex-1 text-[12px]">
            <thead><tr className="text-left text-[11px] text-ink3"><th className="py-1 font-normal">Model</th><th className="py-1 text-right font-normal">Picked</th><th className="py-1 text-right font-normal">Avg conf.</th><th className="py-1 text-right font-normal">Cost share</th><th className="py-1 text-right font-normal">Avg time</th></tr></thead>
            <tbody>{(o.leaderboard ?? []).map((r) => (
              <tr key={r.role} className="border-t border-line2">
                <td className="py-1.5"><span className="mr-1.5 inline-block h-2 w-2 rounded-full align-middle" style={{ background: ROLE_COLOR[r.role] }} />{ROLE_SHORT[r.role] ?? r.role}</td>
                <td className="num py-1.5 text-right">{r.role === "verifier" ? <span className="text-ink3" title="The checker double-checks answers; it never gives the final answer">{r.calls} checks</span> : r.final_answers}</td>
                <td className="num py-1.5 text-right">{r.avg_confidence?.toFixed(2) ?? "–"}</td>
                <td className="num py-1.5 text-right">{pct0(r.cost_share)}</td>
                <td className="num py-1.5 text-right text-ink2">{ms(r.avg_latency_ms)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>}
      <p className="mt-2 text-[11px] text-ink2">Picked = which model gave the final answer. Cost share counts every call, checks and escalations included.</p>
    </section>
  );
}

// ================================================================ complexity heatmap
function Heatmap({ o, className = "" }: { o: Overview; className?: string }) {
  const rows = o.heatmap ?? [];
  const max = Math.max(1, ...rows.flatMap((r) => [r.simple, r.moderate, r.complex]));
  const sevColor: Record<string, string> = { simple: "var(--color-good)", moderate: "var(--color-s1)", complex: "var(--color-warn)" };
  return (
    <section className={`rounded-xl border border-line bg-panel p-4 ${className}`}>
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 className="text-[14.5px] font-semibold text-ink">Where the hard questions come from</h2>
        <span className="text-xs text-ink2">Requests by HR feature and by how complex NeuroRoute judged them</span>
      </div>
      {!rows.length ? <div className="py-10 text-center text-[13px] text-ink2">No requests yet.</div> :
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[520px] border-separate border-spacing-1 text-[12px]">
            <thead><tr className="text-[11px] text-ink3"><th className="text-left font-normal">Feature</th>{["simple", "moderate", "complex"].map((s) => <th key={s} className="w-[17%] font-normal">{SEV_LABEL[s]}</th>)}<th className="w-[12%] text-right font-normal">Avg score</th><th className="w-[12%] text-right font-normal">Large used</th></tr></thead>
            <tbody>{rows.map((r, k) => (
              <tr key={r.feature}>
                <td className="truncate pr-2 text-ink">{r.label}</td>
                {(["simple", "moderate", "complex"] as const).map((s) => {
                  const v = r[s];
                  return <td key={s} className="nr-rise rounded-md text-center" style={{ animationDelay: `${k * 50}ms`, background: v ? alpha(sevColor[s], 12 + Math.round((v / max) * 60)) : "var(--color-sunken)" }}>
                    <span className={`num block py-1.5 ${v ? "font-medium text-ink" : "text-ink3"}`}>{v}</span></td>;
                })}
                <td className="num text-right text-ink2">{r.avg_complexity?.toFixed(2) ?? "–"}</td>
                <td className="num text-right text-ink2">{pct0(r.large_share)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>}
      <p className="mt-2 text-[11px] text-ink2">Darker = more requests. “Large used” is the share answered by the Large model; the fixed pipeline would be 100% everywhere.</p>
    </section>
  );
}

// ================================================================ drive it: question, budget and latency sliders
function Controls({ o, onRun, locked }: { o: Overview | null; onRun: (r: RunOut, scroll?: boolean) => void; locked: boolean }) {
  const [q, setQ] = useState("");
  const [bi, setBi] = useState(BUDGETS.length - 1);
  const [li, setLi] = useState(LATENCY_CAPS.length - 1);
  const [compare, setCompare] = useState(true);
  const [last, setLast] = useState<Row | null>(null);
  const { busy, run } = useAction();
  const lastQ = useRef<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const budget = BUDGETS[bi], latency = LATENCY_CAPS[li];

  const go_ = useCallback(async (question: string, b: number, l: number, cmp: boolean, scroll = true) => {
    const r = await run(() => http.post<RunOut>(`${API}/run`, { question, max_usd: b || null, max_ms: l || null, compare_fixed: cmp }));
    if (!r) return;
    lastQ.current = question;
    setLast(r.adaptive.row);
    onRun(r, scroll);
  }, [run, onRun]);
  const rerun = (b: number, l: number) => {
    window.clearTimeout(timer.current);
    if (lastQ.current && lastQ.current === q.trim()) timer.current = window.setTimeout(() => go_(lastQ.current!, b, l, false, false), 600);
  };
  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <section className="rounded-xl border border-line bg-panel p-4">
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 className="text-[14.5px] font-semibold text-ink">Drive it yourself</h2>
        <span className="text-xs text-ink2">Ask a question, then drag a slider: the same question re-runs and re-routes on the spot.</span>
      </div>
      <div className="mt-3 space-y-3">
        <div className="flex flex-wrap gap-1.5">
          {(o?.presets ?? []).map((p) => (
            <button key={p.label} onClick={() => setQ(p.question)} title={p.question}
              className={`rounded-full border px-2.5 py-1 text-xs transition-colors ${q === p.question ? "border-s1 text-ink" : "border-line text-ink2 hover:border-line-hover hover:text-ink"}`}>{p.label}</button>
          ))}
        </div>
        <TextArea value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask an HR question, or pick an example above" rows={2} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Slider label="Cost cap per question" value={bi} max={BUDGETS.length - 1} shown={budget ? usdAuto(budget) : "No cap"} ends={["Tight", "Generous"]}
            onChange={(v) => { setBi(v); rerun(BUDGETS[v], latency); }} />
          <Slider label="Time cap per question" value={li} max={LATENCY_CAPS.length - 1} shown={latency ? ms(latency) : "No cap"} ends={["Fast", "Patient"]}
            onChange={(v) => { setLi(v); rerun(budget, LATENCY_CAPS[v]); }} />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Check checked={compare} onChange={setCompare}>Also run the fixed pipeline (fills the race)</Check>
          <Button kind="primary" icon="play" className="ml-auto" disabled={busy || locked || q.trim().length < 3} onClick={() => go_(q.trim(), budget, latency, compare)}>{busy ? "Running…" : "Run"}</Button>
        </div>
        {last && (
          <div className="nr-fade flex flex-wrap items-center gap-2 rounded-md border border-line2 bg-sunken px-3 py-2 text-[12px]">
            <span className="text-ink2">Route now:</span><Route steps={last.steps} esc={last.escalations} />
            <span className="num text-ink">{usdAuto(last.cost_usd)}</span><span className="num text-ink2">{ms(last.latency_ms)}</span>
            <span className="min-w-0 flex-1 truncate text-[11px] text-ink2" title={last.reasons.join("; ")}>{last.reasons.slice(-1)[0] ?? ""}</span>
          </div>
        )}
        <p className="text-[11px] text-ink2">A tighter cost or time cap makes NeuroRoute plan a cheaper, quicker route: it drops the second check first, then picks a smaller model. Time per model comes from planning estimates{o?.simulated ? " (simulated models)" : ""}.</p>
      </div>
    </section>
  );
}

function Slider({ label, value, max, shown, ends, onChange }: { label: string; value: number; max: number; shown: string; ends: [string, string]; onChange: (v: number) => void }) {
  return (
    <label className="block">
      <div className="flex items-center justify-between text-xs text-ink2"><span>{label}</span><span className="num font-medium text-ink">{shown}</span></div>
      <input type="range" min={0} max={max} step={1} value={value} onChange={(e) => onChange(Number(e.target.value))} className="mt-1.5 w-full accent-[var(--color-s1)]" aria-label={label} />
      <div className="flex justify-between text-[10px] text-ink3"><span>{ends[0]}</span><span>{ends[1]}</span></div>
    </label>
  );
}

// ================================================================ benchmark evidence (real numbers when available)
function EvidencePanel({ ev, error, className = "" }: { ev: Evidence | null; error: boolean; className?: string }) {
  const g = ev?.general, dk = ev?.desks;
  const ci = g?.ci;
  const row = (label: string, a: ReactNode, f: ReactNode, delta?: ReactNode) => (
    <tr className="border-t border-line2"><td className="py-1.5 text-ink2">{label}</td><td className="num py-1.5 text-right text-ink">{a}</td><td className="num py-1.5 text-right text-ink2">{f}</td><td className="num py-1.5 text-right">{delta}</td></tr>
  );
  const pctTone = (x?: number | null, goodNeg = true) => x == null ? "–" : <span className={(goodNeg ? x < 0 : x > 0) ? "text-good" : "text-warn"}>{x > 0 ? "+" : ""}{x.toFixed(0)}%</span>;
  return (
    <section className={`rounded-xl border border-line bg-panel p-4 ${className}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-[14.5px] font-semibold text-ink">Benchmark evidence</h2>
        {ev && (ev.real ? <Badge tone="real">Real models</Badge> : <Badge tone="sim">Simulated models</Badge>)}
        <button onClick={() => go("#benchmark")} className="ml-auto text-xs text-s1-ink hover:underline">Full results</button>
      </div>
      {error ? <div className="py-6 text-[13px] text-ink2">Benchmark results could not be loaded.</div> : !ev ? <Loading rows={3} /> : !g ? <div className="py-6 text-[13px] text-ink2">No benchmark has been run yet.</div> : <>
        <p className="mt-1 text-[11.5px] text-ink2">{g.n} test questions, each answered by both pipelines (run {g.run_id}).</p>
        <table className="mt-2 w-full text-[12px]">
          <thead><tr className="text-left text-[11px] text-ink3"><th className="py-1 font-normal" /><th className="py-1 text-right font-normal">NeuroRoute</th><th className="py-1 text-right font-normal">Fixed</th><th className="py-1 text-right font-normal">Change</th></tr></thead>
          <tbody>
            {row("Task success", pct0(g.adaptive.task_success_rate), pct0(g.fixed.task_success_rate),
              g.comparison ? <span className="text-ink">{g.comparison.task_success_change_pts > 0 ? "+" : ""}{g.comparison.task_success_change_pts?.toFixed(1)} pts</span> : "–")}
            {row("Cost per question", usdAuto(g.adaptive.avg_cost_usd), usdAuto(g.fixed.avg_cost_usd), pctTone(g.comparison?.cost_change_pct))}
            {row("Median time", ms(g.adaptive.p50_latency_ms), ms(g.fixed.p50_latency_ms), pctTone(g.comparison?.p50_latency_change_pct))}
            {row("Slowest 5% (p95)", ms(g.adaptive.p95_latency_ms), ms(g.fixed.p95_latency_ms), pctTone(g.comparison?.p95_latency_change_pct))}
            {row("Model calls per question", g.adaptive.avg_model_calls?.toFixed(2) ?? "–", g.fixed.avg_model_calls?.toFixed(2) ?? "–")}
          </tbody>
        </table>
        {ci && <p className="mt-1.5 text-[11px] text-ink2">Task success difference 95% interval: {(ci[1] * 100).toFixed(1)} to {(ci[2] * 100).toFixed(1)} points{ci[1] < 0 && ci[2] > 0 ? " (quality parity: the interval includes zero)" : ""}.</p>}
        {dk && <p className="mt-1 text-[11px] text-ink2">HR and Support desks ({dk.n} held-out questions): success {pct0(dk.adaptive.success)} vs {pct0(dk.fixed.success)}, cost {usdAuto(dk.adaptive.cost)} vs {usdAuto(dk.fixed.cost)} per question, {dk.leaks} data leaks{dk.simulated ? ", simulated" : ""}.</p>}
      </>}
      {ev && !ev.real && (
        <div className="mt-3 rounded-md border border-warn/30 bg-warn/[0.06] px-3 py-2 text-[11.5px] text-ink2">
          <b className="font-medium text-warn-ink">These numbers come from simulated models.</b> To replace them with real ones, run this on the laptop that has the Nebius key in <code className="num">.env</code>:
          <code className="num mt-1.5 block rounded bg-sunken px-2 py-1 text-[12px] text-ink">make real</code>
          <span className="mt-1 block">It costs about $1-3 (capped by NR_BENCH_MAX_USD). Restart the server afterwards and this panel switches to the real run.</span>
        </div>
      )}
    </section>
  );
}

// ================================================================ full request history
function History({ o, reloadKey, playing, onPlay }: { o: Overview | null; reloadKey: number; playing: number | null; onPlay: (id: number) => void }) {
  const [feature, setFeature] = useState("");
  const [severity, setSeverity] = useState("");
  const [esc, setEsc] = useState(false);
  const [text, setText] = useState("");
  const [n, setN] = useState(60);
  const r = useApi<ReqList>(`${API}/requests${qs({ feature: feature || null, severity: severity || null, escalated: esc ? true : null, limit: 500, days: 365 })}`, [reloadKey]);
  const seen = useRef<Set<number> | null>(null);
  const items = useMemo(() => (r.data?.items ?? []).filter((x) => !text || x.question.toLowerCase().includes(text.toLowerCase()) || x.feature_label.toLowerCase().includes(text.toLowerCase())), [r.data, text]);
  const fresh = useMemo(() => {
    const ids = new Set((r.data?.items ?? []).map((x) => x.id));
    const prev = seen.current;
    seen.current = ids;
    return prev ? new Set([...ids].filter((id) => !prev.has(id))) : new Set<number>();
  }, [r.data]);
  return (
    <section className="rounded-xl border border-line bg-panel">
      <div className="flex flex-wrap items-center gap-2 border-b border-line2 px-4 py-3">
        <div className="mr-auto">
          <h2 className="text-[14.5px] font-semibold text-ink">Full request history</h2>
          <p className="text-xs text-ink2">Every AI request in the HR system, with the route NeuroRoute chose and why. Click a row to replay it.</p>
        </div>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search questions" aria-label="Search questions" className="nr-input h-8 w-44 px-2.5 text-xs" />
        <select aria-label="Feature" className="nr-input h-8 w-44 px-2 text-xs" value={feature} onChange={(e) => setFeature(e.target.value)}>
          <option value="">All features</option>{(o?.by_feature ?? []).map((f) => <option key={f.feature} value={f.feature}>{f.label} ({f.requests})</option>)}
        </select>
        <select aria-label="Complexity" className="nr-input h-8 w-36 px-2 text-xs" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">Any complexity</option>{["simple", "moderate", "complex"].map((s) => <option key={s} value={s}>{SEV_LABEL[s]}</option>)}
        </select>
        <Check checked={esc} onChange={setEsc}>Escalated only</Check>
      </div>
      {r.error ? <div className="p-4"><ErrorState error={r.error} onRetry={r.reload} /></div> : !r.data ? <div className="p-4"><Loading rows={6} /></div> :
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px] text-[12.5px]">
            <thead><tr className="border-b border-line2 text-left text-[11px] text-ink3">
              {["#", "When", "Feature", "Question and why", "Complexity", "Route", "Confidence", "Cost", "Fixed est.", "Time"].map((h, k) => <th key={h} className={`px-3 py-2 font-normal ${k >= 6 ? "text-right" : ""}`}>{h}</th>)}
            </tr></thead>
            <tbody>
              {items.slice(0, n).map((x) => (
                <tr key={x.id} onClick={() => onPlay(x.id)} className={`cursor-pointer border-b border-line2 last:border-0 hover:bg-raised ${fresh.has(x.id) ? "nr-rise bg-s1/[0.05]" : ""} ${x.id === playing ? "bg-s1/[0.07]" : ""}`}>
                  <td className="num px-3 py-1.5 text-[11px] text-ink3">{x.id === playing ? <span className="text-s1-ink">▶</span> : x.id}</td>
                  <td className="whitespace-nowrap px-3 py-1.5 text-xs text-ink2">{fmtDateTime(x.at)}</td>
                  <td className="whitespace-nowrap px-3 py-1.5 text-xs">{x.feature_label}{x.mode === "fixed" && <span className="ml-1 text-ink3">(fixed)</span>}</td>
                  <td className="max-w-[300px] px-3 py-1.5"><span className="block truncate text-xs text-ink" title={x.question}>{x.question}</span>
                    <span className="block truncate text-[11px] text-ink2" title={[...x.reasons, ...x.decisions.map((d) => d.reason)].join("\n")}>{x.reasons.join("; ") || "–"}</span></td>
                  <td className="whitespace-nowrap px-3 py-1.5 text-xs"><span className="num">{x.complexity?.toFixed(2) ?? "–"}</span> <span className="text-ink2">{SEV_LABEL[x.severity ?? ""] ?? ""}</span></td>
                  <td className="px-3 py-1.5"><Route steps={x.steps} esc={x.escalations} /></td>
                  <td className={`num px-3 py-1.5 text-right text-xs ${x.status === "low_confidence" ? "text-warn" : ""}`}>{x.confidence?.toFixed(2) ?? "–"}</td>
                  <td className="num px-3 py-1.5 text-right text-xs">{usdAuto(x.cost_usd)}</td>
                  <td className="num px-3 py-1.5 text-right text-xs text-ink2">{x.mode === "fixed" ? "–" : usdAuto(x.fixed_estimate_usd)}</td>
                  <td className="num px-3 py-1.5 text-right text-xs">{ms(x.latency_ms)}</td>
                </tr>
              ))}
              {!items.length && <tr><td colSpan={10} className="px-3 py-10 text-center text-[13px] text-ink2">No requests match these filters.</td></tr>}
            </tbody>
          </table>
        </div>}
      {r.data && <div className="flex items-center gap-3 border-t border-line2 px-4 py-2 text-xs text-ink2">
        <span>Showing {Math.min(n, items.length)} of {items.length}{r.data.total > r.data.items.length ? ` (latest ${r.data.items.length} of ${r.data.total} loaded)` : ""}.</span>
        {items.length > n && <button className="text-s1-ink hover:underline" onClick={() => setN((x) => x + 100)}>Show more</button>}
      </div>}
    </section>
  );
}

export type { Beat };
