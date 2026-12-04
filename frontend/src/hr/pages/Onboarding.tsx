import { useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import {
  Check, ConfirmButton, ErrorState, Field, Input, KVList, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable, Tabs, TextArea,
  fmtDate, inr, label, todayIso, useAction, useApi, useFormState, useMe,
} from "../kit";
import { go, setQuery, useRoute } from "../router";
import { useLookups } from "./Employees";

type Kind = "onboarding" | "offboarding";
type Overview = { employee: Brief; status: string; join_date: string; exit_date: string | null; progress: Progress; next_task: { title: string; due_date: string | null; owner: string } | null };
type Progress = { total: number; done: number; overdue: number; pct: number };
type Task = { id: number; title: string; category: string; owner: string; due_date: string | null; status: string; completed_at: string | null; completed_by: string | null; notes: string | null; can_update: boolean };
type Asset = { id: number; asset_type: string; asset_tag: string; description: string | null; issued_on: string; returned_on: string | null; condition_on_return: string | null };
type Checklist = { employee: Brief; status: string; join_date: string; progress: Progress; tasks: Task[]; assets: Asset[] };
type Template = { id: number; kind: Kind; name: string; is_default: boolean; tasks: { title: string; category: string; owner: string; due_offset_days: number }[] };
type Exit = { id: number; employee: Brief; employee_id: number; exit_type: string; submitted_on: string; requested_last_day: string; approved_last_day: string | null;
  reason_category: string; reason: string; status: string; exit_interview_done: boolean; exit_interview_notes: string | null; settlement_status: string;
  settlement_amount: string | null; is_sample: boolean; can_decide?: boolean };

const OWNERS = ["hr", "it", "manager", "employee", "finance"].map((o) => ({ value: o, label: o === "hr" || o === "it" ? o.toUpperCase() : label(o) }));
const REASONS = ["career_growth", "compensation", "relocation", "higher_studies", "personal", "health", "other"].map((r) => ({ value: r, label: label(r) }));

export default function Onboarding() {
  const { can, me } = useMe();
  const route = useRoute();
  if (route.parts[0] === "employee" && route.parts[1]) return <EmployeeChecklist id={Number(route.parts[1])} kind={(route.query.get("kind") as Kind) || "onboarding"} />;
  const hr = can("onboarding.read");
  const tabs = [
    ...(hr ? [{ key: "joiners", label: "Joiners" }, { key: "leavers", label: "Leavers" }] : [{ key: "mine", label: "My checklist" }]),
    { key: "exits", label: hr ? "Exits" : "Resignation" },
    ...(can("onboarding.manage") ? [{ key: "templates", label: "Templates" }] : []),
  ];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : tabs[0].key;
  return (
    <div>
      <PageHeader title="Onboarding & exits" sample={me.organization.is_sample}
        sub={hr ? "Joining and leaving checklists, equipment, resignations, clearance and settlement." : "Your joining checklist and, if you ever need it, your resignation."} />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === tabs[0].key ? null : v)} tabs={tabs} />
      {tab === "joiners" && <Board kind="onboarding" />}
      {tab === "leavers" && <Board kind="offboarding" />}
      {tab === "mine" && (me.employee ? <ChecklistBody id={me.employee.id} kind="onboarding" /> : <Panel><p className="text-[13px] text-ink2">This account has no employee record.</p></Panel>)}
      {tab === "exits" && <Exits />}
      {tab === "templates" && <Templates />}
    </div>
  );
}

