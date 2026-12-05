// KPI tiles for the HR dashboard: a trend chart with range tabs and callouts, number tiles with
// deltas and sparklines, a goal ring and gauges. Plain SVG (no chart library) so the tiles stay light
// and size to their box. Colours come from theme tokens; numbers always come from the dashboard API.
import { useId, type ReactNode } from "react";

const GOOD = "var(--color-good)", CRIT = "var(--color-crit)", ACCENT = "var(--color-s1)";

export function Tile({ title, right, children, className = "", href }: { title: ReactNode; right?: ReactNode; children: ReactNode; className?: string; href?: string }) {
  return (
    <section className={`flex min-w-0 flex-col rounded-lg border border-line bg-panel px-4 pb-3 pt-3 ${className}`}>
      <header className="mb-1 flex items-center gap-2">
        <h2 className="min-w-0 flex-1 truncate text-[13.5px] font-semibold tracking-[-0.01em] text-s1-ink">
          {href ? <a href={href} className="hover:underline">{title}</a> : title}
        </h2>
        {right}
      </header>
      {children}
    </section>
  );
}

export function RangeTabs<T extends string>({ value, options, onChange, label }: { value: T; options: { key: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-0.5 text-[12px]">
      {options.map((o) => (
        <button key={o.key} role="tab" aria-selected={value === o.key} onClick={() => onChange(o.key)}
          className={`border-b-2 px-2.5 py-1 transition-colors ${value === o.key ? "border-s1 font-medium text-ink" : "border-transparent text-ink2 hover:text-ink"}`}>{o.label}</button>
      ))}
    </div>
  );
}

/** Area sparkline; the last point is ringed. Tone follows the direction of the change. */
export function Spark({ values, color = ACCENT, height = 44, className = "" }: { values: number[]; color?: string; height?: number; className?: string }) {
  const id = useId().replace(/:/g, "");
  if (values.length < 2) return <div style={{ height }} />;
  const W = 200, H = height, pad = 4;
  const lo = Math.min(...values), hi = Math.max(...values), span = hi - lo || 1;
  const pts = values.map((v, i) => [pad + (i * (W - 2 * pad)) / (values.length - 1), pad + (1 - (v - lo) / span) * (H - 2 * pad)] as const);
  const line = pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const [lx, ly] = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className={`block w-full ${className}`} style={{ height }} aria-hidden>
      <defs><linearGradient id={`sp${id}`} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={color} stopOpacity="0.22" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
      <polygon points={`${pad},${H} ${line} ${W - pad},${H}`} fill={`url(#sp${id})`} />
      <polyline points={line} fill="none" stroke={color} strokeWidth={1.6} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      <circle cx={lx} cy={ly} r={3.2} fill="var(--color-panel)" stroke={color} strokeWidth={1.4} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** Up/down/flat triangle. `goodWhenUp` decides the colour (attrition going up is bad). */
export function Trend({ delta, goodWhenUp = true, size = 40 }: { delta: number; goodWhenUp?: boolean; size?: number }) {
  if (!delta) return <span aria-label="no change" className="inline-block shrink-0 rounded-sm bg-raised" style={{ width: size * 0.7, height: 4 }} />;
  const up = delta > 0, good = up === goodWhenUp;
  return (
    <svg width={size} height={size * 0.85} viewBox="0 0 40 34" className="shrink-0" role="img" aria-label={up ? "up" : "down"}>
      <path d={up ? "M20 2 L38 32 L2 32 Z" : "M2 2 L38 2 L20 32 Z"} fill={good ? GOOD : CRIT} />
    </svg>
  );
}
export const toneOf = (delta: number, goodWhenUp = true) => (!delta ? "var(--color-ink3)" : (delta > 0) === goodWhenUp ? GOOD : CRIT);
export const signed = (n: number, fmt: (x: number) => string = (x) => String(x)) => `${n > 0 ? "+" : n < 0 ? "−" : "±"}${fmt(Math.abs(n))}`;

/** Big number with a triangle, a delta line and a sparkline beside it. */
export function StatTile({ title, value, delta, deltaText, series, goodWhenUp = true, href, note }: {
  title: string; value: ReactNode; delta: number; deltaText: ReactNode; series: number[]; goodWhenUp?: boolean; href?: string; note?: ReactNode;
}) {
  return (
    <Tile title={title} href={href}>
      <div className="flex items-center gap-3">
        <Trend delta={delta} goodWhenUp={goodWhenUp} size={34} />
        <div className="min-w-0 shrink-0">
          <div className="num text-[30px] font-semibold leading-none tracking-[-0.03em] text-ink">{value}</div>
          <div className="num mt-1 text-[12px] text-ink2">{deltaText}</div>
        </div>
        <Spark values={series} color={toneOf(delta, goodWhenUp)} className="min-w-[80px] flex-1" />
      </div>
      {note && <div className="mt-1.5 truncate text-[11.5px] text-ink3">{note}</div>}
    </Tile>
  );
}

/** Centered big number over a full-width sparkline, with optional range tabs. */
export function CenterTile<T extends string>({ title, kicker, value, sub, series, color = ACCENT, tabs, href, footer }: {
  title: string; kicker?: string; value: ReactNode; sub?: ReactNode; series?: number[]; color?: string; href?: string; footer?: ReactNode;
  tabs?: { value: T; options: { key: T; label: string }[]; onChange: (v: T) => void };
}) {
  return (
    <Tile title={title} href={href}>
      {tabs && <RangeTabs label={`${title} range`} {...tabs} />}
      <div className="mt-3 text-center">
        {kicker && <div className="text-[11px] text-ink3">{kicker}</div>}
        <div className="num text-[36px] font-semibold leading-none tracking-[-0.035em] text-ink">{value}</div>
        {sub && <div className="num mt-1.5 text-[12px] text-ink2">{sub}</div>}
      </div>
      {series ? <Spark values={series} color={color} height={52} className="mt-auto pt-3" /> : <div className="mt-auto pt-3">{footer}</div>}
    </Tile>
  );
}

/** Line chart with range tabs, a dashed comparison line, and peak / low / last value callouts. */
export function TrendChart({ points, compare, fmt = (v) => String(v), height = 230, compareLabel, valueLabel }: {
  points: { label: string; value: number }[]; compare?: number[]; fmt?: (v: number) => string; height?: number; compareLabel?: string; valueLabel: string;
}) {
  const id = useId().replace(/:/g, "");
  if (points.length < 2) return <p className="py-10 text-center text-[13px] text-ink2">Not enough history yet.</p>;
  const W = 640, H = height, L = 40, R = 14, T = 46, B = 26;
  const vals = points.map((p) => p.value);
  const all = compare ? [...vals, ...compare] : vals;
  const lo0 = Math.min(...all), hi0 = Math.max(...all);
  const padv = (hi0 - lo0) * 0.15 || 1;
  const lo = Math.max(0, lo0 - padv), hi = hi0 + padv;
  const x = (i: number) => L + (i * (W - L - R)) / (points.length - 1);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const line = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const iMax = vals.indexOf(Math.max(...vals)), iMin = vals.indexOf(Math.min(...vals)), iLast = vals.length - 1;
  const ticks = [0, 1, 2, 3].map((k) => lo + ((hi - lo) * k) / 3);
  const labelEvery = Math.max(1, Math.ceil(points.length / 6));
  const callout = (i: number, above: boolean) => {
    const cx = Math.min(Math.max(x(i), L + 22), W - R - 22), cy = y(vals[i]) + (above ? -14 : 16);
    const t = fmt(vals[i]); const w = t.length * 6.4 + 10;
    return (
      <g key={`c${i}${above}`}>
        <rect x={cx - w / 2} y={cy - 9} width={w} height={16} rx={3} fill="var(--color-panel)" stroke="var(--color-line)" />
        <text x={cx} y={cy + 3} textAnchor="middle" fontSize={10.5} fill="var(--color-ink)" className="num">{t}</text>
      </g>
    );
  };
  return (
    <div className="relative">
      <div className="pointer-events-none absolute left-[52px] top-0 leading-tight">
        <div className="text-[11.5px] text-ink2">last value</div>
        <div className="num text-[20px] font-semibold tracking-[-0.02em] text-ink">{fmt(vals[iLast])}</div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img"
        aria-label={`${valueLabel}: ${points[0].label} ${fmt(vals[0])}, peak ${fmt(vals[iMax])} in ${points[iMax].label}, last ${fmt(vals[iLast])} in ${points[iLast].label}`}>
        <defs><linearGradient id={`tc${id}`} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={ACCENT} stopOpacity="0.18" /><stop offset="1" stopColor={ACCENT} stopOpacity="0" /></linearGradient></defs>
        {ticks.map((t, k) => (
          <g key={k}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--color-grid)" />
            <text x={L - 6} y={y(t) + 3} textAnchor="end" fontSize={10} fill="var(--color-ink3)" className="num">{fmt(Math.round(t))}</text></g>
        ))}
        {compare && compare.length === vals.length && (
          <polyline points={compare.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ")} fill="none" stroke="var(--color-mute)" strokeWidth={1.3} strokeDasharray="4 4" />
        )}
        <polygon points={`${x(0)},${H - B} ${line} ${x(iLast)},${H - B}`} fill={`url(#tc${id})`} />
        <polyline points={line} fill="none" stroke={ACCENT} strokeWidth={2} strokeLinejoin="round" />
        <circle cx={x(iLast)} cy={y(vals[iLast])} r={5} fill="var(--color-panel)" stroke={ACCENT} strokeWidth={2} />
        {iMax !== iLast && callout(iMax, true)}
        {iMin !== iLast && iMin !== iMax && callout(iMin, false)}
        {callout(iLast, true)}
        {points.map((p, i) => ((i % labelEvery === 0 && iLast - i >= Math.max(2, labelEvery / 2)) || i === iLast) && (
          <text key={i} x={x(i)} y={H - 8} textAnchor={i === 0 ? "start" : i === iLast ? "end" : "middle"} fontSize={10.5} fill="var(--color-ink2)">{p.label}</text>
        ))}
      </svg>
      <div className="mt-1 flex flex-wrap gap-4 text-[11.5px] text-ink2">
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-s1" />{valueLabel}</span>
        {compare && compareLabel && <span className="flex items-center gap-1.5"><span className="w-4 border-t border-dashed border-mute" />{compareLabel}</span>}
      </div>
    </div>
  );
}

/** Goal ring: share done in the accent colour, the rest pale, value in the middle. */
export function Donut({ share, label, sub }: { share: number; label: string; sub?: string }) {
  const s = Math.max(0, Math.min(1, share));
  const r = 54, c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 160 160" className="mx-auto block h-[170px] w-[170px]" role="img" aria-label={`${label}${sub ? `, ${sub}` : ""}`}>
      <circle cx={80} cy={80} r={r} fill="none" stroke={`color-mix(in srgb, ${ACCENT} 22%, transparent)`} strokeWidth={22} />
      <circle cx={80} cy={80} r={r} fill="none" stroke={ACCENT} strokeWidth={22} strokeDasharray={`${c * s} ${c}`} transform="rotate(-90 80 80)" />
      <circle cx={80} cy={80} r={r + 16} fill="none" stroke={GOOD} strokeWidth={3} strokeDasharray={`${2 * Math.PI * (r + 16) * s} 999`} transform="rotate(-90 80 80)" strokeLinecap="round" />
      <text x={80} y={84} textAnchor="middle" fontSize={28} fontWeight={600} fill="var(--color-ink)" className="num" letterSpacing="-0.03em">{label}</text>
      {sub && <text x={80} y={102} textAnchor="middle" fontSize={10.5} fill="var(--color-ink2)">{sub}</text>}
    </svg>
  );
}

/** Half-circle gauge from 0 to `max`, with an optional target tick and a needle at `value`. */
export function Gauge({ value, max, target, fmt = (v) => String(v), label }: { value: number; max: number; target?: number; fmt?: (v: number) => string; label: string }) {
  const cx = 110, cy = 112, r = 84, w = 30;
  const ang = (v: number) => Math.PI * (1 - Math.max(0, Math.min(1, v / (max || 1))));
  const pt = (a: number, rr: number) => [cx + rr * Math.cos(a), cy - rr * Math.sin(a)] as const;
  const arc = (a0: number, a1: number, rr: number) => { const [x0, y0] = pt(a0, rr), [x1, y1] = pt(a1, rr); return `M ${x0} ${y0} A ${rr} ${rr} 0 0 1 ${x1} ${y1}`; };
  const a = ang(value), [nx, ny] = pt(a, r - 6);
  return (
    <svg viewBox="0 0 220 130" className="mx-auto block w-full max-w-[280px]" role="img" aria-label={`${label}: ${fmt(value)} of ${fmt(max)}${target != null ? `, target ${fmt(target)}` : ""}`}>
      <path d={arc(Math.PI, 0, r)} fill="none" stroke={`color-mix(in srgb, ${ACCENT} 22%, transparent)`} strokeWidth={w} />
      {value > 0 && <path d={arc(Math.PI, a, r)} fill="none" stroke={ACCENT} strokeWidth={w} />}
      {target != null && (() => { const t = ang(target); const [x0, y0] = pt(t, r - w / 2 - 4), [x1, y1] = pt(t, r + w / 2 + 4); return <line x1={x0} y1={y0} x2={x1} y2={y1} stroke="var(--color-ink)" strokeWidth={2.5} />; })()}
      <line x1={cx} y1={cy} x2={nx} y2={ny} stroke="var(--color-ink)" strokeWidth={4} strokeLinecap="round" />
      <circle cx={cx} cy={cy} r={9} fill="var(--color-panel)" stroke="var(--color-ink)" strokeWidth={2} />
      <text x={cx - r - w / 2} y={cy + 14} fontSize={10} fill="var(--color-ink3)">0</text>
      <text x={cx + r + w / 2} y={cy + 14} fontSize={10} fill="var(--color-ink3)" textAnchor="end">{fmt(max)}</text>
    </svg>
  );
}
