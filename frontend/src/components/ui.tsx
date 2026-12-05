import { useEffect, useRef, useState, type ReactNode } from "react";
import { STATUS_COLOR, STATUS_LABEL, alpha } from "../theme";
import { Icon, type IconName } from "./icons";

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn().then((d) => alive && (setData(d), setError(null))).catch((e) => alive && setError(String(e.message ?? e)))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1) };
}

/** A panel: thin border, compact header with an optional source tag and actions. */
export function Card({ title, subtitle, children, right, className = "", pad = true, id }: {
  title?: ReactNode; subtitle?: ReactNode; children: ReactNode; right?: ReactNode; className?: string; pad?: boolean; id?: string;
}) {
  return (
    <section id={id} className={`rounded-md border border-line bg-panel ${className}`}>
      {(title || right) && (
        <header className="flex min-h-10 flex-wrap items-start justify-between gap-x-4 gap-y-1.5 border-b border-line2 px-4 py-2.5 sm:flex-nowrap">
          <div className="min-w-0 flex-1">
            {title && <h2 className="text-[13px] font-medium text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-ink2">{subtitle}</p>}
          </div>
          {right && <div className="flex shrink-0 flex-wrap items-center gap-2">{right}</div>}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

/** Section heading between panels. */
export function SectionTitle({ children, right, sub }: { children: ReactNode; right?: ReactNode; sub?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-2 pt-2">
      <div>
        <h2 className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink2">{children}</h2>
        {sub && <p className="mt-0.5 text-xs text-ink2">{sub}</p>}
      </div>
      {right}
    </div>
  );
}

/** Compact KPI: label, value, optional delta/hint and a sparkline. Many fit in one row. */
export function Stat({ label, value, hint, help, delta, spark, tone }: {
  label: string; value: ReactNode; hint?: ReactNode; help?: string; delta?: { text: string; good?: boolean | null }; spark?: number[]; tone?: "good" | "warn" | "crit";
}) {
  const toneCls = tone === "good" ? "text-good" : tone === "warn" ? "text-warn" : tone === "crit" ? "text-crit" : "text-ink";
  return (
    <div className="min-w-0 bg-panel px-3.5 py-3">
      <div className="truncate text-xs text-ink2">{help ? <Term help={help}>{label}</Term> : label}</div>
      <div className="mt-1 flex items-baseline gap-2">
        <span className={`num text-lg font-semibold tracking-tight ${toneCls}`}>{typeof value === "string" ? <CountText text={value} /> : value}</span>
        {delta && <span className={`num text-xs ${delta.good == null ? "text-ink2" : delta.good ? "text-good" : "text-crit"}`}>{delta.text}</span>}
      </div>
      <div className="mt-1 flex min-h-[18px] items-end justify-between gap-2">
        <div className="min-w-0 truncate text-[11px] text-ink2">{hint}</div>
        {spark && spark.length > 1 && <Sparkline values={spark} />}
      </div>
    </div>
  );
}

/** A row of KPIs separated by hairlines, wrapping to fewer columns on smaller screens. */
export function KpiStrip({ children, cols = 4 }: { children: ReactNode; cols?: 3 | 4 | 6 | 8 }) {
  const c = { 3: "sm:grid-cols-3", 4: "sm:grid-cols-2 lg:grid-cols-4", 6: "sm:grid-cols-3 xl:grid-cols-6", 8: "sm:grid-cols-4 xl:grid-cols-8" }[cols];
  return <div className={`grid grid-cols-2 gap-px overflow-hidden rounded-md border border-line bg-line ${c}`}>{children}</div>;
}

export function Sparkline({ values, width = 64, height = 18, color = "var(--color-s1)" }: { values: number[]; width?: number; height?: number; color?: string }) {
  const v = values.filter((x) => Number.isFinite(x));
  if (v.length < 2) return null;
  const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const pts = v.map((x, i) => `${(i / (v.length - 1)) * width},${height - 1.5 - ((x - lo) / span) * (height - 3)}`).join(" ");
  return <svg width={width} height={height} className="shrink-0 opacity-80" aria-hidden><polyline points={pts} pathLength={1} className="nr-draw-slow" fill="none" stroke={color} strokeWidth="1.25" strokeLinejoin="round" /></svg>;
}

export type Tone = "neutral" | "sim" | "real" | "warn" | "accent" | "crit";
export function Badge({ children, tone = "neutral", title }: { children: ReactNode; tone?: Tone; title?: string }) {
  const cls = {
    neutral: "border-line bg-raised text-ink2",
    sim: "border-warn/35 bg-warn/10 text-warn-ink",
    warn: "border-warn/35 bg-warn/10 text-warn-ink",
    real: "border-good/35 bg-good/10 text-good-ink",
    accent: "border-s1/40 bg-s1/10 text-s1-ink",
    crit: "border-crit/40 bg-crit/10 text-crit-ink",
  }[tone];
  return <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-px text-[11px] font-medium leading-4 ${cls}`}>{children}</span>;
}

/** Where a number comes from. Every metric panel carries one, so simulated data is never mistaken for a measurement. */
export function SourceTag({ source, simulated }: { source: "test" | "server" | "run" | "config" | "replay"; simulated?: boolean }) {
  const what = { test: "Test set", server: "This server", run: "This run", config: "Config", replay: "Recorded run" }[source];
  return (
    <Badge tone={simulated ? "sim" : simulated === false ? "real" : "neutral"}
      title={simulated ? "Model replies, tokens, costs and timings come from the simulator, not real models." : simulated === false ? "Measured with real model calls." : undefined}>
      {what}{simulated != null && <span className="opacity-80">· {simulated ? "simulated" : "real models"}</span>}
    </Badge>
  );
}

const STATUS_ICON: Record<string, IconName> = { ok: "check", low_confidence: "alert", budget_exhausted: "dollar", error: "x", not_implemented: "skip" };

export function StatusPill({ status }: { status: string }) {
  const c = STATUS_COLOR[status] ?? "var(--color-fixed)";
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-ink">
      <span className="inline-flex h-4 w-4 items-center justify-center rounded-full" style={{ background: alpha(c, 15), color: c }}>
        <Icon name={STATUS_ICON[status] ?? "dot"} size={10} strokeWidth={2.2} />
      </span>
      {STATUS_LABEL[status] ?? status.replace("_", " ")}
    </span>
  );
}

export function SimBanner({ simulated, what = "These numbers" }: { simulated: boolean; what?: string }) {
  if (!simulated) return null;
  return (
    <details className="group rounded-md border border-warn/30 bg-warn/[0.06] px-3 py-2 text-xs text-warn-ink2">
      <summary className="flex cursor-pointer items-center gap-2">
        <Icon name="info" size={13} className="shrink-0 text-warn" />
        <span><b className="font-medium text-warn-ink3">Demo numbers.</b> {what} come from simulated AI models, not real ones.</span>
        <span className="ml-auto shrink-0 text-ink2 underline decoration-dotted underline-offset-2 group-open:hidden">What is real?</span>
      </summary>
      <p className="mt-1.5 pl-5 text-ink2">The routing decisions, data access rules, confidence checks, escalation, budgets and scoring are the real NeuroRoute code.
        Only the model replies, token counts and response times are simulated, so cost and speed figures show the method, not a measured result.
        Real-model runs use the same screens.</p>
    </details>
  );
}

/** A friendly error with an optional retry. Raw server detail stays available but folded away. */
export function ErrorBox({ error, onRetry, what = "Something went wrong" }: { error: string | null; onRetry?: () => void; what?: string }) {
  if (!error) return null;
  const offline = /failed to fetch|networkerror|load failed/i.test(error);
  const status = Number(error.match(/^(\d{3})/)?.[1] ?? 0);
  const hint = offline ? "The NeuroRoute server isn't reachable. Check that it is running, then try again."
    : status === 401 || status === 403 ? "This person isn't allowed to see that. Pick another person or sign in with the demo passcode."
    : status === 404 ? "That item doesn't exist any more."
    : status >= 500 ? "The server hit a problem while answering. Trying again usually works."
    : "Please try again.";
  return (
    <div role="alert" className="rounded-md border border-crit/35 bg-crit/[0.07] px-3 py-2.5 text-xs text-crit-ink2">
      <div className="flex flex-wrap items-center gap-2">
        <Icon name="alert" size={13} className="text-crit" />
        <b className="font-medium text-crit-ink3">{what}.</b><span>{hint}</span>
        {onRetry && <button onClick={onRetry} className="ml-auto rounded border border-crit/40 px-2 py-0.5 font-medium text-ink hover:bg-crit/15">Try again</button>}
      </div>
      <details className="mt-1 pl-5 text-[11px] text-ink2"><summary className="cursor-pointer hover:text-ink">Technical detail</summary><code className="mono break-all">{error}</code></details>
    </div>
  );
}

/** A term with a plain-language explanation on hover or keyboard focus. */
export function Term({ children, help }: { children: ReactNode; help: string }) {
  return (
    <span tabIndex={0} aria-label={`${typeof children === "string" ? children : ""}: ${help}`}
      className="group/term relative cursor-help underline decoration-ink3 decoration-dotted underline-offset-[3px] outline-none">
      {children}
      <span role="tooltip" className="pointer-events-none absolute bottom-full left-0 z-50 mb-1.5 hidden w-64 whitespace-normal rounded-md border border-line bg-raised px-2.5 py-2 text-[11px] font-normal normal-case leading-snug tracking-normal text-ink shadow-[var(--nr-shadow)] group-hover/term:block group-focus-visible/term:block">
        {help}
      </span>
    </span>
  );
}

/** "Working on it" state with a short, plain explanation of what is happening. */
export function Thinking({ label = "Thinking…", detail = "Picking the smallest model that can answer, then checking the answer." }: { label?: string; detail?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 rounded-md border border-line bg-panel px-3.5 py-2.5 text-xs text-ink2">
      <span className="h-3.5 w-3.5 shrink-0 animate-spin rounded-full border-[1.5px] border-s1/25 border-t-s1" aria-hidden />
      <span><b className="font-medium text-ink">{label}</b> {detail}</span>
    </div>
  );
}

/** Skeleton placeholders while data loads. */
export function Skeleton({ h = 14, w = "100%", className = "" }: { h?: number; w?: number | string; className?: string }) {
  return <div className={`nr-skel ${className}`} style={{ height: h, width: w }} aria-hidden />;
}
export function PanelSkeleton({ rows = 4, height }: { rows?: number; height?: number }) {
  return (
    <div className="space-y-2.5 rounded-md border border-line bg-panel p-4" role="status" aria-label="Loading">
      <Skeleton h={12} w={160} />
      {height ? <Skeleton h={height} /> : Array.from({ length: rows }, (_, i) => <Skeleton key={i} h={12} w={`${90 - i * 12}%`} />)}
    </div>
  );
}

export function Empty({ children, action, icon = "info" }: { children: ReactNode; action?: { label: string; href: string }; icon?: IconName }) {
  return (
    <div className="flex flex-col items-center px-4 py-12 text-center text-[13px] text-ink2">
      <span className="relative mb-4 grid h-11 w-11 place-items-center rounded-xl border border-line bg-panel text-ink2 shadow-[var(--nr-shadow)]">
        <span aria-hidden className="absolute -inset-2 rounded-2xl border border-dashed border-line2" /><Icon name={icon} size={17} /></span>
      <div className="max-w-md">{children}</div>
      {action && <a href={action.href} className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-s1 px-3 py-1.5 text-xs font-medium text-white hover:bg-s1-hover">{action.label}<Icon name="chevron" size={12} /></a>}
    </div>
  );
}

export type SortState = { key: number; dir: 1 | -1 } | null;

/** Data table: sticky header, optional sorting (click a header) and keyboard-operable rows. */
export function Table({ head, rows, onRow, selected, sort, onSort, sortable, align, dense = false, maxHeight, nowrap = false }: {
  head: ReactNode[]; rows: ReactNode[][]; onRow?: (i: number) => void; selected?: number | null;
  sort?: SortState; onSort?: (s: SortState) => void; sortable?: boolean[]; align?: ("l" | "r" | undefined)[]; dense?: boolean; maxHeight?: number; nowrap?: boolean;
}) {
  const py = dense ? "py-1.5" : "py-2";
  return (
    <div className="overflow-auto" style={maxHeight ? { maxHeight } : undefined}>
      <table className="w-full border-collapse text-left text-xs">
        <thead className="sticky top-0 z-10 bg-panel">
          <tr className="border-b border-line text-ink2">
            {head.map((h, i) => {
              const can = onSort && sortable?.[i];
              const active = sort?.key === i;
              return (
                <th key={i} scope="col" aria-sort={active ? (sort!.dir === 1 ? "ascending" : "descending") : undefined}
                  className={`whitespace-nowrap px-3 ${py} font-medium ${align?.[i] === "r" ? "text-right" : ""}`}>
                  {can ? (
                    <button onClick={() => onSort!(active ? (sort!.dir === -1 ? { key: i, dir: 1 } : null) : { key: i, dir: -1 })}
                      className={`inline-flex items-center gap-1 hover:text-ink ${active ? "text-ink" : ""}`}>
                      {h}<span className="text-[10px] text-ink3">{active ? (sort!.dir === 1 ? "▲" : "▼") : "↕"}</span>
                    </button>
                  ) : h}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} onClick={onRow ? () => onRow(i) : undefined} aria-selected={onRow ? selected === i : undefined}
              tabIndex={onRow ? 0 : undefined} onKeyDown={onRow ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRow(i); } } : undefined}
              className={`border-b border-line2 last:border-0 ${onRow ? "cursor-pointer outline-none transition-colors hover:bg-raised focus-visible:bg-raised" : ""} ${selected === i ? "bg-s1/[0.08] shadow-[inset_2px_0_0_var(--color-s1)]" : ""}`}>
              {r.map((c, j) => <td key={j} className={`num px-3 ${py} align-top text-ink ${nowrap ? "whitespace-nowrap" : ""} ${align?.[j] === "r" ? "text-right" : ""}`}>{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Legend({ items }: { items: { label: string; color: string; dashed?: boolean }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-ink2">
      {items.map((i) => (
        <span key={i.label} className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-[2px]" style={i.dashed ? { border: `1px dashed ${i.color}` } : { background: i.color }} />{i.label}
        </span>
      ))}
    </div>
  );
}

/** Segmented control (single choice). */
export function Segmented<T extends string>({ value, options, onChange, label, size = "md" }: {
  value: T; options: { value: T; label: ReactNode; title?: string }[]; onChange: (v: T) => void; label: string; size?: "sm" | "md";
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex max-w-full flex-wrap rounded-md border border-line bg-sunken p-0.5">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} title={o.title} onClick={() => onChange(o.value)}
          className={`rounded-[4px] ${size === "sm" ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs"} transition-colors ${value === o.value ? "bg-raised text-ink shadow-[0_0_0_1px_var(--color-node)]" : "text-ink2 hover:text-ink"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Button({ children, onClick, kind = "secondary", disabled, type = "button", title, icon, className = "" }: {
  children?: ReactNode; onClick?: () => void; kind?: "primary" | "secondary" | "ghost"; disabled?: boolean; type?: "button" | "submit"; title?: string; icon?: IconName; className?: string;
}) {
  const cls = {
    primary: "bg-s1 text-white hover:bg-s1-hover border-transparent",
    secondary: "border-line bg-raised text-ink hover:border-line-hover hover:bg-raised/70",
    ghost: "border-transparent text-ink2 hover:bg-raised hover:text-ink",
  }[kind];
  return (
    <button type={type} onClick={onClick} disabled={disabled} title={title} aria-label={!children ? title : undefined}
      className={`inline-flex h-8 items-center justify-center gap-1.5 rounded-md border px-3 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${cls} ${className}`}>
      {icon && <Icon name={icon} size={13} />}{children}
    </button>
  );
}

/** Animate a number towards its new value. Respects reduced motion. */
export function useTween(target: number, ms = 220, start?: number) {
  const [v, setV] = useState(start ?? target);
  const from = useRef(start ?? target);
  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce || !Number.isFinite(target)) { setV(target); from.current = target; return; }
    const a = from.current, t0 = performance.now();
    let raf = 0;
    const step = (t: number) => {
      const k = Math.min((t - t0) / ms, 1), e = 1 - Math.pow(1 - k, 3);
      setV(a + (target - a) * e);
      if (k < 1) raf = requestAnimationFrame(step); else from.current = target;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

/** A number that eases to new values when live data refreshes. */
export function TweenNum({ value, fmt }: { value: number; fmt: (x: number) => string }) {
  return <>{fmt(useTween(value, 650, 0))}</>;
}

/** A formatted KPI string ("$0.0123", "73.9%", "1.24 s", "12.4k") whose number counts up from zero when it first
 *  appears and eases to new values on refresh. Text it can't parse is shown as is. */
const NUM_RE = /^([^\d−-]*)([−-]?)([\d,]*\.?\d+)(.*)$/;
export function CountText({ text, ms = 650 }: { text: string; ms?: number }) {
  const m = NUM_RE.exec(text);
  const target = m ? Number(m[3].replace(/,/g, "")) : NaN;
  const v = useTween(Number.isFinite(target) ? target : 0, ms, 0);
  if (!m || !Number.isFinite(target)) return <>{text}</>;
  const dec = (m[3].split(".")[1] ?? "").length;
  const body = m[3].includes(",") ? v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec }) : v.toFixed(dec);
  return <>{m[1]}{m[2]}{body}{m[4]}</>;
}

/** Small key/value list used in inspectors. */
export function KV({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-xs">
      {rows.map(([k, v], i) => <div key={i} className="contents"><dt className="text-ink2">{k}</dt><dd className="num min-w-0 break-words text-ink">{v}</dd></div>)}
    </dl>
  );
}

/** Horizontal meter (budget, share). */
export function Meter({ label, used, max, fmt, warnAt = 0.85 }: { label: ReactNode; used: number; max: number; fmt: (x: number) => string; warnAt?: number }) {
  const share = max ? Math.min(used / max, 1) : 0;
  return (
    <div>
      <div className="flex justify-between gap-2 text-[11px]"><span className="text-ink2">{label}</span><span className="num text-ink">{fmt(used)} <span className="text-ink2">/ {fmt(max)}</span></span></div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-sunken shadow-[inset_0_0_0_1px_var(--color-line2)]">
        <div className="nr-grow-x h-full rounded-full transition-[width] duration-300 ease-out" style={{ width: `${Math.max(share * 100, used > 0 ? 1.5 : 0)}%`, background: share >= warnAt ? "var(--color-crit)" : "var(--color-s1)" }} />
      </div>
    </div>
  );
}
