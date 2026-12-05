// Building blocks for the HR app: data hooks, page header, forms, dialogs, server-side tables, toasts.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Icon, type IconName } from "../components/icons";
import { Badge, Button, Empty, Skeleton, type Tone } from "../components/ui";
import { ApiError, http, qs, type Me, type PageOf } from "./api";

// ---------------------------------------------------------------- session context
export const MeCtx = createContext<{ me: Me; reloadMe: () => void } | null>(null);
export function useMe() {
  const c = useContext(MeCtx);
  if (!c) throw new Error("useMe outside the HR app");
  const perms = new Set(c.me.permissions);
  return { ...c, can: (...p: string[]) => p.some((x) => perms.has(x)) };
}

// ---------------------------------------------------------------- data
export function useApi<T>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(!!path);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) { setLoading(false); return; }
    let alive = true;
    setLoading(true);
    http.get<T>(path).then((d) => { if (alive) { setData(d); setError(null); } })
      .catch((e) => { if (alive) setError(e instanceof ApiError ? e : new ApiError(0, String(e?.message ?? e))); })
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, tick, ...deps]);
  return { data, error, loading, reload: useCallback(() => setTick((t) => t + 1), []), setData };
}

/** Run an action with a busy flag; success and failure become toasts. Returns the result or undefined. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const run = useCallback(async <T,>(fn: () => Promise<T>, ok?: string): Promise<T | undefined> => {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast(ok, "good");
      return r;
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), "crit");
      return undefined;
    } finally { setBusy(false); }
  }, []);
  return { busy, run };
}

// ---------------------------------------------------------------- toasts
type ToastT = { id: number; text: string; tone: "good" | "crit" | "info" };
let toastSink: ((t: ToastT) => void) | null = null;
let nextId = 1;
export function toast(text: string, tone: ToastT["tone"] = "info") { toastSink?.({ id: nextId++, text, tone }); }
export function Toaster() {
  const [items, setItems] = useState<ToastT[]>([]);
  useEffect(() => {
    toastSink = (t) => {
      setItems((xs) => [...xs.slice(-3), t]);
      setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== t.id)), t.tone === "crit" ? 7000 : 3500);
    };
    return () => { toastSink = null; };
  }, []);
  return (
    <div aria-live="polite" className="fixed bottom-4 right-4 z-[60] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2">
      {items.map((t) => (
        <div key={t.id} role={t.tone === "crit" ? "alert" : "status"}
          className="nr-toast relative flex items-start gap-2.5 overflow-hidden rounded-lg border border-line bg-panel px-3 py-2.5 text-[13px] shadow-[var(--nr-shadow-lg)]">
          <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full ${t.tone === "crit" ? "bg-crit/15 text-crit" : t.tone === "good" ? "bg-good/15 text-good" : "bg-s1/15 text-s1"}`}>
            <Icon name={t.tone === "crit" ? "alert" : t.tone === "good" ? "check" : "info"} size={11} /></span>
          <span className="pt-px leading-snug text-ink">{t.text}</span>
          <button className="ml-auto text-ink3 hover:text-ink" aria-label="Dismiss" onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))}><Icon name="x" size={12} /></button>
          <span aria-hidden className={`nr-countdown absolute bottom-0 left-0 h-[2px] w-full origin-left ${t.tone === "crit" ? "bg-crit/60" : t.tone === "good" ? "bg-good/60" : "bg-s1/60"}`}
            style={{ animationDuration: t.tone === "crit" ? "7000ms" : "3500ms" }} />
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- layout
export function PageHeader({ title, sub, actions, sample }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; sample?: boolean }) {
  return (
    <div className="mb-4 flex flex-wrap items-start gap-3">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-[26px] font-semibold leading-tight tracking-[-0.025em] text-ink">{title}</h1>
          {sample && <SampleBadge />}
        </div>
        {sub && <p className="mt-1 max-w-3xl text-[14px] leading-relaxed text-ink2">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function SampleBadge({ title = "Fictional sample data generated for this demo. No real people or companies." }: { title?: string }) {
  return <Badge tone="warn" title={title}>Sample data</Badge>;
}

export function Tabs<T extends string>({ value, onChange, tabs }: { value: T; onChange: (v: T) => void; tabs: { key: T; label: ReactNode; count?: number }[] }) {
  return (
    <div role="tablist" className="mb-4 flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={`-mb-px flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-[13px] transition-colors ${value === t.key ? "border-s1 font-medium text-ink" : "border-transparent text-ink2 hover:text-ink"}`}>
          {t.label}{t.count != null && <span className="rounded bg-raised px-1.5 text-[11px] text-ink2">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Panel({ title, sub, right, children, pad = true, className = "" }: { title?: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; pad?: boolean; className?: string }) {
  return (
    <section className={`rounded-lg border border-line bg-panel ${className}`}>
      {(title || right) && (
        <header className="flex flex-wrap items-center gap-2 border-b border-line2 px-4 py-3">
          <div className="min-w-0 flex-1">
            {title && <h2 className="text-[14.5px] font-semibold tracking-[-0.01em] text-ink">{title}</h2>}
            {sub && <p className="mt-0.5 text-[12.5px] text-ink2">{sub}</p>}
          </div>
          {right}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Kpi({ label, value, hint, tone, icon, href }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "good" | "warn" | "crit"; icon?: IconName; href?: string }) {
  const body = (
    <>
      <div className="flex items-center gap-2">
        {icon && <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md border border-line2 bg-sunken text-ink2"><Icon name={icon} size={12} /></span>}
        <span className="min-w-0 truncate text-[12.5px] font-medium text-ink2">{label}</span>
        {href && <Icon name="chevron" size={11} className="ml-auto shrink-0 text-ink3 opacity-0 transition-opacity group-hover:opacity-100" />}
      </div>
      <div className={`num mt-2.5 text-[28px] font-semibold leading-none tracking-[-0.03em] ${tone === "good" ? "text-good" : tone === "warn" ? "text-warn" : tone === "crit" ? "text-crit" : "text-ink"}`}>{value}</div>
      {hint && <div className="mt-2 truncate text-[12px] text-ink2">{hint}</div>}
    </>
  );
  const cls = "group block min-w-0 rounded-xl border border-line bg-panel px-4 py-3.5";
  return href ? <a href={href} className={`${cls} transition-colors hover:border-line-hover hover:bg-raised/40`}>{body}</a> : <div className={cls}>{body}</div>;
}

// ---------------------------------------------------------------- status pills
const TONES: Record<string, Tone> = {
  active: "real", approved: "real", present: "real", locked: "real", completed: "real", done: "real", hired: "real", accepted: "real", open: "accent", published: "real", passed: "real", ok: "real", confirmed: "real",
  pending: "warn", pending_approval: "warn", calculated: "accent", draft: "neutral", probation: "accent", notice: "warn", submitted: "warn", in_progress: "accent", scheduled: "accent", half_day: "warn", late: "warn", self_review: "accent", manager_review: "accent", sent: "accent", interview: "accent", screening: "accent", offer: "accent", on_leave: "accent",
  rejected: "crit", cancelled: "neutral", absent: "crit", exited: "neutral", inactive: "neutral", declined: "crit", withdrawn: "neutral", failed: "crit", overdue: "crit", closed: "neutral", on_hold: "warn", low_confidence: "warn", error: "crit",
};
export const label = (s: string | null | undefined) => (s ? s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : "–");
export function Pill({ status, text }: { status: string; text?: string }) {
  return <Badge tone={TONES[status] ?? "neutral"}>{text ?? label(status)}</Badge>;
}

// ---------------------------------------------------------------- formatting
export const inr = (v: string | number | null | undefined, dp = 0) => {
  if (v == null || v === "") return "–";
  const n = typeof v === "string" ? Number(v) : v;
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: dp, maximumFractionDigits: dp })}`;
};
export const fmtDate = (d: string | null | undefined, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" }) =>
  d ? new Date(d.length === 10 ? `${d}T00:00:00` : d).toLocaleDateString("en-IN", opts) : "–";
export const fmtDateTime = (d: string | null | undefined) =>
  d ? new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(d) || d.length === 10 ? d : `${d}Z`).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
export const fmtTime = (d: string | null | undefined) => (d ? new Date(d).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "–");
export const days = (n: string | number) => { const x = Number(n); return `${x % 1 ? x.toFixed(1) : x} day${x === 1 ? "" : "s"}`; };
export const hours = (min: number) => `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, "0")}m`;
export const todayIso = () => new Date().toISOString().slice(0, 10);

export function Avatar({ name, size = 28 }: { name: string; size?: number }) {
  const ini = name.split(/\s+/).filter(Boolean).slice(0, 2).map((s) => s[0]).join("").toUpperCase();
  let h = 0; for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360;
  return (
    <span aria-hidden className="inline-flex shrink-0 items-center justify-center rounded-full font-semibold ring-1 ring-inset ring-black/5"
      style={{ width: size, height: size, fontSize: Math.max(9.5, size * 0.38), background: `hsl(${h} 60% 55% / 0.18)`, color: `hsl(${h} 50% 50%)` }}>{ini}</span>
  );
}

export function Person({ p, sub }: { p: { name: string; code?: string; designation?: string | null } | null | undefined; sub?: ReactNode }) {
  if (!p) return <span className="text-ink3">–</span>;
  return (
    <span className="flex min-w-0 items-center gap-2">
      <Avatar name={p.name} size={30} />
      <span className="min-w-0">
        <span className="block truncate text-[13px] font-medium text-ink">{p.name}</span>
        <span className="block truncate text-[11px] text-ink2">{sub ?? [p.code, p.designation].filter(Boolean).join(" · ")}</span>
      </span>
    </span>
  );
}

// ---------------------------------------------------------------- forms
export function Field({ label: l, hint, children, className = "", required }: { label: ReactNode; hint?: ReactNode; children: ReactNode; className?: string; required?: boolean }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-xs font-medium text-ink2">{l}{required && <span className="text-crit"> *</span>}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-ink3">{hint}</span>}
    </label>
  );
}
type InputProps = React.InputHTMLAttributes<HTMLInputElement>;
export const Input = (p: InputProps) => <input {...p} className={`nr-input h-9 w-full px-2.5 text-[13px] ${p.className ?? ""}`} />;
export const TextArea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea rows={3} {...p} className={`nr-input w-full px-2.5 py-2 text-[13px] ${p.className ?? ""}`} />;
export function Select({ value, onChange, options, placeholder, className = "", ...rest }: {
  value: string | number | null | undefined; onChange: (v: string) => void; options: { value: string | number; label: string }[]; placeholder?: string; className?: string;
} & Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange">) {
  return (
    <select {...rest} value={value ?? ""} onChange={(e) => onChange(e.target.value)} className={`nr-input h-9 w-full px-2 text-[13px] ${className}`}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}
export function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode }) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-2 text-[13px] text-ink">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4 accent-[var(--color-s1)]" />{children}
    </label>
  );
}

/** Small state helper for forms: f.v.name, f.set("name", value), f.bind("name") for inputs. */
export function useFormState<T extends Record<string, unknown>>(init: T) {
  const [v, setV] = useState<T>(init);
  const set = <K extends keyof T>(k: K, val: T[K]) => setV((s) => ({ ...s, [k]: val }));
  const bind = (k: keyof T) => ({ value: (v[k] ?? "") as string, onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => set(k, e.target.value as T[keyof T]) });
  return { v, set, bind, reset: () => setV(init), setAll: setV };
}

