import { useEffect, useMemo, useState } from "react";
import { Icon } from "../../components/icons";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import {
  Check, ConfirmButton, DataTable, Drawer, ErrorState, Field, Input, KVList, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable,
  Tabs, TextArea, days, fmtDate, fmtDateTime, todayIso, useAction, useApi, useMe,
} from "../kit";
import { setQuery, useRoute } from "../router";

type Bal = { leave_type_id: number; code: string; name: string; is_paid: boolean; color: string; annual_quota: string; credited: string; used: string; lapsed: string; pending: string; balance: string; available: string };
type Req = { id: number; employee: Brief; leave_type: string; leave_code: string; color: string; start_date: string; end_date: string; half_day: boolean; days: string;
  reason: string | null; status: string; current_step: number; step_label: string | null; applied_at: string; decided_at: string | null; can_act: boolean; is_sample: boolean };
type ReqDetail = Req & { workflow: { step: number; label: string }[]; timeline: { step: number; action: string; by: string | null; comment: string | null; at: string }[]; balance: Record<string, string> | null };
type LType = { id: number; code: string; name: string; description: string; is_paid: boolean; annual_quota: string; accrual: string; carry_forward_max: string; max_consecutive_days: number | null; min_notice_days: number; allow_half_day: boolean; requires_document_after_days: number | null; applies_to_gender: string | null; color: string; is_active: boolean };

const SWATCH: Record<string, string> = { blue: "#4F8CFF", teal: "#2BA39A", violet: "#8B6FD1", amber: "#D99A36", rose: "#D9577B", slate: "#7A8798", green: "#22A06B", gray: "#8A94A3" };

export default function Leave() {
  const { can, me } = useMe();
  const route = useRoute();
  const approver = can("leave.approve.team", "leave.approve.org");
  const tabs = [
    { key: "mine", label: "My leave" },
    ...(approver ? [{ key: "approvals", label: "Approvals" }] : []),
    ...(can("leave.read.team", "leave.read.org") ? [{ key: "team", label: can("leave.read.org") ? "All requests" : "Team requests" }] : []),
    { key: "calendar", label: "Calendar" },
    { key: "holidays", label: "Holidays" },
    ...(can("leave.manage") ? [{ key: "policies", label: "Leave types" }] : []),
  ];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : "mine";
  const [applying, setApplying] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [rk, setRk] = useState(0);
  const refresh = () => setRk((k) => k + 1);
  return (
    <div>
      <PageHeader title="Leave" sample={me.organization.is_sample} sub="Balances come from a ledger of credits and debits, so every number can be traced. Approvals follow the company's workflow."
        actions={me.employee && <Button kind="primary" icon="plus" onClick={() => setApplying(true)}>Apply for leave</Button>} />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === "mine" ? null : v)} tabs={tabs} />
      {tab === "mine" && <Mine reloadKey={rk} onOpen={setOpen} />}
      {tab === "approvals" && <Requests view="approvals" reloadKey={rk} onOpen={setOpen} />}
      {tab === "team" && <Requests view={can("leave.read.org") ? "all" : "team"} reloadKey={rk} onOpen={setOpen} />}
      {tab === "calendar" && <Calendar />}
      {tab === "holidays" && <Holidays />}
      {tab === "policies" && <Policies />}
      {applying && <Apply onClose={() => setApplying(false)} onDone={() => { setApplying(false); refresh(); }} />}
      {open && <RequestDrawer id={open} onClose={() => setOpen(null)} onChange={refresh} />}
    </div>
  );
}

