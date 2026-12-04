import { useState } from "react";
import { Icon } from "../../components/icons";
import { Badge, Button } from "../../components/ui";
import { http, qs, V1, type Brief } from "../api";
import {
  Check, ConfirmButton, DataTable, ErrorState, Field, Input, KVList, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable, Tabs,
  TextArea, downloadUrl, fmtDate, inr, label, todayIso, toast, useAction, useApi, useFormState, useMe,
} from "../kit";
import { go, setQuery, useRoute } from "../router";

export type Lookups = {
  departments: { id: number; name: string; code: string }[]; designations: { id: number; title: string; level: number; department_id: number | null }[];
  branches: { id: number; name: string }[]; shifts: { id: number; name: string; start: string; end: string }[];
  leave_types: { id: number; code: string; name: string; is_paid: boolean; color: string; allow_half_day: boolean }[];
  people: { id: number; name: string; code: string }[]; structures?: { id: number; name: string }[];
};
type Row = Brief & { first_name: string; last_name: string; work_email: string; work_phone: string | null; department_id: number; branch: string; status: string;
  work_mode: string; manager: Brief | null; is_sample: boolean; join_date?: string; employment_type?: string };

export function useLookups() { return useApi<Lookups>(`${V1}/lookups`); }

export default function Employees() {
  const route = useRoute();
  if (route.parts[0]) return <EmployeeDetail id={Number(route.parts[0])} />;
  return <Directory />;
}

function Directory() {
  const { can, me } = useMe();
  const route = useRoute();
  const lk = useLookups().data;
  const [dept, setDept] = useState(route.query.get("department") ?? "");
  const [branch, setBranch] = useState("");
  const [status, setStatus] = useState(route.query.get("status") ?? "");
  const scope = route.query.get("scope") === "team" ? "team" : "all";
  const [adding, setAdding] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const hr = can("employee.read.org");
  const params = { department_id: dept, branch_id: branch, status, scope };
  return (
    <div>
      <PageHeader title="Employees" sample={me.organization.is_sample}
        sub={hr ? "Everyone in the organisation. Personal and salary details open only for roles allowed to see them." : "The company directory. Your own record has more detail under My profile."}
        actions={<>
          {hr && <Button icon="download" onClick={() => downloadUrl(`${V1}/employees/export${qs({ department_id: dept, branch_id: branch, status })}`)}>Export CSV</Button>}
          {can("employee.write") && <Button kind="primary" icon="plus" onClick={() => setAdding(true)}>Add employee</Button>}
        </>} />
      {me.team_size > 0 && (
        <Tabs value={scope} onChange={(v) => setQuery("scope", v === "team" ? "team" : null)}
          tabs={[{ key: "all", label: "Directory" }, { key: "team", label: "My team", count: me.team_size }]} />
      )}
      <DataTable<Row> path={`${V1}/employees`} params={params} reloadKey={reloadKey} rowKey={(r) => r.id}
        searchPlaceholder="Search name, ID or email" onRow={(r) => go(`/employees/${r.id}`)}
        toolbar={<>
          <Select className="!w-auto" value={dept} onChange={setDept} placeholder="All departments" options={(lk?.departments ?? []).map((d) => ({ value: d.id, label: d.name }))} />
          <Select className="!w-auto" value={branch} onChange={setBranch} placeholder="All locations" options={(lk?.branches ?? []).map((d) => ({ value: d.id, label: d.name }))} />
          <Select className="!w-auto" value={status} onChange={setStatus} placeholder="Current employees"
            options={[{ value: "active", label: "Active" }, { value: "probation", label: "On probation" }, { value: "notice", label: "Serving notice" }, { value: "inactive", label: "Inactive" }, ...(hr ? [{ value: "exited", label: "Former employees" }, { value: "all", label: "Everyone" }] : [])]} />
        </>}
        columns={[
          { key: "name", label: "Name", sort: "name", render: (r) => <Person p={r} sub={`${r.code} · ${r.designation ?? ""}`} /> },
          { key: "dept", label: "Department", render: (r) => <span className="text-ink2">{r.department}</span> },
          { key: "branch", label: "Location", render: (r) => <span className="text-ink2">{r.branch}</span> },
          { key: "manager", label: "Manager", render: (r) => <span className="text-ink2">{r.manager?.name ?? "–"}</span> },
          { key: "status", label: "Status", sort: "status", render: (r) => <Pill status={r.status} /> },
          { key: "join", label: "Joined", sort: "join_date", render: (r) => <span className="text-ink2">{r.join_date ? fmtDate(r.join_date) : "–"}</span> },
        ]} />
      {adding && lk && <AddEmployee lk={lk} onClose={() => setAdding(false)} onDone={(id) => { setAdding(false); setReloadKey((k) => k + 1); go(`/employees/${id}`); }} />}
    </div>
  );
}

