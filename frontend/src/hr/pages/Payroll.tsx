import { useState } from "react";
import { GroupedBars, HBars } from "../../components/charts";
import { Icon } from "../../components/icons";
import { Badge, Button } from "../../components/ui";
import { GOOD, SERIES, WARN } from "../../theme";
import { http, V1, type Brief } from "../api";
import {
  Check, ConfirmButton, ErrorState, Field, Input, Kpi, KVList, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable, Tabs, TextArea,
  downloadUrl, fmtDate, fmtDateTime, inr, label, useAction, useApi, useMe,
} from "../kit";
import { go, setQuery, useRoute } from "../router";
import { useLookups } from "./Employees";

type Run = { id: number; year: number; month: number; label: string; status: string; employee_count: number; total_gross: string; total_deductions: string; total_net: string;
  total_employer_cost: string; prepared_by: string | null; prepared_by_user_id: number | null; calculated_at: string | null; approved_by: string | null; approved_at: string | null; locked_at: string | null; notes: string | null; is_sample: boolean };
type RunDetail = Run & { payslips: { id: number; employee: Brief; gross: string; total_deductions: string; net_pay: string; lop_days: string; payable_days: string; annual_ctc: string }[];
  by_department: { department: string; gross: string; net: string; count: string }[]; components: { name: string; amount: string }[]; lop_employees: number;
  can_approve: boolean; approve_blocked_reason: string | null; previous: { label: string; total_net: string; employee_count: number } | null };
type Line = { code: string; name: string; kind: string; amount: string };
type Slip = { id: number; run_id: number; period: string; run_status: string; organization: string; employee: Brief & { join_date: string; bank: string | null; account: string | null };
  days_in_month: number; payable_days: string; lop_days: string; annual_ctc: string; gross: string; total_deductions: string; net_pay: string; employer_contributions: string;
  earnings: Line[]; deductions: Line[]; calc_trace: string[]; is_sample: boolean };

export default function Payroll() {
  const route = useRoute();
  const { can } = useMe();
  if (route.parts[0] === "payslip" && route.parts[1]) return <Payslip id={Number(route.parts[1])} />;
  if (route.parts[0] && can("payroll.read")) return <RunView id={Number(route.parts[0])} />;
  return can("payroll.read") ? <Admin /> : <MyPayslips />;
}

function MyPayslips({ embedded }: { embedded?: boolean }) {
  const { me } = useMe();
  const { data, error, loading, reload } = useApi<{ id: number; period: string; gross: string; total_deductions: string; net_pay: string; lop_days: string }[]>(`${V1}/payroll/payslips/mine`);
  return (
    <div>
      {!embedded && <PageHeader title="Payslips" sample={me.organization.is_sample} sub="Payslips appear here once payroll for the month is approved and locked." />}
      <ErrorState error={error} onRetry={reload} />
      <Panel pad={false} title={embedded ? "My payslips" : undefined}>{loading && !data ? <Loading /> : (
        <SimpleTable rows={data ?? []} onRow={(s) => go(`/payroll/payslip/${s.id}`)} empty="No payslips released yet." columns={[
          { key: "p", label: "Month", render: (s) => <span className="font-medium">{s.period}</span> },
          { key: "g", label: "Gross", align: "r", render: (s) => inr(s.gross) },
          { key: "d", label: "Deductions", align: "r", render: (s) => inr(s.total_deductions) },
          { key: "n", label: "Net pay", align: "r", render: (s) => <b className="font-semibold">{inr(s.net_pay)}</b> },
          { key: "l", label: "Unpaid days", align: "r", render: (s) => Number(s.lop_days) || "–" },
          { key: "x", label: "", render: () => <Icon name="chevron" className="text-ink3" /> },
        ]} />
      )}</Panel>
    </div>
  );
}

