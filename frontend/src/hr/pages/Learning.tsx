import { useMemo, useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import {
  Check, ErrorState, Field, Input, Kpi, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable, Tabs, TextArea,
  fmtDate, label, useAction, useApi, useFormState, useMe,
} from "../kit";
import { setQuery, useRoute } from "../router";
import { useLookups } from "./Employees";

type Course = { id: number; title: string; category: string; provider: string | null; mode: string; duration_hours: string; description: string | null; skills: string;
  is_mandatory: boolean; is_active: boolean; enrolled: number; completed: number; my_enrollment: { id: number; status: string; progress_pct: number; due_date: string | null } | null };
type My = {
  enrollments: { id: number; course: string; course_id: number; category: string; status: string; progress_pct: number; due_date: string | null; is_mandatory: boolean; score: number | null; pass_score: number | null; completed_at: string | null }[];
  skills: { name: string; level: number; target_level: number | null; verified: boolean }[];
  certifications: { id: number; name: string; issuer: string | null; issued_on: string | null; expires_on: string | null }[];
  plans: { id: number; title: string; actions: string; status: string; target_date: string | null }[];
};
type Matrix = { cells: { employee: Brief | null; skill: string; level: number; target: number | null; verified: boolean }[]; gaps: { skill: string; people: number; avg_level: number; below_target: number }[]; mandatory_completion_pct: number };

export default function Learning() {
  const { can, me } = useMe();
  const route = useRoute();
  const tabs = [
    { key: "mine", label: "My learning" },
    { key: "catalog", label: "Course catalogue" },
    ...(can("learning.team", "learning.manage") ? [{ key: "skills", label: "Skills matrix" }] : []),
  ];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : "mine";
  return (
    <div>
      <PageHeader title="Learning" sample={me.organization.is_sample} sub="Courses, mandatory training, skills and certifications. Skill gaps are counted from recorded levels and targets." />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === "mine" ? null : v)} tabs={tabs} />
      {tab === "mine" && <Mine />}
      {tab === "catalog" && <Catalog />}
      {tab === "skills" && <SkillsMatrix />}
    </div>
  );
}