function Mine({ reloadKey, onOpen }: { reloadKey: number; onOpen: (id: number) => void }) {
  const { me } = useMe();
  const { data, error, reload } = useApi<{ label: string; balances: Bal[] }>(me.employee ? `${V1}/leave/balances` : null, [reloadKey]);
  const [ledger, setLedger] = useState<Bal | null>(null);
  if (!me.employee) return <Panel><p className="text-[13px] text-ink2">This account has no employee record, so it has no leave of its own.</p></Panel>;
  return (
    <div className="space-y-4">
      <ErrorState error={error} onRetry={reload} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {data?.balances.map((b) => (
          <button key={b.code} onClick={() => setLedger(b)} className="rounded-lg border border-line bg-panel px-3.5 py-3 text-left transition-colors hover:border-line-hover">
            <div className="flex items-center gap-1.5 text-xs text-ink2"><span className="h-2 w-2 rounded-full" style={{ background: SWATCH[b.color] ?? SWATCH.gray }} />{b.name}</div>
            <div className="num mt-1 text-xl font-semibold text-ink">{Number(b.available)}<span className="ml-1 text-xs font-normal text-ink2">available</span></div>
            <div className="mt-0.5 text-[11px] text-ink2">{Number(b.used)} used{Number(b.pending) ? ` · ${Number(b.pending)} pending` : ""}{Number(b.annual_quota) ? ` · ${Number(b.annual_quota)}/yr` : ""}</div>
          </button>
        ))}
      </div>
      {data && <p className="text-[11px] text-ink3">{data.label}. Select a balance to see every credit and debit behind it.</p>}
      <SectionRequests view="mine" reloadKey={reloadKey} onOpen={onOpen} />
      {ledger && me.employee && <Ledger emp={me.employee.id} bal={ledger} onClose={() => setLedger(null)} />}
    </div>
  );
}

function Ledger({ emp, bal, onClose }: { emp: number; bal: Bal; onClose: () => void }) {
  const { data } = useApi<{ id: number; date: string; type: string; days: string; balance: string; note: string | null }[]>(`${V1}/leave/ledger?employee_id=${emp}&leave_type_id=${bal.leave_type_id}`);
  return (
    <Modal open onClose={onClose} wide title={`${bal.name}: ledger`} sub={`Credited ${Number(bal.credited)} · used ${Number(bal.used)} · lapsed ${Number(bal.lapsed)} · pending ${Number(bal.pending)} → available ${Number(bal.available)}`}>
      {data ? <SimpleTable rows={data} empty="No entries this year." columns={[
        { key: "d", label: "Date", render: (r) => fmtDate(r.date) },
        { key: "t", label: "Entry", render: (r) => <Pill status={r.type === "debit" ? "pending" : "active"} text={r.type.replace(/_/g, " ")} /> },
        { key: "n", label: "Note", render: (r) => <span className="text-ink2">{r.note}</span> },
        { key: "x", label: "Days", align: "r", render: (r) => <span className={Number(r.days) < 0 ? "text-crit-ink" : "text-good-ink"}>{Number(r.days) > 0 ? "+" : ""}{Number(r.days)}</span> },
        { key: "b", label: "Balance", align: "r", render: (r) => Number(r.balance) },
      ]} /> : <Loading />}
    </Modal>
  );
}

function SectionRequests(props: { view: string; reloadKey: number; onOpen: (id: number) => void }) {
  return <div><h2 className="mb-2 text-[13px] font-semibold text-ink">My requests</h2><Requests {...props} /></div>;
}

function Requests({ view, reloadKey, onOpen }: { view: string; reloadKey: number; onOpen: (id: number) => void }) {
  const [status, setStatus] = useState(view === "approvals" ? "" : "");
  const mine = view === "mine";
  return (
    <DataTable<Req> path={`${V1}/leave/requests`} params={{ view, status }} reloadKey={reloadKey} rowKey={(r) => r.id} onRow={(r) => onOpen(r.id)}
      searchPlaceholder={mine ? null : "Search employee"} empty={view === "approvals" ? "No requests are waiting for you." : "No leave requests."}
      toolbar={<Select className="!w-auto" value={status} onChange={setStatus} placeholder="Any status" options={["pending", "approved", "rejected", "cancelled"].map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))} />}
      columns={[
        ...(mine ? [] : [{ key: "e", label: "Employee", render: (r: Req) => <Person p={r.employee} /> }]),
        { key: "t", label: "Type", render: (r) => <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: SWATCH[r.color] ?? SWATCH.gray }} />{r.leave_type}</span> },
        { key: "d", label: "Dates", sort: "start_date", render: (r) => <>{fmtDate(r.start_date, { day: "numeric", month: "short" })}{r.end_date !== r.start_date && ` – ${fmtDate(r.end_date, { day: "numeric", month: "short" })}`}{r.half_day && " (half day)"}</> },
        { key: "n", label: "Days", align: "r", render: (r) => Number(r.days) },
        { key: "s", label: "Status", render: (r) => <span className="inline-flex flex-wrap items-center gap-1.5"><Pill status={r.status} />{r.status === "pending" && r.step_label && <span className="text-[11px] text-ink2">with {r.step_label}</span>}</span> },
        { key: "a", label: "Applied", sort: "applied", render: (r) => <span className="text-ink2">{fmtDateTime(r.applied_at)}</span> },
        ...(view === "approvals" ? [{ key: "x", label: "", render: (r: Req) => r.can_act ? <Badge tone="accent">Your action</Badge> : null }] : []),
      ]} />
  );
}