function Board({ kind }: { kind: Kind }) {
  const { can } = useMe();
  const [all, setAll] = useState(false);
  const [rk, setRk] = useState(0);
  const [starting, setStarting] = useState(false);
  const r = useApi<Overview[]>(`${V1}/onboarding/overview?kind=${kind}&include_completed=${all}`, [rk]);
  return (
    <Panel title={kind === "onboarding" ? "People joining" : "People leaving"} pad={false}
      sub={kind === "onboarding" ? "Each joiner gets the default checklist. Tasks are owned by HR, IT, the manager, finance or the joiner." : "Created when HR accepts a resignation. Clearance tasks and asset returns must close before the exit completes."}
      right={<div className="flex items-center gap-3"><Check checked={all} onChange={setAll}>Show completed</Check>
        {can("onboarding.manage") && kind === "onboarding" && <Button icon="plus" onClick={() => setStarting(true)}>Start checklist</Button>}</div>}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.loading && !r.data ? <Loading /> : (
        <SimpleTable rows={r.data ?? []} rowKey={(x) => x.employee.id} onRow={(x) => go(`#/onboarding/employee/${x.employee.id}?kind=${kind}`)}
          empty={kind === "onboarding" ? "No one is onboarding right now." : "No one is leaving right now."}
          columns={[
            { key: "e", label: "Employee", render: (x) => <Person p={x.employee} sub={x.employee.department} /> },
            { key: "d", label: kind === "onboarding" ? "Joins" : "Last day", render: (x) => fmtDate(kind === "onboarding" ? x.join_date : x.exit_date) },
            { key: "p", label: "Progress", render: (x) => <ProgressBar p={x.progress} /> },
            { key: "n", label: "Next task", render: (x) => x.next_task ? <div><div className="text-[13px]">{x.next_task.title}</div><div className="text-[11px] text-ink2">{label(x.next_task.owner)} · due {fmtDate(x.next_task.due_date)}</div></div> : <span className="text-ink2">All done</span> },
            { key: "o", label: "", render: (x) => x.progress.overdue ? <Badge tone="warn">{x.progress.overdue} overdue</Badge> : null },
          ]} />
      )}
      {starting && <StartChecklist onClose={() => setStarting(false)} onDone={() => { setStarting(false); setRk((k) => k + 1); }} />}
    </Panel>
  );
}

function ProgressBar({ p }: { p: Progress }) {
  return (
    <div className="flex min-w-[140px] items-center gap-2">
      <div className="h-1.5 flex-1 overflow-hidden rounded bg-raised"><div className="h-full rounded bg-s1" style={{ width: `${p.pct}%` }} /></div>
      <span className="num text-xs text-ink2">{p.done}/{p.total}</span>
    </div>
  );
}

function StartChecklist({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const lk = useLookups().data;
  const [emp, setEmp] = useState("");
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Start an onboarding checklist" sub="Copies the default onboarding template, with due dates counted from the joining date."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button>
        <Button kind="primary" disabled={!emp || busy} onClick={async () => { if (await run(() => http.post(`${V1}/onboarding/employees/${emp}/start?kind=onboarding`), "Checklist created")) onDone(); }}>Create</Button></>}>
      <Field label="Employee" required><Select value={emp} onChange={setEmp} placeholder="Choose…" options={(lk?.people ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))} /></Field>
    </Modal>
  );
}

function EmployeeChecklist({ id, kind }: { id: number; kind: Kind }) {
  return (
    <div>
      <button onClick={() => go(`#/onboarding${kind === "offboarding" ? "?tab=leavers" : ""}`)} className="mb-3 text-xs text-ink2 hover:text-ink">← Back to {kind === "onboarding" ? "joiners" : "leavers"}</button>
      <ChecklistBody id={id} kind={kind} />
    </div>
  );
}