function Mine() {
  const r = useApi<My>(`${V1}/learning/my`);
  const [progress, setProgress] = useState<My["enrollments"][number] | null>(null);
  const [skill, setSkill] = useState(false);
  const [cert, setCert] = useState(false);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  const d = r.data;
  const mand = d.enrollments.filter((e) => e.is_mandatory);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Courses" value={d.enrollments.length} hint={`${d.enrollments.filter((e) => e.status === "completed").length} completed`} />
        <Kpi label="Mandatory done" value={`${mand.filter((e) => e.status === "completed").length}/${mand.length}`} tone={mand.some((e) => e.status !== "completed") ? "warn" : undefined} />
        <Kpi label="Skills recorded" value={d.skills.length} hint={`${d.skills.filter((s) => s.target_level && s.level < s.target_level).length} below target`} />
        <Kpi label="Certifications" value={d.certifications.length} />
      </div>
      <Panel title="My courses" pad={false}>
        <SimpleTable rows={d.enrollments} rowKey={(e) => e.id} onRow={(e) => e.status !== "completed" && setProgress(e)} empty="You aren't enrolled in anything. Browse the catalogue."
          columns={[
            { key: "c", label: "Course", render: (e) => <div><div>{e.course} {e.is_mandatory && <Badge tone="warn">Mandatory</Badge>}</div><div className="text-[11px] text-ink2">{e.category}</div></div> },
            { key: "p", label: "Progress", render: (e) => <div className="flex min-w-[120px] items-center gap-2"><div className="h-1.5 flex-1 rounded bg-raised"><div className="h-full rounded bg-s1" style={{ width: `${e.progress_pct}%` }} /></div><span className="num text-xs text-ink2">{e.progress_pct}%</span></div> },
            { key: "d", label: "Due", render: (e) => fmtDate(e.due_date) },
            { key: "s", label: "Status", render: (e) => <div><Pill status={e.status} />{e.score !== null && <span className="ml-1 text-[11px] text-ink2">score {e.score}</span>}</div> },
          ]} />
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="My skills" pad={false} right={<Button icon="plus" onClick={() => setSkill(true)}>Add skill</Button>}>
          <SimpleTable rows={d.skills} rowKey={(s) => s.name} empty="No skills recorded."
            columns={[
              { key: "n", label: "Skill", render: (s) => s.name },
              { key: "l", label: "Level", render: (s) => <span className="num">{s.level}/5{s.target_level ? ` (target ${s.target_level})` : ""}</span> },
              { key: "v", label: "", render: (s) => s.verified ? <Badge tone="real">Verified</Badge> : <Badge>Self-rated</Badge> },
            ]} />
        </Panel>
        <Panel title="Certifications" pad={false} right={<Button icon="plus" onClick={() => setCert(true)}>Add</Button>}>
          <SimpleTable rows={d.certifications} rowKey={(c) => c.id} empty="None recorded."
            columns={[
              { key: "n", label: "Name", render: (c) => <div><div>{c.name}</div><div className="text-[11px] text-ink2">{c.issuer}</div></div> },
              { key: "i", label: "Issued", render: (c) => fmtDate(c.issued_on) },
              { key: "e", label: "Expires", render: (c) => fmtDate(c.expires_on) },
            ]} />
        </Panel>
      </div>
      {d.plans.length > 0 && (
        <Panel title="Development plans">
          <div className="space-y-3">{d.plans.map((p) => (
            <div key={p.id} className="rounded-md border border-line2 p-3">
              <div className="flex items-center gap-2"><b className="text-[13px]">{p.title}</b><Pill status={p.status} /><span className="ml-auto text-xs text-ink2">Target {fmtDate(p.target_date)}</span></div>
              <p className="mt-1 whitespace-pre-wrap text-[13px] text-ink2">{p.actions}</p>
            </div>))}</div>
        </Panel>
      )}
      {progress && <ProgressModal e={progress} onClose={() => setProgress(null)} onDone={() => { setProgress(null); r.reload(); }} />}
      {skill && <SkillModal onClose={() => setSkill(false)} onDone={() => { setSkill(false); r.reload(); }} />}
      {cert && <CertModal onClose={() => setCert(false)} onDone={() => { setCert(false); r.reload(); }} />}
    </div>
  );
}

function ProgressModal({ e, onClose, onDone }: { e: My["enrollments"][number]; onClose: () => void; onDone: () => void }) {
  const [pct, setPct] = useState(String(e.progress_pct));
  const [score, setScore] = useState(e.score !== null ? String(e.score) : "");
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title={`Update progress: ${e.course}`} sub={e.pass_score !== null ? `Completing needs an assessment score of ${e.pass_score} or more.` : undefined}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy}
        onClick={async () => { if (await run(() => http.patch(`${V1}/learning/enrollments/${e.id}`, { progress_pct: Number(pct), score: score === "" ? null : Number(score) }), "Progress saved")) onDone(); }}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={`Progress: ${pct}%`}><input type="range" min={0} max={100} step={5} value={pct} onChange={(ev) => setPct(ev.target.value)} className="w-full accent-[var(--color-s1)]" /></Field>
        {e.pass_score !== null && <Field label="Assessment score"><Input type="number" min={0} max={100} value={score} onChange={(ev) => setScore(ev.target.value)} /></Field>}
      </div>
    </Modal>
  );
}

