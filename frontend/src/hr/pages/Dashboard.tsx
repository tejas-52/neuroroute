import { GroupedBars, HBars, SeriesLine } from "../../components/charts";
import { Icon, type IconName } from "../../components/icons";
import { Badge, Button } from "../../components/ui";
import { ACCENT, GOOD, SERIES, WARN } from "../../theme";
import { http, V1, type Brief } from "../api";
import PolicyAssistant from "../PolicyAssistant";
import { Kbd, openPalette } from "../CommandPalette";
import { ErrorState, Kpi, Loading, PageHeader, Panel, Person, Pill, SampleBadge, days, fmtDate, fmtTime, inr, toast, useAction, useApi, useMe } from "../kit";

type NV = { name: string; value: number };
type Dash = {
  today: string; sections: string[]; approvals: Record<string, number>; unread_notifications: number;
  workforce?: { total: number; active: number; probation: number; notice: number; exited_fy: number; new_joiners_30d: number; attrition_fy_pct: number;
    joining_soon: (Brief & { join_date: string })[]; by_department: NV[]; trend: { month: string; headcount: number; joiners: number; leavers: number }[]; tenure: NV[]; gender: NV[]; work_mode: NV[] };
  attendance?: { headcount: number; checked_in: number; on_leave: number; late: number; not_in: number; non_working_day: boolean; trend: { date: string; rate: number }[] };
  team?: { size: number; members: (Brief & { status: string })[] };
  leave?: { upcoming: { employee: Brief; start: string; end: string; days: string }[]; by_type_fy: NV[] };
  recruitment?: { open_jobs: number; open_positions: number; active_candidates: number; interviews_7d: number; offers_out: number; funnel: NV[] };
  payroll?: { runs: { id: number; label: string; status: string; net: string; gross: string; employees: number }[] };
  me?: { employee: Brief; status: string; join_date: string; attendance: { check_in: string | null; check_out: string | null };
    balances: { name: string; available: string; code: string }[]; pending_requests: number; tasks: { id?: number; title: string; due_date?: string }[];
    courses_due: { title: string; due_date: string; progress: number }[]; goals: { title: string; status: string }[];
    last_payslip: { id: number; period: string; net_pay: string } | null };
  events: { date: string; type: string; title: string; detail: string | null }[];
  announcements: { id: number; title: string; category: string; publish_at: string; is_pinned: boolean }[];
};

const greet = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };

export default function Dashboard() {
  const { me, can } = useMe();
  const { data: d, error, loading, reload } = useApi<Dash>(`${V1}/dashboard`);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading && !d) return <Loading rows={8} />;
  if (!d) return null;
  const first = (me.employee?.name ?? me.user.name).split(" ")[0];
  const approvals = Object.entries(d.approvals).filter(([, n]) => n > 0);
  return (
    <div className="space-y-4">
      <PageHeader title={`${greet()}, ${first}`} sample={me.organization.is_sample}
        sub={<>{new Date(`${d.today}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" })} · {me.roles.map((r) => r.name).join(", ")}</>} />

      <Launcher showEngine={me.nav.some((n) => n.key === "neuroroute")} canAsk={me.nav.some((n) => n.key === "assistant")} />

      {approvals.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-s1/30 bg-s1/[0.05] px-4 py-3">
          <Icon name="check" size={15} className="text-s1" />
          <b className="text-[13px] font-medium text-ink">Waiting for you:</b>
          {approvals.map(([k, n]) => (
            <a key={k} href={APPROVAL_LINK[k] ?? "#/dashboard"} className="rounded-md border border-line bg-panel px-2.5 py-1 text-xs text-ink hover:border-s1/50">
              {n} {APPROVAL_LABEL[k] ?? k}
            </a>
          ))}
        </div>
      )}

      {d.me && <MyDay me={d.me} onChange={reload} />}

      {can("ai.use") && !d.workforce && <PolicyAssistant />}

      {d.workforce && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <Kpi icon="users" label="Headcount" value={d.workforce.total} hint={`${d.workforce.active} active · ${d.workforce.probation} on probation`} href="#/employees" />
            <Kpi icon="userplus" label="Joined in 30 days" value={d.workforce.new_joiners_30d} hint={`${d.workforce.joining_soon.length} joining soon`} href="#/onboarding" />
            <Kpi icon="clock" label="Checked in today" value={d.attendance ? `${d.attendance.checked_in}/${d.attendance.headcount}` : "–"} hint={d.attendance?.non_working_day ? "Not a working day" : `${d.attendance?.late ?? 0} late · ${d.attendance?.on_leave ?? 0} on leave`} href="#/attendance" />
            <Kpi icon="logout" label="Attrition this FY" value={`${d.workforce.attrition_fy_pct}%`} hint={`${d.workforce.exited_fy} left · ${d.workforce.notice} serving notice`} />
            {d.recruitment ? <Kpi icon="briefcase" label="Open positions" value={d.recruitment.open_positions} hint={`${d.recruitment.active_candidates} candidates · ${d.recruitment.interviews_7d} interviews this week`} href="#/recruitment" />
              : <Kpi icon="calendar" label="On leave today" value={d.attendance?.on_leave ?? 0} href="#/leave" />}
          </div>
          <div className="grid gap-4 xl:grid-cols-3">
            <Panel title="Headcount over 12 months" sub="Month-end headcount with joiners and leavers" className="xl:col-span-2">
              <GroupedBars data={d.workforce.trend.map((t) => ({ name: t.month, Joiners: t.joiners, Leavers: t.leavers }))}
                series={[{ key: "Joiners", label: "Joiners", color: GOOD }, { key: "Leavers", label: "Leavers", color: WARN }]} height={200} />
              <div className="mt-2"><SeriesLine data={d.workforce.trend} dataKey="headcount" color={ACCENT} label="Headcount" height={120} xKey="month" /></div>
            </Panel>
            <Panel title="By department"><HBars data={d.workforce.by_department.map((x, i) => ({ ...x, color: SERIES[i % SERIES.length] }))} labelWidth={150} /></Panel>
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            <Panel title="Tenure"><HBars data={d.workforce.tenure} labelWidth={90} /></Panel>
            <Panel title="Work mode"><HBars data={d.workforce.work_mode} labelWidth={90} /></Panel>
            <Panel title="Gender"><HBars data={d.workforce.gender} labelWidth={90} /></Panel>
          </div>
        </>
      )}

      {d.team && (
        <div className="grid gap-3 sm:grid-cols-3">
          <Kpi icon="users" label="My team" value={d.team.size} hint="Direct and indirect reports" href="#/employees?scope=team" />
          <Kpi icon="clock" label="Team checked in today" value={d.attendance ? `${d.attendance.checked_in}/${d.attendance.headcount}` : "–"} hint={`${d.attendance?.late ?? 0} late · ${d.attendance?.on_leave ?? 0} on leave`} href="#/attendance?tab=team" />
          <Kpi icon="calendar" label="Team leave coming up" value={d.leave?.upcoming.length ?? 0} hint="Next 30 days" href="#/leave?tab=calendar" />
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-3">
        {d.attendance && d.attendance.trend.length > 0 && (
          <Panel title={d.team && !d.workforce ? "Team attendance, last 14 working days" : "Attendance rate, last 14 working days"} className="xl:col-span-2">
            <SeriesLine data={d.attendance.trend} xKey="date" dataKey="rate" color={GOOD} label="Attendance %" fmt={(v) => `${v}%`} height={180} />
          </Panel>
        )}
        {d.leave && (
          <Panel title="Upcoming leave" sub="Approved, next 30 days" right={<a className="text-xs text-s1-ink hover:underline" href="#/leave?tab=calendar">Calendar</a>}>
            {d.leave.upcoming.length ? (
              <ul className="space-y-2.5">{d.leave.upcoming.slice(0, 6).map((l, i) => (
                <li key={i} className="flex items-center gap-2"><Person p={l.employee} sub={`${fmtDate(l.start, { day: "numeric", month: "short" })}${l.end !== l.start ? ` – ${fmtDate(l.end, { day: "numeric", month: "short" })}` : ""} · ${days(l.days)}`} /></li>
              ))}</ul>
            ) : <p className="text-[13px] text-ink2">No approved leave in the next 30 days.</p>}
          </Panel>
        )}
      </div>

      {(d.recruitment || d.payroll) && (
        <div className="grid gap-4 lg:grid-cols-2">
          {d.recruitment && (
            <Panel title="Hiring funnel" sub="Active applications by stage" right={<a className="text-xs text-s1-ink hover:underline" href="#/recruitment">Open pipeline</a>}>
              <HBars data={d.recruitment.funnel} labelWidth={90} />
            </Panel>
          )}
          {d.payroll && (
            <Panel title="Payroll runs" right={<a className="text-xs text-s1-ink hover:underline" href="#/payroll">Open payroll</a>}>
              <ul className="divide-y divide-line2">
                {d.payroll.runs.map((r) => (
                  <li key={r.id} className="flex items-center gap-3 py-2.5 text-[13px]">
                    <a href={`#/payroll/${r.id}`} className="font-medium text-ink hover:underline">{r.label}</a><Pill status={r.status} />
                    <span className="ml-auto text-right"><span className="num block text-ink">{inr(r.net)}</span><span className="block text-[11px] text-ink2">net · {r.employees} people</span></span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Announcements" right={<a className="text-xs text-s1-ink hover:underline" href="#/announcements">All</a>}>
          {d.announcements.length ? <ul className="divide-y divide-line2">{d.announcements.map((a) => (
            <li key={a.id} className="py-2.5"><a href={`#/announcements/${a.id}`} className="flex items-center gap-2 text-[13px] text-ink hover:underline">
              {a.is_pinned && <Badge tone="accent">Pinned</Badge>}{a.title}</a>
              <span className="text-[11px] text-ink2">{fmtDate(a.publish_at)} · {a.category}</span></li>
          ))}</ul> : <p className="text-[13px] text-ink2">No announcements.</p>}
        </Panel>
        <Panel title="Coming up" sub="Holidays, birthdays and work anniversaries">
          {d.events.length ? <ul className="space-y-2">{d.events.slice(0, 8).map((e, i) => (
            <li key={i} className="flex items-center gap-3 text-[13px]">
              <span className="w-14 shrink-0 text-xs text-ink2">{fmtDate(e.date, { day: "numeric", month: "short" })}</span>
              <Icon name={(EVENT_ICON[e.type] ?? "dot") as IconName} size={14} className="text-ink3" />
              <span className="text-ink">{e.title}</span><span className="text-xs text-ink2">{e.type === "holiday" ? "Holiday" : e.type === "birthday" ? "Birthday" : `Work anniversary${e.detail ? `, ${e.detail}` : ""}`}</span>
            </li>
          ))}</ul> : <p className="text-[13px] text-ink2">Nothing in the next two weeks.</p>}
        </Panel>
      </div>
      {me.organization.is_sample && <p className="flex items-center gap-2 text-[11px] text-ink3"><SampleBadge /> Every figure on this page comes from fictional sample data.</p>}
    </div>
  );
}

/** One row under the greeting: search-or-ask (opens Ctrl+K) and, for people who can see the engine, its measured result. */
function Launcher({ showEngine, canAsk }: { showEngine: boolean; canAsk: boolean }) {
  const h = useApi<{ available: boolean; meta: { simulated: boolean; n_items: number }; comparison: { cost_change_pct: number } }>(showEngine ? "/api/headline" : null).data;
  return (
    <div className={`grid gap-3 ${showEngine && h?.available ? "lg:grid-cols-[1fr_auto]" : ""}`}>
      <button type="button" onClick={openPalette}
        className="group flex h-12 items-center gap-3 rounded-xl border border-line bg-panel px-4 text-left transition-colors hover:border-s1/50">
        <span className="grid h-7 w-7 place-items-center rounded-lg border border-s1/40 bg-s1/10 text-s1"><Icon name={canAsk ? "sparkle" : "search"} size={13} /></span>
        <span className="min-w-0 flex-1 truncate text-[13.5px] text-ink3 group-hover:text-ink2">{canAsk ? "Ask HR anything, or jump to a page or person…" : "Jump to a page or person…"}</span>
        <span className="hidden items-center gap-1 sm:flex"><Kbd>Ctrl</Kbd><Kbd>K</Kbd></span>
      </button>
      {showEngine && h?.available && (
        <a href="#/mission" className="group flex h-12 items-center gap-3 rounded-xl border border-line bg-panel px-4 transition-colors hover:border-line-hover">
          <Icon name="layers" size={14} className="text-s1" />
          <span className="text-[12.5px] text-ink2">NeuroRoute on {h.meta.n_items} {h.meta.simulated ? "simulated" : "real-model"} questions</span>
          <span className="num text-[15px] font-semibold text-good">−{Math.abs(Math.round(h.comparison.cost_change_pct))}% cost</span>
          <span className="inline-flex items-center gap-1 text-[12px] text-s1-ink">Watch<Icon name="chevron" size={11} className="transition-transform group-hover:translate-x-0.5" /></span>
        </a>
      )}
    </div>
  );
}

const APPROVAL_LABEL: Record<string, string> = { leave: "leave requests", attendance_corrections: "attendance corrections", exits: "resignations", offers: "offers to approve", payroll: "payroll run to approve" };
const APPROVAL_LINK: Record<string, string> = { leave: "#/leave?tab=approvals", attendance_corrections: "#/attendance?tab=corrections", exits: "#/onboarding?tab=exits", offers: "#/recruitment?tab=offers", payroll: "#/payroll" };
const EVENT_ICON: Record<string, string> = { holiday: "calendar", birthday: "sparkle", anniversary: "flag" };

function MyDay({ me, onChange }: { me: NonNullable<Dash["me"]>; onChange: () => void }) {
  const { busy, run } = useAction();
  const a = me.attendance;
  const action = !a.check_in ? "check-in" : !a.check_out ? "check-out" : null;
  return (
    <div className="grid gap-3 lg:grid-cols-4">
      <div className="rounded-lg border border-line bg-panel px-4 py-3">
        <div className="flex items-center gap-2 text-xs text-ink2"><Icon name="clock" size={13} className="text-ink3" />Today</div>
        <div className="mt-1.5 text-[13px] text-ink">{a.check_in ? <>In {fmtTime(a.check_in)}{a.check_out ? <> · Out {fmtTime(a.check_out)}</> : null}</> : "Not checked in yet"}</div>
        {action && <Button kind="primary" className="mt-2" disabled={busy} icon={action === "check-in" ? "play" : "stop"}
          onClick={async () => { if (await run(() => http.post(`${V1}/attendance/${action}`), action === "check-in" ? "Checked in" : "Checked out")) onChange(); }}>
          {action === "check-in" ? "Check in" : "Check out"}</Button>}
      </div>
      <a href="#/leave" className="rounded-lg border border-line bg-panel px-4 py-3 hover:border-line-hover">
        <div className="flex items-center gap-2 text-xs text-ink2"><Icon name="calendar" size={13} className="text-ink3" />Leave balance</div>
        <div className="mt-1.5 space-y-0.5">{me.balances.slice(0, 3).map((b) => <div key={b.code} className="flex justify-between text-[13px]"><span className="text-ink2">{b.name}</span><span className="num font-medium text-ink">{Number(b.available)}</span></div>)}</div>
        {me.pending_requests > 0 && <div className="mt-1 text-[11px] text-warn-ink">{me.pending_requests} request(s) waiting for approval</div>}
      </a>
      <a href={me.last_payslip ? `#/payroll/payslip/${me.last_payslip.id}` : "#/payroll"} className="rounded-lg border border-line bg-panel px-4 py-3 hover:border-line-hover">
        <div className="flex items-center gap-2 text-xs text-ink2"><Icon name="wallet" size={13} className="text-ink3" />Latest payslip</div>
        {me.last_payslip ? <><div className="num mt-1.5 text-[26px] font-semibold leading-none tracking-[-0.03em] text-ink">{inr(me.last_payslip.net_pay)}</div><div className="text-[11px] text-ink2">Net pay · {me.last_payslip.period}</div></> : <div className="mt-1.5 text-[13px] text-ink2">No payslip released yet.</div>}
      </a>
      <div className="rounded-lg border border-line bg-panel px-4 py-3">
        <div className="flex items-center gap-2 text-xs text-ink2"><Icon name="flag" size={13} className="text-ink3" />To do</div>
        <ul className="mt-1.5 space-y-1 text-[13px]">
          {me.tasks.slice(0, 2).map((t, i) => <li key={`t${i}`}><a href="#/onboarding" className="text-ink hover:underline">{t.title}</a></li>)}
          {me.courses_due.slice(0, 2).map((c, i) => <li key={`c${i}`}><a href="#/learning" className="text-ink hover:underline">{c.title}</a> <span className="text-[11px] text-ink2">due {fmtDate(c.due_date, { day: "numeric", month: "short" })} · {c.progress}%</span></li>)}
          {me.goals.filter((g) => g.status === "behind").slice(0, 1).map((g, i) => <li key={`g${i}`}><a href="#/performance" className="text-ink hover:underline">{g.title}</a> <Pill status="late" text="Behind" /></li>)}
          {!me.tasks.length && !me.courses_due.length && !me.goals.some((g) => g.status === "behind") && <li className="text-ink2">Nothing pending.</li>}
        </ul>
      </div>
    </div>
  );
}

export { toast };
