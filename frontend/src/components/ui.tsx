import { useEffect, useState, type ReactNode } from "react";
import { STATUS_COLOR, STATUS_LABEL } from "../theme";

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

export function Card({ title, subtitle, children, right, className = "" }: { title?: ReactNode; subtitle?: string; children: ReactNode; right?: ReactNode; className?: string }) {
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

export function Stat({ label, value, hint, help }: { label: string; value: ReactNode; hint?: ReactNode; help?: string }) {
  return (
    <div className="rounded-xl border border-line bg-panel px-5 py-4">
      <div className="text-xs text-ink2">{help ? <Term help={help}>{label}</Term> : label}</div>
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
      {STATUS_LABEL[status] ?? status.replace("_", " ")}
    </span>
  );
}

export function SimBanner({ simulated, what = "These numbers" }: { simulated: boolean; what?: string }) {
  if (!simulated) return null;
  return (
    <details className="group rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-xs text-amber-900">
      <summary className="cursor-pointer list-none">
        <b>Demo numbers.</b> {what} come from simulated AI models, not real ones. <span className="underline decoration-dotted group-open:hidden">What is real?</span>
      </summary>
      <p className="mt-1.5">The routing decisions, data access rules, confidence checks, escalation, budgets and scoring are the real NeuroRoute code.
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
    <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-xs text-red-900">
      <div className="flex flex-wrap items-center gap-2">
        <b>{what}.</b><span>{hint}</span>
        {onRetry && <button onClick={onRetry} className="ml-auto rounded border border-red-300 bg-white px-2 py-0.5 font-medium hover:bg-red-100">Try again</button>}
      </div>
      <details className="mt-1 text-[11px] text-red-800/80"><summary className="cursor-pointer">Technical detail</summary><code className="break-all">{error}</code></details>
    </div>
  );
}

/** A term with a plain-language explanation on hover or focus. */
export function Term({ children, help }: { children: ReactNode; help: string }) {
  return (
    <span tabIndex={0} title={help} aria-label={`${typeof children === "string" ? children : ""}: ${help}`}
      className="cursor-help underline decoration-dotted decoration-ink2/50 underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-s1/50">{children}</span>
  );
}

/** "Working on it" state with a short, plain explanation of what is happening. */
export function Thinking({ label = "Thinking…", detail = "Picking the smallest model that can answer, then checking the answer." }: { label?: string; detail?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 rounded-xl border border-line bg-panel px-4 py-3 text-xs text-ink2">
      <span className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-s1/30 border-t-s1" aria-hidden />
      <span><b className="text-ink">{label}</b> {detail}</span>
    </div>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: { label: string; href: string } }) {
  return (
    <div className="py-10 text-center text-sm text-ink2">
      <div>{children}</div>
      {action && <a href={action.href} className="mt-3 inline-block rounded-lg bg-s1 px-3 py-1.5 text-xs font-semibold text-white hover:opacity-90">{action.label}</a>}
    </div>
  );
}

export function Table({ head, rows, onRow }: { head: ReactNode[]; rows: ReactNode[][]; onRow?: (i: number) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead><tr className="border-b border-line text-ink2">{head.map((h, i) => <th key={i} className="px-2 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} onClick={onRow ? () => onRow(i) : undefined}
              tabIndex={onRow ? 0 : undefined} onKeyDown={onRow ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRow(i); } } : undefined}
              className={`border-b border-line/60 ${onRow ? "cursor-pointer outline-none hover:bg-stone-50 focus-visible:bg-sky-50" : ""}`}>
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