function AddEmployee({ lk, onClose, onDone }: { lk: Lookups; onClose: () => void; onDone: (id: number) => void }) {
  const { can } = useMe();
  const f = useFormState({ first_name: "", last_name: "", work_email: "", work_phone: "", gender: "", date_of_birth: "", department_id: "", designation_id: "",
    branch_id: "", manager_id: "", shift_id: "", employment_type: "full_time", work_mode: "office", join_date: todayIso(), notice_period_days: "30",
    annual_ctc: "", structure_id: "", start_onboarding: true, create_login: true });
  const { busy, run } = useAction();
  const v = f.v;
  const submit = async () => {
    const body: Record<string, unknown> = { ...v, notice_period_days: Number(v.notice_period_days) };
    for (const k of ["department_id", "designation_id", "branch_id", "manager_id", "shift_id", "structure_id"]) body[k] = v[k as keyof typeof v] ? Number(v[k as keyof typeof v]) : null;
    for (const k of ["gender", "date_of_birth", "work_phone", "annual_ctc"]) if (!body[k]) body[k] = null;
    const r = await run(() => http.post<{ id: number; employee_code: string; temporary_password?: string }>(`${V1}/employees`, body), "Employee added");
    if (r) { if (r.temporary_password) toast(`Login created. Temporary password: ${r.temporary_password} (shown once)`, "info"); onDone(r.id); }
  };
  const desig = lk.designations.filter((d) => !v.department_id || !d.department_id || String(d.department_id) === v.department_id);
  return (
    <Modal open onClose={onClose} wide title="Add employee" sub="Creates the record, the joining history entry, pro-rated leave and, if chosen, a login and onboarding checklist."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !v.first_name || !v.last_name || !v.work_email || !v.department_id || !v.designation_id || !v.branch_id} onClick={submit}>Add employee</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="First name" required><Input {...f.bind("first_name")} /></Field>
        <Field label="Last name" required><Input {...f.bind("last_name")} /></Field>
        <Field label="Work email" required><Input type="email" {...f.bind("work_email")} /></Field>
        <Field label="Work phone"><Input {...f.bind("work_phone")} /></Field>
        <Field label="Department" required><Select value={v.department_id} onChange={(x) => f.set("department_id", x)} placeholder="Choose" options={lk.departments.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Designation" required><Select value={v.designation_id} onChange={(x) => f.set("designation_id", x)} placeholder="Choose" options={desig.map((d) => ({ value: d.id, label: d.title }))} /></Field>
        <Field label="Location" required><Select value={v.branch_id} onChange={(x) => f.set("branch_id", x)} placeholder="Choose" options={lk.branches.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Reporting manager"><Select value={v.manager_id} onChange={(x) => f.set("manager_id", x)} placeholder="None" options={lk.people.map((d) => ({ value: d.id, label: `${d.name} (${d.code})` }))} /></Field>
        <Field label="Joining date" required><Input type="date" {...f.bind("join_date")} /></Field>
        <Field label="Employment type"><Select value={v.employment_type} onChange={(x) => f.set("employment_type", x)} options={["full_time", "part_time", "contract", "intern"].map((x) => ({ value: x, label: label(x) }))} /></Field>
        <Field label="Work mode"><Select value={v.work_mode} onChange={(x) => f.set("work_mode", x)} options={["office", "hybrid", "remote"].map((x) => ({ value: x, label: label(x) }))} /></Field>
        <Field label="Shift"><Select value={v.shift_id} onChange={(x) => f.set("shift_id", x)} placeholder="Default shift" options={lk.shifts.map((s) => ({ value: s.id, label: `${s.name} (${s.start}–${s.end})` }))} /></Field>
        <Field label="Gender"><Select value={v.gender} onChange={(x) => f.set("gender", x)} placeholder="Not recorded" options={["Male", "Female", "Non-binary", "Prefer not to say"].map((x) => ({ value: x, label: x }))} /></Field>
        <Field label="Date of birth"><Input type="date" {...f.bind("date_of_birth")} /></Field>
        <Field label="Notice period (days)"><Input type="number" min={0} max={180} {...f.bind("notice_period_days")} /></Field>
        {can("employee.salary.read") && <>
          <Field label="Annual CTC (₹)" hint="Optional. Visible only to salary-authorised roles."><Input type="number" min={0} {...f.bind("annual_ctc")} /></Field>
          <Field label="Salary structure"><Select value={v.structure_id} onChange={(x) => f.set("structure_id", x)} placeholder="Default" options={(lk.structures ?? []).map((s) => ({ value: s.id, label: s.name }))} /></Field>
        </>}
      </div>
      <div className="mt-4 flex flex-wrap gap-5">
        <Check checked={v.start_onboarding} onChange={(x) => f.set("start_onboarding", x)}>Start onboarding checklist</Check>
        <Check checked={v.create_login} onChange={(x) => f.set("create_login", x)}>Create a login</Check>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- employee record
type Detail = Row & {
  reports: Brief[]; access: { job: boolean; personal: boolean; salary: boolean; edit: boolean };
  gender?: string; date_of_birth?: string; employment_type?: string; join_date?: string; probation_end_date?: string | null; confirmation_date?: string | null;
  notice_period_days?: number; exit_date?: string | null; exit_reason?: string | null; shift?: string; shift_id?: number; tenure_days?: number; designation_id: number; branch_id: number; manager_id: number | null;
  history?: { date: string; type: string; summary: string; from: string | null; to: string | null }[];
  documents?: { id: number; title: string; category: string; expires_on: string | null; updated_at: string }[];
  leave_balances?: { code: string; name: string; available: string }[];
  personal?: Record<string, string | null>; emergency_contacts?: { id: number; name: string; relationship: string; phone: string; email: string | null; is_primary: boolean }[];
  compensation?: { id: number; annual_ctc: string; structure: string; effective_from: string; effective_to: string | null; reason: string }[];
  has_login?: boolean;
};

export function EmployeeDetail({ id, self = false }: { id: number; self?: boolean }) {
  const { can, me } = useMe();
  const { data: e, error, loading, reload } = useApi<Detail>(`${V1}/employees/${id}`);
  const lk = useLookups().data;
  const [tab, setTab] = useState("overview");
  const [edit, setEdit] = useState<null | "job" | "personal" | "comp" | "contact">(null);
  const [life, setLife] = useState<string | null>(null);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading && !e) return <Loading rows={8} />;
  if (!e) return null;
  const isSelf = me.employee?.id === e.id;
  const tabs = [{ key: "overview", label: "Overview" },
    ...(e.personal ? [{ key: "personal", label: "Personal" }] : []),
    ...(e.compensation ? [{ key: "pay", label: "Compensation" }] : []),
    ...(e.documents ? [{ key: "docs", label: "Documents", count: e.documents.length }] : []),
    ...(e.history ? [{ key: "history", label: "History" }] : [])];
  const actions = e.access.edit && !isSelf ? LIFECYCLE.filter((a) => a.from.includes(e.status)) : [];
  return (
    <div>
      {!self && <a href="#/employees" className="mb-3 inline-flex items-center gap-1 text-xs text-ink2 hover:text-ink"><Icon name="chevron" size={12} className="rotate-180" />Employees</a>}
      <div className="mb-4 flex flex-wrap items-start gap-4 rounded-lg border border-line bg-panel p-4">
        <span className="flex h-14 w-14 items-center justify-center rounded-full bg-s1/12 text-lg font-semibold text-s1-ink">{e.first_name[0]}{e.last_name[0]}</span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2"><h1 className="text-lg font-semibold text-ink">{e.name}</h1><Pill status={e.status} />{e.is_sample && <Badge tone="warn">Sample</Badge>}</div>
          <div className="text-[13px] text-ink2">{e.designation} · {e.department} · {e.branch}</div>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink2"><span>{e.code}</span><span>{e.work_email}</span>{e.work_phone && <span>{e.work_phone}</span>}{e.manager && <span>Reports to <a className="text-s1-ink hover:underline" href={`#/employees/${e.manager.id}`}>{e.manager.name}</a></span>}</div>
        </div>
        <div className="flex flex-wrap gap-2">
          {e.access.edit && !isSelf && <Button icon="edit" onClick={() => setEdit("job")}>Edit job details</Button>}
          {actions.length > 0 && <Select className="!h-8 !w-auto text-xs" value="" onChange={(x) => setLife(x)} placeholder="Change status…" options={actions.map((a) => ({ value: a.key, label: a.label }))} />}
        </div>
      </div>
      {!e.access.job && <p className="mb-4 flex items-center gap-2 rounded-md border border-line bg-sunken px-3 py-2 text-xs text-ink2"><Icon name="lock" size={13} />Directory view. Job, personal and pay details are visible to the person, their managers and HR.</p>}
      {e.access.job && <Tabs value={tab} onChange={setTab} tabs={tabs} />}
      {e.access.job && tab === "overview" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <Panel title="Job" className="lg:col-span-2">
            <KVList rows={[["Employee ID", e.code], ["Employment type", label(e.employment_type)], ["Work mode", label(e.work_mode)], ["Shift", e.shift],
              ["Joined", fmtDate(e.join_date)], ["Tenure", e.tenure_days != null ? `${Math.floor(e.tenure_days / 365)} y ${Math.floor((e.tenure_days % 365) / 30)} m` : "–"],
              ["Probation ends", fmtDate(e.probation_end_date)], ["Confirmed", fmtDate(e.confirmation_date)], ["Notice period", `${e.notice_period_days} days`],
              ...(e.exit_date ? [["Last day", fmtDate(e.exit_date)], ["Exit reason", e.exit_reason]] as [string, string | null | undefined][] : []),
              ["Gender", e.gender], ["Date of birth", e.date_of_birth ? fmtDate(e.date_of_birth) : null]]} />
          </Panel>
          <div className="space-y-4">
            {e.leave_balances && <Panel title="Leave balance"><ul className="space-y-1.5">{e.leave_balances.map((b) => <li key={b.code} className="flex justify-between text-[13px]"><span className="text-ink2">{b.name}</span><span className="num font-medium">{Number(b.available)}</span></li>)}</ul></Panel>}
            {e.reports.length > 0 && <Panel title={`Direct reports (${e.reports.length})`}><ul className="space-y-2">{e.reports.map((r) => <li key={r.id}><a href={`#/employees/${r.id}`} className="hover:underline"><Person p={r} /></a></li>)}</ul></Panel>}
          </div>
        </div>
      )}
      {tab === "personal" && e.personal && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="Personal details" sub="Sensitive. Every view by someone other than the employee is written to the audit log."
            right={(isSelf || (can("employee.personal.read") && can("employee.write"))) && <Button icon="edit" onClick={() => setEdit("personal")}>Edit</Button>}>
            <KVList rows={[["Personal email", e.personal.personal_email], ["Personal phone", e.personal.personal_phone], ["Address", [e.personal.address_line, e.personal.city, e.personal.state, e.personal.postal_code].filter(Boolean).join(", ")],
              ["Marital status", e.personal.marital_status], ["Nationality", e.personal.nationality], ["National ID", <span className="mono">{e.personal.national_id}</span>],
              ["Bank", e.personal.bank_name], ["Account", <span className="mono">{e.personal.bank_account}</span>], ["IFSC", e.personal.bank_ifsc]]} />
            <p className="mt-3 text-[11px] text-ink3">ID and bank numbers are masked on screen. Payroll uses the full values server-side.</p>
          </Panel>
          <Panel title="Emergency contacts" right={(isSelf || (can("employee.personal.read") && can("employee.write"))) && <Button icon="plus" onClick={() => setEdit("contact")}>Add</Button>}>
            <SimpleTable rows={e.emergency_contacts ?? []} empty="No emergency contacts." columns={[
              { key: "n", label: "Name", render: (c) => <>{c.name}{c.is_primary && <Badge tone="accent">Primary</Badge>}</> },
              { key: "r", label: "Relationship", render: (c) => c.relationship },
              { key: "p", label: "Phone", render: (c) => c.phone },
              { key: "x", label: "", render: (c) => <button aria-label={`Remove ${c.name}`} className="text-ink3 hover:text-crit" onClick={async () => { await http.del(`${V1}/employees/${e.id}/emergency-contacts/${c.id}`); reload(); }}><Icon name="trash" /></button> },
            ]} />
          </Panel>
        </div>
      )}
      {tab === "pay" && e.compensation && (
        <Panel title="Compensation history" sub="Restricted to the employee, HR Admin and Finance. Changes apply from the effective date in payroll."
          right={can("payroll.manage") && <Button icon="plus" onClick={() => setEdit("comp")}>Revise salary</Button>}>
          <SimpleTable rows={e.compensation} columns={[
            { key: "f", label: "Effective", render: (c) => `${fmtDate(c.effective_from)} – ${c.effective_to ? fmtDate(c.effective_to) : "now"}` },
            { key: "c", label: "Annual CTC", align: "r", render: (c) => <b className="font-medium">{inr(c.annual_ctc)}</b> },
            { key: "m", label: "Monthly", align: "r", render: (c) => inr(Number(c.annual_ctc) / 12) },
            { key: "s", label: "Structure", render: (c) => c.structure },
            { key: "r", label: "Reason", render: (c) => <span className="text-ink2">{c.reason}</span> },
          ]} />
        </Panel>
      )}
      {tab === "docs" && e.documents && (
        <Panel title="Documents" right={<a href="#/documents" className="text-xs text-s1-ink hover:underline">Open documents</a>}>
          <SimpleTable rows={e.documents} empty="No documents." columns={[
            { key: "t", label: "Title", render: (d) => <a className="hover:underline" href={`${V1}/documents/${d.id}/download`}>{d.title}</a> },
            { key: "c", label: "Category", render: (d) => label(d.category) },
            { key: "e", label: "Expires", render: (d) => fmtDate(d.expires_on) },
          ]} />
        </Panel>
      )}
      {tab === "history" && e.history && (
        <Panel title="Employment history">
          <ol className="relative ml-2 border-l border-line pl-5">
            {e.history.map((h, i) => (
              <li key={i} className="mb-4 last:mb-0"><span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full border-2 border-panel bg-s1" />
                <div className="text-xs text-ink2">{fmtDate(h.date)} · {label(h.type)}</div><div className="text-[13px] text-ink">{h.summary}</div>
                {(h.from || h.to) && <div className="text-xs text-ink2">{h.from ?? "–"} → {h.to ?? "–"}</div>}
              </li>
            ))}
          </ol>
        </Panel>
      )}
      {edit === "job" && lk && <EditJob e={e} lk={lk} onClose={() => setEdit(null)} onDone={() => { setEdit(null); reload(); }} />}
      {edit === "personal" && e.personal && <EditPersonal e={e} onClose={() => setEdit(null)} onDone={() => { setEdit(null); reload(); }} />}
      {edit === "contact" && <AddContact id={e.id} onClose={() => setEdit(null)} onDone={() => { setEdit(null); reload(); }} />}
      {edit === "comp" && lk && <ReviseSalary e={e} lk={lk} onClose={() => setEdit(null)} onDone={() => { setEdit(null); reload(); }} />}
      {life && <Lifecycle e={e} action={life} onClose={() => setLife(null)} onDone={() => { setLife(null); reload(); }} />}
    </div>
  );
}

