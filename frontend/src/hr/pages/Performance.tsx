import { useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import {
  ConfirmButton, ErrorState, Field, Input, KVList, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable, Tabs, TextArea,
  fmtDate, label, useAction, useApi, useFormState, useMe,
} from "../kit";
import { setQuery, useRoute } from "../router";
import { PerfPrep } from "./PerformanceAi";

type Cycle = { id: number; name: string; start_date: string; end_date: string; status: string; self_review_due: string | null; manager_review_due: string | null; reviews: number; completed: number };
type Goal = { id: number; employee: Brief | null; employee_id: number; cycle_id: number | null; title: string; description: string | null; category: string; metric: string | null;
  target_value: string | null; current_value: string | null; unit: string | null; weight: number; status: string; due_date: string | null; progress_pct: number | null };
type Review = { id: number; employee: Brief | null; employee_id: number; cycle: string | null; cycle_id: number; reviewer: Brief | null; status: string;
  self_rating: number | null; self_comments: string | null; manager_rating: number | null; manager_comments: string | null; recommendation: string | null;
  completed_at: string | null; can_self: boolean; can_manage: boolean };

const GOAL_STATUS = ["not_started", "on_track", "at_risk", "behind", "completed"].map((s) => ({ value: s, label: label(s) }));
const FLOW = ["draft", "goal_setting", "self_review", "manager_review", "closed"];

export default function Performance() {
  const { can, me } = useMe();
  const route = useRoute();
  const tabs = [
    { key: "mine", label: "My goals & reviews" },
    ...(can("performance.team") ? [{ key: "team", label: "My team" }] : []),
    ...(can("performance.manage") ? [{ key: "cycles", label: "Review cycles" }, { key: "all", label: "All reviews" }] : []),
  ];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : "mine";
  return (
    <div>
      <PageHeader title="Performance" sample={me.organization.is_sample}
        sub="Goals with weights, self-assessment, then the manager's review. Ratings come from people; nothing here is scored automatically." />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === "mine" ? null : v)} tabs={tabs} />
      {tab === "mine" && <Mine />}
      {tab === "team" && <Team />}
      {tab === "cycles" && <Cycles />}
      {tab === "all" && <Reviews scope="all" />}
    </div>
  );
}

function useCycles() { return useApi<Cycle[]>(`${V1}/performance/cycles`); }

function Mine() {
  const { me } = useMe();
  const [prep, setPrep] = useState(false);
  if (!me.employee) return <Panel><p className="text-[13px] text-ink2">This account has no employee record.</p></Panel>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-s1/25 bg-s1/[0.03] px-4 py-3">
        <p className="mr-auto text-[13px] text-ink">Getting ready for your appraisal? See your goal progress, strengths, skill gaps and suggested courses in one place.</p>
        <Button icon="sparkle" onClick={() => setPrep(true)}>Prepare my summary</Button>
      </div>
      {prep && <PerfPrep employeeId={me.employee.id} onClose={() => setPrep(false)} />}
      <Goals scope="mine" employeeId={me.employee.id} />
      <Reviews scope="mine" />
    </div>
  );
}

function Team() {
  const [emp, setEmp] = useState<number | null>(null);
  return (
    <div className="space-y-4">
      <Reviews scope="team" onPick={(r) => setEmp(r.employee_id)} />
      <Goals scope="team" employeeId={emp ?? undefined} />
    </div>
  );
}

