import { useState } from "react";
import { Button } from "../../components/ui";
import { V1, qs } from "../api";
import { ErrorState, Field, Input, Loading, PageHeader, Panel, SimpleTable, downloadUrl, fmtDate, inr, label, todayIso, useApi, useMe } from "../kit";
import { go, useRoute } from "../router";

type Cat = { key: string; title: string; available: boolean; reason: string | null };
type Rep = { key: string; title: string; start: string; end: string; columns: string[]; rows: Record<string, string | number | null>[]; note?: string };

const DESC: Record<string, string> = {
  headcount: "Headcount at the start and end, joiners, leavers and attrition by department.",
  employees: "Everyone with department, role, branch, status and joining date.",
  attendance: "Present, absent and late days, and overtime by department.",
  leave: "Requests and approved days by department and leave type.",
  payroll: "Gross, deductions and net pay per run, from locked payroll only.",
  recruitment: "Openings, applications, interviews, offers and hires per job.",
};
const back = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10); };
const MONEY = /(gross|net|deduction|cost|ctc|amount|salary|pay)/;

export default function Reports() {
  const { me } = useMe();
  const route = useRoute();
  const key = route.parts[0];
  return (
    <div>
      <PageHeader title="Reports" sample={me.organization.is_sample} sub="Computed from the records in this system. Every CSV export is written to the audit log." />
      {key ? <Report k={key} /> : <Catalogue />}
    </div>
  );
}

function Catalogue() {
  const r = useApi<Cat[]>(`${V1}/reports`);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  return (
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {r.data.map((c) => (
        <button key={c.key} disabled={!c.available} onClick={() => go(`#/reports/${c.key}`)}
          className="rounded-lg border border-line bg-panel p-4 text-left transition-colors enabled:hover:border-line-hover disabled:opacity-60">
          <div className="text-[14px] font-semibold text-ink">{c.title}</div>
          <p className="mt-1 text-[13px] text-ink2">{DESC[c.key]}</p>
          {!c.available && <p className="mt-2 text-xs text-warn-ink">{c.reason}</p>}
        </button>
      ))}
    </div>
  );
}

function Report({ k }: { k: string }) {
  const [start, setStart] = useState(back(90));
  const [end, setEnd] = useState(todayIso());
  const q = qs({ start, end });
  const r = useApi<Rep>(`${V1}/reports/${k}${q}`);
  const fmt = (col: string, v: string | number | null) => {
    if (v === null || v === undefined || v === "") return "–";
    if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v)) return fmtDate(v);
    if (MONEY.test(col) && !isNaN(Number(v))) return inr(v);
    if (col.endsWith("_pct")) return `${v}%`;
    return String(v);
  };
  return (
    <div className="space-y-3">
      <button onClick={() => go("#/reports")} className="text-xs text-ink2 hover:text-ink">← All reports</button>
      <Panel title={r.data?.title ?? "Report"} sub={r.data ? `${fmtDate(r.data.start)} – ${fmtDate(r.data.end)} · ${r.data.rows.length} rows` : undefined} pad={false}
        right={<div className="flex items-end gap-2">
          <Field label="From"><Input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} className="!h-8" /></Field>
          <Field label="To"><Input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} className="!h-8" /></Field>
          <Button icon="download" disabled={!r.data} onClick={() => downloadUrl(`${V1}/reports/${k}/csv${q}`)}>CSV</Button>
        </div>}>
        <ErrorState error={r.error} onRetry={r.reload} />
        {r.loading && !r.data ? <Loading /> : r.data && (
          <>
            {r.data.note && <p className="px-4 pt-3 text-xs text-ink2">{r.data.note}</p>}
            <SimpleTable rows={r.data.rows} rowKey={(x) => JSON.stringify(x)} empty="No data in this range."
              columns={r.data.columns.map((c) => ({ key: c, label: label(c), align: typeof r.data!.rows[0]?.[c] === "number" ? "r" as const : undefined,
                render: (x: Record<string, string | number | null>) => <span className={typeof x[c] === "number" ? "num" : ""}>{fmt(c, x[c])}</span> }))} />
          </>
        )}
      </Panel>
    </div>
  );
}
