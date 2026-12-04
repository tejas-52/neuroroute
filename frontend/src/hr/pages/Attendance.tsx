import { useState } from "react";
import { Icon } from "../../components/icons";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import {
  ConfirmButton, DataTable, ErrorState, Field, Input, Kpi, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable, Tabs, TextArea,
  fmtDate, fmtTime, hours, todayIso, useAction, useApi, useMe,
} from "../kit";
import { setQuery, useRoute } from "../router";
import { useLookups } from "./Employees";

type Rec = { id: number; date: string; check_in: string | null; check_out: string | null; status: string; worked_minutes: number; late_minutes: number; overtime_minutes: number; source: string; note: string | null };
type Summary = { working_days: number; present: number; absent: number; on_leave: number; late: number; late_minutes: number; overtime_minutes: number; avg_worked_minutes: number; attendance_rate: number };
type Today = { has_employee: boolean; date: string; record: Rec | null; working_day: boolean; on_leave: boolean; shift: { name: string; start: string; end: string; grace_minutes: number } | null; now: string };
type Corr = { id: number; employee: Brief; date: string; check_in: string | null; check_out: string | null; reason: string; status: string; decision_note: string | null; created_at: string; can_act: boolean };

const thisMonth = () => todayIso().slice(0, 7);

export default function Attendance() {
  const { can, me } = useMe();
  const route = useRoute();
  const tabs = [
    { key: "mine", label: "My attendance" },
    ...(can("attendance.read.team", "attendance.read.org") ? [{ key: "team", label: can("attendance.read.org") ? "Today" : "Team today" }, { key: "monthly", label: "Monthly register" }] : []),
    { key: "corrections", label: "Corrections" },
    ...(can("attendance.manage") ? [{ key: "shifts", label: "Shifts" }] : []),
  ];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : "mine";
  return (
    <div>
      <PageHeader title="Attendance" sample={me.organization.is_sample} sub="Check in and out from the web. Late marks, half days and overtime follow your shift's rules." />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === "mine" ? null : v)} tabs={tabs} />
      {tab === "mine" && <Mine />}
      {tab === "team" && <Daily />}
      {tab === "monthly" && <Monthly />}
      {tab === "corrections" && <Corrections />}
      {tab === "shifts" && <Shifts />}
    </div>
  );
}