// ---------------------------------------------------------------- dialogs
export function Modal({ open, onClose, title, sub, children, footer, wide }: { open: boolean; onClose: () => void; title: ReactNode; sub?: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    const t = setTimeout(() => ref.current?.querySelector<HTMLElement>("input, select, textarea, button:not([aria-label='Close'])")?.focus(), 30);
    const on = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", on);
    return () => { clearTimeout(t); window.removeEventListener("keydown", on); prev?.focus?.(); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4 sm:items-center" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} role="dialog" aria-modal="true" className={`nr-rise w-full ${wide ? "max-w-3xl" : "max-w-lg"} rounded-lg border border-line bg-panel shadow-[var(--nr-shadow-lg)]`}>
        <header className="flex items-start gap-3 border-b border-line2 px-5 py-3.5">
          <div className="min-w-0 flex-1"><h2 className="text-[15px] font-semibold text-ink">{title}</h2>{sub && <p className="mt-0.5 text-[12.5px] text-ink2">{sub}</p>}</div>
          <button aria-label="Close" onClick={onClose} className="rounded p-1 text-ink2 hover:bg-raised hover:text-ink"><Icon name="x" /></button>
        </header>
        <div className="max-h-[70vh] overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-line2 px-5 py-3">{footer}</footer>}
      </div>
    </div>
  );
}

