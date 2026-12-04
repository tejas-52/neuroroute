import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ACTION_LABEL, DATA_NEED_LABEL, ROLE_HINT, ROLE_LABEL } from "../theme";

// ---------------------------------------------------------------- data
interface Step { id: string; kind: string; label: string; runtime: boolean }
interface Item {
  key: string; group: string; title: string; query: string; status: string; simulated: boolean; provider_mode: string;
  complexity: number | null; severity: string | null; drivers: string[]; task: string | null; data_need: string | null;
  selected_role: string | null; selected_model: string | null; final_role: string | null; reasons: string[];
  steps: Step[]; path: string[]; cost_usd: number; fixed_estimate_usd: number | null; latency_ms: number;
  model_calls: number; escalations: number; confidence: number | null; raw_confidence: number | null;
  decisions: { action: string; confidence: number; reason: string }[]; citations: string[]; answer: string;
}
interface Walkthrough { items: Item[]; thresholds: { high: number | null; low: number | null }; simulated: boolean }

const ICON: Record<string, string> = { fact: "💡", calc: "🧮", code: "⌨", sql: "🗄", rag: "📚", multi: "🧩" };
const SUB: Record<string, string> = {
  fact: "general knowledge", calc: "uses a calculator", code: "writes code and tests it", sql: "looks up company records",
  rag: "reads company documents", multi: "records + documents + reasoning",
};
const TIERS = [
  { role: "t1", label: "Small" }, { role: "code", label: "Code" }, { role: "t2", label: "Medium" }, { role: "t3", label: "Large" },
];

// palette on the dark navy surface
const C = { bg: "#0a0f24", ink: "#e8edff", mute: "#8b96bb", line: "rgba(120,150,255,0.16)", blue: "#4ea1ff", cyan: "#62e3ff", amber: "#f5b74e", panel: "rgba(16,24,56,0.72)" };
const CYCLE_MS = 5200;
const OUT_DELAY_MS = 1300;

// ---------------------------------------------------------------- geometry
type Pt = { x: number; y: number };
type Curve = [Pt, Pt, Pt, Pt];
const bez = ([a, b, c, d]: Curve, t: number): Pt => {
  const u = 1 - t;
  return {
    x: u * u * u * a.x + 3 * u * u * t * b.x + 3 * u * t * t * c.x + t * t * t * d.x,
    y: u * u * u * a.y + 3 * u * u * t * b.y + 3 * u * t * t * c.y + t * t * t * d.y,
  };
};
const curve = (from: Pt, to: Pt): Curve => {
  const dx = (to.x - from.x) * 0.5;
  return [from, { x: from.x + dx, y: from.y }, { x: to.x - dx, y: to.y }, to];
};

interface Particle { t: number; speed: number; size: number; hue: "blue" | "cyan" | "amber"; jitter: number }
const spawn = (n: number, active: boolean): Particle[] => Array.from({ length: n }, () => ({
  t: Math.random(), speed: (active ? 0.0038 : 0.0016) * (0.7 + Math.random() * 0.6), size: active ? 1.4 + Math.random() * 1.8 : 0.9 + Math.random() * 0.9,
  hue: active ? (Math.random() < 0.3 ? "amber" : "cyan") : "blue", jitter: (Math.random() - 0.5) * 3,
}));

