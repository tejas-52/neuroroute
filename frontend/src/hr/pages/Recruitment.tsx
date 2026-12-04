import { useState } from "react";
import { HBars } from "../../components/charts";
import { Icon } from "../../components/icons";
import { Badge, Button } from "../../components/ui";
import { SERIES } from "../../theme";
import { http, V1, type Brief } from "../api";
import {
  AiNote, ConfirmButton, DataTable, Drawer, ErrorState, Field, Input, Kpi, KVList, Loading, Modal, PageHeader, Panel, Person, Pill, Select, SimpleTable, Tabs, TextArea,
  fmtDate, fmtDateTime, inr, label, useAction, useApi, useMe,
} from "../kit";
import { go, setQuery, useRoute } from "../router";
import { useLookups, type Lookups } from "./Employees";
import { ApplicationMatch, CandidateAi, CvFill, JobRanking } from "./RecruitmentAi";

type Job = { id: number; title: string; department: string; department_id: number; branch: string | null; branch_id: number | null; designation_id: number | null; hiring_manager: Brief | null; hiring_manager_id: number | null;
  employment_type: string; work_mode: string; openings: number; status: string; description: string; requirements: string; skills: string; min_experience_years: number; salary_min: string | null; salary_max: string | null;
  posted_at: string | null; closes_at: string | null; applicants: number; in_process: number; hired: number; stages: Record<string, number>; is_sample: boolean };
type PipeRow = { application_id: number; candidate_id: number; name: string; current_title: string | null; current_company: string | null; experience_years: string | null; skills: string; stage: string; rating: number | null; applied_at: string; source: string; interviews: number; avg_feedback: number | null };
type Cand = { id: number; full_name: string; email: string; phone: string | null; location: string | null; current_company: string | null; current_title: string | null; experience_years: string | null; skills: string; source: string; has_resume: boolean; applications: { job: string; stage: string }[]; is_sample: boolean };
type CandDetail = Omit<Cand, "applications"> & { notes: string | null; resume_text: string | null; resume_document_id: number | null;
  applications: { id: number; job: { id: number; title: string }; stage: string; rating: number | null; applied_at: string; rejection_reason: string | null; allowed_next: string[];
    interviews: { id: number; round_name: string; scheduled_at: string; status: string; interviewer: Brief | null; feedback: { rating: number; recommendation: string; strengths: string | null; concerns: string | null; reviewer: string }[] }[];
    offer: { id: number; status: string; annual_ctc: string; joining_date: string } | null }[] };
type Iv = { id: number; round_name: string; scheduled_at: string; duration_minutes: number; mode: string; status: string; interviewer: Brief | null; candidate: { id: number; name: string; skills: string }; job: string; feedback_submitted: boolean; can_give_feedback: boolean };
type Offer = { id: number; candidate: { id: number; name: string }; job: string; status: string; annual_ctc: string; joining_date: string; employee_id: number | null; can_approve: boolean };

const STAGES = ["applied", "screening", "interview", "offer", "hired"];

export default function Recruitment() {
  const { can, me } = useMe();
  const route = useRoute();
  const full = can("recruitment.read");
  const tabs = [...(full ? [{ key: "jobs", label: "Jobs" }, { key: "candidates", label: "Candidates" }] : []), { key: "interviews", label: full ? "Interviews" : "My interviews" },
    ...(full ? [{ key: "offers", label: "Offers" }, { key: "analytics", label: "Analytics" }] : [])];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : tabs[0].key;
  const [cand, setCand] = useState<number | null>(null);
  if (route.parts[0] && full) return <JobView id={Number(route.parts[0])} onCandidate={setCand} cand={cand} onClose={() => setCand(null)} />;
  return (
    <div>
      <PageHeader title="Recruitment" sample={me.organization.is_sample} sub={full ? "Jobs, candidates, interviews and offers in one pipeline. Hiring decisions are made by people; AI only summarises and searches." : "Interviews you're on, and the feedback you owe."} />
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === tabs[0].key ? null : v)} tabs={tabs} />
      {tab === "jobs" && <Jobs />}
      {tab === "candidates" && <Candidates onOpen={setCand} />}
      {tab === "interviews" && <Interviews />}
      {tab === "offers" && <Offers />}
      {tab === "analytics" && <Analytics />}
      {cand && <CandidateDrawer id={cand} onClose={() => setCand(null)} />}
    </div>
  );
}