function ChecklistBody({ id, kind }: { id: number; kind: Kind }) {
  const { can } = useMe();
  const r = useApi<Checklist>(`${V1}/onboarding/employees/${id}?kind=${kind}`);
  const { busy, run } = useAction();
  const [adding, setAdding] = useState(false);
  const [issuing, setIssuing] = useState(false);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  const c = r.data;
  const manage = can("onboarding.manage");
  const setStatus = async (t: Task, status: string) => { if (await run(() => http.patch(`${V1}/onboarding/tasks/${t.id}`, { status }))) r.reload(); };
  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-center gap-4">
          <Person p={c.employee} sub={`${c.employee.department ?? ""} · ${kind === "onboarding" ? `joins ${fmtDate(c.join_date)}` : "leaving"}`} />
          <div className="w-60"><ProgressBar p={c.progress} /></div>
          {c.progress.overdue > 0 && <Badge tone="warn">{c.progress.overdue} overdue</Badge>}
          <div className="ml-auto flex gap-2">
            {manage && <Button icon="plus" onClick={() => setAdding(true)}>Add task</Button>}
            {manage && <Button onClick={() => setIssuing(true)}>Issue equipment</Button>}
          </div>
        </div>
      </Panel>
      <Panel title={`${label(kind)} tasks`} pad={false}>
        <SimpleTable rows={c.tasks} rowKey={(t) => t.id} empty="No checklist yet. HR starts one from the joiners list."
          columns={[
            { key: "t", label: "Task", render: (t) => <div><div className={t.status === "done" ? "text-ink2 line-through" : ""}>{t.title}</div>{t.notes && <div className="text-[11px] text-ink2">{t.notes}</div>}</div> },
            { key: "c", label: "Category", render: (t) => label(t.category) },
            { key: "o", label: "Owner", render: (t) => t.owner === "hr" || t.owner === "it" ? t.owner.toUpperCase() : label(t.owner) },
            { key: "d", label: "Due", render: (t) => <span className={t.status === "pending" && t.due_date && t.due_date < todayIso() ? "text-warn-ink" : ""}>{fmtDate(t.due_date)}</span> },
            { key: "s", label: "Status", render: (t) => <div><Pill status={t.status} />{t.completed_by && <div className="mt-0.5 text-[11px] text-ink2">by {t.completed_by}</div>}</div> },
            { key: "a", label: "", align: "r", render: (t) => t.can_update ? (
              <div className="flex justify-end gap-1.5">
                {t.status === "pending" ? <Button disabled={busy} onClick={() => setStatus(t, "done")}>Mark done</Button> : <Button kind="ghost" disabled={busy} onClick={() => setStatus(t, "pending")}>Reopen</Button>}
                {manage && t.status === "pending" && <Button kind="ghost" disabled={busy} onClick={() => setStatus(t, "skipped")}>Skip</Button>}
              </div>) : null },
          ]} />
      </Panel>
      <Panel title="Equipment" pad={false}>
        <SimpleTable rows={c.assets} rowKey={(a) => a.id} empty="No equipment issued."
          columns={[
            { key: "t", label: "Item", render: (a) => <div><div>{a.asset_type}</div><div className="text-[11px] text-ink2">{a.description}</div></div> },
            { key: "g", label: "Asset tag", render: (a) => <span className="num">{a.asset_tag}</span> },
            { key: "i", label: "Issued", render: (a) => fmtDate(a.issued_on) },
            { key: "r", label: "Returned", render: (a) => a.returned_on ? `${fmtDate(a.returned_on)} · ${a.condition_on_return ?? ""}` : <Badge tone="neutral">With employee</Badge> },
            { key: "x", label: "", align: "r", render: (a) => manage && !a.returned_on ? <ReturnAsset a={a} onDone={r.reload} /> : null },
          ]} />
      </Panel>
      {adding && <AddTask emp={c.employee.id} kind={kind} onClose={() => setAdding(false)} onDone={() => { setAdding(false); r.reload(); }} />}
      {issuing && <IssueAsset emp={c.employee.id} onClose={() => setIssuing(false)} onDone={() => { setIssuing(false); r.reload(); }} />}
    </div>
  );
}

function AddTask({ emp, kind, onClose, onDone }: { emp: number; kind: Kind; onClose: () => void; onDone: () => void }) {
  const f = useFormState({ title: "", category: "general", owner: "hr", due_date: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Add a task"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || f.v.title.length < 2}
        onClick={async () => { if (await run(() => http.post(`${V1}/onboarding/tasks`, { ...f.v, employee_id: emp, kind, due_date: f.v.due_date || null }), "Task added")) onDone(); }}>Add</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Task" required className="sm:col-span-2"><Input {...f.bind("title")} maxLength={200} /></Field>
        <Field label="Category"><Input {...f.bind("category")} maxLength={40} /></Field>
        <Field label="Owner"><Select value={f.v.owner} onChange={(v) => f.set("owner", v)} options={OWNERS} /></Field>
        <Field label="Due date"><Input type="date" {...f.bind("due_date")} /></Field>
      </div>
    </Modal>
  );
}

function IssueAsset({ emp, onClose, onDone }: { emp: number; onClose: () => void; onDone: () => void }) {
  const f = useFormState({ asset_type: "Laptop", asset_tag: "", description: "", issued_on: todayIso() });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Issue equipment"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || f.v.asset_tag.length < 2}
        onClick={async () => { if (await run(() => http.post(`${V1}/onboarding/assets`, { ...f.v, employee_id: emp, description: f.v.description || null }), "Equipment recorded")) onDone(); }}>Issue</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Type" required><Input {...f.bind("asset_type")} /></Field>
        <Field label="Asset tag" required><Input {...f.bind("asset_tag")} placeholder="e.g. LT-0451" /></Field>
        <Field label="Description" className="sm:col-span-2"><Input {...f.bind("description")} /></Field>
        <Field label="Issued on"><Input type="date" {...f.bind("issued_on")} /></Field>
      </div>
    </Modal>
  );
}