function Goals({ scope, employeeId }: { scope: "mine" | "team"; employeeId?: number }) {
  const cycles = useCycles().data ?? [];
  const [cycle, setCycle] = useState("");
  const [edit, setEdit] = useState<Goal | "new" | null>(null);
  const path = `${V1}/performance/goals?${scope === "team" && employeeId ? `employee_id=${employeeId}` : `scope=${scope}`}${cycle ? `&cycle_id=${cycle}` : ""}`;
  const r = useApi<Goal[]>(path);
  const total = (r.data ?? []).filter((g) => cycle && String(g.cycle_id) === cycle).reduce((s, g) => s + g.weight, 0);
  return (
    <Panel title={scope === "mine" ? "My goals" : "Team goals"} pad={false}
      sub={cycle ? `Weights in this cycle add up to ${total}% (limit 100%).` : "Weights within one cycle can't exceed 100%."}
      right={<div className="flex gap-2">
        <Select className="!h-8 !w-48" value={cycle} onChange={setCycle} placeholder="All cycles" options={cycles.map((c) => ({ value: c.id, label: c.name }))} />
        {(scope === "mine" || employeeId) && <Button icon="plus" onClick={() => setEdit("new")}>Add goal</Button>}
      </div>}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.loading && !r.data ? <Loading /> : (
        <SimpleTable rows={r.data ?? []} rowKey={(g) => g.id} onRow={setEdit} empty={scope === "team" && !employeeId ? "No team goals yet. Pick someone from the reviews above to add one." : "No goals yet."}
          columns={[
            ...(scope === "team" ? [{ key: "e", label: "Employee", render: (g: Goal) => <Person p={g.employee} /> }] : []),
            { key: "t", label: "Goal", render: (g) => <div><div>{g.title}</div><div className="text-[11px] text-ink2">{label(g.category)}{g.metric ? ` · ${g.metric}` : ""}</div></div> },
            { key: "p", label: "Progress", render: (g) => g.progress_pct !== null ? (
              <div className="flex min-w-[120px] items-center gap-2"><div className="h-1.5 flex-1 rounded bg-raised"><div className="h-full rounded bg-s1" style={{ width: `${g.progress_pct}%` }} /></div><span className="num text-xs text-ink2">{g.current_value}/{g.target_value}{g.unit ? ` ${g.unit}` : ""}</span></div>
            ) : <span className="text-ink2">–</span> },
            { key: "w", label: "Weight", align: "r", render: (g) => <span className="num">{g.weight}%</span> },
            { key: "d", label: "Due", render: (g) => fmtDate(g.due_date) },
            { key: "s", label: "Status", render: (g) => <Pill status={g.status} /> },
          ]} />
      )}
      {edit && <GoalForm goal={edit === "new" ? null : edit} employeeId={employeeId} cycles={cycles} onClose={() => setEdit(null)} onDone={() => { setEdit(null); r.reload(); }} />}
    </Panel>
  );
}

function GoalForm({ goal, employeeId, cycles, onClose, onDone }: { goal: Goal | null; employeeId?: number; cycles: Cycle[]; onClose: () => void; onDone: () => void }) {
  const f = useFormState({
    title: goal?.title ?? "", description: goal?.description ?? "", category: goal?.category ?? "kpi", metric: goal?.metric ?? "",
    target_value: goal?.target_value ?? "", current_value: goal?.current_value ?? "", unit: goal?.unit ?? "", weight: String(goal?.weight ?? 20),
    status: goal?.status ?? "not_started", due_date: goal?.due_date ?? "", cycle_id: goal?.cycle_id ? String(goal.cycle_id) : String(cycles.find((c) => c.status !== "closed")?.id ?? ""),
  });
  const { busy, run } = useAction();
  const n = (s: string) => (s === "" ? null : s);
  const save = async () => {
    const common = { title: f.v.title, description: n(f.v.description), current_value: n(f.v.current_value), target_value: n(f.v.target_value), status: f.v.status, weight: Number(f.v.weight), due_date: n(f.v.due_date) };
    const ok = goal
      ? await run(() => http.patch(`${V1}/performance/goals/${goal.id}`, common), "Goal updated")
      : await run(() => http.post(`${V1}/performance/goals`, { ...common, employee_id: employeeId ?? null, cycle_id: f.v.cycle_id ? Number(f.v.cycle_id) : null, category: f.v.category, metric: n(f.v.metric), unit: n(f.v.unit) }), "Goal added");
    if (ok) onDone();
  };
  return (
    <Modal open wide onClose={onClose} title={goal ? "Edit goal" : "Add a goal"}
      footer={<>
        {goal && <ConfirmButton title="Delete this goal?" onConfirm={async () => { if (await run(() => http.del(`${V1}/performance/goals/${goal.id}`), "Goal deleted")) onDone(); }}>Delete</ConfirmButton>}
        <span className="flex-1" />
        <Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || f.v.title.length < 3} onClick={save}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Goal" required className="sm:col-span-3"><Input {...f.bind("title")} maxLength={200} /></Field>
        <Field label="Description" className="sm:col-span-3"><TextArea {...f.bind("description")} /></Field>
        {!goal && <Field label="Cycle"><Select value={f.v.cycle_id} onChange={(v) => f.set("cycle_id", v)} placeholder="No cycle" options={cycles.map((c) => ({ value: c.id, label: c.name }))} /></Field>}
        {!goal && <Field label="Type"><Select value={f.v.category} onChange={(v) => f.set("category", v)} options={[{ value: "kpi", label: "KPI" }, { value: "project", label: "Project" }, { value: "development", label: "Development" }]} /></Field>}
        {!goal && <Field label="Metric"><Input {...f.bind("metric")} placeholder="e.g. Tickets closed" /></Field>}
        <Field label="Target"><Input type="number" {...f.bind("target_value")} /></Field>
        <Field label="Current"><Input type="number" {...f.bind("current_value")} /></Field>
        {!goal && <Field label="Unit"><Input {...f.bind("unit")} placeholder="%, ₹, count" /></Field>}
        <Field label="Weight (%)"><Input type="number" min={0} max={100} {...f.bind("weight")} /></Field>
        <Field label="Status"><Select value={f.v.status} onChange={(v) => f.set("status", v)} options={GOAL_STATUS} /></Field>
        <Field label="Due date"><Input type="date" {...f.bind("due_date")} /></Field>
      </div>
    </Modal>
  );
}