function SkillModal({ employeeId, onClose, onDone }: { employeeId?: number; onClose: () => void; onDone: () => void }) {
  const f = useFormState({ skill: "", level: "3", target_level: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Record a skill" sub={employeeId ? "Your rating marks the skill as verified." : "Self-rated skills show as unverified until a manager rates them."}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !f.v.skill}
        onClick={async () => { if (await run(() => http.post(`${V1}/learning/skills${employeeId ? `?employee_id=${employeeId}` : ""}`, { skill: f.v.skill, level: Number(f.v.level), target_level: f.v.target_level ? Number(f.v.target_level) : null }), "Skill saved")) onDone(); }}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Skill" required className="sm:col-span-3"><Input {...f.bind("skill")} placeholder="e.g. PostgreSQL" /></Field>
        <Field label="Level (1–5)"><Select value={f.v.level} onChange={(v) => f.set("level", v)} options={[1, 2, 3, 4, 5].map((n) => ({ value: n, label: String(n) }))} /></Field>
        <Field label="Target"><Select value={f.v.target_level} onChange={(v) => f.set("target_level", v)} placeholder="None" options={[1, 2, 3, 4, 5].map((n) => ({ value: n, label: String(n) }))} /></Field>
      </div>
    </Modal>
  );
}

function CertModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const f = useFormState({ name: "", issuer: "", issued_on: "", expires_on: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Add a certification"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || f.v.name.length < 2}
        onClick={async () => { if (await run(() => http.post(`${V1}/learning/certifications`, { name: f.v.name, issuer: f.v.issuer || null, issued_on: f.v.issued_on || null, expires_on: f.v.expires_on || null }), "Certification added")) onDone(); }}>Add</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" required className="sm:col-span-2"><Input {...f.bind("name")} /></Field>
        <Field label="Issuer" className="sm:col-span-2"><Input {...f.bind("issuer")} /></Field>
        <Field label="Issued"><Input type="date" {...f.bind("issued_on")} /></Field>
        <Field label="Expires"><Input type="date" {...f.bind("expires_on")} /></Field>
      </div>
      <p className="mt-2 text-xs text-ink2">To keep the certificate file, upload it under Documents.</p>
    </Modal>
  );
}

function Catalog() {
  const { can } = useMe();
  const r = useApi<Course[]>(`${V1}/learning/courses`);
  const [q, setQ] = useState("");
  const [assign, setAssign] = useState<Course | null>(null);
  const [adding, setAdding] = useState(false);
  const { busy, run } = useAction();
  const rows = useMemo(() => (r.data ?? []).filter((c) => !q || `${c.title} ${c.category} ${c.skills}`.toLowerCase().includes(q.toLowerCase())), [r.data, q]);
  const assigner = can("learning.manage", "learning.team");
  return (
    <Panel title="Course catalogue" pad={false}
      right={<div className="flex gap-2"><Input className="!h-8 !w-56" placeholder="Search courses or skills" value={q} onChange={(e) => setQ(e.target.value)} />
        {can("learning.manage") && <Button icon="plus" onClick={() => setAdding(true)}>New course</Button>}</div>}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.loading && !r.data ? <Loading /> : (
        <SimpleTable rows={rows} rowKey={(c) => c.id} empty="No courses match."
          columns={[
            { key: "t", label: "Course", render: (c) => <div><div>{c.title} {c.is_mandatory && <Badge tone="warn">Mandatory</Badge>}</div><div className="max-w-md truncate text-[11px] text-ink2">{c.description}</div></div> },
            { key: "c", label: "Category", render: (c) => c.category },
            { key: "m", label: "Format", render: (c) => <span className="text-xs">{label(c.mode)} · {Number(c.duration_hours)}h</span> },
            { key: "s", label: "Skills", render: (c) => <span className="text-xs text-ink2">{c.skills}</span> },
            { key: "e", label: "Enrolled", align: "r", render: (c) => <span className="num text-xs">{c.completed}/{c.enrolled} done</span> },
            { key: "a", label: "", align: "r", render: (c) => <div className="flex justify-end gap-1.5">
              {c.my_enrollment ? <Pill status={c.my_enrollment.status} /> : <Button disabled={busy} onClick={async () => { if (await run(() => http.post(`${V1}/learning/enrollments`, { course_id: c.id }), "Enrolled")) r.reload(); }}>Enroll</Button>}
              {assigner && <Button kind="ghost" onClick={() => setAssign(c)}>Assign</Button>}
            </div> },
          ]} />
      )}
      {assign && <AssignModal c={assign} onClose={() => setAssign(null)} onDone={() => { setAssign(null); r.reload(); }} />}
      {adding && <CourseModal onClose={() => setAdding(false)} onDone={() => { setAdding(false); r.reload(); }} />}
    </Panel>
  );
}