function Apply({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { can } = useMe();
  const types = useApi<LType[]>(`${V1}/leave/types`).data?.filter((t) => t.is_active) ?? [];
  const people = useApi<{ people: { id: number; name: string; code: string }[] }>(can("leave.approve.org") ? `${V1}/lookups` : null).data?.people;
  const [v, setV] = useState({ leave_type_id: "", start_date: todayIso(), end_date: todayIso(), half_day: false, reason: "", employee_id: "" });
  const [pv, setPv] = useState<{ days: string; problems: string[]; available: string; after: string | null; approvers: string[] } | null>(null);
  const { busy, run } = useAction();
  const body = useMemo(() => ({ ...v, leave_type_id: Number(v.leave_type_id), employee_id: v.employee_id ? Number(v.employee_id) : null, reason: v.reason || null, end_date: v.half_day ? v.start_date : v.end_date }), [v]);
  useEffect(() => {
    if (!v.leave_type_id || !v.start_date || !v.end_date) { setPv(null); return; }
    const t = setTimeout(() => http.post<typeof pv>(`${V1}/leave/preview`, body).then(setPv).catch((e) => setPv({ days: "0", problems: [e.message], available: "0", after: null, approvers: [] })), 250);
    return () => clearTimeout(t);
  }, [body, v.leave_type_id, v.start_date, v.end_date]);
  const lt = types.find((t) => String(t.id) === v.leave_type_id);
  return (
    <Modal open onClose={onClose} title="Apply for leave" sub="Weekends and company holidays are not counted."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !pv || pv.problems.length > 0} onClick={async () => { if (await run(() => http.post(`${V1}/leave/requests`, body), "Leave request sent")) onDone(); }}>Submit request</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        {people && <Field label="On behalf of" className="sm:col-span-2" hint="HR only. Leave empty to apply for yourself."><Select value={v.employee_id} onChange={(x) => setV({ ...v, employee_id: x })} placeholder="Myself" options={people.map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))} /></Field>}
        <Field label="Leave type" required className="sm:col-span-2"><Select value={v.leave_type_id} onChange={(x) => setV({ ...v, leave_type_id: x })} placeholder="Choose" options={types.map((t) => ({ value: t.id, label: t.name }))} /></Field>
        {lt && <p className="-mt-1 text-[11px] text-ink2 sm:col-span-2">{lt.description}</p>}
        <Field label="From" required><Input type="date" value={v.start_date} onChange={(e) => setV({ ...v, start_date: e.target.value, end_date: e.target.value > v.end_date ? e.target.value : v.end_date })} /></Field>
        <Field label="To" required><Input type="date" value={v.half_day ? v.start_date : v.end_date} disabled={v.half_day} min={v.start_date} onChange={(e) => setV({ ...v, end_date: e.target.value })} /></Field>
        {lt?.allow_half_day && <div className="sm:col-span-2"><Check checked={v.half_day} onChange={(x) => setV({ ...v, half_day: x })}>Half day</Check></div>}
        <Field label="Reason" className="sm:col-span-2" hint="Sick-leave reasons are visible to HR only, not to your manager."><TextArea value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} maxLength={500} /></Field>
      </div>
      {pv && (
        <div className={`mt-4 rounded-md border px-3 py-2.5 text-[13px] ${pv.problems.length ? "border-crit/35 bg-crit/[0.05]" : "border-line bg-sunken"}`}>
          {pv.problems.length ? <ul className="space-y-1 text-crit-ink2">{pv.problems.map((p, i) => <li key={i} className="flex gap-2"><Icon name="alert" size={13} className="mt-0.5 shrink-0 text-crit" />{p}</li>)}</ul> : (
            <KVList rows={[["Working days", days(pv.days)], ["Available now", Number(pv.available)], ...(pv.after != null ? [["After this request", Number(pv.after)]] as [string, number][] : []), ["Approval", pv.approvers.join(" → ") || "Automatic"]]} />
          )}
        </div>
      )}
    </Modal>
  );
}