function Mine() {
  const { me } = useMe();
  const [month, setMonth] = useState(thisMonth());
  const [rk, setRk] = useState(0);
  const today = useApi<Today>(`${V1}/attendance/today`, [rk]);
  const rec = useApi<{ records: Rec[]; summary: Summary; holidays: string[] }>(me.employee ? `${V1}/attendance/records?month=${month}` : null, [rk]);
  const { busy, run } = useAction();
  const [correct, setCorrect] = useState<string | null>(null);
  if (!me.employee) return <Panel><p className="text-[13px] text-ink2">This account has no employee record, so it has no attendance of its own.</p></Panel>;
  const t = today.data, r = t?.record;
  const s = rec.data?.summary;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 lg:grid-cols-[minmax(280px,1fr)_2fr]">
        <div className="rounded-lg border border-line bg-panel p-4">
          <div className="text-xs text-ink2">{t ? new Date(`${t.date}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" }) : "Today"}</div>
          {t?.shift && <div className="mt-0.5 text-[13px] text-ink">{t.shift.name} shift · {t.shift.start}–{t.shift.end} <span className="text-ink2">({t.shift.grace_minutes} min grace)</span></div>}
          <div className="mt-3 flex items-center gap-6">
            <div><div className="text-[11px] text-ink2">In</div><div className="num text-lg font-semibold">{fmtTime(r?.check_in)}</div></div>
            <div><div className="text-[11px] text-ink2">Out</div><div className="num text-lg font-semibold">{fmtTime(r?.check_out)}</div></div>
            {r && <div><div className="text-[11px] text-ink2">Status</div><Pill status={r.status} /></div>}
          </div>
          {t && !t.working_day && <p className="mt-2 text-xs text-ink2">Not a working day for your shift.</p>}
          {t?.on_leave && <p className="mt-2 text-xs text-ink2">You're on approved leave today.</p>}
          <div className="mt-3 flex gap-2">
            {!r?.check_in && <Button kind="primary" icon="play" disabled={busy} onClick={async () => { if (await run(() => http.post(`${V1}/attendance/check-in`), "Checked in")) setRk((k) => k + 1); }}>Check in</Button>}
            {r?.check_in && !r.check_out && <Button kind="primary" icon="stop" disabled={busy} onClick={async () => { if (await run(() => http.post(`${V1}/attendance/check-out`), "Checked out")) setRk((k) => k + 1); }}>Check out</Button>}
            <Button onClick={() => setCorrect(todayIso())}>Request correction</Button>
          </div>
          {r && r.late_minutes > 0 && <p className="mt-2 text-xs text-warn-ink">Marked late by {r.late_minutes} min.</p>}
        </div>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Kpi label="Attendance rate" value={s ? `${Math.round(s.attendance_rate * 100)}%` : "–"} hint={s ? `${s.present} of ${s.working_days} working days` : undefined} />
          <Kpi label="Late arrivals" value={s?.late ?? "–"} hint={s ? `${s.late_minutes} min in total` : undefined} tone={s && s.late > 3 ? "warn" : undefined} />
          <Kpi label="Average day" value={s ? hours(s.avg_worked_minutes) : "–"} hint="Worked time after breaks" />
          <Kpi label="Overtime" value={s ? hours(s.overtime_minutes) : "–"} hint="Counted in blocks of 30 min or more" />
        </div>
      </div>
      <Panel title="Daily log" right={<Input type="month" value={month} max={thisMonth()} onChange={(e) => setMonth(e.target.value)} className="!h-8 !w-40" />} pad={false}>
        <ErrorState error={rec.error} onRetry={rec.reload} />
        {rec.loading && !rec.data ? <Loading /> : (
          <SimpleTable rows={rec.data?.records ?? []} empty="No attendance records this month." columns={[
            { key: "d", label: "Date", render: (x) => fmtDate(x.date, { weekday: "short", day: "numeric", month: "short" }) },
            { key: "i", label: "In", render: (x) => fmtTime(x.check_in) }, { key: "o", label: "Out", render: (x) => fmtTime(x.check_out) },
            { key: "w", label: "Worked", align: "r", render: (x) => x.worked_minutes ? hours(x.worked_minutes) : "–" },
            { key: "s", label: "Status", render: (x) => <span className="inline-flex gap-1.5"><Pill status={x.status} />{x.late_minutes > 0 && <Badge tone="warn">Late {x.late_minutes}m</Badge>}{x.overtime_minutes > 0 && <Badge>OT {hours(x.overtime_minutes)}</Badge>}</span> },
            { key: "src", label: "Source", render: (x) => <span className="text-ink2">{x.source}</span> },
            { key: "x", label: "", render: (x) => <button className="text-xs text-s1-ink hover:underline" onClick={() => setCorrect(x.date)}>Correct</button> },
          ]} />
        )}
      </Panel>
      {correct && <CorrectionForm date={correct} onClose={() => setCorrect(null)} onDone={() => { setCorrect(null); setRk((k) => k + 1); }} />}
    </div>
  );
}

function CorrectionForm({ date, onClose, onDone }: { date: string; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState({ date, check_in: "", check_out: "", reason: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Request an attendance correction" sub="Your manager approves it; the day is then recalculated."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || v.reason.length < 5 || (!v.check_in && !v.check_out)}
        onClick={async () => { if (await run(() => http.post(`${V1}/attendance/corrections`, { date: v.date, check_in: v.check_in || null, check_out: v.check_out || null, reason: v.reason }), "Correction requested")) onDone(); }}>Send request</Button></>}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Date"><Input type="date" value={v.date} max={todayIso()} onChange={(e) => setV({ ...v, date: e.target.value })} /></Field>
        <Field label="Check-in time"><Input type="time" value={v.check_in} onChange={(e) => setV({ ...v, check_in: e.target.value })} /></Field>
        <Field label="Check-out time"><Input type="time" value={v.check_out} onChange={(e) => setV({ ...v, check_out: e.target.value })} /></Field>
        <Field label="Reason" className="sm:col-span-3" required hint="For example: forgot to check out, client visit, power cut."><TextArea value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function Daily() {
  const lk = useLookups().data;
  const { can } = useMe();
  const [day, setDay] = useState(todayIso());
  const [dept, setDept] = useState("");
  const { data, error, loading, reload } = useApi<{ date: string; rows: { employee: Brief; status: string; check_in?: string | null; check_out?: string | null; late_minutes?: number; worked_minutes?: number }[]; counts: Record<string, number>; late: number }>(`${V1}/attendance/daily?day=${day}${dept ? `&department_id=${dept}` : ""}`);
  const order = ["present", "half_day", "on_leave", "absent", "not_checked_in", "holiday", "weekend"];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Input type="date" value={day} max={todayIso()} onChange={(e) => setDay(e.target.value)} className="!h-8 !w-40" />
        {can("attendance.read.org") && <Select className="!h-8 !w-auto" value={dept} onChange={setDept} placeholder="All departments" options={(lk?.departments ?? []).map((d) => ({ value: d.id, label: d.name }))} />}
        <div className="flex flex-wrap gap-1.5">{data && Object.entries(data.counts).sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([k, n]) => <Pill key={k} status={k} text={`${n} ${k.replace(/_/g, " ")}`} />)}
          {data && data.late > 0 && <Badge tone="warn">{data.late} late</Badge>}</div>
      </div>
      <ErrorState error={error} onRetry={reload} />
      <Panel pad={false}>{loading && !data ? <Loading /> : (
        <SimpleTable rows={data?.rows ?? []} empty="Nobody to show." columns={[
          { key: "e", label: "Employee", render: (x) => <Person p={x.employee} /> },
          { key: "s", label: "Status", render: (x) => <span className="inline-flex gap-1.5"><Pill status={x.status} />{(x.late_minutes ?? 0) > 0 && <Badge tone="warn">Late {x.late_minutes}m</Badge>}</span> },
          { key: "i", label: "In", render: (x) => fmtTime(x.check_in) }, { key: "o", label: "Out", render: (x) => fmtTime(x.check_out) },
          { key: "w", label: "Worked", align: "r", render: (x) => x.worked_minutes ? hours(x.worked_minutes) : "–" },
        ]} />
      )}</Panel>
    </div>
  );
}

function Monthly() {
  const lk = useLookups().data;
  const { can } = useMe();
  const [month, setMonth] = useState(thisMonth());
  const [dept, setDept] = useState("");
  const { data, error, loading, reload } = useApi<{ month: string; rows: ({ employee: Brief } & Summary)[] }>(`${V1}/attendance/monthly?month=${month}${dept ? `&department_id=${dept}` : ""}`);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Input type="month" value={month} max={thisMonth()} onChange={(e) => setMonth(e.target.value)} className="!h-8 !w-40" />
        {can("attendance.read.org") && <Select className="!h-8 !w-auto" value={dept} onChange={setDept} placeholder="All departments" options={(lk?.departments ?? []).map((d) => ({ value: d.id, label: d.name }))} />}
        <span className="text-xs text-ink2">Payroll uses this register for loss-of-pay days.</span>
      </div>
      <ErrorState error={error} onRetry={reload} />
      <Panel pad={false}>{loading && !data ? <Loading /> : (
        <SimpleTable rows={data?.rows ?? []} columns={[
          { key: "e", label: "Employee", render: (x) => <Person p={x.employee} /> },
          { key: "w", label: "Working days", align: "r", render: (x) => x.working_days },
          { key: "p", label: "Present", align: "r", render: (x) => x.present },
          { key: "a", label: "Absent", align: "r", render: (x) => <span className={x.absent ? "text-crit-ink" : ""}>{x.absent}</span> },
          { key: "l", label: "Leave", align: "r", render: (x) => x.on_leave },
          { key: "late", label: "Late", align: "r", render: (x) => <span className={x.late > 3 ? "text-warn-ink" : ""}>{x.late}</span> },
          { key: "ot", label: "Overtime", align: "r", render: (x) => hours(x.overtime_minutes) },
          { key: "r", label: "Rate", align: "r", render: (x) => `${Math.round(x.attendance_rate * 100)}%` },
        ]} />
      )}</Panel>
    </div>
  );
}

function Corrections() {
  const { can } = useMe();
  const approver = can("attendance.approve.team", "attendance.approve.org");
  const [view, setView] = useState(approver ? "approvals" : "mine");
  const [rk, setRk] = useState(0);
  const { run } = useAction();
  const decide = async (c: Corr, approve: boolean, note: string) => { if (await run(() => http.post(`${V1}/attendance/corrections/${c.id}/decide`, { approve, note: note || null }), approve ? "Correction approved" : "Correction rejected")) setRk((k) => k + 1); };
  return (
    <div>
      {approver && <div className="mb-3"><Select className="!w-auto" value={view} onChange={setView} options={[{ value: "approvals", label: "Waiting for me" }, { value: "mine", label: "My requests" }, { value: "all", label: can("attendance.approve.org") ? "All requests" : "Team requests" }]} /></div>}
      <DataTable<Corr> path={`${V1}/attendance/corrections`} params={{ view }} reloadKey={rk} searchPlaceholder={null} rowKey={(r) => r.id}
        empty={view === "approvals" ? "No corrections are waiting for you." : "No correction requests."}
        columns={[
          ...(view !== "mine" ? [{ key: "e", label: "Employee", render: (c: Corr) => <Person p={c.employee} /> }] : []),
          { key: "d", label: "Date", sort: "date", render: (c) => fmtDate(c.date) },
          { key: "t", label: "Requested times", render: (c) => `${c.check_in ? fmtTime(c.check_in) : "–"} → ${c.check_out ? fmtTime(c.check_out) : "–"}` },
          { key: "r", label: "Reason", render: (c) => <span className="text-ink2">{c.reason}</span> },
          { key: "s", label: "Status", render: (c) => <span title={c.decision_note ?? undefined}><Pill status={c.status} /></span> },
          { key: "x", label: "", render: (c) => c.can_act ? <span className="flex gap-1.5">
            <ConfirmButton title="Reject correction?" withNote="Note for the employee" onConfirm={(n) => decide(c, false, n)}>Reject</ConfirmButton>
            <ConfirmButton kind="primary" title="Approve correction?" body="The day's status, late minutes and overtime are recalculated from the corrected times." onConfirm={(n) => decide(c, true, n)}>Approve</ConfirmButton>
          </span> : null },
        ]} />
    </div>
  );
}

type Shift = { id: number; name: string; start_time: string; end_time: string; grace_minutes: number; break_minutes: number; working_days: string; is_default: boolean; employees: number };
function Shifts() {
  const { data, error, reload } = useApi<Shift[]>(`${V1}/attendance/shifts`);
  const lk = useLookups().data;
  const [edit, setEdit] = useState<Partial<Shift> | null>(null);
  const [assign, setAssign] = useState<{ shift_id: string; employee_ids: number[] } | null>(null);
  const { run } = useAction();
  const save = async () => {
    if (!edit) return;
    const body = { name: edit.name, start_time: edit.start_time, end_time: edit.end_time, grace_minutes: Number(edit.grace_minutes ?? 10), break_minutes: Number(edit.break_minutes ?? 60), working_days: edit.working_days ?? "Mon,Tue,Wed,Thu,Fri", is_default: !!edit.is_default };
    if (await run(() => edit.id ? http.patch(`${V1}/attendance/shifts/${edit.id}`, body) : http.post(`${V1}/attendance/shifts`, body), "Shift saved")) { setEdit(null); reload(); }
  };
  return (
    <Panel title="Shifts" sub="Late marks use start time plus grace. A break is deducted from days longer than 5 hours."
      right={<div className="flex gap-2"><Button onClick={() => setAssign({ shift_id: String(data?.[0]?.id ?? ""), employee_ids: [] })}>Assign people</Button><Button kind="primary" icon="plus" onClick={() => setEdit({ name: "", start_time: "09:30", end_time: "18:30", grace_minutes: 10, break_minutes: 60, working_days: "Mon,Tue,Wed,Thu,Fri" })}>New shift</Button></div>}>
      <ErrorState error={error} onRetry={reload} />
      <SimpleTable rows={data ?? []} onRow={setEdit} columns={[
        { key: "n", label: "Shift", render: (s) => <>{s.name} {s.is_default && <Badge tone="accent">Default</Badge>}</> },
        { key: "t", label: "Hours", render: (s) => `${s.start_time}–${s.end_time}` },
        { key: "g", label: "Grace", align: "r", render: (s) => `${s.grace_minutes} min` },
        { key: "b", label: "Break", align: "r", render: (s) => `${s.break_minutes} min` },
        { key: "d", label: "Days", render: (s) => <span className="text-ink2">{s.working_days.replace(/,/g, ", ")}</span> },
        { key: "e", label: "People", align: "r", render: (s) => s.employees },
      ]} />
      {edit && (
        <Modal open onClose={() => setEdit(null)} title={edit.id ? `Edit ${edit.name}` : "New shift"} footer={<><Button kind="ghost" onClick={() => setEdit(null)}>Cancel</Button><Button kind="primary" disabled={!edit.name} onClick={save}>Save</Button></>}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name" className="sm:col-span-2"><Input value={edit.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Start"><Input type="time" value={edit.start_time ?? ""} onChange={(e) => setEdit({ ...edit, start_time: e.target.value })} /></Field>
            <Field label="End"><Input type="time" value={edit.end_time ?? ""} onChange={(e) => setEdit({ ...edit, end_time: e.target.value })} /></Field>
            <Field label="Grace (minutes)"><Input type="number" value={edit.grace_minutes ?? 10} onChange={(e) => setEdit({ ...edit, grace_minutes: Number(e.target.value) })} /></Field>
            <Field label="Break (minutes)"><Input type="number" value={edit.break_minutes ?? 60} onChange={(e) => setEdit({ ...edit, break_minutes: Number(e.target.value) })} /></Field>
            <Field label="Working days" className="sm:col-span-2" hint="Comma-separated, e.g. Mon,Tue,Wed,Thu,Fri"><Input value={edit.working_days ?? ""} onChange={(e) => setEdit({ ...edit, working_days: e.target.value })} /></Field>
          </div>
        </Modal>
      )}
      {assign && (
        <Modal open onClose={() => setAssign(null)} title="Assign people to a shift" footer={<><Button kind="ghost" onClick={() => setAssign(null)}>Cancel</Button>
          <Button kind="primary" disabled={!assign.employee_ids.length} onClick={async () => { if (await run(() => http.post(`${V1}/attendance/shifts/assign`, { shift_id: Number(assign.shift_id), employee_ids: assign.employee_ids }), "Shift assigned")) { setAssign(null); reload(); } }}>Assign {assign.employee_ids.length || ""}</Button></>}>
          <Field label="Shift"><Select value={assign.shift_id} onChange={(x) => setAssign({ ...assign, shift_id: x })} options={(data ?? []).map((s) => ({ value: s.id, label: s.name }))} /></Field>
          <div className="mt-3 max-h-72 overflow-y-auto rounded-md border border-line">
            {(lk?.people ?? []).map((p) => (
              <label key={p.id} className="flex cursor-pointer items-center gap-2 border-b border-line2 px-3 py-1.5 text-[13px] last:border-0 hover:bg-raised">
                <input type="checkbox" checked={assign.employee_ids.includes(p.id)} onChange={(e) => setAssign({ ...assign, employee_ids: e.target.checked ? [...assign.employee_ids, p.id] : assign.employee_ids.filter((x) => x !== p.id) })} />
                {p.name} <span className="text-ink3">{p.code}</span>
              </label>
            ))}
          </div>
        </Modal>
      )}
      <p className="mt-3 flex items-center gap-1.5 text-[11px] text-ink3"><Icon name="info" size={12} />Holidays are managed under Leave → Holidays.</p>
    </Panel>
  );
}
