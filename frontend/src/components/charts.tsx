import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import type { ReactNode } from "react";
import { ACCENT, GRID, INK2, INK3, LINE, SERIES } from "../theme";

const axis = { tick: { fontSize: 11, fill: INK3 }, stroke: LINE, tickLine: false };
// Bars grow and lines draw from their baseline once, so a reader sees magnitude and direction; skipped for reduced motion.
const reduce = typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const anim = { isAnimationActive: !reduce, animationDuration: 550, animationEasing: "ease-out" as const };
const cursor = { fill: "var(--nr-cursor)" };
const inkText = (v: ReactNode) => <span style={{ color: INK2, fontSize: 11 }}>{v}</span>;
const keepOrder = (labels: string[]) => (item: { value?: unknown }) => labels.indexOf(String(item.value));
const legendStyle = { fontSize: 11, paddingTop: 6 };

/** Horizontal bars, one colour per entity (colour follows the entity, not its rank). */
export function HBars({ data, fmt = (v: number) => String(v), height, labelWidth = 150 }: { data: { name: string; value: number; color?: string }[]; fmt?: (v: number) => string; height?: number; labelWidth?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(96, data.length * 30 + 28)}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 64, top: 2, bottom: 2 }}>
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" {...axis} tickFormatter={fmt} />
        <YAxis type="category" dataKey="name" width={labelWidth} {...axis} tick={{ fontSize: 11, fill: INK2 }} />
        <Tooltip formatter={(v) => fmt(Number(v))} cursor={cursor} />
        <Bar dataKey="value" radius={[0, 2, 2, 0]} barSize={12} {...anim} label={{ position: "right", fontSize: 11, fill: INK2, formatter: (v: unknown) => fmt(Number(v)) }}>
          {data.map((d, i) => <Cell key={i} fill={d.color ?? SERIES[0]} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Grouped vertical bars: categories on x, one bar per series. */
export function GroupedBars({ data, series, fmt = (v: number) => String(v), height = 240, domain }: {
  data: Record<string, string | number>[]; series: { key: string; label: string; color: string }[]; fmt?: (v: number) => string; height?: number; domain?: [number, number];
}) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: -8, right: 8, top: 6 }} barGap={2}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="name" {...axis} tick={{ fontSize: 11, fill: INK2 }} />
        <YAxis {...axis} tickFormatter={fmt} domain={domain} width={52} />
        <Tooltip formatter={(v) => fmt(Number(v))} cursor={cursor} />
        <Legend wrapperStyle={legendStyle} iconType="square" iconSize={8} formatter={inkText} itemSorter={keepOrder(series.map((s) => s.label))} />
        {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color} radius={[2, 2, 0, 0]} maxBarSize={28} {...anim} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Stacked 100% horizontal bars: one row per group, segments per entity. */
export function StackedShare({ data, series, height, labelWidth = 130 }: { data: Record<string, string | number>[]; series: { key: string; label: string; color: string }[]; height?: number; labelWidth?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height ?? data.length * 36 + 56}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 8 }} stackOffset="expand">
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" {...axis} tickFormatter={(v) => `${Math.round(v * 100)}%`} />
        <YAxis type="category" dataKey="name" width={labelWidth} {...axis} tick={{ fontSize: 11, fill: INK2 }} />
        <Tooltip formatter={(v, n, p) => {
          const row = p.payload as Record<string, number>;
          const tot = series.reduce((a, s) => a + (Number(row[s.key]) || 0), 0) || 1;
          return [`${((Number(v) / tot) * 100).toFixed(1)}%`, n];
        }} cursor={cursor} />
        <Legend wrapperStyle={legendStyle} iconType="square" iconSize={8} formatter={inkText} itemSorter={keepOrder(series.map((s) => s.label))} />
        {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.label} stackId="a" {...anim} fill={s.color} stroke="var(--color-panel)" strokeWidth={1} barSize={16} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** One measure over request order. One axis only. */