export function Drawer({ open, onClose, title, sub, children, footer }: { open: boolean; onClose: () => void; title: ReactNode; sub?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const on = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <aside role="dialog" aria-modal="true" className="nr-fade flex h-full w-full max-w-2xl flex-col border-l border-line bg-panel shadow-[var(--nr-shadow-lg)]">
        <header className="flex items-start gap-3 border-b border-line2 px-5 py-3.5">
          <div className="min-w-0 flex-1"><h2 className="text-[15px] font-semibold text-ink">{title}</h2>{sub && <div className="mt-0.5 text-xs text-ink2">{sub}</div>}</div>
          <button aria-label="Close" onClick={onClose} className="rounded p-1 text-ink2 hover:bg-raised hover:text-ink"><Icon name="x" /></button>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-line2 px-5 py-3">{footer}</footer>}
      </aside>
    </div>
  );
}

/** A button that asks before doing something consequential. */
export function ConfirmButton({ children, title, body, onConfirm, kind = "secondary", icon, disabled, confirmLabel = "Confirm", withNote }: {
  children: ReactNode; title: string; body?: ReactNode; onConfirm: (note: string) => Promise<unknown> | void; kind?: "primary" | "secondary" | "ghost"; icon?: IconName; disabled?: boolean; confirmLabel?: string; withNote?: string;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <>
      <Button kind={kind} icon={icon} disabled={disabled} onClick={() => setOpen(true)}>{children}</Button>
      <Modal open={open} onClose={() => setOpen(false)} title={title}
        footer={<>
          <Button kind="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          <Button kind="primary" disabled={busy} onClick={async () => { setBusy(true); try { await onConfirm(note); setOpen(false); setNote(""); } finally { setBusy(false); } }}>{confirmLabel}</Button>
        </>}>
        {body && <div className="text-[13px] text-ink2">{body}</div>}
        {withNote && <Field label={withNote} className="mt-3"><TextArea value={note} onChange={(e) => setNote(e.target.value)} /></Field>}
      </Modal>
    </>
  );
}