// ---------------------------------------------------------------- page
export default function HowItWorks() {
  const [data, setData] = useState<Walkthrough | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [pausedUntil, setPausedUntil] = useState(0);
  const [outLit, setOutLit] = useState(false);
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {
    fetch("/api/demo/walkthrough").then(async (r) => (r.ok ? r.json() : Promise.reject(new Error(`${r.status} ${await r.text()}`))))
      .then(setData).catch((e) => setError(String(e.message ?? e)));
  }, []);

  // auto-cycle through the examples; a click pauses it for a while
  useEffect(() => {
    if (!data) return;
    const id = window.setInterval(() => {
      if (Date.now() < pausedUntil) return;
      setActive((a) => (a + 1) % data.items.length);
    }, CYCLE_MS);
    return () => window.clearInterval(id);
  }, [data, pausedUntil]);

  // outputs light up once the input particles have reached the core
  useEffect(() => {
    setOutLit(false);
    const id = window.setTimeout(() => setOutLit(true), reduced ? 0 : OUT_DELAY_MS);
    return () => window.clearTimeout(id);
  }, [active, reduced]);

  const pick = (i: number) => { setActive(i); setPausedUntil(Date.now() + 20000); };
  const item = data?.items[active];
  const groups = data ? [...new Set(data.items.map((i) => i.group))] : [];

  return (
    <div className="space-y-4">
      <Welcome />
      <h2 className="pt-2 text-sm font-semibold text-ink">Watch it decide <span className="font-normal text-ink2">· six example questions, each run through the real pipeline when this page loads. Click one to hold it.</span></h2>
      <div className="relative overflow-hidden rounded-2xl" style={{ background: `radial-gradient(ellipse at 50% 45%, #18245a 0%, ${C.bg} 62%)`, color: C.ink }}>
        <Flow data={data} active={active} outLit={outLit} reduced={!!reduced}>
          {/* left: question types */}
          <div data-col="left" className="flex w-full shrink-0 flex-col gap-2 lg:w-[250px]">
            {groups.map((g) => (
              <div key={g} className="flex flex-col gap-2">
                <div className="mt-1 text-[10px] font-semibold uppercase tracking-[0.14em]" style={{ color: C.mute }}>{g}</div>
                {data!.items.map((it, i) => it.group !== g ? null : (
                  <button key={it.key} data-in={i} onClick={() => pick(i)}
                    className="flex items-center gap-3 rounded-xl border px-3 py-2 text-left transition-all duration-500"
                    style={{
                      borderColor: i === active ? "rgba(245,183,78,0.55)" : "rgba(130,150,220,0.18)",
                      background: i === active ? "linear-gradient(90deg, rgba(245,183,78,0.16), rgba(98,227,255,0.06))" : "rgba(14,20,48,0.7)",
                      boxShadow: i === active ? "0 0 24px rgba(245,183,78,0.18)" : "none",
                    }}>
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-sm"
                      style={{ borderColor: i === active ? C.amber : "rgba(130,150,220,0.3)", background: "rgba(30,44,100,0.6)" }}>{ICON[it.key] ?? "•"}</span>
                    <span className="min-w-0">
                      <span className="block text-[13px] font-medium" style={{ color: C.ink }}>{it.title}</span>
                      <span className="block truncate text-[11px]" style={{ color: C.mute }}>{SUB[it.key] ?? it.task}</span>
                    </span>
                  </button>
                ))}
              </div>
            ))}
          </div>

          {/* centre: the core */}
          <div className="flex w-full min-w-0 flex-1 flex-col items-center justify-center px-4 py-4 lg:w-auto lg:py-0">
            <div data-core className="relative flex h-[150px] w-[150px] items-center justify-center lg:h-[190px] lg:w-[190px]">
              <div className={`absolute inset-0 ${reduced ? "" : "nr-blob"}`} style={{
                background: "radial-gradient(circle at 38% 32%, #7fb4ff 0%, #3a6df0 38%, #1c2f8f 72%, #13205e 100%)",
                boxShadow: outLit ? "0 0 70px rgba(78,161,255,0.55), inset 0 0 40px rgba(180,210,255,0.35)" : "0 0 40px rgba(78,161,255,0.35), inset 0 0 30px rgba(180,210,255,0.25)",
                transition: "box-shadow 600ms ease",
              }} />
              <div className={`absolute -inset-3 opacity-40 ${reduced ? "" : "nr-blob nr-blob-slow"}`} style={{ border: "1px solid rgba(140,180,255,0.35)" }} />
              <span className="relative text-[22px] font-semibold lg:text-[26px] tracking-tight text-white">Neuro<span style={{ color: C.cyan }}>Route</span></span>
            </div>
            <div className="mt-5 text-center text-[13px]" style={{ color: C.mute }}>
              difficulty <span style={{ color: C.ink }}>{item?.complexity != null ? `${Math.round(item.complexity * 100)}/100` : "…"}</span>
              {" → "}starts with <span style={{ color: C.ink }}>{item?.selected_role ? (ROLE_LABEL[item.selected_role] ?? item.selected_role).toLowerCase() : "…"}</span>
              {" → "}sure <span style={{ color: C.cyan, fontWeight: 600 }}>{item?.confidence != null ? `${Math.round(item.confidence * 100)}%` : "…"}</span>
            </div>
            <div className="mt-3 h-[44px] max-w-[420px] text-center text-[13px] italic leading-snug" style={{ color: C.ink }}>
              {item && <span key={item.key} className="nr-fade">“{item.query}”</span>}
            </div>
          </div>

          {/* right: outcome panels */}
          <div data-col="right" className="flex w-full shrink-0 flex-col gap-3 lg:w-[290px]">
            <RoutePanel item={item} lit={outLit} />
            <CostPanel item={item} lit={outLit} />
            <ConfidencePanel item={item} lit={outLit} thresholds={data?.thresholds} />
          </div>
        </Flow>

        {data && (
          <div className="pointer-events-none absolute right-4 top-3 flex items-center gap-2 text-[10px]">
            {data.simulated && <span className="rounded-full border px-2 py-0.5 font-semibold" style={{ borderColor: "rgba(245,183,78,0.6)", color: C.amber, background: "rgba(245,183,78,0.08)" }}>SIMULATED</span>}
          </div>
        )}
        {!data && !error && <div className="absolute inset-x-0 bottom-3 text-center text-xs" style={{ color: C.mute }}>Running the six examples through NeuroRoute…</div>}
        {error && <div role="alert" className="absolute inset-x-0 bottom-3 text-center text-xs text-red-300">Couldn't load the examples. Is the NeuroRoute server running? <button className="underline" onClick={() => window.location.reload()}>Reload</button></div>}
      </div>

      <div className="grid gap-3 text-xs text-ink2 md:grid-cols-3">
        <p><b className="text-ink">1. The question comes in.</b> NeuroRoute rates how hard it is and whether it needs company records, documents, a calculator or code.</p>
        <p><b className="text-ink">2. It picks the cheapest fit.</b> Easy questions go to a small, cheap model; hard ones to a large one. Only the data steps that are needed run.</p>
        <p><b className="text-ink">3. It checks the answer.</b> If it is sure, the answer goes out. If not, a checker double-checks it or a bigger model takes over.
          {data?.simulated && " In this demo the models are simulated, so costs and times are illustrative."}</p>
      </div>
      {item && (
        <div className="rounded-xl border border-line bg-panel p-4 text-xs">
          <div className="mb-1 font-semibold text-ink">Why NeuroRoute answered “{item.title}” this way</div>
          <ul className="list-disc space-y-0.5 pl-5 text-ink2">
            <li>It needed <b>{DATA_NEED_LABEL[item.data_need ?? ""] ?? item.data_need}</b> and was rated <b>{item.severity ?? "–"}</b>, so it started with the <b title={ROLE_HINT[item.selected_role ?? ""]}>{(ROLE_LABEL[item.selected_role ?? ""] ?? item.selected_role ?? "–").toLowerCase()}</b>
              {item.final_role && item.final_role !== item.selected_role ? <> and finished with the <b>{(ROLE_LABEL[item.final_role] ?? item.final_role).toLowerCase()}</b></> : null}.</li>
            {item.decisions.map((d, i) => <li key={`d${i}`}>Confidence {Math.round(d.confidence * 100)}%, so the answer was <b>{ACTION_LABEL[d.action] ?? d.action}</b>.</li>)}
          </ul>
          <details className="mt-2 text-ink2"><summary className="cursor-pointer text-[11px]">Technical reasons</summary>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[11px]">
              <li>task {item.task}, data {item.data_need}, complexity {item.complexity?.toFixed(2)}{item.drivers.length ? `; drivers: ${item.drivers.join(", ")}` : ""}</li>
              {item.reasons.map((r, i) => <li key={i}>{r}</li>)}
              {item.decisions.map((d, i) => <li key={`t${i}`}>{d.reason} → {d.action}</li>)}
            </ul>
          </details>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- welcome: what this is, and where to start
function Welcome() {
  const cards = [
    { href: "#hr", icon: "🧑‍💼", title: "Ask the HR assistant", text: "“How many leave days do I have left?” Answers from your own records and the company policies." },
    { href: "#support", icon: "🎧", title: "Ask the Support assistant", text: "“Which tickets are about to miss their deadline?” Answers for a support agent or team lead." },
    { href: "#playground", icon: "💬", title: "Ask anything", text: "Type any question and see each step NeuroRoute took, what it cost and how sure it is." },
  ];
  return (
    <section aria-labelledby="welcome-h" className="rounded-2xl border border-line bg-panel p-5 sm:p-6">
      <h2 id="welcome-h" className="text-lg font-semibold tracking-tight">Big AI models are slow and expensive. Most questions don't need one.</h2>
      <p className="mt-1 max-w-3xl text-sm text-ink2">
        NeuroRoute sends each question to the smallest model that can answer it well, fetches only the company data it needs, and checks how sure it is.
        When it isn't sure, it double-checks or hands the question to a bigger model. The goal: answers close to what the biggest model gives, for a fraction of the cost. The Results pages show how close it gets.
      </p>
      <div className="mt-4 grid gap-3 md:grid-cols-3">
        {cards.map((c) => (
          <a key={c.href} href={c.href} className="group rounded-xl border border-line bg-stone-50 p-4 transition hover:border-s1 hover:bg-white">
            <div className="flex items-center gap-2 text-sm font-semibold text-ink"><span aria-hidden>{c.icon}</span>{c.title}<span className="ml-auto text-s1 transition group-hover:translate-x-0.5" aria-hidden>→</span></div>
            <p className="mt-1 text-xs text-ink2">{c.text}</p>
          </a>
        ))}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- particle canvas around the columns
function Flow({ data, active, outLit, reduced, children }: { data: Walkthrough | null; active: number; outLit: boolean; reduced: boolean; children: React.ReactNode }) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const geo = useRef<{ ins: Curve[]; outs: Curve[]; core: Pt; r: number; w: number; h: number } | null>(null);
  const parts = useRef<{ ins: Particle[][]; outs: Particle[][] }>({ ins: [], outs: [] });
  const state = useRef({ active, outLit });
  state.current = { active, outLit };

  const measure = useCallback(() => {
    const el = wrap.current, cv = canvas.current;
    if (!el || !cv) return;
    const box = el.getBoundingClientRect();
    const rel = (r: DOMRect, side: "l" | "r" | "c"): Pt => ({
      x: (side === "l" ? r.left : side === "r" ? r.right : r.left + r.width / 2) - box.left, y: r.top + r.height / 2 - box.top,
    });
    const coreEl = el.querySelector("[data-core]") as HTMLElement | null;
    if (!coreEl) return;
    const cr = coreEl.getBoundingClientRect();
    const core = rel(cr, "c");
    const r = cr.width / 2;
    const ins = [...el.querySelectorAll<HTMLElement>("[data-in]")].map((b, i, all) => {
      const spread = ((i - (all.length - 1) / 2) / Math.max(all.length - 1, 1)) * r * 0.9;
      return curve({ ...rel(b.getBoundingClientRect(), "r"), x: rel(b.getBoundingClientRect(), "r").x + 4 }, { x: core.x - r * 0.82, y: core.y + spread });
    });
    const outs = [...el.querySelectorAll<HTMLElement>("[data-out]")].map((p, i, all) => {
      const spread = ((i - (all.length - 1) / 2) / Math.max(all.length - 1, 1)) * r * 0.7;
      return curve({ x: core.x + r * 0.85, y: core.y + spread }, { ...rel(p.getBoundingClientRect(), "l"), x: rel(p.getBoundingClientRect(), "l").x - 6 });
    });
    const dpr = window.devicePixelRatio || 1;
    cv.width = box.width * dpr; cv.height = box.height * dpr;
    cv.style.width = `${box.width}px`; cv.style.height = `${box.height}px`;
    cv.getContext("2d")!.setTransform(dpr, 0, 0, dpr, 0, 0);
    geo.current = { ins, outs, core, r, w: box.width, h: box.height };
    if (parts.current.ins.length !== ins.length) parts.current.ins = ins.map(() => spawn(6, false));
    if (parts.current.outs.length !== outs.length) parts.current.outs = outs.map(() => spawn(5, false));
  }, []);

  useLayoutEffect(() => {
    measure();
    const ro = new ResizeObserver(measure);
    if (wrap.current) ro.observe(wrap.current);
    return () => ro.disconnect();
  }, [measure, data]);

  // re-seed particles when the active question or output state changes
  useEffect(() => {
    parts.current.ins = parts.current.ins.map((_, i) => spawn(i === active ? 28 : 6, i === active));
  }, [active]);
  useEffect(() => {
    parts.current.outs = parts.current.outs.map(() => spawn(outLit ? 18 : 5, outLit));
  }, [outLit, active]);

  useEffect(() => {
    let raf = 0;
    const draw = () => {
      const g = geo.current, cv = canvas.current;
      if (g && cv) {
        const ctx = cv.getContext("2d")!;
        ctx.clearRect(0, 0, g.w, g.h);
        const { active: a, outLit: lit } = state.current;
        const stroke = (c: Curve, on: boolean, color: string) => {
          ctx.beginPath(); ctx.moveTo(c[0].x, c[0].y); ctx.bezierCurveTo(c[1].x, c[1].y, c[2].x, c[2].y, c[3].x, c[3].y);
          ctx.strokeStyle = on ? color : C.line; ctx.lineWidth = on ? 1.6 : 1; ctx.stroke();
        };
        g.ins.forEach((c, i) => stroke(c, i === a, "rgba(98,227,255,0.55)"));
        g.outs.forEach((c) => stroke(c, lit, "rgba(245,183,78,0.45)"));
        // arrow heads on the outputs
        g.outs.forEach((c) => {
          const p = c[3]; ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x - 7, p.y - 4); ctx.lineTo(p.x - 7, p.y + 4); ctx.closePath();
          ctx.fillStyle = lit ? "rgba(245,183,78,0.8)" : "rgba(120,150,255,0.35)"; ctx.fill();
        });
        if (!reduced) {
          const dot = (c: Curve, p: Particle) => {
            p.t += p.speed;
            if (p.t > 1) p.t -= 1;
            const q = bez(c, p.t);
            const col = p.hue === "amber" ? C.amber : p.hue === "cyan" ? C.cyan : C.blue;
            const fade = Math.min(1, p.t * 6, (1 - p.t) * 6);
            ctx.globalAlpha = (p.hue === "blue" ? 0.45 : 0.95) * fade;
            ctx.shadowColor = col; ctx.shadowBlur = p.hue === "blue" ? 0 : 8;
            ctx.beginPath(); ctx.arc(q.x, q.y + p.jitter * fade, p.size, 0, Math.PI * 2); ctx.fillStyle = col; ctx.fill();
          };
          g.ins.forEach((c, i) => parts.current.ins[i]?.forEach((p) => dot(c, p)));
          g.outs.forEach((c, i) => parts.current.outs[i]?.forEach((p) => dot(c, p)));
          ctx.globalAlpha = 1; ctx.shadowBlur = 0;
        }
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [reduced]);

  return (
    <div ref={wrap} className="relative flex items-stretch gap-6 px-4 py-6 sm:px-6 lg:min-h-[560px]">
      <canvas ref={canvas} className="pointer-events-none absolute inset-0 z-0 hidden lg:block" aria-hidden />
      <div className="relative z-10 flex w-full flex-col items-center gap-6 lg:flex-row">{children}</div>
    </div>
  );
}

// ---------------------------------------------------------------- right-hand panels
function Panel({ title, right, lit, children }: { title: string; right?: React.ReactNode; lit: boolean; children: React.ReactNode }) {
  return (
    <div data-out className="rounded-xl border p-3 transition-all duration-700"
      style={{ background: C.panel, borderColor: lit ? "rgba(245,183,78,0.35)" : "rgba(130,150,220,0.18)", boxShadow: lit ? "0 0 22px rgba(245,183,78,0.10)" : "none" }}>
      <div className="mb-2 flex items-center justify-between text-[12px] font-semibold" style={{ color: C.ink }}>
        <span>{title}</span><span style={{ color: C.amber }}>{right}</span>
      </div>
      {children}
    </div>
  );
}

function RoutePanel({ item, lit }: { item?: Item; lit: boolean }) {
  const first = item?.selected_role, last = item?.final_role;
  return (
    <Panel title="Which model answered" lit={lit} right={item && lit && last ? `${TIERS.find((t) => t.role === last)?.label ?? last}${item.escalations ? ` (passed up ×${item.escalations})` : ""}` : ""}>
      <div className="space-y-1">
        {TIERS.map((t, i) => {
          const isFirst = lit && t.role === first, isFinal = lit && t.role === last;
          const color = isFinal ? C.amber : isFirst ? C.blue : "rgba(120,140,210,0.25)";
          return (
            <div key={t.role} className="flex items-center gap-2 text-[11px]">
              <span className="w-[66px]" style={{ color: isFirst || isFinal ? C.ink : C.mute }}>{t.label}</span>
              <div className="h-2 flex-1 rounded-full" style={{ background: "rgba(120,140,210,0.12)" }}>
                <div className="h-2 rounded-full transition-all duration-700" style={{ width: `${30 + i * 23}%`, background: color, opacity: isFirst || isFinal ? 1 : 0.6 }} />
              </div>
              <span className="w-[42px] text-right text-[10px]" style={{ color: isFinal ? C.amber : isFirst ? C.blue : "transparent" }}>{isFinal ? "answer" : isFirst ? "first" : "."}</span>
            </div>
          );
        })}
      </div>
      <div className="mt-2 flex min-h-[22px] flex-wrap gap-1">
        {lit && (item?.steps.length ? item.steps.map((s) => (
          <span key={s.id} className="nr-fade rounded border px-1.5 py-0.5 text-[10px]"
            style={{ borderColor: s.runtime ? "rgba(245,183,78,0.6)" : "rgba(98,227,255,0.45)", color: s.runtime ? C.amber : C.cyan }}>
            {s.label}{s.runtime ? " · added when needed" : ""}
          </span>
        )) : <span className="text-[10px]" style={{ color: C.mute }}>no data or tools needed</span>)}
      </div>
    </Panel>
  );
}

function CostPanel({ item, lit }: { item?: Item; lit: boolean }) {
  const fixed = item?.fixed_estimate_usd ?? 0, ours = item?.cost_usd ?? 0;
  const saved = fixed ? (1 - ours / fixed) * 100 : 0;
  const bar = (v: number, color: string, label: string) => (
    <div className="flex items-center gap-2 text-[11px]">
      <span className="w-[66px]" style={{ color: C.mute }}>{label}</span>
      <div className="h-3 flex-1 rounded" style={{ background: "rgba(120,140,210,0.12)" }}>
        <div className="h-3 rounded transition-all duration-700" style={{ width: lit && fixed ? `${Math.max((v / fixed) * 100, 1.5)}%` : "0%", background: color }} />
      </div>
      <span className="num w-[64px] text-right" style={{ color: C.ink }}>{lit ? `$${v.toFixed(5)}` : ""}</span>
    </div>
  );
  return (
    <Panel title="Cost vs always using the largest model" lit={lit} right={lit && fixed ? `−${saved.toFixed(saved >= 99 ? 1 : 0)}%` : ""}>
      <div className="space-y-1.5">
        {bar(fixed, "rgba(78,161,255,0.75)", "largest (est.)")}
        {bar(ours, C.amber, "NeuroRoute")}
      </div>
      <div className="mt-1.5 text-[10px]" style={{ color: C.mute }}>{lit && item ? `${item.model_calls} model call${item.model_calls === 1 ? "" : "s"} · ${(item.latency_ms / 1000).toFixed(2)} s` : " "}</div>
    </Panel>
  );
}

function ConfidencePanel({ item, lit, thresholds }: { item?: Item; lit: boolean; thresholds?: { high: number | null; low: number | null } }) {
  const hi = thresholds?.high ?? 0.85, lo = thresholds?.low ?? 0.6;
  const conf = item?.confidence ?? 0;
  const last = item?.decisions.at(-1)?.action ?? "";
  return (
    <Panel title="How sure is it?" lit={lit} right={lit && last ? ACTION_LABEL[last] ?? last : ""}>
      <div className="relative mt-3 h-2 rounded-full" style={{ background: "linear-gradient(90deg, rgba(236,70,71,0.45) 0%, rgba(245,183,78,0.45) 55%, rgba(10,172,35,0.55) 100%)" }}>
        {[lo, hi].map((t) => <div key={t} className="absolute -top-1.5 h-5 w-px" style={{ left: `${t * 100}%`, background: "rgba(232,237,255,0.6)" }} />)}
        <div className="absolute -top-[5px] h-[18px] w-[18px] -translate-x-1/2 rounded-full border-2 transition-all duration-1000"
          style={{ left: `${(lit ? conf : 0) * 100}%`, borderColor: "#fff", background: C.amber, boxShadow: "0 0 12px rgba(245,183,78,0.8)" }} />
      </div>
      <div className="mt-2 flex justify-between text-[10px]" style={{ color: C.mute }}>
        <span>pass up &lt; {Math.round(lo * 100)}%</span><span>double-check</span><span>accept ≥ {Math.round(hi * 100)}%</span>
      </div>
      <div className="mt-1.5 flex min-h-[18px] flex-wrap items-center gap-1 text-[10px]">
        {lit && item?.decisions.map((d, i) => (
          <span key={i} className="nr-fade rounded px-1.5 py-0.5" style={{ background: "rgba(98,227,255,0.10)", color: C.ink }}>
            {Math.round(d.confidence * 100)}% → {ACTION_LABEL[d.action] ?? d.action}
          </span>
        ))}
      </div>
    </Panel>
  );
}