const LIFECYCLE = [
  { key: "confirm", label: "Confirm after probation", from: ["probation"] },
  { key: "extend_probation", label: "Extend probation", from: ["probation"] },
  { key: "start_notice", label: "Start notice period", from: ["active", "probation"] },
  { key: "exit", label: "Record exit", from: ["notice", "active", "probation", "inactive"] },
  { key: "deactivate", label: "Deactivate", from: ["active"] },
  { key: "reactivate", label: "Reactivate", from: ["inactive", "exited"] },
];

function Lifecycle({ e, action, onClose, onDone }: { e: Detail; action: string; onClose: () => void; onDone: () => void }) {
  const a = LIFECYCLE.find((x) => x.key === action)!;
  const [date, setDate] = useState(todayIso()); const [note, setNote] = useState(""); const [reason, setReason] = useState("");
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title={`${a.label}: ${e.name}`} sub={action === "extend_probation" ? "The date is the new probation end date." : "Recorded in employment history and the audit log."}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy} onClick={async () => { if (await run(() => http.post(`${V1}/employees/${e.id}/lifecycle`, { action, effective_date: date, note: note || null, exit_reason: reason || null }), "Status updated")) onDone(); }}>{a.label}</Button></>}>
      <div className="space-y-3">
        <Field label={action === "extend_probation" ? "New probation end date" : "Effective date"}><Input type="date" value={date} onChange={(x) => setDate(x.target.value)} /></Field>
        {action === "exit" && <Field label="Exit reason"><Input value={reason} onChange={(x) => setReason(x.target.value)} /></Field>}
        <Field label="Note"><TextArea value={note} onChange={(x) => setNote(x.target.value)} /></Field>
      </div>
    </Modal>
  );
}