function Jobs() {
  const { can } = useMe();
  const lk = useLookups().data;
  const [status, setStatus] = useState("");
  const [edit, setEdit] = useState<Partial<Job> | null>(null);
  const [rk, setRk] = useState(0);
  return (
    <>
      <DataTable<Job> path={`${V1}/recruitment/jobs`} params={{ status }} reloadKey={rk} rowKey={(j) => j.id} onRow={(j) => go(`/recruitment/${j.id}`)} searchPlaceholder="Search jobs"
        toolbar={<><Select className="!w-auto" value={status} onChange={setStatus} placeholder="Any status" options={["open", "draft", "on_hold", "closed"].map((s) => ({ value: s, label: label(s) }))} />
          {can("recruitment.manage") && <span className="ml-auto"><Button kind="primary" icon="plus" onClick={() => setEdit({ status: "draft", employment_type: "full_time", work_mode: "hybrid", openings: 1, min_experience_years: 0 })}>New job</Button></span>}</>}
        columns={[
          { key: "t", label: "Job", render: (j) => <span><span className="block font-medium text-ink">{j.title}</span><span className="text-[11px] text-ink2">{j.department} · {j.branch ?? "Any location"} · {label(j.work_mode)}</span></span> },
          { key: "s", label: "Status", render: (j) => <Pill status={j.status} /> },
          { key: "o", label: "Openings", align: "r", render: (j) => j.openings },
          { key: "a", label: "Applicants", align: "r", render: (j) => j.applicants },
          { key: "p", label: "In process", align: "r", render: (j) => j.in_process },
          { key: "h", label: "Hired", align: "r", render: (j) => j.hired },
          { key: "m", label: "Hiring manager", render: (j) => <span className="text-ink2">{j.hiring_manager?.name ?? "–"}</span> },
          { key: "c", label: "Closes", render: (j) => <span className="text-ink2">{fmtDate(j.closes_at)}</span> },
        ]} />
      {edit && lk && <JobForm job={edit} lk={lk} onClose={() => setEdit(null)} onDone={() => { setEdit(null); setRk((k) => k + 1); }} />}
    </>
  );
}