// ---------------------------------------------------------------- errors & states
export function ErrorState({ error, onRetry }: { error: ApiError | Error | null; onRetry?: () => void }) {
  if (!error) return null;
  const status = (error as ApiError).status ?? 0;
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 rounded-md border border-crit/35 bg-crit/[0.06] px-3 py-2.5 text-[13px] text-crit-ink2">
      <Icon name={status === 403 ? "lock" : "alert"} size={14} className="text-crit" />
      <span>{status === 403 ? "You don't have access to this." : status === 0 ? "The server isn't reachable. Check your connection." : error.message}</span>
      {onRetry && status !== 403 && <button onClick={onRetry} className="ml-auto rounded border border-crit/40 px-2 py-0.5 text-xs font-medium text-ink hover:bg-crit/10">Try again</button>}
    </div>
  );
}
export function Loading({ rows = 5 }: { rows?: number }) {
  return <div className="space-y-2.5 p-4" role="status" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <Skeleton key={i} h={14} w={`${95 - i * 9}%`} />)}</div>;
}

// ---------------------------------------------------------------- server-side data table
export type Col<T> = { key: string; label: ReactNode; render: (row: T) => ReactNode; sort?: string; align?: "r"; className?: string };

/** A paginated, searchable, sortable table backed by an /api/v1 list endpoint that returns {items,total,page,page_size}. */
export function DataTable<T>({ path, params = {}, columns, onRow, searchPlaceholder = "Search", toolbar, empty = "Nothing here yet.", pageSize = 25, reloadKey, rowKey }: {
  path: string; params?: Record<string, string | number | boolean | null | undefined>; columns: Col<T>[]; onRow?: (row: T) => void;
  searchPlaceholder?: string | null; toolbar?: ReactNode; empty?: ReactNode; pageSize?: number; reloadKey?: unknown; rowKey?: (row: T) => string | number;
}) {
  const [q, setQ] = useState(""); const [dq, setDq] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<string | null>(null);
  useEffect(() => { const t = setTimeout(() => { setDq(q); setPage(1); }, 250); return () => clearTimeout(t); }, [q]);
  const pkey = JSON.stringify(params);
  useEffect(() => { setPage(1); }, [pkey]);
  const url = `${path}${qs({ ...params, q: dq, page, page_size: pageSize, sort })}`;
  const { data, error, loading, reload } = useApi<PageOf<T>>(url, [reloadKey]);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-panel">
      {(searchPlaceholder !== null || toolbar) && (
        <div className="flex flex-wrap items-center gap-2 border-b border-line2 px-3 py-2.5">
          {searchPlaceholder !== null && (
            <div className="relative w-full sm:w-72">
              <Icon name="search" size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink3" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={searchPlaceholder} aria-label={searchPlaceholder}
                className="nr-input h-8 w-full pl-8 pr-7 text-[13px]" />
              {q && <button type="button" onClick={() => setQ("")} aria-label="Clear search" className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-ink3 hover:text-ink"><Icon name="x" size={11} /></button>}
            </div>
          )}
          {data && <span className="num text-[12px] text-ink3">{data.total.toLocaleString("en-IN")} {data.total === 1 ? "result" : "results"}</span>}
          {toolbar}
        </div>
      )}
      {error ? <div className="p-3"><ErrorState error={error} onRetry={reload} /></div> : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-line bg-sunken/70 text-[11px] uppercase tracking-[0.05em] text-ink3">
                {columns.map((c) => {
                  const active = sort === c.sort || sort === `-${c.sort}`;
                  return (
                    <th key={c.key} scope="col" className={`whitespace-nowrap px-4 py-2.5 font-medium ${c.align === "r" ? "text-right" : ""}`}
                      aria-sort={active ? (sort!.startsWith("-") ? "descending" : "ascending") : undefined}>
                      {c.sort ? (
                        <button className={`inline-flex items-center gap-1 uppercase tracking-[inherit] hover:text-ink ${active ? "text-ink" : ""}`}
                          onClick={() => setSort(sort === c.sort ? `-${c.sort}` : sort === `-${c.sort}` ? null : c.sort!)}>
                          {c.label}<span className="text-[10px] text-ink3">{active ? (sort!.startsWith("-") ? "▼" : "▲") : "↕"}</span>
                        </button>
                      ) : c.label}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {loading && !data ? (
                Array.from({ length: 6 }, (_, i) => <tr key={i} className="border-b border-line2">{columns.map((c, j) => <td key={c.key} className="px-4 py-3.5">{j === 0
                  ? <span className="flex items-center gap-2"><Skeleton h={28} w={28} className="!rounded-full" /><Skeleton h={12} w="60%" /></span> : <Skeleton h={12} w="70%" />}</td>)}</tr>)
              ) : data && data.items.length === 0 ? (
                <tr><td colSpan={columns.length}><Empty>{dq ? `No results for “${dq}”.` : empty}</Empty></td></tr>
              ) : data?.items.map((row, i) => (
                <tr key={rowKey ? rowKey(row) : i} onClick={onRow ? () => onRow(row) : undefined} tabIndex={onRow ? 0 : undefined}
                  onKeyDown={onRow ? (e) => { if (e.key === "Enter") onRow(row); } : undefined}
                  className={`border-b border-line2 transition-colors last:border-0 ${onRow ? "cursor-pointer outline-none hover:bg-raised/60 focus-visible:bg-raised" : ""} ${loading ? "opacity-60" : ""}`}>
                  {columns.map((c) => <td key={c.key} className={`num px-4 py-3 align-middle ${c.align === "r" ? "text-right" : ""} ${c.className ?? ""}`}>{c.render(row)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && data.total > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line2 px-4 py-2.5 text-xs text-ink2">
          <span className="num">Showing <span className="text-ink">{(data.page - 1) * data.page_size + 1}–{Math.min(data.total, data.page * data.page_size)}</span> of <span className="text-ink">{data.total}</span></span>
          {pages > 1 && <Pager page={page} pages={pages} onPage={setPage} />}
        </div>
      )}
    </div>
  );
}

/** Previous, numbered pages around the current one (with gaps), next. */
function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (p: number) => void }) {
  const nums = Array.from(new Set([1, page - 1, page, page + 1, pages])).filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const btn = "grid h-7 min-w-7 place-items-center rounded-md px-1.5 text-[12px] transition-colors disabled:opacity-40";
  return (
    <nav aria-label="Pages" className="ml-auto flex items-center gap-1">
      <button type="button" className={`${btn} text-ink2 hover:bg-raised hover:text-ink`} disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><Icon name="chevron" size={12} className="rotate-180" /></button>
      {nums.map((n, i) => (
        <span key={n} className="flex items-center gap-1">
          {i > 0 && n - nums[i - 1] > 1 && <span className="px-0.5 text-ink3">…</span>}
          <button type="button" onClick={() => onPage(n)} aria-current={n === page ? "page" : undefined}
            className={`${btn} num ${n === page ? "border border-line bg-raised font-medium text-ink" : "text-ink2 hover:bg-raised hover:text-ink"}`}>{n}</button>
        </span>
      ))}
      <button type="button" className={`${btn} text-ink2 hover:bg-raised hover:text-ink`} disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page"><Icon name="chevron" size={12} /></button>
    </nav>
  );
}

/** A plain (client-side) table for short lists that aren't paginated by the server. */
export function SimpleTable<T>({ rows, columns, onRow, empty = "Nothing here yet.", rowKey }: { rows: T[]; columns: Col<T>[]; onRow?: (r: T) => void; empty?: ReactNode; rowKey?: (r: T) => string | number }) {
  if (!rows.length) return <Empty>{empty}</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-[13px]">
        <thead><tr className="border-b border-line text-[11px] uppercase tracking-[0.05em] text-ink3">{columns.map((c) => <th key={c.key} className={`whitespace-nowrap px-3 py-2.5 font-medium ${c.align === "r" ? "text-right" : ""}`}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey ? rowKey(r) : i} onClick={onRow ? () => onRow(r) : undefined} tabIndex={onRow ? 0 : undefined}
              onKeyDown={onRow ? (e) => { if (e.key === "Enter") onRow(r); } : undefined}
              className={`border-b border-line2 transition-colors last:border-0 ${onRow ? "cursor-pointer outline-none hover:bg-raised/60 focus-visible:bg-raised" : ""}`}>
              {columns.map((c) => <td key={c.key} className={`num px-3 py-3 ${c.align === "r" ? "text-right" : ""} ${c.className ?? ""}`}>{c.render(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function KVList({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(110px,max-content)_1fr] gap-x-4 gap-y-2 text-[13px]">
      {rows.map(([k, v], i) => <div key={i} className="contents"><dt className="text-ink2">{k}</dt><dd className="min-w-0 break-words text-ink">{v ?? "–"}</dd></div>)}
    </dl>
  );
}

/** Advisory label shown under every AI output. */
export function AiNote({ text, simulated }: { text?: string; simulated?: boolean }) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-ink2">
      <Badge tone="accent"><Icon name="sparkle" size={11} />AI · advisory</Badge>
      {simulated && <Badge tone="sim" title="The AI engine is running in demo mode with simulated models">Demo mode: simulated AI</Badge>}
      <span>{text ?? "Check the source before acting. Decisions stay with authorised people."}</span>
    </div>
  );
}

export function downloadUrl(path: string) {
  const a = document.createElement("a"); a.href = path; a.rel = "noopener"; document.body.appendChild(a); a.click(); a.remove();
}
