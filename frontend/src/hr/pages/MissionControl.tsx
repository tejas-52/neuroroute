import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "../../components/icons";
import { useApi } from "../kit";

/* Mission Control: the latest benchmark run replayed. Every question went through both pipelines on real models;
   this page plays the recorded results back (no model calls, nothing simulated) so you can watch NeuroRoute route
   241 questions while the fixed pipeline sends each one to the largest model plus a checker.
   Visual language (from the 21st references cited in the PR): near-black stage, monochrome node cards with hairline
   borders, thin routes with glowing pulses, one accent colour, monospace caps labels, colour reserved for outcomes. */

type Arm = { cost: number; ms: number; ok: boolean };
type Q = { id: string; q: string; kind: string; tier: number; fixed: Arm;
  nr: Arm & { first: string; final: string; esc: number; first_ok: boolean | null; conf: number | null } };
type Save = { id: string; question: string; expected: string; first_role: string; first_answer: string | null;
  decisions: { action: string; confidence: number | null; reason: string }[]; final_role: string; final_answer: string;
  confidence: number | null; cost_usd: number; latency_ms: number; rerun_at: string; source?: string };
type Mission = { available: boolean; run_id: string; simulated: boolean; models: Record<string, string>;
  recorded_saves: number; questions: Q[]; saves: Save[] };

const LANES = [
  { role: "t1", label: "SMALL" }, { role: "t2", label: "MEDIUM" }, { role: "t3", label: "LARGE" }, { role: "code", label: "CODE" },
] as const;
const ROLE_LABEL: Record<string, string> = { t1: "Small model", t2: "Medium model", t3: "Large model", code: "Code model" };
const GAP = 120;                                                  // ms of replay time between two questions entering
const travel = (latencyMs: number) => 2400 + latencyMs * 0.5;     // on-screen trip, scaled from the recorded latency
const usd = (x: number, d = 4) => `$${x.toFixed(d)}`;
const isSave = (q: Q) => q.nr.first_ok === false && q.nr.ok && q.nr.esc > 0 && q.nr.first !== q.nr.final;
const lostToFixed = (q: Q) => !q.nr.ok && q.fixed.ok;
const isEsc = (q: Q) => q.nr.esc > 0 && q.nr.first !== q.nr.final;
// fractions of a trip: [to router, to first model, through it, escalation arc, through the final model, to the outcome]
const SEGS = { plain: [0.18, 0.26, 0.12, 0, 0, 0.44], esc: [0.16, 0.22, 0.08, 0.2, 0.08, 0.26] };
const Label = ({ children, className = "" }: { children: React.ReactNode; className?: string }) =>
  <span className={`mono text-[10.5px] uppercase tracking-[0.08em] text-ink3 ${className}`}>{children}</span>;

export default function MissionControl() {
  const { data } = useApi<Mission>("/api/mission");
  useDark();
  return (
    <div className="min-h-screen bg-page text-ink">
      <TopBar m={data} />
      {!data ? <div className="p-10 text-ink2">Loading the recorded run…</div>
        : !data.available ? <div className="p-10 text-ink2">No benchmark run yet. Run <code className="mono">scripts/run_benchmark.py</code> first.</div>
        : <div className="mx-auto max-w-[1440px]"><Traffic m={data} /><Saves m={data} /></div>}
    </div>
  );
}

/** A stage view: dark regardless of the user's theme, restored on the way out. */
function useDark() {
  useEffect(() => {
    const root = document.documentElement, prev = root.getAttribute("data-theme");
    root.setAttribute("data-theme", "dark");
    return () => { if (prev) root.setAttribute("data-theme", prev); else root.removeAttribute("data-theme"); };
  }, []);
}

function TopBar({ m }: { m?: Mission | null }) {
  return (
    <header className="border-b border-line2 bg-page/80 backdrop-blur">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-x-4 gap-y-2 px-6 py-3">
        <div className="flex items-center gap-2.5">
          <span className="grid h-7 w-7 place-items-center rounded-md border border-line bg-panel text-s1"><Icon name="layers" size={14} /></span>
          <span className="text-[14px] font-semibold tracking-tight">NeuroRoute</span>
          <span className="text-line">/</span>
          <span className="text-[14px] text-ink2">Mission Control</span>
        </div>
        {m?.available && (
          <div className="flex items-center gap-2">
            <span className={`h-1.5 w-1.5 rounded-full ${m.simulated ? "bg-warn" : "bg-good"}`} />
            <Label className="text-ink2">{m.simulated ? "simulated models" : "real models · nebius"} · {m.questions.length} held-out questions · replay of run {m.run_id.slice(0, 8)}</Label>
          </div>
        )}
        <a href="#/neuroroute" className="ml-auto inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 text-[12px] text-ink2 transition-colors hover:border-ink3 hover:text-ink">
          <Icon name="x" size={11} />Exit
        </a>
      </div>
    </header>
  );
}

/* ------------------------------------------------------------------ 1. traffic replay */

type Plan = { q: Q; r: number; tNr: number; tFx: number; doneNr: number; doneFx: number; slot: number; save: boolean; lost: boolean;
  esc: boolean; jitter: number; hitFirst: number; hitFinal: number };