function Admin() {
  const { can, me } = useMe();
  const route = useRoute();
  const tabs = [{ key: "runs", label: "Payroll runs" }, { key: "adjustments", label: "Adjustments" }, { key: "structures", label: "Salary structures" }, { key: "rules", label: "Statutory rules" }, ...(me.employee ? [{ key: "mine", label: "My payslips" }] : [])];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : "runs";
  const [creating, setCreating] = useState(false);
  return (
    <div>
      <PageHeader title="Payroll" sample={me.organization.is_sample}
        sub="Calculated by deterministic rules in code, never by AI. One person prepares a run and a different person approves it; locking releases payslips."
        actions={can("payroll.run") && tab === "runs" && <Button kind="primary" icon="plus" onClick={() => setCreating(true)}>New payroll run</Button>} />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === "runs" ? null : v)} tabs={tabs} />
      {tab === "runs" && <Runs />}
      {tab === "adjustments" && <Adjustments />}
      {tab === "structures" && <Structures />}
      {tab === "rules" && <Rules />}
      {tab === "mine" && <MyPayslips embedded />}
      {creating && <NewRun onClose={() => setCreating(false)} />}
    </div>
  );
}

function Runs() {
  const { data, error, loading, reload } = useApi<Run[]>(`${V1}/payroll/runs`);
  const trend = [...(data ?? [])].reverse().slice(-12);
  return (
    <div className="space-y-4">
      <ErrorState error={error} onRetry={reload} />
      {trend.length > 1 && (
        <Panel title="Payroll cost by month"><GroupedBars data={trend.map((r) => ({ name: r.label.replace(/ (\d{2})(\d{2})$/, " $2"), Gross: Number(r.total_gross), Net: Number(r.total_net) }))}
          series={[{ key: "Gross", label: "Gross", color: SERIES[0] }, { key: "Net", label: "Net", color: SERIES[1] }]} fmt={(v) => `₹${(v / 100000).toFixed(1)}L`} height={200} /></Panel>
      )}
      <Panel pad={false}>{loading && !data ? <Loading /> : (
        <SimpleTable rows={data ?? []} onRow={(r) => go(`/payroll/${r.id}`)} empty="No payroll runs yet. Start one for the current month." columns={[
          { key: "l", label: "Month", render: (r) => <span className="font-medium">{r.label}</span> },
          { key: "s", label: "Status", render: (r) => <Pill status={r.status} /> },
          { key: "e", label: "People", align: "r", render: (r) => r.employee_count },
          { key: "g", label: "Gross", align: "r", render: (r) => inr(r.total_gross) },
          { key: "n", label: "Net", align: "r", render: (r) => inr(r.total_net) },
          { key: "c", label: "Employer cost", align: "r", render: (r) => inr(r.total_employer_cost) },
          { key: "p", label: "Prepared / approved", render: (r) => <span className="text-xs text-ink2">{r.prepared_by ?? "–"} / {r.approved_by ?? "–"}</span> },
        ]} />
      )}</Panel>
    </div>
  );
}

