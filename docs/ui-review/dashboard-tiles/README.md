# HR dashboard: KPI tile grid

Asked for: the dashboard content as a KPI tile grid (trend chart with range tabs and callouts, number tiles with
up/down triangles and sparklines, a goal ring, gauges), without touching the left sidebar, keeping the existing
colours and the Geist fonts.

What changed (HR roles, `frontend/src/hr/pages/Dashboard.tsx` → `WorkforceTiles`; tile kit in `frontend/src/hr/tiles.tsx`):

- Headcount trend chart with 3M / 6M / 1Y tabs, peak / low / last callouts, change over the period.
- Stat tiles: people on payroll (vs last month-end), joiners in the last full month (vs the month before; the
  running month is shown as "so far"), 14-day attendance average (second week vs first).
- Number tiles: joiners and leavers over 3M / 6M / 1Y with sparklines; open positions with the hiring funnel.
- Hiring progress ring (hired vs hired + open positions), checked-in-today gauge, attendance gauge with a 95% target tick.
- By department, upcoming leave, tenure / work mode / gender kept. The separate hiring funnel and attendance
  panels are dropped for HR roles because the tiles now show them. Manager and employee dashboards are unchanged.

Every number comes from `/api/v1/dashboard`; the 95% attendance target is a display reference, not a stored policy.
Sidebar (`HrApp.tsx`) is not modified. Plain SVG, colours from theme tokens, works in light and dark.

Screenshots: `before.png` (typography PR), `after.png`, `after-dark.png`, `after-390.png` (phone width).