function RequestDrawer({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const { me } = useMe();
  const { data: r, error, reload } = useApi<ReqDetail>(`${V1}/leave/requests/${id}`);
  const { run } = useAction();
  const act = async (what: "approve" | "reject" | "cancel", comment: string) => {
    if (await run(() => http.post(`${V1}/leave/requests/${id}/${what}`, { comment: comment || null }), what === "approve" ? "Approved" : what === "reject" ? "Rejected" : "Cancelled")) { reload(); onChange(); }
  };
  const mine = r && me.employee?.id === r.employee.id;
  return (
    <Drawer open onClose={onClose} title={r ? `${r.leave_type} · ${days(r.days)}` : "Leave request"} sub={r && <Person p={r.employee} />}
      footer={r && <>
        {mine && ["pending", "approved"].includes(r.status) && <ConfirmButton title="Cancel this leave?" body="Approved days go back to your balance." withNote="Note (optional)" onConfirm={(n) => act("cancel", n)}>Cancel leave</ConfirmButton>}
        {r.can_act && <ConfirmButton title="Reject this request?" withNote="Reason for the employee" onConfirm={(n) => act("reject", n)}>Reject</ConfirmButton>}
        {r.can_act && <ConfirmButton kind="primary" title="Approve this request?" body={r.workflow.length > r.current_step ? `It then goes to ${r.workflow[r.current_step]?.label}.` : "This is the final approval; the days are deducted from the balance."} withNote="Comment (optional)" onConfirm={(n) => act("approve", n)}>Approve</ConfirmButton>}
      </>}>
      <ErrorState error={error} onRetry={reload} />
      {r && (
        <div className="space-y-5">
          <KVList rows={[["Status", <Pill status={r.status} />], ["Dates", `${fmtDate(r.start_date)}${r.end_date !== r.start_date ? ` – ${fmtDate(r.end_date)}` : ""}${r.half_day ? " (half day)" : ""}`],
            ["Working days", Number(r.days)], ["Reason", r.reason ?? <span className="text-ink3">{r.leave_code === "casual_sick" && !mine ? "Hidden (sick leave)" : "None given"}</span>], ["Applied", fmtDateTime(r.applied_at)],
            ...(r.balance ? [["Balance now", `${Number(r.balance.available)} available`]] as [string, string][] : [])]} />
          <div>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink2">Approval</h3>
            <ol className="space-y-2">
              {r.workflow.map((s) => {
                const done = r.timeline.find((t) => t.step === s.step && ["approved", "rejected"].includes(t.action));
                const current = r.status === "pending" && r.current_step === s.step;
                return (
                  <li key={s.step} className="flex items-start gap-2.5 text-[13px]">
                    <span className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] ${done?.action === "approved" ? "border-good bg-good/15 text-good" : done?.action === "rejected" ? "border-crit bg-crit/15 text-crit" : current ? "border-s1 text-s1" : "border-line text-ink3"}`}>
                      {done ? <Icon name={done.action === "approved" ? "check" : "x"} size={10} /> : s.step}</span>
                    <span><span className="text-ink">{s.label}</span>{done && <span className="block text-xs text-ink2">{done.action} {done.by ? `by ${done.by}` : ""} · {fmtDateTime(done.at)}{done.comment ? ` · “${done.comment}”` : ""}</span>}
                      {current && <span className="block text-xs text-s1-ink">Waiting</span>}</span>
                  </li>
                );
              })}
            </ol>
          </div>
        </div>
      )}
    </Drawer>
  );
}

type CalEvent = { id: number; employee: Brief; start: string; end: string; status: string; days: string; leave_type: string; color: string };
function Calendar() {
  const { can } = useMe();
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [scope, setScope] = useState(can("leave.read.org") ? "org" : can("leave.read.team") ? "team" : "mine");
  const start = new Date(month.getFullYear(), month.getMonth(), 1), end = new Date(month.getFullYear(), month.getMonth() + 1, 0);
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const { data, error } = useApi<{ events: CalEvent[]; holidays: { date: string; name: string; optional: boolean }[] }>(`${V1}/leave/calendar?start=${iso(start)}&end=${iso(end)}&scope=${scope}`);
  const cells: (Date | null)[] = [];
  for (let i = 0; i < (start.getDay() + 6) % 7; i++) cells.push(null);
  for (let d = 1; d <= end.getDate(); d++) cells.push(new Date(month.getFullYear(), month.getMonth(), d));
  return (
    <Panel title={month.toLocaleDateString("en-IN", { month: "long", year: "numeric" })}
      right={<div className="flex items-center gap-2">
        <Select className="!h-8 !w-auto text-xs" value={scope} onChange={setScope} options={[{ value: "mine", label: "Only me" }, ...(can("leave.read.team") ? [{ value: "team", label: "My team" }] : []), ...(can("leave.read.org") ? [{ value: "org", label: "Everyone" }] : [])]} />
        <Button kind="ghost" title="Previous month" icon="chevron" className="rotate-180" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))} />
        <Button kind="ghost" onClick={() => { const d = new Date(); setMonth(new Date(d.getFullYear(), d.getMonth(), 1)); }}>Today</Button>
        <Button kind="ghost" title="Next month" icon="chevron" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))} />
      </div>}>
      <ErrorState error={error} />
      <div className="grid grid-cols-7 gap-px overflow-hidden rounded-md border border-line bg-line text-xs">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="bg-sunken px-2 py-1.5 font-medium text-ink2">{d}</div>)}
        {cells.map((d, i) => {
          if (!d) return <div key={i} className="min-h-24 bg-page" />;
          const k = iso(d);
          const hol = data?.holidays.find((h) => h.date === k);
          const evs = data?.events.filter((e) => e.start <= k && e.end >= k) ?? [];
          const weekend = d.getDay() === 0 || d.getDay() === 6;
          return (
            <div key={i} className={`min-h-24 p-1.5 ${weekend ? "bg-sunken" : "bg-panel"}`}>
              <div className={`mb-1 text-[11px] ${k === todayIso() ? "inline-flex h-5 w-5 items-center justify-center rounded-full bg-s1 font-semibold text-white" : "text-ink2"}`}>{d.getDate()}</div>
              {hol && <div className="mb-1 truncate rounded bg-warn/15 px-1 text-[10.5px] text-warn-ink" title={hol.name}>{hol.name}</div>}
              {evs.slice(0, 3).map((e) => <div key={e.id} title={`${e.employee.name}: ${e.leave_type} (${e.status})`} className={`mb-0.5 truncate rounded px-1 text-[10.5px] ${e.status === "pending" ? "border border-dashed" : ""}`} style={{ background: `${SWATCH[e.color] ?? SWATCH.gray}22`, color: "var(--color-ink)", borderColor: SWATCH[e.color] }}>{e.employee.name.split(" ")[0]}</div>)}
              {evs.length > 3 && <div className="text-[10px] text-ink2">+{evs.length - 3} more</div>}
            </div>
          );
        })}
      </div>
      <p className="mt-2 text-[11px] text-ink3">Dashed entries are still waiting for approval.</p>
    </Panel>
  );
}

function Holidays() {
  const { can } = useMe();
  const [year, setYear] = useState(new Date().getFullYear());
  const { data, reload } = useApi<{ id: number; date: string; name: string; optional: boolean; weekday: string }[]>(`${V1}/leave/holidays?year=${year}`);
  const [adding, setAdding] = useState(false);
  const [v, setV] = useState({ date: todayIso(), name: "", optional: false });
  const { run } = useAction();
  return (
    <Panel title={`Holidays ${year}`} right={<div className="flex gap-2"><Select className="!h-8 !w-auto text-xs" value={year} onChange={(x) => setYear(Number(x))} options={[year - 1, year, year + 1].map((y) => ({ value: y, label: String(y) }))} />
      {can("attendance.manage") && <Button icon="plus" onClick={() => setAdding(true)}>Add holiday</Button>}</div>}>
      <SimpleTable rows={data ?? []} empty="No holidays configured for this year." columns={[
        { key: "d", label: "Date", render: (h) => fmtDate(h.date) }, { key: "w", label: "Day", render: (h) => <span className="text-ink2">{h.weekday}</span> },
        { key: "n", label: "Holiday", render: (h) => h.name }, { key: "o", label: "", render: (h) => h.optional ? <Badge>Optional</Badge> : null },
        ...(can("attendance.manage") ? [{ key: "x", label: "", render: (h: { id: number; name: string }) => <button aria-label={`Delete ${h.name}`} className="text-ink3 hover:text-crit" onClick={async () => { if (await run(() => http.del(`${V1}/leave/holidays/${h.id}`), "Holiday removed")) reload(); }}><Icon name="trash" /></button> }] : []),
      ]} />
      <Modal open={adding} onClose={() => setAdding(false)} title="Add holiday" footer={<><Button kind="ghost" onClick={() => setAdding(false)}>Cancel</Button><Button kind="primary" disabled={!v.name} onClick={async () => { if (await run(() => http.post(`${V1}/leave/holidays`, v), "Holiday added")) { setAdding(false); reload(); } }}>Add</Button></>}>
        <div className="space-y-3"><Field label="Date"><Input type="date" value={v.date} onChange={(e) => setV({ ...v, date: e.target.value })} /></Field>
          <Field label="Name"><Input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
          <Check checked={v.optional} onChange={(x) => setV({ ...v, optional: x })}>Optional (restricted) holiday</Check></div>
      </Modal>
    </Panel>
  );
}

function Policies() {
  const { data, error, reload } = useApi<LType[]>(`${V1}/leave/types`);
  const [edit, setEdit] = useState<LType | null>(null);
  const { run } = useAction();
  return (
    <Panel title="Leave types" sub="Changes apply to new requests and future credits. Every change is audited.">
      <ErrorState error={error} onRetry={reload} />
      <SimpleTable rows={data ?? []} onRow={setEdit} columns={[
        { key: "n", label: "Type", render: (t) => <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: SWATCH[t.color] ?? SWATCH.gray }} />{t.name}</span> },
        { key: "q", label: "Quota / year", align: "r", render: (t) => Number(t.annual_quota) || "–" },
        { key: "a", label: "Credit", render: (t) => t.accrual },
        { key: "c", label: "Carry forward", align: "r", render: (t) => Number(t.carry_forward_max) || "–" },
        { key: "m", label: "Notice", render: (t) => t.min_notice_days ? `${t.min_notice_days} days` : "–" },
        { key: "p", label: "Paid", render: (t) => t.is_paid ? "Yes" : "No" },
        { key: "s", label: "Status", render: (t) => <Pill status={t.is_active ? "active" : "inactive"} /> },
      ]} />
      {edit && (
        <Modal open onClose={() => setEdit(null)} title={`Edit ${edit.name}`} footer={<><Button kind="ghost" onClick={() => setEdit(null)}>Cancel</Button>
          <Button kind="primary" onClick={async () => { if (await run(() => http.patch(`${V1}/leave/types/${edit.id}`, { annual_quota: edit.annual_quota, carry_forward_max: edit.carry_forward_max, min_notice_days: edit.min_notice_days, max_consecutive_days: edit.max_consecutive_days, allow_half_day: edit.allow_half_day, is_active: edit.is_active, description: edit.description }), "Leave type saved")) { setEdit(null); reload(); } }}>Save</Button></>}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Annual quota (days)"><Input type="number" step="0.5" value={edit.annual_quota} onChange={(e) => setEdit({ ...edit, annual_quota: e.target.value })} /></Field>
            <Field label="Carry forward max"><Input type="number" step="0.5" value={edit.carry_forward_max} onChange={(e) => setEdit({ ...edit, carry_forward_max: e.target.value })} /></Field>
            <Field label="Minimum notice (days)"><Input type="number" value={edit.min_notice_days} onChange={(e) => setEdit({ ...edit, min_notice_days: Number(e.target.value) })} /></Field>
            <Field label="Max consecutive days"><Input type="number" value={edit.max_consecutive_days ?? ""} onChange={(e) => setEdit({ ...edit, max_consecutive_days: e.target.value ? Number(e.target.value) : null })} /></Field>
            <Field label="Description" className="sm:col-span-2"><TextArea value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            <Check checked={edit.allow_half_day} onChange={(x) => setEdit({ ...edit, allow_half_day: x })}>Allow half days</Check>
            <Check checked={edit.is_active} onChange={(x) => setEdit({ ...edit, is_active: x })}>Active</Check>
          </div>
        </Modal>
      )}
    </Panel>
  );
}