function EditJob({ e, lk, onClose, onDone }: { e: Detail; lk: Lookups; onClose: () => void; onDone: () => void }) {
  const f = useFormState({ department_id: String(e.department_id ?? ""), designation_id: String(e.designation_id ?? ""), branch_id: String(e.branch_id ?? ""),
    manager_id: String(e.manager_id ?? ""), shift_id: String(e.shift_id ?? ""), work_mode: e.work_mode ?? "office", employment_type: e.employment_type ?? "full_time",
    work_phone: e.work_phone ?? "", notice_period_days: String(e.notice_period_days ?? 30) });
  const { busy, run } = useAction();
  const save = async () => {
    const v = f.v;
    const body = { ...v, department_id: Number(v.department_id), designation_id: Number(v.designation_id), branch_id: Number(v.branch_id),
      manager_id: v.manager_id ? Number(v.manager_id) : null, shift_id: v.shift_id ? Number(v.shift_id) : null, notice_period_days: Number(v.notice_period_days), work_phone: v.work_phone || null };
    if (await run(() => http.patch(`${V1}/employees/${e.id}`, body), "Saved")) onDone();
  };
  return (
    <Modal open onClose={onClose} wide title={`Edit job details: ${e.name}`} sub="Department, role, location and manager changes are recorded in employment history."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy} onClick={save}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Department"><Select value={f.v.department_id} onChange={(x) => f.set("department_id", x)} options={lk.departments.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Designation"><Select value={f.v.designation_id} onChange={(x) => f.set("designation_id", x)} options={lk.designations.map((d) => ({ value: d.id, label: d.title }))} /></Field>
        <Field label="Location"><Select value={f.v.branch_id} onChange={(x) => f.set("branch_id", x)} options={lk.branches.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Reporting manager"><Select value={f.v.manager_id} onChange={(x) => f.set("manager_id", x)} placeholder="None" options={lk.people.filter((p) => p.id !== e.id).map((d) => ({ value: d.id, label: `${d.name} (${d.code})` }))} /></Field>
        <Field label="Shift"><Select value={f.v.shift_id} onChange={(x) => f.set("shift_id", x)} placeholder="Default" options={lk.shifts.map((s) => ({ value: s.id, label: s.name }))} /></Field>
        <Field label="Work mode"><Select value={f.v.work_mode} onChange={(x) => f.set("work_mode", x)} options={["office", "hybrid", "remote"].map((x) => ({ value: x, label: label(x) }))} /></Field>
        <Field label="Employment type"><Select value={f.v.employment_type} onChange={(x) => f.set("employment_type", x)} options={["full_time", "part_time", "contract", "intern"].map((x) => ({ value: x, label: label(x) }))} /></Field>
        <Field label="Notice period (days)"><Input type="number" {...f.bind("notice_period_days")} /></Field>
        <Field label="Work phone"><Input {...f.bind("work_phone")} /></Field>
      </div>
    </Modal>
  );
}