function NewRun({ onClose }: { onClose: () => void }) {
  const d = new Date();
  const [v, setV] = useState({ year: d.getFullYear(), month: d.getMonth() + 1, notes: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="New payroll run" sub="Creates a draft. Calculate it, review the numbers, then send it for approval."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy} onClick={async () => { const r = await run(() => http.post<{ id: number }>(`${V1}/payroll/runs`, { ...v, notes: v.notes || null }), "Draft created"); if (r) go(`/payroll/${r.id}`); }}>Create draft</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Year"><Input type="number" value={v.year} onChange={(e) => setV({ ...v, year: Number(e.target.value) })} /></Field>
        <Field label="Month"><Select value={v.month} onChange={(x) => setV({ ...v, month: Number(x) })} options={Array.from({ length: 12 }, (_, i) => ({ value: i + 1, label: new Date(2000, i, 1).toLocaleString("en", { month: "long" }) }))} /></Field>
        <Field label="Notes" className="sm:col-span-2"><TextArea value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function RunView({ id }: { id: number }) {
  const { can, me } = useMe();
  const { data: r, error, loading, reload } = useApi<RunDetail>(`${V1}/payroll/runs/${id}`);
  const { busy, run } = useAction();
  const [q, setQ] = useState("");
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading && !r) return <Loading rows={8} />;
  if (!r) return null;
  const act = async (what: string, body: unknown = {}, ok = "Done") => { if (await run(() => http.post(`${V1}/payroll/runs/${id}/${what}`, body), ok)) reload(); };
  const delta = r.previous ? Number(r.total_net) - Number(r.previous.total_net) : null;
  const isMaker = r.prepared_by_user_id === me.user.id;
  const slips = r.payslips.filter((s) => !q || `${s.employee.name} ${s.employee.code}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="space-y-4">
      <a href="#/payroll" className="inline-flex items-center gap-1 text-xs text-ink2 hover:text-ink"><Icon name="chevron" size={12} className="rotate-180" />Payroll runs</a>
      <PageHeader title={`Payroll · ${r.label}`} sample={r.is_sample}
        sub={<span className="inline-flex flex-wrap items-center gap-2"><Pill status={r.status} />
          {r.prepared_by && <span>Prepared by {r.prepared_by}{r.calculated_at ? ` · ${fmtDateTime(r.calculated_at)}` : ""}</span>}
          {r.approved_by && <span>· Approved by {r.approved_by}</span>}</span>}
        actions={<>
          {can("payroll.run") && ["draft", "calculated"].includes(r.status) && <Button disabled={busy} icon="calc" onClick={() => act("calculate", {}, "Calculated")}>{r.status === "draft" ? "Calculate" : "Recalculate"}</Button>}
          {r.status === "calculated" && can("payroll.approve") && <ConfirmButton title="Reject this run?" withNote="What needs fixing" onConfirm={(n) => act("reject", { comment: n || null }, "Sent back to draft")}>Reject</ConfirmButton>}
          {r.status === "calculated" && can("payroll.approve") && (r.can_approve
            ? <ConfirmButton kind="primary" title={`Approve payroll for ${r.label}?`} body={`${r.employee_count} people, net ${inr(r.total_net)}. After approval the run can only be locked, not changed.`} withNote="Comment (optional)" onConfirm={(n) => act("approve", { comment: n || null }, "Approved")}>Approve</ConfirmButton>
            : <Badge tone="warn" title={r.approve_blocked_reason ?? undefined}>{isMaker ? "You prepared this run; another approver must approve it" : r.approve_blocked_reason ?? "Can't approve"}</Badge>)}
          {r.status === "approved" && can("payroll.approve") && <ConfirmButton kind="primary" title="Lock and release payslips?" body="Locking is final. Employees can then see their payslips." onConfirm={() => act("lock", {}, "Locked; payslips released")}>Lock and release</ConfirmButton>}
          {["approved", "locked"].includes(r.status) && can("payroll.approve") && <Button icon="download" onClick={() => downloadUrl(`${V1}/payroll/runs/${id}/bank-file`)}>Bank file</Button>}
        </>} />
      {r.status === "draft" && <div className="rounded-md border border-line bg-sunken px-3 py-2 text-[13px] text-ink2">This run hasn't been calculated yet. Add any one-off adjustments for {r.label} first, then calculate.</div>}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi label="People paid" value={r.employee_count} hint={r.previous ? `${r.previous.employee_count} last month` : undefined} />
        <Kpi label="Gross" value={inr(r.total_gross)} />
        <Kpi label="Deductions" value={inr(r.total_deductions)} />
        <Kpi label="Net pay" value={inr(r.total_net)} hint={delta != null ? `${delta >= 0 ? "+" : ""}${inr(delta)} vs ${r.previous!.label}` : undefined} />
        <Kpi label="Employer cost" value={inr(r.total_employer_cost)} hint={`${r.lop_employees} with unpaid days`} />
      </div>
      {r.payslips.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="By department"><GroupedBars data={r.by_department.map((d) => ({ name: d.department.split(" ")[0], Gross: Number(d.gross), Net: Number(d.net) }))}
            series={[{ key: "Gross", label: "Gross", color: SERIES[0] }, { key: "Net", label: "Net", color: GOOD }]} fmt={(v) => `₹${(v / 100000).toFixed(1)}L`} height={200} /></Panel>
          <Panel title="By component"><HBars data={r.components.map((c) => ({ name: c.name, value: Number(c.amount), color: /tax|fund|insurance|PF|ESI|TDS|Professional/i.test(c.name) ? WARN : SERIES[0] }))} fmt={(v) => `₹${(v / 100000).toFixed(1)}L`} labelWidth={170} /></Panel>
        </div>
      )}
      <Panel title="Payslips" pad={false} right={<Input placeholder="Find a person" value={q} onChange={(e) => setQ(e.target.value)} className="!h-8 !w-48" />}>
        <SimpleTable rows={slips} onRow={(s) => go(`/payroll/payslip/${s.id}`)} empty={r.status === "draft" ? "Calculate the run to create payslips." : "No match."} columns={[
          { key: "e", label: "Employee", render: (s) => <Person p={s.employee} /> },
          { key: "c", label: "Annual CTC", align: "r", render: (s) => inr(s.annual_ctc) },
          { key: "d", label: "Paid days", align: "r", render: (s) => <>{Number(s.payable_days)}{Number(s.lop_days) > 0 && <span className="ml-1 text-[11px] text-warn-ink">(−{Number(s.lop_days)})</span>}</> },
          { key: "g", label: "Gross", align: "r", render: (s) => inr(s.gross) },
          { key: "x", label: "Deductions", align: "r", render: (s) => inr(s.total_deductions) },
          { key: "n", label: "Net", align: "r", render: (s) => <b className="font-semibold">{inr(s.net_pay)}</b> },
        ]} />
      </Panel>
    </div>
  );
}

function Payslip({ id }: { id: number }) {
  const { can } = useMe();
  const { data: s, error, loading } = useApi<Slip>(`${V1}/payroll/payslips/${id}`);
  const [trace, setTrace] = useState(false);
  if (error) return <ErrorState error={error} />;
  if (loading || !s) return <Loading rows={8} />;
  return (
    <div className="mx-auto max-w-3xl space-y-3">
      <div className="flex items-center gap-2 print:hidden">
        <a href={can("payroll.read") ? `#/payroll/${s.run_id}` : "#/payroll"} className="inline-flex items-center gap-1 text-xs text-ink2 hover:text-ink"><Icon name="chevron" size={12} className="rotate-180" />Back</a>
        <span className="ml-auto" /><Button icon="download" onClick={() => window.print()}>Print / save as PDF</Button>
      </div>
      <article className="rounded-lg border border-line bg-panel p-6">
        <header className="flex flex-wrap items-start gap-3 border-b border-line2 pb-4">
          <div className="flex-1"><div className="text-xs uppercase tracking-wide text-ink2">Payslip</div><h1 className="text-lg font-semibold text-ink">{s.period}</h1><div className="text-[13px] text-ink2">{s.organization}</div></div>
          {s.is_sample && <Badge tone="warn">Sample data</Badge>}{s.run_status !== "locked" && <Badge tone="warn">Draft: not released</Badge>}
        </header>
        <div className="grid gap-4 border-b border-line2 py-4 sm:grid-cols-2">
          <KVList rows={[["Employee", `${s.employee.name} (${s.employee.code})`], ["Designation", s.employee.designation], ["Department", s.employee.department], ["Joined", fmtDate(s.employee.join_date)]]} />
          <KVList rows={[["Bank", s.employee.bank ?? "–"], ["Account", <span className="mono">{s.employee.account ?? "–"}</span>], ["Paid days", `${Number(s.payable_days)} of ${s.days_in_month}`], ["Unpaid days", Number(s.lop_days)]]} />
        </div>
        <div className="grid gap-6 py-4 sm:grid-cols-2">
          <Lines title="Earnings" rows={s.earnings} total={s.gross} />
          <Lines title="Deductions" rows={s.deductions} total={s.total_deductions} />
        </div>
        <div className="flex items-center justify-between rounded-md bg-s1/[0.07] px-4 py-3"><span className="text-[13px] font-medium text-ink">Net pay</span><span className="num text-xl font-semibold text-ink">{inr(s.net_pay)}</span></div>
        <p className="mt-3 text-[11px] text-ink2">Employer contributions (not part of take-home): {inr(s.employer_contributions)} · Annual CTC {inr(s.annual_ctc)}</p>
        <div className="mt-4 print:hidden">
          <button className="inline-flex items-center gap-1 text-xs text-s1-ink hover:underline" onClick={() => setTrace(!trace)}><Icon name={trace ? "down" : "chevron"} size={12} />How this was calculated</button>
          {trace && <ol className="mono mt-2 list-decimal space-y-0.5 rounded-md border border-line bg-sunken py-2 pl-8 pr-3 text-[11.5px] text-ink2">{s.calc_trace.map((t, i) => <li key={i}>{t}</li>)}</ol>}
        </div>
      </article>
      <p className="text-[11px] text-ink3">Calculated by the payroll engine's fixed rules (no AI involved). Statutory rates are sample settings for this demo organisation.</p>
    </div>
  );
}
function Lines({ title, rows, total }: { title: string; rows: Line[]; total: string }) {
  return (
    <div>
      <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink2">{title}</h2>
      <ul className="space-y-1.5 text-[13px]">{rows.map((l) => <li key={l.code} className="flex justify-between gap-3"><span className="text-ink2">{l.name}</span><span className="num text-ink">{inr(l.amount)}</span></li>)}
        {!rows.length && <li className="text-ink3">None</li>}</ul>
      <div className="mt-2 flex justify-between border-t border-line2 pt-2 text-[13px] font-medium"><span>Total</span><span className="num">{inr(total)}</span></div>
    </div>
  );
}

type Adj = { id: number; employee: Brief; kind: string; name: string; amount: string; taxable: boolean; note: string | null };
function Adjustments() {
  const { can } = useMe();
  const d = new Date();
  const [ym, setYm] = useState({ year: d.getFullYear(), month: d.getMonth() + 1 });
  const { data, error, reload } = useApi<Adj[]>(`${V1}/payroll/adjustments?year=${ym.year}&month=${ym.month}`);
  const lk = useLookups().data;
  const [v, setV] = useState<{ employee_id: string; kind: string; name: string; amount: string; taxable: boolean; note: string } | null>(null);
  const { run } = useAction();
  return (
    <Panel title="One-off adjustments" sub="Bonuses, reimbursements and recoveries for a month. Locked once that month's run is approved."
      right={<div className="flex gap-2"><Input type="month" value={`${ym.year}-${String(ym.month).padStart(2, "0")}`} onChange={(e) => { const [y, m] = e.target.value.split("-").map(Number); if (y) setYm({ year: y, month: m }); }} className="!h-8 !w-40" />
        {can("payroll.run", "payroll.manage") && <Button kind="primary" icon="plus" onClick={() => setV({ employee_id: "", kind: "earning", name: "", amount: "", taxable: true, note: "" })}>Add</Button>}</div>}>
      <ErrorState error={error} onRetry={reload} />
      <SimpleTable rows={data ?? []} empty="No adjustments for this month." columns={[
        { key: "e", label: "Employee", render: (a) => <Person p={a.employee} /> },
        { key: "n", label: "Item", render: (a) => a.name }, { key: "k", label: "Type", render: (a) => <Pill status={a.kind === "earning" ? "active" : "pending"} text={label(a.kind)} /> },
        { key: "a", label: "Amount", align: "r", render: (a) => inr(a.amount) }, { key: "t", label: "Taxable", render: (a) => a.taxable ? "Yes" : "No" },
        { key: "x", label: "", render: (a) => <button aria-label="Delete" className="text-ink3 hover:text-crit" onClick={async () => { if (await run(() => http.del(`${V1}/payroll/adjustments/${a.id}`), "Removed")) reload(); }}><Icon name="trash" /></button> },
      ]} />
      {v && (
        <Modal open onClose={() => setV(null)} title="Add adjustment" footer={<><Button kind="ghost" onClick={() => setV(null)}>Cancel</Button>
          <Button kind="primary" disabled={!v.employee_id || !v.name || !v.amount} onClick={async () => { if (await run(() => http.post(`${V1}/payroll/adjustments`, { ...v, employee_id: Number(v.employee_id), ...ym, note: v.note || null }), "Adjustment added")) { setV(null); reload(); } }}>Add</Button></>}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Employee" className="sm:col-span-2"><Select value={v.employee_id} onChange={(x) => setV({ ...v, employee_id: x })} placeholder="Choose" options={(lk?.people ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))} /></Field>
            <Field label="Type"><Select value={v.kind} onChange={(x) => setV({ ...v, kind: x })} options={[{ value: "earning", label: "Earning (paid)" }, { value: "deduction", label: "Deduction (recovered)" }]} /></Field>
            <Field label="Amount (₹)"><Input type="number" min={1} value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} /></Field>
            <Field label="Description" className="sm:col-span-2"><Input value={v.name} placeholder="e.g. Spot award, Laptop recovery" onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
            <Field label="Note" className="sm:col-span-2"><Input value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} /></Field>
            <Check checked={v.taxable} onChange={(x) => setV({ ...v, taxable: x })}>Taxable</Check>
          </div>
        </Modal>
      )}
    </Panel>
  );
}