function ReturnAsset({ a, onDone }: { a: Asset; onDone: () => void }) {
  const [cond, setCond] = useState("Good");
  return (
    <ConfirmButton title={`Record return of ${a.asset_tag}`} confirmLabel="Record return"
      body={<Field label="Condition"><Input value={cond} onChange={(e) => setCond(e.target.value)} /></Field>}
      onConfirm={async () => { await http.post(`${V1}/onboarding/assets/${a.id}/return`, { returned_on: todayIso(), condition: cond }); onDone(); }}>Returned</ConfirmButton>
  );
}

function Exits() {
  const { can, me } = useMe();
  const r = useApi<Exit[]>(`${V1}/onboarding/exits`);
  const [open, setOpen] = useState<Exit | null>(null);
  const [resigning, setResigning] = useState(false);
  const mine = r.data?.filter((x) => x.employee_id === me.employee?.id) ?? [];
  const hasOpen = mine.some((x) => ["submitted", "approved", "clearance"].includes(x.status));
  return (
    <Panel title="Exits" pad={false}
      sub={can("onboarding.manage") ? "HR approves exits and runs clearance. An exit completes only when clearance tasks are done and equipment is back." : "Resign here. Your manager and HR are notified; you can withdraw until HR accepts it."}
      right={me.employee && can("exit.self") && !hasOpen ? <Button onClick={() => setResigning(true)}>{can("onboarding.manage") ? "Record an exit" : "Submit resignation"}</Button> : undefined}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.loading && !r.data ? <Loading /> : (
        <SimpleTable rows={r.data ?? []} rowKey={(x) => x.id} onRow={setOpen} empty="No exits."
          columns={[
            { key: "e", label: "Employee", render: (x) => <Person p={x.employee} sub={x.employee.department} /> },
            { key: "t", label: "Type", render: (x) => label(x.exit_type) },
            { key: "s", label: "Submitted", render: (x) => fmtDate(x.submitted_on) },
            { key: "l", label: "Last day", render: (x) => fmtDate(x.approved_last_day ?? x.requested_last_day) },
            { key: "r", label: "Reason", render: (x) => label(x.reason_category) },
            { key: "st", label: "Status", render: (x) => <Pill status={x.status} /> },
          ]} />
      )}
      {open && <ExitDrawer x={open} onClose={() => setOpen(null)} onChanged={() => { setOpen(null); r.reload(); }} />}
      {resigning && <Resign onClose={() => setResigning(false)} onDone={() => { setResigning(false); r.reload(); }} />}
    </Panel>
  );
}

function Resign({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { can, me } = useMe();
  const hr = can("onboarding.manage");
  const lk = useLookups().data;
  const f = useFormState({ employee_id: hr ? "" : String(me.employee?.id ?? ""), exit_type: "resignation", requested_last_day: "", reason_category: "career_growth", reason: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title={hr ? "Record an exit" : "Submit resignation"} sub="Your notice period is in your employment terms. HR confirms the final last working day."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !f.v.requested_last_day || f.v.reason.length < 3 || !f.v.employee_id}
        onClick={async () => { const res = await run(() => http.post<{ notice_period_end: string }>(`${V1}/onboarding/exits`, { ...f.v, employee_id: Number(f.v.employee_id) }), "Submitted"); if (res) onDone(); }}>Submit</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        {hr && <Field label="Employee" required className="sm:col-span-2"><Select value={f.v.employee_id} onChange={(v) => f.set("employee_id", v)} placeholder="Choose…" options={(lk?.people ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))} /></Field>}
        {hr && <Field label="Type"><Select value={f.v.exit_type} onChange={(v) => f.set("exit_type", v)} options={["resignation", "termination", "retirement"].map((x) => ({ value: x, label: label(x) }))} /></Field>}
        <Field label="Requested last working day" required><Input type="date" min={todayIso()} {...f.bind("requested_last_day")} /></Field>
        <Field label="Main reason"><Select value={f.v.reason_category} onChange={(v) => f.set("reason_category", v)} options={REASONS} /></Field>
        <Field label="Details" required className="sm:col-span-2"><TextArea {...f.bind("reason")} maxLength={2000} /></Field>
      </div>
    </Modal>
  );
}

