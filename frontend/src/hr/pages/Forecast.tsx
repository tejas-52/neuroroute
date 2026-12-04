// Predictive HR analytics: headcount outlook, attrition, absenteeism, hiring needs next quarter, training needs and
// retention signals. Every figure is computed by explainable code (the method is shown under each panel); the AI briefing only words it.
import { useState } from "react";
import { ActualForecast, HBars, MultiLine } from "../../components/charts";
import { Badge, Button } from "../../components/ui";
import { ACCENT, SERIES, WARN } from "../../theme";
import { http, V1 } from "../api";
import { ErrorState, Kpi, Loading, PageHeader, Panel, Person, SimpleTable, fmtDate, useAction, useApi, useMe } from "../kit";
import { AiBlock, Method, type AiOut } from "../ai";

type Dept = string;
type A = {
  scope: string; as_of: string; per_person_visible: boolean; advisory: string;
  workforce: { history: { month: string; headcount: number }[]; forecast: { month: string; trend: number }[]; monthly_trend: number; open_positions: number; known_exits: number; method: string };
  attrition: { leavers_12m: number; rate_12m: number; reasons: [string, number][]; by_department: { department: Dept; headcount: number; leavers_12m: number; rate_12m: number | null }[]; method: string };
  absenteeism: { weekly: { week: string; unplanned_pct: number; planned_leave_pct: number; records: number }[]; direction: string; trend_pct_points_per_week: number; by_department_30d: { department: Dept; unplanned_pct: number }[]; method: string };
  recruitment: { quarter_end: string; total_hires_needed: number; by_department: { department: Dept; open_positions: number; notice_exits: number; expected_unplanned_exits: number; hires_needed: number }[]; method: string };
  training: { skill_gaps: { skill: string; people: number; avg_gap: number; courses: string[] }[]; mandatory_incomplete: { course: string; incomplete: number; overdue: number }[]; certifications_expiring_90d: { name: string; people: number }[]; method: string };
  retention: { by_department: { department: Dept; elevated: number; watch: number; low: number }[]; factors: string[]; levels: string; caveat: string;
    people: ({ id: number; code: string; name: string; department: string | null; designation: string | null; points: number; level: string; drivers: string[] })[] | null };
};

const mon = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