type Comp = { id?: number; code: string; name: string; calc: string; value: string; taxable: boolean };
type Struct = { id: number; name: string; description: string | null; is_active: boolean; employees: number; components: Comp[] };
const CALC: Record<string, string> = { percent_of_ctc: "% of CTC", percent_of_basic: "% of basic", fixed: "Fixed ₹/month", balance: "Balance of gross" };
function Structures() {
  const { can } = useMe();
  const { data, error, reload } = useApi<Struct[]>(`${V1}/payroll/structures`);
  const [edit, setEdit] = useState<{ id?: number; name: string; description: string; components: Comp[] } | null>(null);
  const { run } = useAction();
  const save = async () => {
    if (!edit) return;
    const body = { name: edit.name, description: edit.description || null, components: edit.components.map((c) => ({ code: c.code, name: c.name, calc: c.calc, value: Number(c.value || 0), taxable: c.taxable })) };
    if (await run(() => edit.id ? http.put(`${V1}/payroll/structures/${edit.id}`, body) : http.post(`${V1}/payroll/structures`, body), "Structure saved")) { setEdit(null); reload(); }
  };
  return (
    <div className="space-y-4">
      <ErrorState error={error} onRetry={reload} />
      {can("payroll.manage") && <div><Button kind="primary" icon="plus" onClick={() => setEdit({ name: "", description: "", components: [{ code: "BASIC", name: "Basic", calc: "percent_of_ctc", value: "40", taxable: true }, { code: "SPECIAL", name: "Special allowance", calc: "balance", value: "0", taxable: true }] })}>New structure</Button></div>}
      <div className="grid gap-4 lg:grid-cols-2">
        {data?.map((s) => (
          <Panel key={s.id} title={s.name} sub={s.description} right={<><Badge>{s.employees} people</Badge>{can("payroll.manage") && <Button icon="edit" onClick={() => setEdit({ id: s.id, name: s.name, description: s.description ?? "", components: s.components })}>Edit</Button>}</>}>
            <SimpleTable rows={s.components} columns={[{ key: "c", label: "Code", render: (c) => <span className="mono">{c.code}</span> }, { key: "n", label: "Component", render: (c) => c.name },
              { key: "k", label: "Rule", render: (c) => c.calc === "balance" ? CALC.balance : `${Number(c.value)} ${CALC[c.calc]}` }, { key: "t", label: "Taxable", render: (c) => c.taxable ? "Yes" : "No" }]} />
          </Panel>
        ))}
      </div>
      {edit && (
        <Modal open wide onClose={() => setEdit(null)} title={edit.id ? `Edit ${edit.name}` : "New salary structure"} sub="Basic first; exactly one component takes the balance. Employer PF sits inside CTC. Changes apply from the next calculation."
          footer={<><Button kind="ghost" onClick={() => setEdit(null)}>Cancel</Button><Button kind="primary" disabled={!edit.name} onClick={save}>Save</Button></>}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Description"><Input value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
          </div>
          <div className="mt-4 space-y-2">
            {edit.components.map((c, i) => {
              const upd = (p: Partial<Comp>) => setEdit({ ...edit, components: edit.components.map((x, j) => j === i ? { ...x, ...p } : x) });
              return (
                <div key={i} className="grid grid-cols-[110px_1fr_150px_90px_auto_auto] items-center gap-2">
                  <Input value={c.code} onChange={(e) => upd({ code: e.target.value.toUpperCase() })} aria-label="Code" />
                  <Input value={c.name} onChange={(e) => upd({ name: e.target.value })} aria-label="Name" />
                  <Select value={c.calc} onChange={(x) => upd({ calc: x })} options={Object.entries(CALC).map(([k, l]) => ({ value: k, label: l }))} />
                  <Input type="number" value={c.value} disabled={c.calc === "balance"} onChange={(e) => upd({ value: e.target.value })} aria-label="Value" />
                  <Check checked={c.taxable} onChange={(x) => upd({ taxable: x })}>Tax</Check>
                  <button aria-label="Remove" className="text-ink3 hover:text-crit" onClick={() => setEdit({ ...edit, components: edit.components.filter((_, j) => j !== i) })}><Icon name="trash" /></button>
                </div>
              );
            })}
            <Button icon="plus" onClick={() => setEdit({ ...edit, components: [...edit.components, { code: "", name: "", calc: "fixed", value: "0", taxable: true }] })}>Add component</Button>
          </div>
        </Modal>
      )}
    </div>
  );
}