function EditPersonal({ e, onClose, onDone }: { e: Detail; onClose: () => void; onDone: () => void }) {
  const p = e.personal ?? {};
  const f = useFormState({ personal_email: p.personal_email ?? "", personal_phone: p.personal_phone ?? "", address_line: p.address_line ?? "", city: p.city ?? "",
    state: p.state ?? "", postal_code: p.postal_code ?? "", marital_status: p.marital_status ?? "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Edit personal details" sub="Bank and ID changes go through HR with a supporting document."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy} onClick={async () => {
        const body = Object.fromEntries(Object.entries(f.v).map(([k, v]) => [k, v || null]));
        if (await run(() => http.patch(`${V1}/employees/${e.id}/personal`, body), "Saved")) onDone();
      }}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Personal email"><Input type="email" {...f.bind("personal_email")} /></Field>
        <Field label="Personal phone"><Input {...f.bind("personal_phone")} /></Field>
        <Field label="Address" className="sm:col-span-2"><Input {...f.bind("address_line")} /></Field>
        <Field label="City"><Input {...f.bind("city")} /></Field>
        <Field label="State"><Input {...f.bind("state")} /></Field>
        <Field label="Postal code"><Input {...f.bind("postal_code")} /></Field>
        <Field label="Marital status"><Select value={f.v.marital_status} onChange={(x) => f.set("marital_status", x)} placeholder="Not recorded" options={["Single", "Married", "Other"].map((x) => ({ value: x, label: x }))} /></Field>
      </div>
    </Modal>
  );
}