function Stars({ n }: { n: number | null }) {
  if (!n) return <span className="text-ink2">–</span>;
  return <span className="num" title={`${n} of 5`}>{"★".repeat(n)}<span className="text-line">{"★".repeat(5 - n)}</span></span>;
}

function Reviews({ scope, onPick }: { scope: "mine" | "team" | "all"; onPick?: (r: Review) => void }) {
  const cycles = useCycles().data ?? [];
  const [cycle, setCycle] = useState("");
  const r = useApi<Review[]>(`${V1}/performance/reviews?scope=${scope}${cycle ? `&cycle_id=${cycle}` : ""}`);
  const [open, setOpen] = useState<Review | null>(null);
  return (
    <Panel title={scope === "mine" ? "My reviews" : scope === "team" ? "Team reviews" : "All reviews"} pad={false}
      right={<Select className="!h-8 !w-48" value={cycle} onChange={setCycle} placeholder="All cycles" options={cycles.map((c) => ({ value: c.id, label: c.name }))} />}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.loading && !r.data ? <Loading /> : (
        <SimpleTable rows={r.data ?? []} rowKey={(x) => x.id} onRow={(x) => { onPick?.(x); setOpen(x); }} empty="No reviews yet. They open when HR moves a cycle to self-review."
          columns={[
            ...(scope !== "mine" ? [{ key: "e", label: "Employee", render: (x: Review) => <Person p={x.employee} sub={x.employee?.designation} /> }] : []),
            { key: "c", label: "Cycle", render: (x) => x.cycle },
            { key: "r", label: "Reviewer", render: (x) => x.reviewer?.name ?? "–" },
            { key: "s", label: "Self", render: (x) => <Stars n={x.self_rating} /> },
            { key: "m", label: "Manager", render: (x) => <Stars n={x.manager_rating} /> },
            { key: "st", label: "Status", render: (x) => <div className="flex items-center gap-1.5"><Pill status={x.status} />{(x.can_self || x.can_manage) && <Badge tone="accent">Your turn</Badge>}</div> },
          ]} />
      )}
      {open && <ReviewModal r={open} onClose={() => setOpen(null)} onDone={() => { setOpen(null); r.reload(); }} />}
    </Panel>
  );
}

