import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ReactNode } from "react";
import { GRID, INK2, SERIES } from "../theme";

const axis = { tick: { fontSize: 11, fill: INK2 }, stroke: GRID };
// legend text stays in the text ink; the swatch carries identity. Keep the series order as given.
const inkText = (v: ReactNode) => <span style={{ color: INK2 }}>{v}</span>;
const keepOrder = (labels: string[]) => (item: { value?: unknown }) => labels.indexOf(String(item.value));

/** Horizontal bars, one colour per entity (colour follows the entity, not its rank). */
export function HBars({ data, fmt = (v: number) => String(v), height }: { data: { name: string; value: number; color?: string }[]; fmt?: (v: number) => string; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(120, data.length * 32 + 30)}>
      <BarChart data={data} layout="vertical" margin={{ left: 10, right: 40 }}>
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" {...axis} tickFormatter={fmt} />
        <YAxis type="category" dataKey="name" width={150} {...axis} />
        <Tooltip formatter={(v) => fmt(Number(v))} cursor={{ fill: "#f3f3f3" }} />
        <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={16} isAnimationActive={false} label={{ position: "right", fontSize: 11, fill: INK2, formatter: (v: unknown) => fmt(Number(v)) }}>
          {data.map((d, i) => <Cell key={i} fill={d.color ?? SERIES[0]} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Grouped vertical bars: categories on x, one bar per series. */
export function GroupedBars({ data, series, fmt = (v: number) => String(v), height = 260, domain }: {
  data: Record<string, string | number>[]; series: { key: string; label: string; color: string }[]; fmt?: (v: number) => string; height?: number; domain?: [number, number];
}) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: 0, right: 10 }} barGap={2}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="name" {...axis} />
        <YAxis {...axis} tickFormatter={fmt} domain={domain} />
        <Tooltip formatter={(v) => fmt(Number(v))} cursor={{ fill: "#f3f3f3" }} />
        <Legend wrapperStyle={{ fontSize: 11 }} iconType="square" formatter={inkText} itemSorter={keepOrder(series.map((s) => s.label))} />
        {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color} radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Stacked 100% horizontal bars: one row per group, segments per entity. */
export function StackedShare({ data, series, height }: { data: Record<string, string | number>[]; series: { key: string; label: string; color: string }[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height ?? data.length * 44 + 60}>
      <BarChart data={data} layout="vertical" margin={{ left: 10, right: 10 }} stackOffset="expand">
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" {...axis} tickFormatter={(v) => `${Math.round(v * 100)}%`} />
        <YAxis type="category" dataKey="name" width={140} {...axis} />
        <Tooltip formatter={(v) => `${(Number(v) * 100).toFixed(1)}%`} cursor={{ fill: "#f3f3f3" }} />
        <Legend wrapperStyle={{ fontSize: 11 }} iconType="square" formatter={inkText} itemSorter={keepOrder(series.map((s) => s.label))} />
        {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.label} stackId="a" isAnimationActive={false} fill={s.color} stroke="#fff" strokeWidth={2} barSize={22} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** One measure over request order. One axis only. */
export function SeriesLine({ data, dataKey, color, fmt = (v: number) => String(v), label }: { data: Record<string, unknown>[]; dataKey: string; color: string; fmt?: (v: number) => string; label: string }) {
  return (
    <ResponsiveContainer width="100%" height={200}>
      <LineChart data={data.map((d, i) => ({ ...d, i: i + 1 }))} margin={{ left: 0, right: 10 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="i" {...axis} label={{ value: "request #", position: "insideBottomRight", offset: -2, fontSize: 10, fill: INK2 }} />
        <YAxis {...axis} tickFormatter={fmt} />
        <Tooltip formatter={(v) => [fmt(Number(v)), label]} labelFormatter={(l) => `request ${l}`} />
        <Line type="linear" dataKey={dataKey} stroke={color} strokeWidth={2} dot={{ r: 4, strokeWidth: 0, fill: color }} activeDot={{ r: 6 }} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Reliability diagram: stated confidence vs observed accuracy, with the diagonal. */
export function Reliability({ bins, color }: { bins: { confidence: number; accuracy: number; n: number }[]; color: string }) {
  const data = bins.map((b) => ({ x: +b.confidence.toFixed(3), acc: b.accuracy, n: b.n }));
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={data} margin={{ left: 0, right: 10 }}>
        <CartesianGrid stroke={GRID} />
        <XAxis dataKey="x" type="number" domain={[0, 1]} {...axis} label={{ value: "stated confidence", position: "insideBottom", offset: -2, fontSize: 10, fill: INK2 }} />
        <YAxis domain={[0, 1]} {...axis} />
        <Tooltip formatter={(v, name, p) => [`${(Number(v) * 100).toFixed(0)}% (n=${p.payload.n})`, name]} labelFormatter={(l) => `stated ${Number(l).toFixed(2)}`} />
        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="#9c9c9c" strokeDasharray="4 4" ifOverflow="extendDomain" />
        <Line dataKey="acc" name="observed accuracy" type="linear" stroke={color} strokeWidth={2} dot={{ r: 4, fill: color, strokeWidth: 0 }} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}