function AddContact({ id, onClose, onDone }: { id: number; onClose: () => void; onDone: () => void }) {
  const f = useFormState({ name: "", relationship: "", phone: "", email: "", is_primary: false });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Add emergency contact"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !f.v.name || !f.v.phone} onClick={async () => { if (await run(() => http.post(`${V1}/employees/${id}/emergency-contacts`, { ...f.v, email: f.v.email || null }), "Contact added")) onDone(); }}>Add</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" required><Input {...f.bind("name")} /></Field>
        <Field label="Relationship" required><Input {...f.bind("relationship")} /></Field>
        <Field label="Phone" required><Input {...f.bind("phone")} /></Field>
        <Field label="Email"><Input type="email" {...f.bind("email")} /></Field>
      </div>
      <div className="mt-3"><Check checked={f.v.is_primary} onChange={(x) => f.set("is_primary", x)}>Primary contact</Check></div>
    </Modal>
  );
}

function ReviseSalary({ e, lk, onClose, onDone }: { e: Detail; lk: Lookups; onClose: () => void; onDone: () => void }) {
  const cur = e.compensation?.[0];
  const f = useFormState({ annual_ctc: cur?.annual_ctc ?? "", structure_id: String(lk.structures?.[0]?.id ?? ""), effective_from: todayIso(), reason: "Annual increment" });
  const { busy, run } = useAction();
  const pct = cur && f.v.annual_ctc ? ((Number(f.v.annual_ctc) / Number(cur.annual_ctc) - 1) * 100).toFixed(1) : null;
  return (
    <Modal open onClose={onClose} title={`Revise salary: ${e.name}`} sub="The current record is closed the day before the new one starts. Payroll prorates any month that spans the change."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><ConfirmButton kind="primary" title="Save the salary revision?" body={`New annual CTC ${inr(f.v.annual_ctc)} from ${fmtDate(f.v.effective_from)}${pct ? ` (${pct}% change)` : ""}. This is written to the audit log.`}
        onConfirm={async () => { if (await run(() => http.post(`${V1}/employees/${e.id}/compensation`, { ...f.v, structure_id: Number(f.v.structure_id) }), "Salary revised")) onDone(); }} disabled={busy || !f.v.annual_ctc}>Save revision</ConfirmButton></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="New annual CTC (₹)" hint={cur ? `Current ${inr(cur.annual_ctc)}${pct ? ` · change ${pct}%` : ""}` : undefined}><Input type="number" {...f.bind("annual_ctc")} /></Field>
        <Field label="Structure"><Select value={f.v.structure_id} onChange={(x) => f.set("structure_id", x)} options={(lk.structures ?? []).map((s) => ({ value: s.id, label: s.name }))} /></Field>
        <Field label="Effective from"><Input type="date" {...f.bind("effective_from")} /></Field>
        <Field label="Reason"><Input {...f.bind("reason")} /></Field>
      </div>
    </Modal>
  );
}