function AssignModal({ c, onClose, onDone }: { c: Course; onClose: () => void; onDone: () => void }) {
  const { can } = useMe();
  const lk = useLookups().data;
  const team = useApi<{ items: Brief[] }>(can("learning.manage") ? null : `${V1}/employees?scope=team&page_size=100`);
  const people = can("learning.manage") ? (lk?.people ?? []) : (team.data?.items ?? []);
  const [sel, setSel] = useState<number[]>([]);
  const [due, setDue] = useState("");
  const [q, setQ] = useState("");
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title={`Assign: ${c.title}`} sub="People already enrolled are skipped. Each person is notified."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !sel.length}
        onClick={async () => { const res = await run(() => http.post<{ enrolled: number }>(`${V1}/learning/enrollments`, { course_id: c.id, employee_ids: sel, due_date: due || null })); if (res) { onDone(); } }}>Assign to {sel.length}</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Due date"><Input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
        <Field label="Filter"><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or code" /></Field>
      </div>
      <div className="mt-3 max-h-72 space-y-1.5 overflow-y-auto rounded-md border border-line2 p-2">
        {people.filter((p) => !q || `${p.name} ${p.code}`.toLowerCase().includes(q.toLowerCase())).map((p) => (
          <div key={p.id}><Check checked={sel.includes(p.id)} onChange={(v) => setSel((s) => (v ? [...s, p.id] : s.filter((x) => x !== p.id)))}>{p.name} <span className="text-ink2">{p.code}</span></Check></div>
        ))}
      </div>
    </Modal>
  );
}

function CourseModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const f = useFormState({ title: "", category: "", provider: "", mode: "online", duration_hours: "2", description: "", skills: "", is_mandatory: false, pass_score: "" });
  const { busy, run } = useAction();
  return (
    <Modal open wide onClose={onClose} title="New course"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || f.v.title.length < 2 || f.v.category.length < 2}
        onClick={async () => { if (await run(() => http.post(`${V1}/learning/courses`, { ...f.v, provider: f.v.provider || null, description: f.v.description || null, pass_score: f.v.pass_score === "" ? null : Number(f.v.pass_score) }), "Course created")) onDone(); }}>Create</Button></>}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Title" required className="sm:col-span-2"><Input {...f.bind("title")} /></Field>
        <Field label="Category" required><Input {...f.bind("category")} placeholder="e.g. Compliance" /></Field>
        <Field label="Provider"><Input {...f.bind("provider")} /></Field>
        <Field label="Format"><Select value={f.v.mode} onChange={(v) => f.set("mode", v)} options={["online", "classroom", "blended"].map((m) => ({ value: m, label: label(m) }))} /></Field>
        <Field label="Hours"><Input type="number" min={0.5} step={0.5} {...f.bind("duration_hours")} /></Field>
        <Field label="Skills (comma separated)" className="sm:col-span-2"><Input {...f.bind("skills")} /></Field>
        <Field label="Pass score"><Input type="number" min={0} max={100} {...f.bind("pass_score")} placeholder="None" /></Field>
        <Field label="Description" className="sm:col-span-3"><TextArea {...f.bind("description")} /></Field>
        <div className="sm:col-span-3"><Check checked={!!f.v.is_mandatory} onChange={(v) => f.set("is_mandatory", v)}>Mandatory for everyone</Check></div>
      </div>
    </Modal>
  );
}