type Cfg = { pf: { enabled: boolean; employee_rate: string; employer_rate: string; wage_ceiling: string }; esi: { enabled: boolean; employee_rate: string; employer_rate: string; gross_threshold: string };
  professional_tax: Record<string, string[][]>; income_tax: { regime: string; standard_deduction: string; slabs: string[][]; rebate_limit: string; cess_rate: string }; _label?: string };
function Rules() {
  const { can } = useMe();
  const { data: c, error, reload } = useApi<Cfg>(`${V1}/payroll/config`);
  const [json, setJson] = useState<string | null>(null);
  const { run } = useAction();
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!c) return <Loading />;
  return (
    <div className="space-y-4">
      {c._label && <div className="flex items-center gap-2 rounded-md border border-warn/30 bg-warn/[0.06] px-3 py-2 text-[13px] text-warn-ink2"><Icon name="alert" size={14} className="text-warn" />{c._label}</div>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Provident fund"><KVList rows={[["Enabled", c.pf.enabled ? "Yes" : "No"], ["Employee rate", `${c.pf.employee_rate}% of basic`], ["Employer rate", `${c.pf.employer_rate}% of basic`], ["Wage ceiling", inr(c.pf.wage_ceiling)]]} /></Panel>
        <Panel title="ESI"><KVList rows={[["Enabled", c.esi.enabled ? "Yes" : "No"], ["Employee rate", `${c.esi.employee_rate}% of gross`], ["Employer rate", `${c.esi.employer_rate}% of gross`], ["Applies up to gross", inr(c.esi.gross_threshold)]]} /></Panel>
        <Panel title="Professional tax (by state)"><SimpleTable rows={Object.entries(c.professional_tax).flatMap(([st, slabs]) => slabs.map((s) => ({ st, over: s[0], amt: s[1] })))} columns={[
          { key: "s", label: "State", render: (r) => r.st }, { key: "o", label: "Monthly gross over", align: "r", render: (r) => inr(r.over) }, { key: "a", label: "Tax / month", align: "r", render: (r) => inr(r.amt) }]} /></Panel>
        <Panel title={`Income tax (${c.income_tax.regime} regime)`}>
          <KVList rows={[["Standard deduction", inr(c.income_tax.standard_deduction)], ["Rebate if taxable income ≤", inr(c.income_tax.rebate_limit)], ["Cess", `${c.income_tax.cess_rate}%`]]} />
          <div className="mt-3"><SimpleTable rows={c.income_tax.slabs} columns={[{ key: "u", label: "Income up to", align: "r", render: (s) => s[0] === "inf" || !s[0] ? "Above" : inr(s[0]) }, { key: "r", label: "Rate", align: "r", render: (s) => `${s[1]}%` }]} /></div>
        </Panel>
      </div>
      {can("payroll.manage") && (json === null
        ? <Button icon="edit" onClick={() => setJson(JSON.stringify({ pf: c.pf, esi: c.esi, professional_tax: c.professional_tax, income_tax: c.income_tax }, null, 2))}>Edit rules</Button>
        : <Panel title="Edit statutory rules" sub="The engine runs once with the new rules before saving; invalid settings are refused. Every change is audited.">
            <TextArea rows={18} value={json} onChange={(e) => setJson(e.target.value)} className="mono !text-xs" />
            <div className="mt-3 flex gap-2"><Button kind="ghost" onClick={() => setJson(null)}>Cancel</Button>
              <Button kind="primary" onClick={async () => { let body; try { body = JSON.parse(json); } catch { return void run(() => Promise.reject(new Error("That isn't valid JSON"))); } if (await run(() => http.put(`${V1}/payroll/config`, body), "Rules saved")) { setJson(null); reload(); } }}>Save rules</Button></div>
          </Panel>)}
    </div>
  );
}