function ReviewModal({ r, onClose, onDone }: { r: Review; onClose: () => void; onDone: () => void }) {
  const s = useFormState({ self_rating: String(r.self_rating ?? 3), self_comments: r.self_comments ?? "" });
  const m = useFormState({ manager_rating: String(r.manager_rating ?? 3), manager_comments: r.manager_comments ?? "", recommendation: r.recommendation ?? "retain" });
  const { busy, run } = useAction();
  const [prep, setPrep] = useState(false);
  const ratings = [1, 2, 3, 4, 5].map((n) => ({ value: n, label: `${n} – ${["Needs improvement", "Partly meets", "Meets", "Exceeds", "Outstanding"][n - 1]}` }));
  return (
    <Modal open wide onClose={onClose} title={`${r.cycle ?? "Review"}${r.employee ? `: ${r.employee.name}` : ""}`} sub={<Pill status={r.status} />}
      footer={<>
        <Button icon="sparkle" className="mr-auto" onClick={() => setPrep(true)}>{r.can_self || r.can_manage ? "Prepare with AI" : "Performance summary"}</Button>
        <Button kind="ghost" onClick={onClose}>Close</Button>
        {r.can_self && <Button kind="primary" disabled={busy || s.v.self_comments.length < 10}
          onClick={async () => { if (await run(() => http.post(`${V1}/performance/reviews/${r.id}/self`, { self_rating: Number(s.v.self_rating), self_comments: s.v.self_comments }), "Self-assessment submitted")) onDone(); }}>Submit self-assessment</Button>}
        {r.can_manage && <Button kind="primary" disabled={busy || m.v.manager_comments.length < 10}
          onClick={async () => { if (await run(() => http.post(`${V1}/performance/reviews/${r.id}/manager`, { ...m.v, manager_rating: Number(m.v.manager_rating) }), "Review completed")) onDone(); }}>Complete review</Button>}
      </>}>
      {prep && <PerfPrep employeeId={r.employee_id} cycleId={r.cycle_id} onClose={() => setPrep(false)}
        onUse={r.can_manage || r.can_self ? (t) => { if (r.can_manage) m.set("manager_comments", t); else s.set("self_comments", t); } : undefined} />}
      <KVList rows={[["Reviewer", r.reviewer?.name ?? "–"], ["Completed", fmtDate(r.completed_at)]]} />
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div className="rounded-md border border-line2 p-3">
          <div className="mb-2 text-[13px] font-medium">Self-assessment</div>
          {r.can_self ? <>
            <Field label="Rating"><Select value={s.v.self_rating} onChange={(v) => s.set("self_rating", v)} options={ratings} /></Field>
            <Field label="What went well, what to improve" className="mt-2"><TextArea rows={6} {...s.bind("self_comments")} /></Field>
          </> : <><Stars n={r.self_rating} /><p className="mt-1 whitespace-pre-wrap text-[13px] text-ink2">{r.self_comments ?? "Not submitted yet."}</p></>}
        </div>
        <div className="rounded-md border border-line2 p-3">
          <div className="mb-2 text-[13px] font-medium">Manager review</div>
          {r.can_manage ? <>
            {r.status === "pending_self" && <p className="mb-2 text-xs text-warn-ink">The self-assessment isn't in yet. You can still complete the review.</p>}
            <Field label="Rating"><Select value={m.v.manager_rating} onChange={(v) => m.set("manager_rating", v)} options={ratings} /></Field>
            <Field label="Comments" className="mt-2"><TextArea rows={5} {...m.bind("manager_comments")} /></Field>
            <Field label="Recommendation" className="mt-2"><Select value={m.v.recommendation} onChange={(v) => m.set("recommendation", v)} options={[{ value: "promotion", label: "Promotion" }, { value: "development", label: "Development" }, { value: "retain", label: "Retain" }, { value: "pip", label: "Improvement plan" }]} /></Field>
          </> : r.manager_rating !== null ? <><Stars n={r.manager_rating} /><p className="mt-1 whitespace-pre-wrap text-[13px] text-ink2">{r.manager_comments}</p>
            {r.recommendation && <p className="mt-2 text-xs">Recommendation: <b>{label(r.recommendation)}</b></p>}</>
            : <p className="text-[13px] text-ink2">Shared with you once the review is completed.</p>}
        </div>
      </div>
    </Modal>
  );
}

function Cycles() {
  const r = useCycles();
  const [adding, setAdding] = useState(false);
  const { run } = useAction();
  return (
    <Panel title="Review cycles" pad={false} sub="Draft → goal setting → self-review (opens a review for every active employee) → manager review → closed."
      right={<Button icon="plus" onClick={() => setAdding(true)}>New cycle</Button>}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.loading && !r.data ? <Loading /> : (
        <SimpleTable rows={r.data ?? []} rowKey={(c) => c.id} empty="No cycles yet."
          columns={[
            { key: "n", label: "Cycle", render: (c) => <div><div>{c.name}</div><div className="text-[11px] text-ink2">{fmtDate(c.start_date)} – {fmtDate(c.end_date)}</div></div> },
            { key: "d", label: "Deadlines", render: (c) => <div className="text-xs text-ink2">Self {fmtDate(c.self_review_due)}<br />Manager {fmtDate(c.manager_review_due)}</div> },
            { key: "p", label: "Reviews", render: (c) => <span className="num">{c.completed}/{c.reviews} completed</span> },
            { key: "s", label: "Stage", render: (c) => <Pill status={c.status} /> },
            { key: "a", label: "", align: "r", render: (c) => c.status !== "closed" ? (
              <ConfirmButton title={`Move ${c.name} to ${label(FLOW[FLOW.indexOf(c.status) + 1])}?`}
                body={FLOW[FLOW.indexOf(c.status) + 1] === "self_review" ? "Every active employee gets a review to fill in, and is notified." : undefined}
                onConfirm={async () => { if (await run(() => http.post(`${V1}/performance/cycles/${c.id}/advance`), "Cycle advanced")) r.reload(); }}>Next stage</ConfirmButton>) : null },
          ]} />
      )}
      {adding && <NewCycle onClose={() => setAdding(false)} onDone={() => { setAdding(false); r.reload(); }} />}
    </Panel>
  );
}

function NewCycle({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const f = useFormState({ name: "", start_date: "", end_date: "", self_review_due: "", manager_review_due: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="New review cycle"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !f.v.name || !f.v.start_date || !f.v.end_date}
        onClick={async () => { if (await run(() => http.post(`${V1}/performance/cycles`, { ...f.v, self_review_due: f.v.self_review_due || null, manager_review_due: f.v.manager_review_due || null }), "Cycle created")) onDone(); }}>Create</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" required className="sm:col-span-2"><Input {...f.bind("name")} placeholder="e.g. H1 2027" /></Field>
        <Field label="Starts" required><Input type="date" {...f.bind("start_date")} /></Field>
        <Field label="Ends" required><Input type="date" {...f.bind("end_date")} /></Field>
        <Field label="Self-review due"><Input type="date" {...f.bind("self_review_due")} /></Field>
        <Field label="Manager review due"><Input type="date" {...f.bind("manager_review_due")} /></Field>
      </div>
    </Modal>
  );
}