type Totals = { n: number; nrCost: number; fxCost: number; nrOk: number; fxOk: number; nrDone: number; fxDone: number; esc: number; saves: number };
type Event = { key: string; id: string; from: string; to: string };

function Traffic({ m }: { m: Mission }) {
  const plans = useMemo<Plan[]>(() => {
    const ps = m.questions.map((q, i) => {
      const r = i * GAP, tNr = travel(q.nr.ms), tFx = travel(q.fixed.ms), esc = isEsc(q);
      let h = 0; for (const ch of q.id) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
      const s = esc ? SEGS.esc : SEGS.plain;
      const atFirst = s[0] + s[1] + s[2] / 2, atFinal = esc ? s[0] + s[1] + s[2] + s[3] + s[4] / 2 : atFirst;
      return { q, r, tNr, tFx, doneNr: r + tNr, doneFx: r + tFx, slot: 0, save: isSave(q), lost: lostToFixed(q), esc,
        jitter: (h % 13) - 6, hitFirst: r + tNr * atFirst, hitFinal: r + tNr * atFinal };
    });
    const counters = { ok: 0, bad: 0 };   // outcome grid slots, in arrival order
    [...ps].sort((a, b) => a.doneNr - b.doneNr).forEach((p) => { p.slot = p.q.nr.ok ? counters.ok++ : counters.bad++; });
    return ps;
  }, [m]);
  const end = useMemo(() => Math.max(...plans.map((p) => Math.max(p.doneNr, p.doneFx))) + 400, [plans]);
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  const canvas = useRef<HTMLCanvasElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const clock = useRef(reduced ? end : 0);
  const [speed, setSpeed] = useState(1);
  const [playing, setPlaying] = useState(!reduced);
  const [totals, setTotals] = useState<Totals>(() => tally(plans, reduced ? end : 0));
  const [events, setEvents] = useState<Event[]>([]);
  const [picked, setPicked] = useState<Q | null>(null);
  const [current, setCurrent] = useState<Q | null>(null);
  const [progress, setProgress] = useState(reduced ? 1 : 0);
  const seen = useRef(new Set<string>());
  const geom = useRef<G | null>(null);
  const pickedRef = useRef<string | null>(null);
  const speedRef = useRef(speed), playRef = useRef(playing);
  speedRef.current = speed; playRef.current = playing; pickedRef.current = picked?.id ?? null;

  useEffect(() => {
    const cv = canvas.current!, ctx = cv.getContext("2d")!;
    const css = getComputedStyle(document.documentElement);
    const col = (n: string) => css.getPropertyValue(`--color-${n}`).trim() || "#888";
    const C: Palette = { s1: col("s1"), good: col("good"), warn: col("warn"), crit: col("crit"), ink: col("ink"), ink2: col("ink2"),
      ink3: col("ink3"), line: col("line"), line2: col("line2"), panel: col("panel"), page: col("page"), sunken: col("sunken") };
    const font = getComputedStyle(document.body).fontFamily, mono = css.getPropertyValue("--font-mono").trim() || "monospace";
    let raf = 0, last = performance.now(), lastUi = 0;
    const resize = () => {
      const w = box.current!.clientWidth, h = Math.max(440, Math.min(560, window.innerHeight - 300));
      const dpr = window.devicePixelRatio || 1;
      cv.width = w * dpr; cv.height = h * dpr; cv.style.width = `${w}px`; cv.style.height = `${h}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      geom.current = layout(w, h);
    };
    resize();
    const ro = new ResizeObserver(resize); ro.observe(box.current!);

    const frame = (now: number) => {
      const dt = Math.min(64, now - last); last = now;
      if (playRef.current) clock.current = Math.min(end, clock.current + dt * speedRef.current);
      if (clock.current >= end && playRef.current) setPlaying(false);
      const t = clock.current, g = geom.current!;
      draw(ctx, g, plans, t, C, font, mono, m.models, pickedRef.current);
      for (const p of plans) {
        if (t >= p.doneNr && !seen.current.has(p.q.id)) {
          seen.current.add(p.q.id);
          if (p.save) setEvents((e) => [{ key: `${p.q.id}-${now}`, id: p.q.id, from: p.q.nr.first, to: p.q.nr.final }, ...e].slice(0, 4));
        }
      }
      if (now - lastUi > 90) {
        lastUi = now;
        setTotals(tally(plans, t));
        setProgress(t / end);
        const live = plans.filter((p) => t >= p.r && t < p.doneNr);
        setCurrent(live.length ? live[live.length - 1].q : null);
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, [plans, end, m.models]);

  const restart = () => { clock.current = 0; seen.current.clear(); setEvents([]); setPicked(null); setPlaying(true); };
  const onClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const g = geom.current; if (!g) return;
    const rect = e.currentTarget.getBoundingClientRect(), x = e.clientX - rect.left, y = e.clientY - rect.top;
    let best: { p: Plan; d: number } | null = null;
    for (const p of plans) {
      if (clock.current < p.doneNr) continue;
      const [px, py] = pileXY(g, p);
      const d = Math.hypot(px - x, py - y);
      if (d < 8 && (!best || d < best.d)) best = { p, d };
    }
    setPicked(best ? best.p.q : null);
  };
  const done = clock.current >= end - 1;
  const saved = totals.fxCost > 0 ? 1 - totals.nrCost / totals.fxCost : 0;

  return (
    <section className="px-6 pb-8 pt-5" aria-label="Traffic replay of the benchmark run">
      <div className="grid gap-px overflow-hidden rounded-xl border border-line bg-line lg:grid-cols-[1fr_1fr_1fr_auto]">
        <Meter label="Fixed pipeline" hint="largest model + checker, every question" value={usd(totals.fxCost)} dim
          foot={<><span className="num text-ink">{totals.fxOk}</span> right · {totals.fxDone}/{totals.n} answered</>} />
        <Meter label="NeuroRoute" hint="smallest model that copes, checked, escalated when weak" value={usd(totals.nrCost)}
          foot={<><span className="num text-ink">{totals.nrOk}</span> right · {totals.nrDone}/{totals.n} answered</>} />
        <Meter label="Saved so far" hint="NeuroRoute spend against the fixed pipeline" value={totals.nrDone ? `${Math.round(saved * 100)}%` : "–"} accent
          foot={<><span className="num text-ink">{totals.esc}</span> escalated · <span className="num text-ink">{totals.saves}</span> caught and corrected</>} />
        <div className="flex items-center gap-2 bg-panel px-4 py-3 lg:flex-col lg:items-stretch lg:justify-center">
          <button type="button" onClick={() => (done ? restart() : setPlaying((p) => !p))}
            className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md bg-ink px-4 text-[13px] font-medium text-page transition-opacity hover:opacity-90">
            <Icon name={done ? "replay" : playing ? "pause" : "play"} size={13} />{done ? "Replay" : playing ? "Pause" : "Play"}
          </button>
          <div className="flex rounded-md border border-line p-0.5" role="group" aria-label="Replay speed">
            {[1, 2, 5].map((s) => (
              <button key={s} type="button" onClick={() => setSpeed(s)} aria-pressed={speed === s}
                className={`mono flex-1 rounded px-2.5 py-0.5 text-[11px] transition-colors ${speed === s ? "bg-raised text-ink" : "text-ink3 hover:text-ink"}`}>{s}×</button>
            ))}
          </div>
        </div>
      </div>

      <div className="mt-4 flex items-center gap-3">
        <Label>{done ? "complete" : playing ? "routing" : "paused"}</Label>
        <span className="min-w-0 flex-1 truncate text-[12.5px] text-ink2">{current ? current.q : done ? "All 241 questions answered." : "…"}</span>
        <button type="button" onClick={restart} className="mono text-[10.5px] uppercase tracking-[0.08em] text-ink3 hover:text-ink">restart</button>
      </div>
      <div className="mt-2 h-px w-full bg-line2"><div className="h-px bg-s1 transition-[width] duration-100" style={{ width: `${progress * 100}%` }} /></div>

      <div className="relative mt-3 overflow-hidden rounded-xl border border-line bg-sunken" ref={box}>
        <canvas ref={canvas} onClick={onClick} className="block cursor-crosshair" role="img"
          aria-label={`${totals.n} benchmark questions routed. NeuroRoute ${usd(totals.nrCost)} against ${usd(totals.fxCost)} for the fixed pipeline; ${totals.esc} escalated; ${totals.saves} answers caught and corrected.`} />
        <div className="pointer-events-none absolute right-4 top-4 w-[272px] space-y-1.5" aria-live="polite">
          {events.map((e) => (
            <div key={e.key} className="nr-rise flex items-start gap-2 rounded-lg border border-line bg-panel/95 px-3 py-2 shadow-lg backdrop-blur">
              <span className="mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full bg-good/15 text-good"><Icon name="check" size={10} /></span>
              <div className="min-w-0 text-[11.5px] leading-snug text-ink2">
                <span className="mono text-ink">{e.id}</span> caught: the {(ROLE_LABEL[e.from] ?? e.from).toLowerCase()} was wrong,
                the {(ROLE_LABEL[e.to] ?? e.to).toLowerCase()} got it right
              </div>
            </div>
          ))}
        </div>
        {picked && <Picked q={picked} models={m.models} onClose={() => setPicked(null)} />}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-[11.5px] text-ink2">
        <Key dot="bg-s1 shadow-[0_0_6px] shadow-s1" label="routing" />
        <Key dot="bg-warn" label="escalated to a larger model" />
        <Key dot="bg-good" label="right" />
        <Key dot="bg-good ring-[1.5px] ring-offset-2 ring-offset-sunken ring-good" label="caught and corrected" />
        <Key dot="bg-crit" label="wrong where the fixed pipeline was right" />
        <Key dot="bg-ink3/60" label="both wrong" />
        <span className="ml-auto text-ink3">Click a finished dot to see its question.</span>
      </div>

      {done && <Summary t={totals} />}
    </section>
  );
}

function tally(plans: Plan[], t: number): Totals {
  const o: Totals = { n: plans.length, nrCost: 0, fxCost: 0, nrOk: 0, fxOk: 0, nrDone: 0, fxDone: 0, esc: 0, saves: 0 };
  for (const p of plans) {
    if (t >= p.doneNr) { o.nrDone++; o.nrCost += p.q.nr.cost; if (p.q.nr.ok) o.nrOk++; if (p.q.nr.esc > 0) o.esc++; if (p.save) o.saves++; }
    if (t >= p.doneFx) { o.fxDone++; o.fxCost += p.q.fixed.cost; if (p.q.fixed.ok) o.fxOk++; }
  }
  return o;
}

type Palette = Record<"s1" | "good" | "warn" | "crit" | "ink" | "ink2" | "ink3" | "line" | "line2" | "panel" | "page" | "sunken", string>;

const CELL = 8;
function layout(w: number, h: number) {
  const fixedY = h - 30, top = 64, bottom = fixedY - 58;
  const laneY: Record<string, number> = {};
  LANES.forEach((l, i) => { laneY[l.role] = top + ((bottom - top) * (i + 0.5)) / LANES.length; });
  const pileX = w * 0.68, cols = Math.max(14, Math.min(24, Math.floor((w - pileX - 300) / CELL)));
  return { w, h, mid: (top + bottom) / 2, srcX: 36, routerX: w * 0.2, laneX: w * 0.47, laneW: 168, laneH: 50, pileX, fixedY, laneY,
    okY: top - 6, badY: (top + bottom) / 2 + 30, cols };
}
type G = ReturnType<typeof layout>;

function pileXY(g: G, p: Plan): [number, number] {
  const col = p.slot % g.cols, row = Math.floor(p.slot / g.cols);
  return [g.pileX + 4 + col * CELL, (p.q.nr.ok ? g.okY + 24 : g.badY + 24) + row * CELL];
}

const bez = (a: [number, number], b: [number, number], t: number): [number, number] => {
  const dx = (b[0] - a[0]) / 2, u = 1 - t;
  return [u * u * u * a[0] + 3 * u * u * t * (a[0] + dx) + 3 * u * t * t * (b[0] - dx) + t * t * t * b[0],
    u * u * u * a[1] + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t * t * t * b[1]];
};

/** Where a NeuroRoute dot is at progress p (0..1): source → router → first model → (escalation arc) → final model → outcome. */
function nrXY(g: G, pl: Plan, p: number): { x: number; y: number; esc: boolean } {
  const q = pl.q, esc = pl.esc && g.laneY[q.nr.first] != null;
  const y0 = g.mid + pl.jitter * 0.5, yF = g.laneY[q.nr.first] ?? g.mid, yL = g.laneY[q.nr.final] ?? g.mid;
  const L = g.laneX - g.laneW / 2, R = g.laneX + g.laneW / 2;
  const segs = esc ? SEGS.esc : SEGS.plain;
  let acc = 0;
  const at = (i: number) => (segs[i] ? Math.min(1, Math.max(0, (p - acc) / segs[i])) : 1);
  const step = (i: number) => p < acc + segs[i] || i === segs.length - 1;
  if (step(0)) { const t = at(0); return { x: g.srcX + (g.routerX - g.srcX) * t, y: y0, esc: false }; } acc += segs[0];
  if (step(1)) { const [x, y] = bez([g.routerX + 24, y0], [L, yF], at(1)); return { x, y, esc: false }; } acc += segs[1];
  if (step(2)) { const t = at(2); return { x: L + (R - L) * t * (esc ? 1 : 1), y: yF, esc: false }; } acc += segs[2];
  if (esc) {
    if (step(3)) {
      const t = at(3), u = 1 - t, cx = R + 46;
      return { x: u * u * R + 2 * u * t * cx + t * t * R, y: u * u * yF + 2 * u * t * ((yF + yL) / 2) + t * t * yL, esc: true };
    } acc += segs[3];
    if (step(4)) { const t = at(4); return { x: R - (R - L) * 0.25 * (1 - t), y: yL, esc: true }; } acc += segs[4];
  }
  const [px, py] = pileXY(g, pl);
  const [x, y] = bez([R, yL], [px, py], at(5));
  return { x, y, esc };
}

function draw(ctx: CanvasRenderingContext2D, g: G, plans: Plan[], t: number, C: Palette, font: string, mono: string,
  models: Record<string, string>, picked: string | null) {
  ctx.clearRect(0, 0, g.w, g.h);
  const text = (s: string, x: number, y: number, color: string, size = 11, weight = 400, align: CanvasTextAlign = "left", face = font) => {
    ctx.fillStyle = color; ctx.font = `${weight} ${size}px ${face}`; ctx.textAlign = align; ctx.fillText(s, x, y);
  };
  const caps = (s: string, x: number, y: number, color = C.ink3, align: CanvasTextAlign = "left") => {
    ctx.save(); ctx.letterSpacing = "0.9px"; text(s.toUpperCase(), x, y, color, 10, 500, align, mono); ctx.restore();
  };
  const curve = (a: [number, number], b: [number, number]) => {
    const dx = (b[0] - a[0]) / 2; ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.bezierCurveTo(a[0] + dx, a[1], b[0] - dx, b[1], b[0], b[1]); ctx.stroke();
  };

  // dot grid, as on the sign-in page
  ctx.fillStyle = C.line2;
  for (let x = 12; x < g.w; x += 22) for (let y = 12; y < g.h; y += 22) ctx.fillRect(x, y, 1, 1);

  caps("Questions", g.srcX, 28); caps("Router", g.routerX, 28, C.ink3, "center");
  caps("Model it ran on", g.laneX, 28, C.ink3, "center"); caps("Outcome", g.pileX + 4, 28);

  // per-lane traffic so far, and how recently each lane received a question (for the glow)
  const traffic: Record<string, number> = {}, hit: Record<string, number> = {}, served: Record<string, { n: number; cost: number }> = {};
  for (const l of LANES) { traffic[l.role] = 0; hit[l.role] = -1e9; served[l.role] = { n: 0, cost: 0 }; }
  const escPairs = new Set<string>();
  for (const p of plans) {
    const q = p.q;
    if (t >= p.hitFirst && traffic[q.nr.first] != null) { traffic[q.nr.first]++; hit[q.nr.first] = Math.max(hit[q.nr.first], p.hitFirst); }
    if (p.esc && t >= p.hitFinal && hit[q.nr.final] != null) { hit[q.nr.final] = Math.max(hit[q.nr.final], p.hitFinal); escPairs.add(`${q.nr.first}>${q.nr.final}`); }
    if (t >= p.doneNr && served[q.nr.final]) { served[q.nr.final].n++; served[q.nr.final].cost += q.nr.cost; }
  }
  const maxTraffic = Math.max(1, ...Object.values(traffic));

  // routes: hairlines; a route that carries traffic turns accent, brighter with more traffic
  ctx.lineCap = "round";
  ctx.strokeStyle = C.line; ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(g.srcX, g.mid); ctx.lineTo(g.routerX - 24, g.mid); ctx.stroke();
  for (const l of LANES) {
    const y = g.laneY[l.role], k = traffic[l.role] / maxTraffic;
    ctx.strokeStyle = C.line; ctx.lineWidth = 1; curve([g.routerX + 24, g.mid], [g.laneX - g.laneW / 2, y]);
    if (traffic[l.role]) { ctx.globalAlpha = 0.18 + 0.5 * k; ctx.strokeStyle = C.s1; ctx.lineWidth = 1 + 1.2 * k; curve([g.routerX + 24, g.mid], [g.laneX - g.laneW / 2, y]); ctx.globalAlpha = 1; }
    ctx.strokeStyle = C.line; ctx.lineWidth = 1;
    curve([g.laneX + g.laneW / 2, y], [g.pileX - 6, g.okY + 26]);
    curve([g.laneX + g.laneW / 2, y], [g.pileX - 6, g.badY + 26]);
  }
  ctx.setLineDash([2, 4]); ctx.strokeStyle = C.warn; ctx.globalAlpha = 0.55; ctx.lineWidth = 1;
  for (const key of escPairs) {
    const [a, b] = key.split(">"), ya = g.laneY[a], yb = g.laneY[b], R = g.laneX + g.laneW / 2;
    if (ya == null || yb == null) continue;
    ctx.beginPath(); ctx.moveTo(R, ya); ctx.quadraticCurveTo(R + 46, (ya + yb) / 2, R, yb); ctx.stroke();
  }
  ctx.setLineDash([]); ctx.globalAlpha = 1;

  // fixed pipeline: one dim lane along the bottom
  caps("Fixed pipeline · large + checker on every question", g.srcX, g.fixedY - 14);
  ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(g.srcX, g.fixedY); ctx.lineTo(g.w - 28, g.fixedY); ctx.stroke();

  // moving dots: comets with a soft glow
  ctx.globalCompositeOperation = "lighter";
  for (const p of plans) {
    if (t < p.r) continue;
    if (t < p.doneFx) {
      const f = (t - p.r) / p.tFx, x = g.srcX + (g.w - 28 - g.srcX) * f;
      ctx.globalAlpha = 0.5; ctx.fillStyle = C.ink3; ctx.beginPath(); ctx.arc(x, g.fixedY, 1.8, 0, Math.PI * 2); ctx.fill();
    }
    if (t < p.doneNr) {
      const k = (t - p.r) / p.tNr, head = nrXY(g, p, k), color = head.esc ? C.warn : C.s1;
      ctx.strokeStyle = color; ctx.lineWidth = 2;
      let prev = head;
      for (let j = 1; j <= 6; j++) {
        const pt = nrXY(g, p, Math.max(0, k - j * 0.008));
        ctx.globalAlpha = 0.5 * (1 - j / 7); ctx.beginPath(); ctx.moveTo(prev.x, prev.y); ctx.lineTo(pt.x, pt.y); ctx.stroke(); prev = pt;
      }
      ctx.globalAlpha = 1; ctx.shadowColor = color; ctx.shadowBlur = 10; ctx.fillStyle = color;
      ctx.beginPath(); ctx.arc(head.x, head.y, 2.6, 0, Math.PI * 2); ctx.fill(); ctx.shadowBlur = 0;
    }
  }
  ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;

  // router hub
  ctx.save(); ctx.shadowColor = C.s1; ctx.shadowBlur = 24; ctx.fillStyle = C.panel; ctx.strokeStyle = C.s1; ctx.lineWidth = 1.2;
  roundRect(ctx, g.routerX - 24, g.mid - 24, 48, 48, 12); ctx.fill(); ctx.restore();
  ctx.strokeStyle = C.s1; ctx.lineWidth = 1.2; roundRect(ctx, g.routerX - 24, g.mid - 24, 48, 48, 12); ctx.stroke();
  text("NR", g.routerX, g.mid + 4, C.ink, 12, 600, "center", mono);

  // model nodes on top of the routes
  for (const l of LANES) {
    const y = g.laneY[l.role], x = g.laneX - g.laneW / 2, glow = Math.max(0, 1 - (t - hit[l.role]) / 450);
    ctx.save();
    if (glow > 0) { ctx.shadowColor = C.s1; ctx.shadowBlur = 18 * glow; }
    ctx.fillStyle = C.panel; roundRect(ctx, x, y - g.laneH / 2, g.laneW, g.laneH, 10); ctx.fill(); ctx.restore();
    ctx.strokeStyle = glow > 0 ? C.s1 : C.line; ctx.globalAlpha = glow > 0 ? 0.35 + 0.65 * glow : 1; ctx.lineWidth = 1;
    roundRect(ctx, x, y - g.laneH / 2, g.laneW, g.laneH, 10); ctx.stroke(); ctx.globalAlpha = 1;
    caps(l.label, x + 12, y - 7);
    const name = (models[l.role] ?? "").replace(/-Instruct.*|-\d{4}$/g, "");
    text(name.length > 20 ? `${name.slice(0, 19)}…` : name, x + 12, y + 11, C.ink2, 10.5, 400, "left", mono);
    const s = served[l.role];
    text(String(s.n), x + g.laneW - 12, y - 1, C.ink, 17, 600, "right");
    text(usd(s.cost, 3), x + g.laneW - 12, y + 14, C.ink3, 10, 400, "right", mono);
  }

  // outcome grids
  let ok = 0, bad = 0;
  for (const p of plans) if (t >= p.doneNr) { if (p.q.nr.ok) ok++; else bad++; }
  caps("Right", g.pileX + 4, g.okY + 10, C.ink2); text(String(ok), g.pileX + 52, g.okY + 10, C.ink, 11, 600, "left", mono);
  caps("Wrong", g.pileX + 4, g.badY + 10, C.ink2); text(String(bad), g.pileX + 52, g.badY + 10, C.ink, 11, 600, "left", mono);
  for (const p of plans) {
    if (t < p.doneNr) continue;
    const [x, y] = pileXY(g, p), age = Math.min(1, (t - p.doneNr) / 300);
    ctx.globalAlpha = p.q.nr.ok ? 0.9 : p.lost ? 0.95 : 0.45;
    ctx.fillStyle = p.q.nr.ok ? C.good : p.lost ? C.crit : C.ink3;
    ctx.beginPath(); ctx.arc(x, y, 2.4 + (1 - age) * 1.6, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 1;
    if (p.save) { ctx.strokeStyle = C.good; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.arc(x, y, 4.6 + (1 - age) * 6, 0, Math.PI * 2); ctx.stroke(); }
    if (picked === p.q.id) { ctx.strokeStyle = C.ink; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.arc(x, y, 5.5, 0, Math.PI * 2); ctx.stroke(); }
  }
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function Meter({ label, hint, value, foot, dim, accent }: { label: string; hint: string; value: string; foot: React.ReactNode; dim?: boolean; accent?: boolean }) {
  return (
    <div className="bg-panel px-5 py-4">
      <div className="flex items-center gap-2">
        {accent ? <span className="h-1.5 w-1.5 rounded-full bg-good" /> : !dim ? <span className="h-1.5 w-1.5 rounded-full bg-s1" /> : <span className="h-1.5 w-1.5 rounded-full bg-ink3" />}
        <Label className="text-ink2">{label}</Label>
      </div>
      <div className={`num mt-2 text-[34px] font-semibold leading-none tracking-[-0.02em] ${accent ? "text-good" : dim ? "text-ink2" : "text-ink"}`}>{value}</div>
      <div className="mt-2 text-[11.5px] text-ink3">{hint}</div>
      <div className="mt-1 text-[11.5px] text-ink2">{foot}</div>
    </div>
  );
}

function Key({ dot, label }: { dot: string; label: string }) {
  return <span className="inline-flex items-center gap-2"><span className={`inline-block h-1.5 w-1.5 rounded-full ${dot}`} />{label}</span>;
}

function Picked({ q, models, onClose }: { q: Q; models: Record<string, string>; onClose: () => void }) {
  const route = q.nr.first === q.nr.final ? ROLE_LABEL[q.nr.final] : `${ROLE_LABEL[q.nr.first]} → ${ROLE_LABEL[q.nr.final]}`;
  const Row = ({ name, r, cost, ms, ok, dim }: { name: string; r: string; cost: number; ms: number; ok: boolean; dim?: boolean }) => (
    <tr className={dim ? "text-ink2" : "text-ink"}>
      <td className="py-1 pr-3 font-medium">{name}</td><td className="py-1 pr-3">{r}</td>
      <td className="num py-1 text-right">{usd(cost, 5)}</td><td className="num py-1 pl-3 text-right">{(ms / 1000).toFixed(1)} s</td>
      <td className="py-1 pl-3 text-right"><span className={ok ? "text-good" : "text-crit"}><Icon name={ok ? "check" : "x"} size={12} /></span></td>
    </tr>
  );
  return (
    <div className="nr-rise absolute bottom-4 left-4 w-[400px] rounded-xl border border-line bg-panel/95 p-4 text-[12px] shadow-2xl backdrop-blur">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1"><Label>{q.id} · {q.kind.replace(/_/g, " ")}</Label>
          <div className="mt-1 text-[13px] leading-snug text-ink">{q.q}</div></div>
        <button type="button" onClick={onClose} aria-label="Close" className="text-ink3 hover:text-ink"><Icon name="x" size={13} /></button>
      </div>
      <table className="mt-3 w-full text-[11.5px]">
        <tbody className="divide-y divide-line2">
          <Row name="NeuroRoute" r={`${route}${q.nr.esc > 0 && q.nr.first === q.nr.final ? " · verified" : ""}`} cost={q.nr.cost} ms={q.nr.ms} ok={q.nr.ok} />
          <Row name="Fixed" r="Large + checker" cost={q.fixed.cost} ms={q.fixed.ms} ok={q.fixed.ok} dim />
        </tbody>
      </table>
      <div className="mono mt-2 text-[10.5px] text-ink3">{models[q.nr.final] ?? ""}{q.nr.conf != null ? ` · confidence ${q.nr.conf.toFixed(2)}` : ""}</div>
    </div>
  );
}

function Summary({ t }: { t: Totals }) {
  const pct = t.fxCost ? Math.round((1 - t.nrCost / t.fxCost) * 100) : 0;
  return (
    <div className="nr-rise mt-5 grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-[auto_1fr]">
      <div className="bg-panel px-6 py-4">
        <Label>Result</Label>
        <div className="num mt-1 text-[28px] font-semibold leading-none text-good">−{pct}%</div>
        <div className="mt-1 text-[11.5px] text-ink3">cost, {usd(t.nrCost, 2)} vs {usd(t.fxCost, 2)}</div>
      </div>
      <div className="bg-panel px-6 py-4 text-[13px] leading-relaxed text-ink2">
        <span className="text-ink">{t.n} questions.</span> {t.esc} got a second step after a weak check (a larger model, an independent checker, or both);
        in {t.saves} of them the first answer was wrong and a larger model corrected it. NeuroRoute answered <span className="text-ink">{t.nrOk}</span> right,
        the fixed pipeline <span className="text-ink">{t.fxOk}</span>: that gap is real and reported in the benchmark, not hidden here.
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 2. the save */

function Saves({ m }: { m: Mission }) {
  const [i, setI] = useState(0);
  const [hold, setHold] = useState(false);
  const n = m.saves.length;
  useEffect(() => {
    if (n < 2 || hold) return;
    const id = window.setInterval(() => setI((k) => (k + 1) % n), 9000);
    return () => window.clearInterval(id);
  }, [n, hold]);
  const s = n ? m.saves[i % n] : null;
  const esc = s?.decisions.find((d) => d.action === "escalate");
  return (
    <section className="px-6 pb-12" aria-labelledby="save-title" onMouseEnter={() => setHold(true)} onMouseLeave={() => setHold(false)}>
      <div className="flex flex-wrap items-end gap-3 border-t border-line2 pt-8">
        <div className="max-w-3xl">
          <Label>The save</Label>
          <h2 id="save-title" className="mt-1 text-[20px] font-semibold tracking-tight">Cheap by default. Safe because every answer is checked.</h2>
          <p className="mt-1 text-[12.5px] leading-relaxed text-ink2">
            In the run, {m.recorded_saves} first answers were wrong, caught by the confidence check and corrected by a larger model.
            {m.saves.some((x) => x.source)
              ? <> Each step was recorded during the benchmark run itself; all {n} are shown exactly as they ran.</>
              : <> Those questions were run again to record each step; the {n} caught again are shown here, exactly as they ran.</>}
          </p>
        </div>
        {n > 1 && (
          <div className="ml-auto flex items-center gap-1" role="tablist" aria-label="Saves">
            {m.saves.map((x, k) => (
              <button key={x.id} type="button" role="tab" aria-selected={k === i % n} aria-label={`Save ${k + 1}: ${x.id}`} onClick={() => setI(k)}
                className={`mono rounded px-2 py-1 text-[10.5px] transition-colors ${k === i % n ? "bg-raised text-ink" : "text-ink3 hover:text-ink"}`}>{x.id}</button>
            ))}
          </div>
        )}
      </div>
      {!s ? (
        <div className="mt-4 rounded-xl border border-line bg-panel p-4 text-[13px] text-ink2">
          No recorded steps yet. Run <code className="mono">python scripts/capture_saves.py</code> to record them.
        </div>
      ) : (
        <div key={s.id} className="nr-rise mt-4 overflow-hidden rounded-xl border border-line bg-panel">
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-line2 px-5 py-4">
            <div className="min-w-0 flex-1 text-[15px] font-medium text-ink">{s.question}</div>
            <Label>expected <span className="normal-case tracking-normal text-ink2">{s.expected}</span></Label>
          </div>
          <ol className="grid lg:grid-cols-3">
            <Step n={1} state="fail" title={`${ROLE_LABEL[s.first_role] ?? s.first_role}`} meta="first answer">
              <span className="text-ink2 line-through decoration-crit/70 decoration-1">{clip(s.first_answer)}</span>
            </Step>
            <Step n={2} state="check" title="Confidence check" meta={esc ? "escalate" : "check"}>
              <Gauge v={esc?.confidence ?? null} />
              <div className="mt-3 text-[12px] leading-relaxed text-ink2">{esc ? plainReason(esc.reason) : "Confidence too low."}</div>
            </Step>
            <Step n={3} state="pass" title={`${ROLE_LABEL[s.final_role] ?? s.final_role}`} meta="final answer" last
              foot={<>confidence <span className="text-ink">{s.confidence?.toFixed(2) ?? "–"}</span> · {usd(s.cost_usd, 5)} whole route · {(s.latency_ms / 1000).toFixed(1)} s</>}>
              <span className="text-ink">{clip(s.final_answer, 360)}</span>
            </Step>
          </ol>
          <div className="border-t border-line2 px-5 py-2.5"><Label>{s.source ? `recorded in benchmark run ${s.rerun_at}` : `re-run ${s.rerun_at.slice(0, 10)} · same models and settings as the benchmark run`}</Label></div>
        </div>
      )}
    </section>
  );
}

function Step({ n, state, title, meta, children, foot, last }: { n: number; state: "fail" | "check" | "pass"; title: string; meta: string;
  children: React.ReactNode; foot?: React.ReactNode; last?: boolean }) {
  const icon = { fail: { name: "x", c: "text-crit bg-crit/12" }, check: { name: "alert", c: "text-warn bg-warn/12" }, pass: { name: "check", c: "text-good bg-good/12" } }[state];
  return (
    <li className={`relative flex flex-col px-5 py-4 ${last ? "" : "border-b border-line2 lg:border-b-0 lg:border-r"}`}>
      <div className="flex items-center gap-2.5">
        <span className={`grid h-6 w-6 place-items-center rounded-full ${icon.c}`}><Icon name={icon.name as "x"} size={12} /></span>
        <div className="min-w-0">
          <div className="text-[13px] font-medium text-ink">{title}</div>
          <Label>step {n} · {meta}</Label>
        </div>
      </div>
      <div className="mt-3 flex-1 whitespace-pre-line text-[13px] leading-relaxed">{children}</div>
      {foot && <div className="mono mt-3 text-[10.5px] text-ink3">{foot}</div>}
      {!last && <span className="absolute -right-[9px] top-[22px] z-10 hidden h-4 w-4 place-items-center rounded-full border border-line bg-panel text-ink3 lg:grid" aria-hidden><Icon name="chevron" size={9} /></span>}
    </li>
  );
}

function Gauge({ v }: { v: number | null }) {
  const pct = Math.round((v ?? 0) * 100);
  return (
    <div>
      <div className="flex items-baseline gap-2">
        <span className="num text-[30px] font-semibold leading-none text-ink">{v != null ? v.toFixed(2) : "–"}</span>
        <span className="text-[11.5px] text-ink3">of 1.00 · needs 0.60 to stay</span>
      </div>
      <div className="relative mt-3 h-1.5 rounded-full bg-raised">
        <div className="absolute inset-y-0 left-0 rounded-full bg-warn" style={{ width: `${pct}%` }} />
        <div className="absolute -top-1 h-3.5 w-px bg-ink2" style={{ left: "60%" }} title="escalation threshold 0.60" />
      </div>
      <div className="mono mt-1.5 flex justify-between text-[9.5px] text-ink3"><span>0</span><span style={{ marginLeft: "52%" }}>0.60</span><span>1</span></div>
    </div>
  );
}

function clip(s: string | null | undefined, n = 260) {
  const t = (s ?? "").replace(/\\\(|\\\)|\\\[|\\\]|\$/g, "").replace(/\\times/g, "×").replace(/\\cdot/g, "·").replace(/\\div/g, "÷")
    .replace(/\\frac\{([^}]*)\}\{([^}]*)\}/g, "$1/$2").replace(/\\text\{([^}]*)\}/g, "$1").replace(/\*\*/g, "").trim();
  return t.length > n ? `${t.slice(0, n).trimEnd()}…` : t || "(no answer)";
}

function plainReason(r: string) {
  const m = r.match(/confidence ([\d.]+) < ([\d.]+): escalate (\w+) → (\w+)/);
  return m ? `Below the ${m[2]} threshold, so NeuroRoute escalates from the ${(ROLE_LABEL[m[3]] ?? m[3]).toLowerCase()} to the ${(ROLE_LABEL[m[4]] ?? m[4]).toLowerCase()}.` : r;
}