function SkillsMatrix() {
  const { can } = useMe();
  const [scope, setScope] = useState<"team" | "org">(can("learning.manage") ? "org" : "team");
  const r = useApi<Matrix>(`${V1}/learning/skills-matrix?scope=${scope}`);
  const [rate, setRate] = useState<number | null>(null);
  const [plan, setPlan] = useState<number | null>(null);
  const grid = useMemo(() => {
    const skills = [...new Set((r.data?.cells ?? []).map((c) => c.skill))].sort();
    const people = new Map<number, { p: Brief; cells: Record<string, Matrix["cells"][number]> }>();
    for (const c of r.data?.cells ?? []) {
      if (!c.employee) continue;
      const row = people.get(c.employee.id) ?? { p: c.employee, cells: {} };
      row.cells[c.skill] = c; people.set(c.employee.id, row);
    }
    return { skills, rows: [...people.values()].sort((a, b) => a.p.name.localeCompare(b.p.name)) };
  }, [r.data]);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        {can("learning.manage") && <Select className="!w-48" value={scope} onChange={(v) => setScope(v as "team" | "org")} options={[{ value: "org", label: "Whole organisation" }, { value: "team", label: "My team" }]} />}
        <Badge tone="neutral">Mandatory training completion: {r.data.mandatory_completion_pct}%</Badge>
      </div>
      <Panel title="Biggest skill gaps" sub="People below their target level, from recorded skill levels." pad={false}>
        <SimpleTable rows={r.data.gaps.slice(0, 10)} rowKey={(g) => g.skill} empty="No skills recorded."
          columns={[
            { key: "s", label: "Skill", render: (g) => g.skill },
            { key: "p", label: "People", align: "r", render: (g) => <span className="num">{g.people}</span> },
            { key: "a", label: "Avg level", align: "r", render: (g) => <span className="num">{g.avg_level}</span> },
            { key: "b", label: "Below target", align: "r", render: (g) => <span className={`num ${g.below_target ? "text-warn-ink" : ""}`}>{g.below_target}</span> },
          ]} />
      </Panel>
      <Panel title="Matrix" sub="Level out of 5; amber means below target. Click a person to rate a skill or add a development plan." pad={false}>
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]">
            <thead><tr className="border-b border-line2 text-left text-ink2"><th className="px-3 py-2 font-medium">Person</th>{grid.skills.map((s) => <th key={s} className="px-2 py-2 text-center font-medium">{s}</th>)}<th /></tr></thead>
            <tbody>{grid.rows.map(({ p, cells }) => (
              <tr key={p.id} className="border-b border-line2 last:border-0">
                <td className="px-3 py-1.5"><Person p={p} /></td>
                {grid.skills.map((s) => { const c = cells[s]; const below = c && c.target && c.level < c.target; return (
                  <td key={s} className="px-2 py-1.5 text-center"><span className={`num inline-block min-w-[26px] rounded px-1 ${c ? (below ? "bg-warn/15 text-warn-ink" : "bg-raised") : "text-line"}`} title={c ? `${c.level}${c.target ? ` / target ${c.target}` : ""}${c.verified ? " · verified" : " · self-rated"}` : "Not recorded"}>{c ? c.level : "·"}</span></td>); })}
                <td className="whitespace-nowrap px-2 py-1.5 text-right"><Button kind="ghost" onClick={() => setRate(p.id)}>Rate</Button><Button kind="ghost" onClick={() => setPlan(p.id)}>Plan</Button></td>
              </tr>))}</tbody>
          </table>
        </div>
      </Panel>
      {rate && <SkillModal employeeId={rate} onClose={() => setRate(null)} onDone={() => { setRate(null); r.reload(); }} />}
      {plan && <PlanModal employeeId={plan} onClose={() => setPlan(null)} onDone={() => setPlan(null)} />}
    </div>
  );
}

function PlanModal({ employeeId, onClose, onDone }: { employeeId: number; onClose: () => void; onDone: () => void }) {
  const f = useFormState({ title: "", actions: "", target_date: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Development plan"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || f.v.title.length < 3 || f.v.actions.length < 3}
        onClick={async () => { if (await run(() => http.post(`${V1}/learning/plans`, { employee_id: employeeId, ...f.v, target_date: f.v.target_date || null }), "Plan saved")) onDone(); }}>Save</Button></>}>
      <div className="grid gap-3">
        <Field label="Title" required><Input {...f.bind("title")} /></Field>
        <Field label="Actions" required><TextArea rows={5} {...f.bind("actions")} /></Field>
        <Field label="Target date"><Input type="date" {...f.bind("target_date")} /></Field>
      </div>
    </Modal>
  );
}