function JobForm({ job, lk, onClose, onDone }: { job: Partial<Job>; lk: Lookups; onClose: () => void; onDone: (id?: number) => void }) {
  const [v, setV] = useState({ ...job });
  const { busy, run } = useAction();
  const set = (p: Partial<Job>) => setV({ ...v, ...p });
  const save = async () => {
    const body = { title: v.title, department_id: Number(v.department_id), branch_id: v.branch_id ? Number(v.branch_id) : null, designation_id: v.designation_id ? Number(v.designation_id) : null,
      hiring_manager_id: v.hiring_manager_id ? Number(v.hiring_manager_id) : null, employment_type: v.employment_type, work_mode: v.work_mode, openings: Number(v.openings ?? 1),
      description: v.description ?? "", requirements: v.requirements ?? "", skills: v.skills ?? "", min_experience_years: Number(v.min_experience_years ?? 0),
      salary_min: v.salary_min || null, salary_max: v.salary_max || null, status: v.status, closes_at: v.closes_at || null };
    const r = await run(() => v.id ? http.put<{ id: number }>(`${V1}/recruitment/jobs/${v.id}`, body) : http.post<{ id: number }>(`${V1}/recruitment/jobs`, body), "Job saved");
    if (r) onDone(r.id);
  };
  return (
    <Modal open wide onClose={onClose} title={v.id ? `Edit ${v.title}` : "New job"} footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !v.title || !v.department_id} onClick={save}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Title" required><Input value={v.title ?? ""} onChange={(e) => set({ title: e.target.value })} /></Field>
        <Field label="Status"><Select value={v.status ?? "draft"} onChange={(x) => set({ status: x })} options={["draft", "open", "on_hold", "closed"].map((s) => ({ value: s, label: label(s) }))} /></Field>
        <Field label="Department" required><Select value={v.department_id ?? ""} onChange={(x) => set({ department_id: Number(x) })} placeholder="Choose" options={lk.departments.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Location"><Select value={v.branch_id ?? ""} onChange={(x) => set({ branch_id: x ? Number(x) : null })} placeholder="Any" options={lk.branches.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Designation"><Select value={v.designation_id ?? ""} onChange={(x) => set({ designation_id: x ? Number(x) : null })} placeholder="Choose" options={lk.designations.map((d) => ({ value: d.id, label: d.title }))} /></Field>
        <Field label="Hiring manager"><Select value={v.hiring_manager_id ?? ""} onChange={(x) => set({ hiring_manager_id: x ? Number(x) : null })} placeholder="None" options={lk.people.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Openings"><Input type="number" min={1} value={v.openings ?? 1} onChange={(e) => set({ openings: Number(e.target.value) })} /></Field>
        <Field label="Minimum experience (years)"><Input type="number" min={0} value={v.min_experience_years ?? 0} onChange={(e) => set({ min_experience_years: Number(e.target.value) })} /></Field>
        <Field label="Salary from (₹/yr)"><Input type="number" value={v.salary_min ?? ""} onChange={(e) => set({ salary_min: e.target.value })} /></Field>
        <Field label="Salary to (₹/yr)"><Input type="number" value={v.salary_max ?? ""} onChange={(e) => set({ salary_max: e.target.value })} /></Field>
        <Field label="Work mode"><Select value={v.work_mode ?? "hybrid"} onChange={(x) => set({ work_mode: x })} options={["office", "hybrid", "remote"].map((s) => ({ value: s, label: label(s) }))} /></Field>
        <Field label="Closes on"><Input type="date" value={v.closes_at ?? ""} onChange={(e) => set({ closes_at: e.target.value })} /></Field>
        <Field label="Skills" className="sm:col-span-2" hint="Comma-separated. Used by candidate search."><Input value={v.skills ?? ""} onChange={(e) => set({ skills: e.target.value })} /></Field>
        <Field label="Description" className="sm:col-span-2"><TextArea rows={4} value={v.description ?? ""} onChange={(e) => set({ description: e.target.value })} /></Field>
        <Field label="Requirements" className="sm:col-span-2"><TextArea rows={4} value={v.requirements ?? ""} onChange={(e) => set({ requirements: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function JobView({ id, onCandidate, cand, onClose }: { id: number; onCandidate: (id: number) => void; cand: number | null; onClose: () => void }) {
  const { can } = useMe();
  const lk = useLookups().data;
  const { data: j, error, loading, reload } = useApi<Job & { pipeline: PipeRow[] }>(`${V1}/recruitment/jobs/${id}`);
  const [edit, setEdit] = useState(false);
  const [rank, setRank] = useState(false);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading && !j) return <Loading rows={8} />;
  if (!j) return null;
  return (
    <div className="space-y-4">
      <a href="#/recruitment" className="inline-flex items-center gap-1 text-xs text-ink2 hover:text-ink"><Icon name="chevron" size={12} className="rotate-180" />Jobs</a>
      <PageHeader title={j.title} sample={j.is_sample} sub={<span className="inline-flex flex-wrap items-center gap-2"><Pill status={j.status} />{j.department} · {j.branch ?? "Any location"} · {j.openings} opening(s) · {j.salary_min ? `${inr(j.salary_min)}–${inr(j.salary_max)}` : "Salary not set"}</span>}
        actions={<>{j.pipeline.length > 0 && <Button icon="sparkle" onClick={() => setRank(true)}>Rank applicants</Button>}{can("recruitment.manage") && <Button icon="edit" onClick={() => setEdit(true)}>Edit job</Button>}</>} />
      {rank && <JobRanking jobId={j.id} onCandidate={onCandidate} onClose={() => setRank(false)} />}
      <div className="grid gap-3 overflow-x-auto pb-2 md:grid-cols-5">
        {STAGES.map((s) => {
          const rows = j.pipeline.filter((p) => p.stage === s);
          return (
            <div key={s} className="min-w-[200px] rounded-lg border border-line bg-sunken">
              <div className="flex items-center justify-between border-b border-line px-3 py-2 text-xs font-medium text-ink2">{label(s)}<span className="rounded bg-raised px-1.5">{rows.length}</span></div>
              <div className="space-y-2 p-2">
                {rows.map((p) => (
                  <button key={p.application_id} onClick={() => onCandidate(p.candidate_id)} className="block w-full rounded-md border border-line bg-panel p-2.5 text-left hover:border-s1/50">
                    <div className="text-[13px] font-medium text-ink">{p.name}</div>
                    <div className="truncate text-[11px] text-ink2">{p.current_title}{p.current_company ? ` · ${p.current_company}` : ""}</div>
                    <div className="mt-1.5 flex flex-wrap gap-1 text-[10.5px] text-ink2">{p.experience_years && <span>{Number(p.experience_years)} yrs</span>}{p.interviews > 0 && <span>· {p.interviews} interview(s)</span>}{p.avg_feedback != null && <span>· {p.avg_feedback.toFixed(1)}/5</span>}</div>
                  </button>
                ))}
                {!rows.length && <div className="px-1 py-3 text-center text-[11px] text-ink3">None</div>}
              </div>
            </div>
          );
        })}
      </div>
      {j.pipeline.some((p) => ["rejected", "withdrawn"].includes(p.stage)) && (
        <Panel title="Closed applications" pad={false}><SimpleTable rows={j.pipeline.filter((p) => ["rejected", "withdrawn"].includes(p.stage))} onRow={(p) => onCandidate(p.candidate_id)} columns={[
          { key: "n", label: "Candidate", render: (p) => p.name }, { key: "s", label: "Outcome", render: (p) => <Pill status={p.stage} /> }, { key: "a", label: "Applied", render: (p) => fmtDate(p.applied_at) }]} /></Panel>
      )}
      <Panel title="Job description"><p className="whitespace-pre-line text-[13px] text-ink">{j.description}</p><h3 className="mt-3 text-xs font-semibold text-ink2">Requirements</h3><p className="whitespace-pre-line text-[13px] text-ink">{j.requirements}</p></Panel>
      {edit && lk && <JobForm job={j} lk={lk} onClose={() => setEdit(false)} onDone={() => { setEdit(false); reload(); }} />}
      {cand && <CandidateDrawer id={cand} onClose={() => { onClose(); reload(); }} />}
    </div>
  );
}

function Candidates({ onOpen }: { onOpen: (id: number) => void }) {
  const { can } = useMe();
  const [adding, setAdding] = useState(false);
  const [ai, setAi] = useState(false);
  const [rk, setRk] = useState(0);
  return (
    <>
      <DataTable<Cand> path={`${V1}/recruitment/candidates`} reloadKey={rk} rowKey={(c) => c.id} onRow={(c) => onOpen(c.id)} searchPlaceholder="Search name, email or skill"
        toolbar={<span className="ml-auto flex gap-2"><Button icon="sparkle" onClick={() => setAi(true)}>Find by skills</Button>{can("recruitment.manage") && <Button kind="primary" icon="plus" onClick={() => setAdding(true)}>Add candidate</Button>}</span>}
        columns={[
          { key: "n", label: "Candidate", render: (c) => <Person p={{ name: c.full_name }} sub={`${c.current_title ?? ""}${c.current_company ? ` · ${c.current_company}` : ""}`} /> },
          { key: "e", label: "Experience", align: "r", render: (c) => c.experience_years ? `${Number(c.experience_years)} yrs` : "–" },
          { key: "s", label: "Skills", render: (c) => <span className="line-clamp-1 text-xs text-ink2">{c.skills}</span> },
          { key: "a", label: "Applications", render: (c) => <span className="flex flex-wrap gap-1">{c.applications.map((a, i) => <Pill key={i} status={a.stage} text={`${a.job}: ${label(a.stage)}`} />)}</span> },
          { key: "src", label: "Source", render: (c) => <span className="text-ink2">{label(c.source)}</span> },
        ]} />
      {adding && <AddCandidate onClose={() => setAdding(false)} onDone={(id) => { setAdding(false); setRk((k) => k + 1); onOpen(id); }} />}
      {ai && <SkillSearch onClose={() => setAi(false)} onOpen={(id) => { setAi(false); onOpen(id); }} />}
    </>
  );
}

function SkillSearch({ onClose, onOpen }: { onClose: () => void; onOpen: (id: number) => void }) {
  const jobs = useApi<{ items: Job[] }>(`${V1}/recruitment/jobs?status=open&page_size=50`).data?.items ?? [];
  const [q, setQ] = useState(""); const [job, setJob] = useState("");
  const [res, setRes] = useState<{ items: { candidate_id: number; name: string; current_title: string | null; experience_years: string | null; location: string | null; score: number; matched_skills: string[] }[]; method: string; advisory: string } | null>(null);
  const { busy, run } = useAction();
  return (
    <Modal open wide onClose={onClose} title="Find candidates by skills" sub="Ranks your candidate pool by how well CVs and skills match. A text-match score, not a judgement of the person.">
      <div className="flex flex-wrap gap-2">
        <Input placeholder="e.g. Python FastAPI PostgreSQL" value={q} onChange={(e) => setQ(e.target.value)} className="!w-auto flex-1" onKeyDown={(e) => { if (e.key === "Enter" && q.length > 1) (e.currentTarget.nextSibling?.nextSibling as HTMLButtonElement)?.click(); }} />
        <Select className="!w-56" value={job} onChange={setJob} placeholder="Any job" options={jobs.map((j) => ({ value: j.id, label: j.title }))} />
        <Button kind="primary" disabled={busy || q.length < 2} onClick={async () => setRes((await run(() => http.get<NonNullable<typeof res>>(`${V1}/ai/candidates/search?q=${encodeURIComponent(q)}${job ? `&job_id=${job}` : ""}`))) ?? null)}>Search</Button>
      </div>
      {res && (
        <div className="mt-4">
          <SimpleTable rows={res.items} onRow={(r) => onOpen(r.candidate_id)} empty="No matches." columns={[
            { key: "n", label: "Candidate", render: (r) => <Person p={{ name: r.name }} sub={r.current_title ?? ""} /> },
            { key: "m", label: "Matched skills", render: (r) => <span className="flex flex-wrap gap-1">{r.matched_skills.map((s) => <Badge key={s} tone="accent">{s}</Badge>)}</span> },
            { key: "e", label: "Exp.", align: "r", render: (r) => r.experience_years ? `${Number(r.experience_years)}y` : "–" },
            { key: "s", label: "Match", align: "r", render: (r) => <span className="inline-flex items-center gap-2"><span className="h-1.5 w-16 overflow-hidden rounded bg-raised"><span className="block h-full bg-s1" style={{ width: `${Math.round(r.score * 100)}%` }} /></span>{Math.round(r.score * 100)}</span> },
          ]} />
          <p className="mt-2 text-[11px] text-ink2">{res.method}</p>
          <AiNote text={res.advisory} />
        </div>
      )}
    </Modal>
  );
}

function AddCandidate({ onClose, onDone }: { onClose: () => void; onDone: (id: number) => void }) {
  const jobs = useApi<{ items: Job[] }>(`${V1}/recruitment/jobs?status=open&page_size=50`).data?.items ?? [];
  const [v, setV] = useState({ full_name: "", email: "", phone: "", location: "", current_company: "", current_title: "", experience_years: "", skills: "", source: "careers_page", job_id: "" });
  const [file, setFile] = useState<File | null>(null);
  const { busy, run } = useAction();
  const submit = async () => {
    const f = new FormData();
    Object.entries(v).forEach(([k, x]) => { if (x) f.append(k, x); });
    if (file) f.append("resume", file);
    const r = await run(() => http.upload<{ id: number }>(`${V1}/recruitment/candidates`, f), "Candidate added");
    if (r) onDone(r.id);
  };
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement>) => setV({ ...v, [k]: e.target.value });
  return (
    <Modal open wide onClose={onClose} title="Add candidate" footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !v.full_name || !v.email} onClick={submit}>Add</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Full name" required><Input value={v.full_name} onChange={set("full_name")} /></Field>
        <Field label="Email" required><Input type="email" value={v.email} onChange={set("email")} /></Field>
        <Field label="Phone"><Input value={v.phone} onChange={set("phone")} /></Field>
        <Field label="Location"><Input value={v.location} onChange={set("location")} /></Field>
        <Field label="Current company"><Input value={v.current_company} onChange={set("current_company")} /></Field>
        <Field label="Current title"><Input value={v.current_title} onChange={set("current_title")} /></Field>
        <Field label="Experience (years)"><Input type="number" step="0.1" value={v.experience_years} onChange={set("experience_years")} /></Field>
        <Field label="Source"><Select value={v.source} onChange={(x) => setV({ ...v, source: x })} options={["careers_page", "referral", "linkedin", "job_board", "agency", "campus"].map((s) => ({ value: s, label: label(s) }))} /></Field>
        <Field label="Skills" className="sm:col-span-2" hint="Comma-separated"><Input value={v.skills} onChange={set("skills")} /></Field>
        <Field label="Apply to job"><Select value={v.job_id} onChange={(x) => setV({ ...v, job_id: x })} placeholder="Not yet" options={jobs.map((j) => ({ value: j.id, label: j.title }))} /></Field>
        <Field label="CV (PDF, DOCX or TXT, max 10 MB)" hint="Stored privately; its text is indexed for search.">
          <div className="flex flex-wrap items-center gap-2"><input type="file" accept=".pdf,.docx,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-xs" />
            <CvFill file={file} onFill={(f) => setV((cur) => {
              const n = { ...cur };
              (Object.keys(cur) as (keyof typeof cur)[]).forEach((k) => { if (!cur[k] && f[k]) n[k] = f[k]; });
              return n;
            })} /></div>
        </Field>
      </div>
    </Modal>
  );
}

function CandidateDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const { can } = useMe();
  const { data: c, error, reload } = useApi<CandDetail>(`${V1}/recruitment/candidates/${id}`);
  const lk = useLookups().data;
  const { run } = useAction();
  const [sched, setSched] = useState<number | null>(null);
  const [offer, setOffer] = useState<number | null>(null);
  const [summary, setSummary] = useState<Record<number, SummaryT | "loading">>({});
  const manage = can("recruitment.manage");
  const move = async (aid: number, stage: string, reason?: string) => { if (await run(() => http.post(`${V1}/recruitment/applications/${aid}/stage`, { stage, reason: reason ?? null }), `Moved to ${label(stage)}`)) reload(); };
  return (
    <Drawer open onClose={onClose} title={c?.full_name ?? "Candidate"} sub={c && `${c.current_title ?? ""}${c.current_company ? ` at ${c.current_company}` : ""}`}>
      <ErrorState error={error} onRetry={reload} />
      {c && (
        <div className="space-y-5">
          <KVList rows={[["Email", c.email], ["Phone", c.phone], ["Location", c.location], ["Experience", c.experience_years ? `${Number(c.experience_years)} years` : null], ["Source", label(c.source)], ["Skills", c.skills]]} />
          {c.resume_document_id && <a className="inline-flex items-center gap-1.5 text-xs text-s1-ink hover:underline" href={`${V1}/documents/${c.resume_document_id}/download`}><Icon name="doc" size={13} />Download CV</a>}
          <CandidateAi id={c.id} hasCv={!!c.resume_text} manage={manage} onUpdated={reload} />
          {c.applications.map((a) => (
            <section key={a.id} className="rounded-lg border border-line">
              <header className="flex flex-wrap items-center gap-2 border-b border-line2 px-3 py-2.5">
                <a href={`#/recruitment/${a.job.id}`} className="text-[13px] font-semibold text-ink hover:underline">{a.job.title}</a><Pill status={a.stage} />
                <span className="text-[11px] text-ink2">applied {fmtDate(a.applied_at)}</span>
                {manage && <span className="ml-auto flex flex-wrap gap-1.5">
                  {a.allowed_next.filter((s) => !["rejected", "hired", "withdrawn"].includes(s)).map((s) => <Button key={s} onClick={() => move(a.id, s)}>Move to {label(s)}</Button>)}
                  {a.allowed_next.includes("rejected") && <ConfirmButton title="Reject this application?" withNote="Reason (kept on record, not sent to the candidate)" onConfirm={(n) => move(a.id, "rejected", n || "Not a fit")}>Reject</ConfirmButton>}
                </span>}
              </header>
              <div className="space-y-3 p-3">
                {a.rejection_reason && <p className="text-xs text-ink2">Closed: {a.rejection_reason}</p>}
                <ApplicationMatch appId={a.id} />
                <div className="flex items-center gap-2"><h4 className="text-xs font-semibold uppercase tracking-wide text-ink2">Interviews</h4>
                  {manage && ["screening", "interview"].includes(a.stage) && <Button kind="ghost" icon="plus" onClick={() => setSched(a.id)}>Schedule</Button>}</div>
                {a.interviews.length ? a.interviews.map((iv) => (
                  <div key={iv.id} className="rounded-md bg-sunken px-3 py-2 text-[13px]">
                    <div className="flex flex-wrap items-center gap-2"><b className="font-medium">{iv.round_name}</b><Pill status={iv.status} /><span className="text-xs text-ink2">{fmtDateTime(iv.scheduled_at)} · {iv.interviewer?.name}</span></div>
                    {iv.feedback.map((f, i) => <div key={i} className="mt-1.5 text-xs"><Badge tone={f.recommendation.includes("no") ? "crit" : "real"}>{label(f.recommendation)}</Badge> <b>{f.rating}/5</b> · {f.reviewer}<div className="text-ink2">+ {f.strengths}{f.concerns ? <><br />− {f.concerns}</> : null}</div></div>)}
                  </div>
                )) : <p className="text-xs text-ink3">No interviews yet.</p>}
                {a.interviews.some((iv) => iv.feedback.length) && <AiSummary appId={a.id} state={summary[a.id]} onRun={async () => {
                  setSummary((s) => ({ ...s, [a.id]: "loading" }));
                  const r = await run(() => http.post<SummaryT>(`${V1}/ai/interview-summary/${a.id}`));
                  setSummary((s) => { const n = { ...s }; if (r) n[a.id] = r; else delete n[a.id]; return n; });
                }} />}
                {a.offer ? (
                  <div className="text-[13px]"><h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink2">Offer</h4><Pill status={a.offer.status} /> {inr(a.offer.annual_ctc)} / year · joining {fmtDate(a.offer.joining_date)} <a href="#/recruitment?tab=offers" className="text-xs text-s1-ink hover:underline">Manage in Offers</a></div>
                ) : manage && ["interview", "offer"].includes(a.stage) && <Button icon="plus" onClick={() => setOffer(a.id)}>Draft offer</Button>}
              </div>
            </section>
          ))}
        </div>
      )}
      {sched && lk && <Schedule appId={sched} lk={lk} onClose={() => setSched(null)} onDone={() => { setSched(null); reload(); }} />}
      {offer && <DraftOffer appId={offer} onClose={() => setOffer(null)} onDone={() => { setOffer(null); reload(); }} />}
    </Drawer>
  );
}

type SummaryT = { answer: string | null; status: string; confidence_level: string | null; advisory: string; simulated: boolean; simulated_note: string | null; decision_note: string;
  facts: { rounds: number; average_rating: number; recommendations: Record<string, number>; split_decision: boolean; rounds_detail: { round: string; interviewer: string; rating: number; recommendation: string; strengths: string | null; concerns: string | null }[] } };
function AiSummary({ state, onRun }: { appId: number; state: SummaryT | "loading" | undefined; onRun: () => void }) {
  if (!state) return <Button icon="sparkle" onClick={onRun}>Summarise feedback</Button>;
  if (state === "loading") return <div className="flex items-center gap-2 text-xs text-ink2"><span className="h-3 w-3 animate-spin rounded-full border-[1.5px] border-s1/25 border-t-s1" />Summarising feedback…</div>;
  return (
    <div className="rounded-md border border-s1/25 bg-s1/[0.04] p-3 text-[13px]">
      <div className="mb-2 flex flex-wrap gap-3 text-xs text-ink2"><span>{state.facts.rounds} rounds</span><span>avg {state.facts.average_rating}/5</span>
        <span>{Object.entries(state.facts.recommendations).map(([k, n]) => `${n} ${label(k).toLowerCase()}`).join(", ")}</span>{state.facts.split_decision && <Badge tone="warn">Interviewers disagree</Badge>}</div>
      {state.answer && <p className="whitespace-pre-line text-ink">{state.answer}</p>}
      <AiNote text={state.decision_note} simulated={state.simulated} />
    </div>
  );
}

function Schedule({ appId, lk, onClose, onDone }: { appId: number; lk: Lookups; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState({ round_name: "Technical interview", scheduled_at: "", duration_minutes: 45, mode: "video", location: "", interviewer_id: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Schedule interview" sub="The interviewer is notified. Overlapping interviews for the same person are refused."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !v.scheduled_at || !v.interviewer_id} onClick={async () => { if (await run(() => http.post(`${V1}/recruitment/interviews`, { ...v, application_id: appId, interviewer_id: Number(v.interviewer_id), location: v.location || null }), "Interview scheduled")) onDone(); }}>Schedule</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Round" className="sm:col-span-2"><Input value={v.round_name} onChange={(e) => setV({ ...v, round_name: e.target.value })} /></Field>
        <Field label="When"><Input type="datetime-local" value={v.scheduled_at} onChange={(e) => setV({ ...v, scheduled_at: e.target.value })} /></Field>
        <Field label="Minutes"><Input type="number" value={v.duration_minutes} onChange={(e) => setV({ ...v, duration_minutes: Number(e.target.value) })} /></Field>
        <Field label="Interviewer"><Select value={v.interviewer_id} onChange={(x) => setV({ ...v, interviewer_id: x })} placeholder="Choose" options={lk.people.map((p) => ({ value: p.id, label: p.name }))} /></Field>
        <Field label="Mode"><Select value={v.mode} onChange={(x) => setV({ ...v, mode: x })} options={["video", "onsite", "phone"].map((s) => ({ value: s, label: label(s) }))} /></Field>
        <Field label="Link or room" className="sm:col-span-2"><Input value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function DraftOffer({ appId, onClose, onDone }: { appId: number; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState({ annual_ctc: "", joining_date: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Draft offer" sub="Another HR Admin or Company Admin approves it before it can be sent."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !v.annual_ctc || !v.joining_date} onClick={async () => { if (await run(() => http.post(`${V1}/recruitment/offers`, { application_id: appId, annual_ctc: Number(v.annual_ctc), joining_date: v.joining_date }), "Offer drafted")) onDone(); }}>Draft offer</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Annual CTC (₹)"><Input type="number" value={v.annual_ctc} onChange={(e) => setV({ ...v, annual_ctc: e.target.value })} /></Field>
        <Field label="Joining date"><Input type="date" value={v.joining_date} onChange={(e) => setV({ ...v, joining_date: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function Interviews() {
  const { can } = useMe();
  const [view, setView] = useState(can("recruitment.read") ? "all" : "mine");
  const { data, error, loading, reload } = useApi<Iv[]>(`${V1}/recruitment/interviews?view=${view}`);
  const [fb, setFb] = useState<Iv | null>(null);
  const { run } = useAction();
  return (
    <div className="space-y-3">
      {can("recruitment.read") && <Select className="!w-auto" value={view} onChange={setView} options={[{ value: "all", label: "All interviews" }, { value: "mine", label: "Mine" }]} />}
      <ErrorState error={error} onRetry={reload} />
      <Panel pad={false}>{loading && !data ? <Loading /> : (
        <SimpleTable rows={data ?? []} empty="No interviews." columns={[
          { key: "w", label: "When", render: (i) => fmtDateTime(i.scheduled_at) },
          { key: "c", label: "Candidate", render: (i) => <span><span className="block">{i.candidate.name}</span><span className="text-[11px] text-ink2">{i.job}</span></span> },
          { key: "r", label: "Round", render: (i) => i.round_name },
          { key: "i", label: "Interviewer", render: (i) => <span className="text-ink2">{i.interviewer?.name}</span> },
          { key: "m", label: "Mode", render: (i) => label(i.mode) },
          { key: "s", label: "Status", render: (i) => <span className="inline-flex gap-1"><Pill status={i.status} />{i.feedback_submitted && <Badge tone="real">Feedback in</Badge>}</span> },
          { key: "x", label: "", render: (i) => <span className="flex gap-1.5">
            {i.can_give_feedback && !i.feedback_submitted && <Button kind="primary" onClick={() => setFb(i)}>Give feedback</Button>}
            {can("recruitment.manage") && i.status === "scheduled" && <Button kind="ghost" onClick={async () => { if (await run(() => http.post(`${V1}/recruitment/interviews/${i.id}/status?status=completed`), "Marked completed")) reload(); }}>Mark done</Button>}
          </span> },
        ]} />
      )}</Panel>
      {fb && <Feedback iv={fb} onClose={() => setFb(null)} onDone={() => { setFb(null); reload(); }} />}
    </div>
  );
}

function Feedback({ iv, onClose, onDone }: { iv: Iv; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState({ rating: 3, recommendation: "hire", strengths: "", concerns: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title={`Feedback: ${iv.candidate.name}`} sub={`${iv.round_name} · ${iv.job}. Only the interviewer can submit it, once.`}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || v.strengths.length < 3} onClick={async () => { if (await run(() => http.post(`${V1}/recruitment/interviews/${iv.id}/feedback`, v), "Feedback submitted")) onDone(); }}>Submit</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Rating (1–5)"><Select value={v.rating} onChange={(x) => setV({ ...v, rating: Number(x) })} options={[1, 2, 3, 4, 5].map((n) => ({ value: n, label: String(n) }))} /></Field>
        <Field label="Recommendation"><Select value={v.recommendation} onChange={(x) => setV({ ...v, recommendation: x })} options={["strong_hire", "hire", "no_hire", "strong_no_hire"].map((s) => ({ value: s, label: label(s) }))} /></Field>
        <Field label="Strengths" className="sm:col-span-2" required><TextArea value={v.strengths} onChange={(e) => setV({ ...v, strengths: e.target.value })} /></Field>
        <Field label="Concerns" className="sm:col-span-2"><TextArea value={v.concerns} onChange={(e) => setV({ ...v, concerns: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function Offers() {
  const { can } = useMe();
  const { data, error, reload } = useApi<Offer[]>(`${V1}/recruitment/offers`);
  const lk = useLookups().data;
  const [hire, setHire] = useState<Offer | null>(null);
  const { run } = useAction();
  const act = async (o: Offer, action: string) => { if (await run(() => http.post(`${V1}/recruitment/offers/${o.id}/action`, { action }), `Offer ${action === "send" ? "sent" : action + "d"}`)) reload(); };
  return (
    <Panel pad={false} sub="Offers need approval from someone other than the person who drafted them.">
      <ErrorState error={error} onRetry={reload} />
      <SimpleTable rows={data ?? []} empty="No offers yet." columns={[
        { key: "c", label: "Candidate", render: (o) => <span><span className="block">{o.candidate.name}</span><span className="text-[11px] text-ink2">{o.job}</span></span> },
        { key: "a", label: "Annual CTC", align: "r", render: (o) => inr(o.annual_ctc) },
        { key: "j", label: "Joining", render: (o) => fmtDate(o.joining_date) },
        { key: "s", label: "Status", render: (o) => <Pill status={o.status} /> },
        { key: "x", label: "", render: (o) => can("recruitment.manage") && <span className="flex flex-wrap gap-1.5">
          {o.status === "pending_approval" && o.can_approve && <ConfirmButton kind="primary" title="Approve this offer?" body={`${o.candidate.name}, ${inr(o.annual_ctc)} per year.`} onConfirm={() => act(o, "approve")}>Approve</ConfirmButton>}
          {o.status === "approved" && <Button kind="primary" onClick={() => act(o, "send")}>Mark sent</Button>}
          {o.status === "sent" && <><Button onClick={() => act(o, "accept")}>Accepted</Button><Button onClick={() => act(o, "decline")}>Declined</Button></>}
          {o.status === "accepted" && !o.employee_id && can("employee.write") && <Button kind="primary" icon="userplus" onClick={() => setHire(o)}>Convert to employee</Button>}
          {o.employee_id && <a href={`#/employees/${o.employee_id}`} className="text-xs text-s1-ink hover:underline">View employee</a>}
          {["pending_approval", "approved", "sent"].includes(o.status) && <ConfirmButton kind="ghost" title="Withdraw this offer?" onConfirm={() => act(o, "withdraw")}>Withdraw</ConfirmButton>}
        </span> },
      ]} />
      {hire && lk && <Hire offer={hire} lk={lk} onClose={() => setHire(null)} onDone={(id) => { setHire(null); reload(); go(`/employees/${id}`); }} />}
    </Panel>
  );
}

function Hire({ offer, lk, onClose, onDone }: { offer: Offer; lk: Lookups; onClose: () => void; onDone: (id: number) => void }) {
  const [v, setV] = useState({ department_id: "", branch_id: "", manager_id: "", work_email: "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title={`Convert ${offer.candidate.name} to an employee`} sub="Creates the employee record with the offered salary, a login, leave credits and the onboarding checklist."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !v.department_id || !v.branch_id || !v.work_email} onClick={async () => {
        const r = await run(() => http.post<{ employee_id: number }>(`${V1}/recruitment/offers/${offer.id}/hire`, { department_id: Number(v.department_id), branch_id: Number(v.branch_id), manager_id: v.manager_id ? Number(v.manager_id) : null, work_email: v.work_email }), "Employee created");
        if (r) onDone(r.employee_id);
      }}>Create employee</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Department"><Select value={v.department_id} onChange={(x) => setV({ ...v, department_id: x })} placeholder="Choose" options={lk.departments.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Location"><Select value={v.branch_id} onChange={(x) => setV({ ...v, branch_id: x })} placeholder="Choose" options={lk.branches.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Manager"><Select value={v.manager_id} onChange={(x) => setV({ ...v, manager_id: x })} placeholder="None" options={lk.people.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Work email"><Input type="email" value={v.work_email} onChange={(e) => setV({ ...v, work_email: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function Analytics() {
  const { data, error, reload } = useApi<{ funnel: { name: string; value: number }[]; rejected: number; withdrawn: number; sources: { name: string; value: number }[]; offer_acceptance: number | null; avg_days_to_accept: number | null; conversion_pct: number | null }>(`${V1}/recruitment/analytics`);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <Loading />;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Applied → hired" value={data.conversion_pct != null ? `${data.conversion_pct}%` : "–"} />
        <Kpi label="Offer acceptance" value={data.offer_acceptance != null ? `${data.offer_acceptance}%` : "–"} />
        <Kpi label="Rejected" value={data.rejected} />
        <Kpi label="Withdrew" value={data.withdrawn} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Funnel" sub="Applications that reached each stage"><HBars data={data.funnel} labelWidth={90} /></Panel>
        <Panel title="Sources"><HBars data={data.sources.map((s, i) => ({ ...s, color: SERIES[i % SERIES.length] }))} labelWidth={110} /></Panel>
      </div>
    </div>
  );
}
