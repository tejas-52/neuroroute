import { useEffect, useState, type ReactNode } from "react";
import { STATUS_COLOR } from "../theme";

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    fn().then((d) => alive && (setData(d), setError(null))).catch((e) => alive && setError(String(e.message ?? e)));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, reload: () => setTick((t) => t + 1) };
}

export function Card({ title, subtitle, children, right, className = "" }: { title?: string; subtitle?: string; children: ReactNode; right?: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-line bg-panel p-5 ${className}`}>
      {(title || right) && (
        <header className="mb-4 flex items-start justify-between gap-4">
          <div>
            {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-ink2">{subtitle}</p>}
          </div>
          {right}
        </header>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-panel px-5 py-4">
      <div className="text-xs text-ink2">{label}</div>
      <div className="num mt-1 text-2xl font-semibold tracking-tight text-ink">{value}</div>
      {hint && <div className="mt-1 text-xs text-ink2">{hint}</div>}
    </div>
  );
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "sim" | "real" | "warn" }) {
  const cls = {
    neutral: "bg-stone-100 text-ink2 border-line",
    sim: "bg-amber-50 text-amber-800 border-amber-300",
    real: "bg-emerald-50 text-emerald-800 border-emerald-300",
    warn: "bg-red-50 text-red-800 border-red-300",
  }[tone];
  return <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${cls}`}>{children}</span>;
}

const STATUS_ICON: Record<string, string> = { ok: "✓", low_confidence: "!", budget_exhausted: "$", error: "✕", not_implemented: "–" };

export function StatusPill({ status }: { status: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink">
      <span className="inline-flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-bold text-white"
        style={{ background: STATUS_COLOR[status] ?? "#9c9c9c" }}>{STATUS_ICON[status] ?? "?"}</span>
      {status.replace("_", " ")}
    </span>
  );
}

export function SimBanner({ simulated, what = "these numbers" }: { simulated: boolean; what?: string }) {
  if (!simulated) return null;
  return (
    <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-xs text-amber-900">
      <b>SIMULATED.</b> {what} come from the mock capability simulator, not real models. Routing, data access,
      confidence, escalation, budgets and scoring are the real code; model answers, tokens and latency are simulated.
    </div>
  );
}

export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-2 text-xs text-red-900">{error}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="py-10 text-center text-sm text-ink2">{children}</div>;
}

export function Table({ head, rows, onRow }: { head: ReactNode[]; rows: ReactNode[][]; onRow?: (i: number) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead><tr className="border-b border-line text-ink2">{head.map((h, i) => <th key={i} className="px-2 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} onClick={onRow ? () => onRow(i) : undefined}
              className={`border-b border-line/60 ${onRow ? "cursor-pointer hover:bg-stone-50" : ""}`}>
              {r.map((c, j) => <td key={j} className="num px-2 py-2 align-top">{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink2">
      {items.map((i) => (
        <span key={i.label} className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: i.color }} />{i.label}
        </span>
      ))}
    </div>
  );
}