export default function Forecast() {
  const { me } = useMe();
  const r = useApi<A>(`${V1}/ai/analytics`);
  const [brief, setBrief] = useState<AiOut | null>(null);
  const { busy, run } = useAction();
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  const a = r.data;
  const series = a ? [
    ...a.workforce.history.map((h, i, arr) => ({ label: mon(h.month), actual: h.headcount, forecast: i === arr.length - 1 ? h.headcount : null })),
    ...a.workforce.forecast.map((f) => ({ label: mon(f.month), actual: null, forecast: f.trend })),
  ] : [];
  return (
    <div>
      <PageHeader title="Predictive analytics" sample={me.organization.is_sample}
        sub={a ? `Workforce outlook for ${a.scope === "organisation" ? "the organisation" : "your team"}, as of ${fmtDate(a.as_of)}. Simple, explainable estimates: each panel says how it was worked out.` : "Workforce outlook"}
        actions={<Button icon="sparkle" kind="primary" disabled={busy || !a} onClick={async () => { const x = await run(() => http.post<{ ai: AiOut }>(`${V1}/ai/analytics/narrative`)); if (x) setBrief(x.ai); }}>{busy ? "Writing…" : "Write a briefing"}</Button>} />
      {!a ? <Loading rows={8} /> : (
        <div className="space-y-3">
          {brief && <AiBlock ai={brief} title="Briefing for HR leadership (teams only, no individuals)" />}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Headcount now" value={a.workforce.history.at(-1)?.headcount ?? 0} hint={`${a.workforce.monthly_trend >= 0 ? "+" : ""}${a.workforce.monthly_trend} a month (6-month trend)`} icon="users" />
            <Kpi label="Attrition, last 12 months" value={pct(a.attrition.rate_12m)} hint={`${a.attrition.leavers_12m} leaver(s)`} icon="logout" />
            <Kpi label="Unplanned absence" value={a.absenteeism.direction} hint={`${a.absenteeism.trend_pct_points_per_week >= 0 ? "+" : ""}${a.absenteeism.trend_pct_points_per_week} points a week`} icon="clock" tone={a.absenteeism.direction === "rising" ? "warn" : undefined} />
            <Kpi label="Hires needed next quarter" value={a.recruitment.total_hires_needed} hint={`until ${fmtDate(a.recruitment.quarter_end)}`} icon="briefcase" />
          </div>

          <div className="grid gap-3 xl:grid-cols-2">
            <Panel title="Workforce requirement" sub={`${a.workforce.open_positions} open position(s) and ${a.workforce.known_exits} resignation(s) in progress, shown beside the trend`}>
              <ActualForecast data={series} color={ACCENT} labels={["Headcount", "Trend projection"]} />
              <Method>{a.workforce.method}</Method>
            </Panel>
            <Panel title="Absenteeism trend" sub="Share of working days, by week (last 12 weeks)">
              <MultiLine data={a.absenteeism.weekly.map((w) => ({ label: fmtDate(w.week, { day: "numeric", month: "short" }), unplanned: w.unplanned_pct, planned: w.planned_leave_pct }))}
                series={[{ key: "unplanned", label: "Unplanned absence", color: WARN }, { key: "planned", label: "Approved leave", color: SERIES[1], dashed: true }]} fmt={(v) => `${v}%`} />
              <Method>{a.absenteeism.method}</Method>
            </Panel>
          </div>

          <div className="grid gap-3 xl:grid-cols-2">
            <Panel title="Recruitment forecast, next quarter" pad={false}>
              <SimpleTable rows={a.recruitment.by_department} rowKey={(x) => x.department} columns={[
                { key: "d", label: "Department", render: (x) => x.department },
                { key: "o", label: "Open roles", render: (x) => x.open_positions, align: "r" },
                { key: "n", label: "Leaving (notice)", render: (x) => x.notice_exits, align: "r" },
                { key: "e", label: "Expected exits", render: (x) => x.expected_unplanned_exits.toFixed(1), align: "r" },
                { key: "h", label: "Hires needed", render: (x) => <strong className="font-semibold">{x.hires_needed}</strong>, align: "r" },
              ]} />
              <div className="px-4 pb-3"><Method>{a.recruitment.method}</Method></div>
            </Panel>
            <Panel title="Attrition by department" sub={a.attrition.reasons.length ? `Reasons given: ${a.attrition.reasons.map(([k, n]) => `${k.replace(/_/g, " ")} (${n})`).join(", ")}` : undefined}>
              <HBars data={a.attrition.by_department.map((d, i) => ({ name: d.department, value: Math.round((d.rate_12m ?? 0) * 1000) / 10, color: SERIES[i % SERIES.length] }))} fmt={(v) => `${v}%`} labelWidth={170} />
              <Method>{a.attrition.method}</Method>
            </Panel>
          </div>

          <Panel title="Training needs" sub="Where skills fall short of their targets, and compliance training still open">
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="lg:col-span-2">
                <SimpleTable rows={a.training.skill_gaps} rowKey={(x) => x.skill} empty="No skill gaps recorded." columns={[
                  { key: "s", label: "Skill", render: (x) => x.skill },
                  { key: "p", label: "People below target", render: (x) => x.people, align: "r" },
                  { key: "g", label: "Avg gap", render: (x) => `${x.avg_gap} level${x.avg_gap === 1 ? "" : "s"}`, align: "r" },
                  { key: "c", label: "Course in catalogue", render: (x) => x.courses.length ? x.courses.join(", ") : <span className="text-warn-ink">None: consider adding one</span> },
                ]} />
              </div>
              <div className="space-y-3 text-[13px]">
                <div>
                  <div className="mb-1 text-xs font-medium text-ink2">Mandatory courses not completed</div>
                  {a.training.mandatory_incomplete.map((m) => <div key={m.course} className="flex justify-between border-b border-line2 py-1"><span>{m.course}</span><span className="tabular-nums">{m.incomplete}{m.overdue ? <span className="text-crit-ink2"> · {m.overdue} overdue</span> : null}</span></div>)}
                </div>
                <div>
                  <div className="mb-1 text-xs font-medium text-ink2">Certifications expiring in 90 days</div>
                  {a.training.certifications_expiring_90d.length ? a.training.certifications_expiring_90d.map((c) => <div key={c.name} className="flex justify-between border-b border-line2 py-1"><span>{c.name}</span><span className="tabular-nums">{c.people}</span></div>) : <p className="text-ink2">None</p>}
                </div>
              </div>
            </div>
            <Method>{a.training.method}</Method>
          </Panel>

          <Panel title="Retention signals" sub={a.retention.levels}>
            <p className="mb-3 rounded border-l-2 border-warn bg-warn/10 px-3 py-2 text-xs text-ink">{a.retention.caveat}</p>
            <div className="grid gap-4 lg:grid-cols-2">
              <SimpleTable rows={a.retention.by_department} rowKey={(x) => x.department} columns={[
                { key: "d", label: "Department", render: (x) => x.department },
                { key: "e", label: "Elevated", render: (x) => x.elevated, align: "r" },
                { key: "w", label: "Watch", render: (x) => x.watch, align: "r" },
                { key: "l", label: "Low", render: (x) => x.low, align: "r" },
              ]} />
              <div>
                <div className="mb-1 text-xs font-medium text-ink2">Signals counted (points)</div>
                <ul className="space-y-0.5 text-[13px] text-ink">{a.retention.factors.map((f) => <li key={f} className="pl-3 before:-ml-3 before:mr-1.5 before:text-ink2 before:content-['•']">{f}</li>)}</ul>
              </div>
            </div>
            {a.retention.people ? (
              <div className="mt-4">
                <div className="mb-1 text-xs font-medium text-ink2">People to check in with (visible to HR admins only)</div>
                <SimpleTable rows={a.retention.people} rowKey={(x) => x.id} empty="No one above the watch level." columns={[
                  { key: "p", label: "Employee", render: (x) => <Person p={x} sub={x.department} /> },
                  { key: "l", label: "Level", render: (x) => <Badge tone={x.level === "elevated" ? "warn" : "neutral"}>{x.level} · {x.points} pts</Badge> },
                  { key: "d", label: "Why", render: (x) => <span className="text-xs text-ink2">{x.drivers.join(" · ")}</span> },
                ]} />
              </div>
            ) : <p className="mt-3 text-xs text-ink2">Names are shown only to HR admins. You see department totals.</p>}
          </Panel>
          <p className="text-[11px] text-ink2">{a.advisory}</p>
        </div>
      )}
    </div>
  );
}
