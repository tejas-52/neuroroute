import { HBars, SeriesLine } from "../../components/charts";
import { Icon, type IconName } from "../../components/icons";
import { Badge, Button } from "../../components/ui";
import { GOOD, SERIES } from "../../theme";
import { http, V1, type Brief } from "../api";
import PolicyAssistant from "../PolicyAssistant";
import { CenterTile, Donut, Gauge, RangeTabs, StatTile, Tile, TrendChart, signed } from "../tiles";
import { useState } from "react";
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

      {d.workforce && <WorkforceTiles d={d} wf={d.workforce} />}

      {d.team && (
        <div className="grid gap-3 sm:grid-cols-3">
          <Kpi icon="users" label="My team" value={d.team.size} hint="Direct and indirect reports" href="#/employees?scope=team" />
          <Kpi icon="clock" label="Team checked in today" value={d.attendance ? `${d.attendance.checked_in}/${d.attendance.headcount}` : "–"} hint={`${d.attendance?.late ?? 0} late · ${d.attendance?.on_leave ?? 0} on leave`} href="#/attendance?tab=team" />
          <Kpi icon="calendar" label="Team leave coming up" value={d.leave?.upcoming.length ?? 0} hint="Next 30 days" href="#/leave?tab=calendar" />
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-3">
        {!d.workforce && d.attendance && d.attendance.trend.length > 0 && (
          <Panel title={d.team && !d.workforce ? "Team attendance, last 14 working days" : "Attendance rate, last 14 working days"} className="xl:col-span-2">
            <SeriesLine data={d.attendance.trend} xKey="date" dataKey="rate" color={GOOD} label="Attendance %" fmt={(v) => `${v}%`} height={180} />
          </Panel>
        )}
        {d.leave && !d.workforce && <UpcomingLeave leave={d.leave} />}
      </div>

      {((d.recruitment && !d.workforce) || d.payroll) && (
        <div className={`grid gap-4 ${d.recruitment && !d.workforce && d.payroll ? "lg:grid-cols-2" : ""}`}>
          {d.recruitment && !d.workforce && (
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

type Range = "3m" | "6m" | "1y";
const RANGES: { key: Range; label: string }[] = [{ key: "3m", label: "3M" }, { key: "6m", label: "6M" }, { key: "1y", label: "1Y" }];
const MONTHS: Record<Range, number> = { "3m": 3, "6m": 6, "1y": 12 };
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
const avg = (xs: number[]) => (xs.length ? sum(xs) / xs.length : 0);
const pct1 = (v: number) => `${v.toFixed(1)}%`;

/** KPI tile grid for HR roles. Every number is read from the dashboard API; nothing is estimated here. */
function WorkforceTiles({ d, wf }: { d: Dash; wf: NonNullable<Dash["workforce"]> }) {
  const [range, setRange] = useState<Range>("1y");
  const [flowRange, setFlowRange] = useState<Range>("6m");
  const trend = wf.trend;
  const shown = trend.slice(-MONTHS[range]);
  const flow = trend.slice(-MONTHS[flowRange]);
  const head = trend.map((t) => t.headcount);
  const last = trend[trend.length - 1], prev = trend[trend.length - 2];
  // The newest month is still running, so the joiners tile compares the last two full months.
  const thisMonth = new Date(`${d.today}T00:00:00`).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });
  const partial = last?.month === thisMonth;
  const full = partial ? trend.slice(0, -1) : trend;
  const jNow = full[full.length - 1], jPrev = full[full.length - 2];
  const att = d.attendance;
  const rates = att?.trend.map((t) => t.rate) ?? [];
  const attAvg = avg(rates);
  const attDelta = rates.length >= 4 ? avg(rates.slice(-Math.floor(rates.length / 2))) - avg(rates.slice(0, Math.floor(rates.length / 2))) : 0;
  const rec = d.recruitment;
  const hired = rec?.funnel.find((f) => f.name === "Hired")?.value ?? 0;
  const fmax = Math.max(1, ...(rec?.funnel.map((f) => f.value) ?? [1]));
  const leaveFy = sum(d.leave?.by_type_fy.map((x) => x.value) ?? []);
  const headDelta = last && prev ? last.headcount - prev.headcount : 0;
  const rangeHead = shown.length > 1 ? shown[shown.length - 1].headcount - shown[0].headcount : 0;
  return (
    <>
      <div className="grid gap-3 xl:grid-cols-3">
        <Tile title="Headcount" href="#/employees" className="xl:col-span-2"
          right={<RangeTabs label="Headcount range" value={range} options={RANGES} onChange={setRange} />}>
          <div className="mb-1 text-[12px] text-ink2">Month-end headcount, {shown[0]?.month} to {shown[shown.length - 1]?.month} ·{" "}
            <span className="num" style={{ color: rangeHead >= 0 ? "var(--color-good-ink)" : "var(--color-crit-ink)" }}>{signed(rangeHead)}</span> in this period</div>
          <TrendChart points={shown.map((t) => ({ label: t.month, value: t.headcount }))} valueLabel="Headcount" height={250} />
        </Tile>
        <div className="grid gap-3">
          <StatTile title="People on payroll" href="#/employees" value={wf.total} delta={headDelta}
            deltaText={<>{signed(headDelta)} since end of {prev?.month ?? "last month"}</>} series={head}
            note={`${wf.active} active · ${wf.probation} on probation · ${wf.notice} serving notice`} />
          {jNow && jPrev && (
            <StatTile title={`Joiners in ${jNow.month}`} href="#/onboarding" value={jNow.joiners} delta={jNow.joiners - jPrev.joiners}
              deltaText={<>{signed(jNow.joiners - jPrev.joiners)} vs {jPrev.month}</>} series={full.map((t) => t.joiners)}
              note={`${partial ? `${last.joiners} so far in ${last.month} · ` : ""}${wf.joining_soon.length} joining soon`} />
          )}
          {att && rates.length > 1 && (
            <StatTile title="Attendance, 14 working days" href="#/attendance" value={pct1(attAvg)} delta={Math.round(attDelta * 10) / 10}
              deltaText={<>{signed(Math.round(attDelta * 10) / 10, (x) => `${x.toFixed(1)} pts`)} second week vs first</>} series={rates}
              note={`${att.trend[0].date} to ${att.trend[att.trend.length - 1].date}`} />
          )}
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        <CenterTile title="Joiners" href="#/onboarding" kicker={`${flow[0]?.month} to ${flow[flow.length - 1]?.month}`}
          value={sum(flow.map((t) => t.joiners))} sub={`about ${avg(flow.map((t) => t.joiners)).toFixed(1)} a month`}
          series={flow.map((t) => t.joiners)} color="var(--color-good)" tabs={{ value: flowRange, options: RANGES, onChange: setFlowRange }} />
        <CenterTile title="Leavers" kicker={`${flow[0]?.month} to ${flow[flow.length - 1]?.month}`}
          value={sum(flow.map((t) => t.leavers))} sub={`Attrition this FY ${wf.attrition_fy_pct}% · ${wf.exited_fy} left`}
          series={flow.map((t) => t.leavers)} color="var(--color-crit)" tabs={{ value: flowRange, options: RANGES, onChange: setFlowRange }} />
        {rec ? (
          <CenterTile title="Open positions" href="#/recruitment" kicker={`${rec.open_jobs} open jobs`} value={rec.open_positions}
            sub={`${rec.active_candidates} candidates · ${rec.interviews_7d} interviews this week · ${rec.offers_out} offers out`}
            footer={<div className="space-y-1">{rec.funnel.map((f) => (
              <div key={f.name} className="flex items-center gap-2 text-[11.5px]">
                <span className="w-16 shrink-0 text-ink2">{f.name}</span>
                <span className="h-2 rounded-sm bg-s1" style={{ width: `${(f.value / fmax) * 100}%`, opacity: 0.35 + 0.65 * (f.value / fmax) }} />
                <span className="num text-ink">{f.value}</span>
              </div>))}</div>} />
        ) : (
          <CenterTile title="Leave days taken this FY" href="#/leave" value={leaveFy} sub={(d.leave?.by_type_fy ?? []).map((x) => `${x.name} ${x.value}`).join(" · ")} />
        )}
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        {rec && (
          <Tile title="Hiring progress" href="#/recruitment">
            <Donut share={hired / Math.max(1, hired + rec.open_positions)} label={`${Math.round((hired / Math.max(1, hired + rec.open_positions)) * 100)}%`} sub={`${hired} hired · ${rec.open_positions} open`} />
            <p className="mt-1 text-center text-[11.5px] text-ink3">Candidates marked hired, against hired plus positions still open</p>
          </Tile>
        )}
        {att && (
          <Tile title="Checked in today" href="#/attendance">
            <Gauge value={att.checked_in} max={Math.max(1, att.headcount)} label="Checked in today" />
            <div className="-mt-1 text-center"><span className="num text-[26px] font-semibold tracking-[-0.03em] text-ink">{att.checked_in}</span><span className="text-[13px] text-ink2"> of {att.headcount}</span></div>
            <p className="text-center text-[11.5px] text-ink3">{att.non_working_day ? "Not a working day" : `${att.late} late · ${att.on_leave} on leave · ${att.not_in} not in yet`}</p>
          </Tile>
        )}
        {att && rates.length > 0 && (
          <Tile title="Attendance against 95% target" href="#/attendance">
            <Gauge value={attAvg} max={100} target={95} fmt={(v) => `${Math.round(v)}%`} label="14-day attendance" />
            <div className="-mt-1 text-center"><span className="num text-[26px] font-semibold tracking-[-0.03em] text-ink">{pct1(attAvg)}</span><span className="text-[13px] text-ink2"> average</span></div>
            <p className="text-center text-[11.5px] text-ink3">Last 14 working days · the tick marks the 95% target</p>
          </Tile>
        )}
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="By department" className="xl:col-span-2"><HBars data={wf.by_department.map((x, i) => ({ ...x, color: SERIES[i % SERIES.length] }))} labelWidth={150} /></Panel>
        {d.leave ? <UpcomingLeave leave={d.leave} /> : <Panel title="Tenure"><HBars data={wf.tenure} labelWidth={90} /></Panel>}
      </div>
      <div className={`grid gap-4 ${d.leave ? "md:grid-cols-3" : "md:grid-cols-2"}`}>
        {d.leave && <Panel title="Tenure"><HBars data={wf.tenure} labelWidth={90} /></Panel>}
        <Panel title="Work mode"><HBars data={wf.work_mode} labelWidth={90} /></Panel>
        <Panel title="Gender"><HBars data={wf.gender} labelWidth={90} /></Panel>
      </div>
    </>
  );
}

function UpcomingLeave({ leave }: { leave: NonNullable<Dash["leave"]> }) {
  return (
          <Panel title="Upcoming leave" sub="Approved, next 30 days" right={<a className="text-xs text-s1-ink hover:underline" href="#/leave?tab=calendar">Calendar</a>}>
            {leave.upcoming.length ? (
              <ul className="space-y-2.5">{leave.upcoming.slice(0, 6).map((l, i) => (
                <li key={i} className="flex items-center gap-2"><Person p={l.employee} sub={`${fmtDate(l.start, { day: "numeric", month: "short" })}${l.end !== l.start ? ` – ${fmtDate(l.end, { day: "numeric", month: "short" })}` : ""} · ${days(l.days)}`} /></li>
              ))}</ul>
            ) : <p className="text-[13px] text-ink2">No approved leave in the next 30 days.</p>}
          </Panel>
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