export function SeriesLine({ data, dataKey, color, fmt = (v: number) => String(v), label, height = 180, xKey = "i" }: { data: Record<string, unknown>[]; dataKey: string; color: string; fmt?: (v: number) => string; label: string; height?: number; xKey?: string }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data.map((d, i) => ({ ...d, i: i + 1 }))} margin={{ left: -8, right: 8, top: 6 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey={xKey} {...axis} minTickGap={24} />
        <YAxis {...axis} tickFormatter={fmt} width={52} />
        <Tooltip formatter={(v) => [fmt(Number(v)), label]} labelFormatter={(l) => (xKey === "i" ? `Request ${l}` : String(l))} />
        <Line type="linear" dataKey={dataKey} stroke={color} strokeWidth={1.5} dot={false} activeDot={{ r: 3 }} {...anim} connectNulls />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Per-request values as faint points with a rolling median and rolling 95th percentile. */
export function BandSeries({ data, color = ACCENT, fmt = (v: number) => String(v), height = 200, window = 15, unit }: {
  data: number[]; color?: string; fmt?: (v: number) => string; height?: number; window?: number; unit: string;
}) {
  const q = (arr: number[], p: number) => { const s = [...arr].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(p * (s.length - 1)))]; };
  const rows = data.map((v, i) => {
    const w = data.slice(Math.max(0, i - window + 1), i + 1);
    return { i: i + 1, v, p50: q(w, 0.5), p95: q(w, 0.95) };
  });
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ left: -8, right: 8, top: 6 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="i" type="number" domain={[1, Math.max(rows.length, 2)]} {...axis} minTickGap={24} />
        <YAxis {...axis} tickFormatter={fmt} width={52} />
        <ZAxis range={[10, 10]} />
        <Tooltip formatter={(v, n) => [fmt(Number(v)), n]} labelFormatter={(l) => `Request ${l}`} />
        <Legend wrapperStyle={legendStyle} iconSize={8} formatter={inkText} />
        <Scatter dataKey="v" name={unit} fill={INK3} fillOpacity={0.45} {...anim} />
        <Line dataKey="p50" name={`rolling median (last ${window})`} stroke={color} strokeWidth={1.5} dot={false} {...anim} />
        <Line dataKey="p95" name={`rolling slowest 5% (last ${window})`} stroke={color} strokeOpacity={0.55} strokeDasharray="3 3" strokeWidth={1.25} dot={false} {...anim} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

/** Stacked bars over request buckets: which model gave the final answer, over time. */
export function StackedColumns({ data, series, height = 180 }: { data: Record<string, string | number>[]; series: { key: string; label: string; color: string }[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: -8, right: 8, top: 6 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="name" {...axis} minTickGap={16} />
        <YAxis {...axis} allowDecimals={false} width={40} />
        <Tooltip cursor={cursor} />
        <Legend wrapperStyle={legendStyle} iconType="square" iconSize={8} formatter={inkText} itemSorter={keepOrder(series.map((s) => s.label))} />
        {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.label} stackId="a" fill={s.color} {...anim} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Reliability diagram: stated confidence vs observed accuracy, with the diagonal. */
export function Reliability({ bins, color }: { bins: { confidence: number; accuracy: number; n: number }[]; color: string }) {
  const data = bins.map((b) => ({ x: +b.confidence.toFixed(3), acc: b.accuracy, n: b.n }));
  return (
    <ResponsiveContainer width="100%" height={240}>
      <LineChart data={data} margin={{ left: -8, right: 12, top: 6, bottom: 8 }}>
        <CartesianGrid stroke={GRID} />
        <XAxis dataKey="x" type="number" domain={[0, 1]} {...axis} label={{ value: "stated confidence", position: "insideBottom", offset: -4, fontSize: 10, fill: INK3 }} />
        <YAxis domain={[0, 1]} {...axis} width={40} />
        <Tooltip formatter={(v, name, p) => [`${(Number(v) * 100).toFixed(0)}% (n=${p.payload.n})`, name]} labelFormatter={(l) => `Stated ${Number(l).toFixed(2)}`} />
        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--color-mute)" strokeDasharray="4 4" ifOverflow="extendDomain" />
        <Line dataKey="acc" name="observed accuracy" type="linear" stroke={color} strokeWidth={1.5} dot={{ r: 3, fill: color, strokeWidth: 0 }} {...anim} />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Cost vs task success, one point per variant. */
export function CostQuality({ points }: { points: { name: string; cost: number; success: number; color: string }[] }) {
  return (
    <ResponsiveContainer width="100%" height={230}>
      <ComposedChart margin={{ left: -4, right: 16, top: 10, bottom: 12 }}>
        <CartesianGrid stroke={GRID} />
        <XAxis dataKey="cost" type="number" {...axis} tickFormatter={(v) => `$${Number(v).toFixed(2)}`} label={{ value: "cost per 1,000 questions", position: "insideBottom", offset: -6, fontSize: 10, fill: INK3 }} domain={[0, "auto"]} />
        <YAxis dataKey="success" type="number" {...axis} tickFormatter={(v) => `${Number(v).toFixed(1)}%`} width={54} domain={["auto", "auto"]} />
        <ZAxis range={[70, 70]} />
        <Tooltip formatter={(v, n) => [n === "cost" ? `$${Number(v).toFixed(3)}` : `${Number(v).toFixed(1)}%`, n === "cost" ? "cost / 1k" : "task success"]} />
        {points.map((p) => <Scatter key={p.name} name={p.name} data={[p]} fill={p.color} {...anim} />)}
        <Legend wrapperStyle={legendStyle} iconSize={8} formatter={inkText} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

/** Actual values as a solid line, projected values dashed, joined at the last actual point. */
export function ActualForecast({ data, color = ACCENT, fmt = (v: number) => String(v), height = 220, labels = ["Actual", "Trend projection"] }: {
  data: { label: string; actual?: number | null; forecast?: number | null }[]; color?: string; fmt?: (v: number) => string; height?: number; labels?: [string, string] | string[];
}) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ left: -8, right: 12, top: 6 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="label" {...axis} minTickGap={16} />
        <YAxis {...axis} tickFormatter={fmt} width={44} domain={["auto", "auto"]} />
        <Tooltip formatter={(v, n) => [fmt(Number(v)), n === "actual" ? labels[0] : labels[1]]} />
        <Legend wrapperStyle={legendStyle} formatter={(v) => inkText(v === "actual" ? labels[0] : labels[1])} />
        <Line type="linear" dataKey="actual" stroke={color} strokeWidth={2} dot={{ r: 2 }} {...anim} connectNulls={false} />
        <Line type="linear" dataKey="forecast" stroke={color} strokeWidth={2} strokeDasharray="5 4" dot={{ r: 2 }} {...anim} connectNulls={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** A few named series over the same x axis (e.g. weekly rates). */
export function MultiLine({ data, series, fmt = (v: number) => String(v), height = 200, xKey = "label" }: {
  data: Record<string, string | number>[]; series: { key: string; label: string; color: string; dashed?: boolean }[]; fmt?: (v: number) => string; height?: number; xKey?: string;
}) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ left: -8, right: 12, top: 6 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey={xKey} {...axis} minTickGap={16} />
        <YAxis {...axis} tickFormatter={fmt} width={44} />
        <Tooltip formatter={(v, n) => [fmt(Number(v)), series.find((s) => s.key === n)?.label ?? String(n)]} />
        <Legend wrapperStyle={legendStyle} itemSorter={keepOrder(series.map((s) => s.key))} formatter={(v) => inkText(series.find((s) => s.key === v)?.label ?? v)} />
        {series.map((s) => <Line key={s.key} type="linear" dataKey={s.key} stroke={s.color} strokeWidth={1.75} strokeDasharray={s.dashed ? "4 3" : undefined} dot={false} activeDot={{ r: 3 }} {...anim} />)}
      </LineChart>
    </ResponsiveContainer>
  );
}