function ExitDrawer({ x, onClose, onChanged }: { x: Exit; onClose: () => void; onChanged: () => void }) {
  const { can, me } = useMe();
  const manage = can("onboarding.manage");
  const self = x.employee_id === me.employee?.id;
  const [lastDay, setLastDay] = useState(x.approved_last_day ?? x.requested_last_day);
  const f = useFormState({ exit_interview_done: x.exit_interview_done, exit_interview_notes: x.exit_interview_notes ?? "", settlement_status: x.settlement_status, settlement_amount: x.settlement_amount ?? "" });
  const { busy, run } = useAction();
  const money = can("employee.salary.read", "payroll.run");
  const decide = (action: string) => async (comment: string) => { if (await run(() => http.post(`${V1}/onboarding/exits/${x.id}/decide`, { action, comment: comment || null, approved_last_day: action === "approve" ? lastDay : null }), `Exit ${action === "withdraw" ? "withdrawn" : action + "d"}`)) onChanged(); };
  return (
    <Modal open onClose={onClose} wide title={`${label(x.exit_type)}: ${x.employee.name}`} sub={<Pill status={x.status} />}
      footer={<>
        {x.status === "submitted" && manage && !self && <>
          <ConfirmButton title="Reject this exit?" withNote="Reason (shared with the employee)" onConfirm={decide("reject")}>Reject</ConfirmButton>
          <ConfirmButton kind="primary" title="Accept this exit?" body={<>The employee moves to notice, last day {fmtDate(lastDay)}. The offboarding checklist is created.</>} onConfirm={decide("approve")}>Accept</ConfirmButton>
        </>}
        {["submitted", "approved"].includes(x.status) && (self || manage) && <ConfirmButton title="Withdraw this exit?" onConfirm={decide("withdraw")}>Withdraw</ConfirmButton>}
        {x.status === "clearance" && manage && <>
          <Button onClick={() => go(`#/onboarding/employee/${x.employee_id}?kind=offboarding`)}>Open clearance checklist</Button>
          <ConfirmButton kind="primary" title="Complete this exit?" body="The employee is marked as exited and their sign-in is turned off from the last day." onConfirm={async () => { if (await run(() => http.post(`${V1}/onboarding/exits/${x.id}/complete`), "Exit completed")) onChanged(); }}>Complete exit</ConfirmButton>
        </>}
      </>}>
      <KVList rows={[
        ["Employee", <Person p={x.employee} sub={x.employee.department} />],
        ["Submitted", fmtDate(x.submitted_on)],
        ["Requested last day", fmtDate(x.requested_last_day)],
        ["Agreed last day", x.status === "submitted" && manage && !self ? <Input type="date" value={lastDay} onChange={(e) => setLastDay(e.target.value)} className="!w-44" /> : fmtDate(x.approved_last_day)],
        ["Reason", <><div>{label(x.reason_category)}</div><div className="text-ink2">{x.reason}</div></>],
        ...(!manage ? [["Settlement", label(x.settlement_status)] as [string, string]] : []),
      ]} />
      {manage && ["clearance", "completed"].includes(x.status) && (
        <div className="mt-4 rounded-md border border-line2 p-3">
          <div className="mb-2 text-[13px] font-medium">Exit interview and settlement</div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2"><Check checked={!!f.v.exit_interview_done} onChange={(v) => f.set("exit_interview_done", v)}>Exit interview done</Check></div>
            <Field label="Interview notes" className="sm:col-span-2"><TextArea {...f.bind("exit_interview_notes")} /></Field>
            <Field label="Settlement status"><Select value={f.v.settlement_status} onChange={(v) => f.set("settlement_status", v)} options={["not_started", "in_progress", "processed", "paid"].map((s) => ({ value: s, label: label(s) }))} /></Field>
            {money ? <Field label="Settlement amount (₹)"><Input type="number" min={0} {...f.bind("settlement_amount")} /></Field>
              : <Field label="Settlement amount"><span className="text-[13px] text-ink2">Needs salary access</span></Field>}
          </div>
          <div className="mt-3 flex justify-end"><Button kind="primary" disabled={busy} onClick={async () => {
            const body: Record<string, unknown> = { exit_interview_done: f.v.exit_interview_done, exit_interview_notes: f.v.exit_interview_notes || null, settlement_status: f.v.settlement_status };
            if (money && f.v.settlement_amount !== "") body.settlement_amount = f.v.settlement_amount;
            if (await run(() => http.patch(`${V1}/onboarding/exits/${x.id}`, body), "Saved")) onChanged();
          }}>Save</Button></div>
          {money && x.settlement_amount && <p className="mt-1 text-xs text-ink2">Recorded: {inr(x.settlement_amount, 2)}</p>}
        </div>
      )}
    </Modal>
  );
}

function Templates() {
  const r = useApi<Template[]>(`${V1}/onboarding/templates`);
  const [edit, setEdit] = useState<Template | null>(null);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {r.data.map((t) => (
        <Panel key={t.id} title={t.name} sub={`${label(t.kind)} · ${t.tasks.length} tasks${t.is_default ? " · default" : ""}`} right={<Button icon="edit" onClick={() => setEdit(t)}>Edit</Button>} pad={false}>
          <SimpleTable rows={t.tasks} rowKey={(x) => x.title} columns={[
            { key: "t", label: "Task", render: (x) => x.title },
            { key: "o", label: "Owner", render: (x) => x.owner.length <= 2 ? x.owner.toUpperCase() : label(x.owner) },
            { key: "d", label: "Due", render: (x) => <span className="num text-xs">{x.due_offset_days === 0 ? "On the day" : `${Math.abs(x.due_offset_days)}d ${x.due_offset_days < 0 ? "before" : "after"}`}</span> },
          ]} />
        </Panel>
      ))}
      {edit && <TemplateEditor t={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); r.reload(); }} />}
    </div>
  );
}

function TemplateEditor({ t, onClose, onDone }: { t: Template; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(t.name);
  const [tasks, setTasks] = useState(t.tasks.map((x) => ({ ...x })));
  const { busy, run } = useAction();
  const upd = (i: number, k: string, v: string | number) => setTasks((ts) => ts.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  return (
    <Modal open wide onClose={onClose} title={`Edit ${t.name}`} sub={`Due days are counted from the ${t.kind === "onboarding" ? "joining date" : "last working day"}. Existing checklists don't change.`}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !tasks.length || tasks.some((x) => x.title.trim().length < 2)}
        onClick={async () => { if (await run(() => http.put(`${V1}/onboarding/templates/${t.id}`, { name, tasks }), "Template saved")) onDone(); }}>Save</Button></>}>
      <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <div className="mt-3 space-y-2">
        {tasks.map((x, i) => (
          <div key={i} className="grid grid-cols-[1fr_110px_110px_80px_auto] items-center gap-2">
            <Input value={x.title} onChange={(e) => upd(i, "title", e.target.value)} aria-label="Task" />
            <Input value={x.category} onChange={(e) => upd(i, "category", e.target.value)} aria-label="Category" />
            <Select value={x.owner} onChange={(v) => upd(i, "owner", v)} options={OWNERS} aria-label="Owner" />
            <Input type="number" value={x.due_offset_days} onChange={(e) => upd(i, "due_offset_days", Number(e.target.value))} aria-label="Due offset days" />
            <Button kind="ghost" icon="trash" title="Remove" onClick={() => setTasks((ts) => ts.filter((_, j) => j !== i))} />
          </div>
        ))}
      </div>
      <Button className="mt-2" icon="plus" onClick={() => setTasks((ts) => [...ts, { title: "", category: "general", owner: "hr", due_offset_days: 0 }])}>Add task</Button>
    </Modal>
  );
}
