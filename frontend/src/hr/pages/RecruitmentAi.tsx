// AI help for recruiters: CV extraction, a transparent skills match per application, interview questions and a
// profile summary. Everything is advisory; moving, rejecting or hiring stays with the recruiter's own buttons.
import { useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1 } from "../api";
import { Modal, SimpleTable, label, toast, useAction, useApi } from "../kit";
import { AiBlock, Chips, CopyButton, Method, ScoreBar, type AiOut } from "../ai";

type Field = { value: string | number | string[]; source: string };
export type Parsed = { fields: Record<string, Field>; text_chars: number; method: string; note: string };
type Match = { score: number; breakdown: { skills: number; experience: number; requirements: number }; skills: { skill: string; status: string; evidence: string }[];
  matched_skills: string[]; missing_skills: string[]; experience: { detail: string; status: string }; requirements: { requirement: string; status: string; evidence: string }[];
  missing_qualifications: string[]; other_skills: string[]; method: string; not_used: string[]; advisory: string };
type Questions = { questions: { topic: string; kind: string; question: string }[]; ai: AiOut; method: string; advisory: string };
type Summary = { profile: { title: string | null; company: string | null; experience_years: number | null; skills: string[]; education: string[]; certifications: string[];
  applications: { job: string; stage: string; match: number }[] }; facts: string[]; ai: AiOut; not_used: string[]; advisory: string };
type Extract = { suggestions: { field: string; current: unknown; suggested: unknown; source: string; added?: string[] }[]; info: Record<string, Field>; method: string };

const KIND: Record<string, string> = { depth: "Depth", gap: "Gap to probe", requirement: "Requirement", behavioural: "Behavioural" };

/** Upload a CV and get values for the Add candidate form. Nothing is saved until the recruiter clicks Add. */
export function CvFill({ file, onFill }: { file: File | null; onFill: (fields: Record<string, string>, parsed: Parsed) => void }) {
  const { busy, run } = useAction();
  const go = async () => {
    if (!file) return;
    const f = new FormData();
    f.append("file", file);
    const r = await run(() => http.upload<Parsed>(`${V1}/ai/cv/parse`, f));
    if (!r) return;
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(r.fields)) out[k] = Array.isArray(v.value) ? v.value.join(", ") : String(v.value);
    onFill(out, r);
    toast(`Filled ${Object.keys(r.fields).length} field(s) from the CV. Check them before adding.`, "good");
  };
  return <Button icon="sparkle" disabled={!file || busy} onClick={go} title={file ? "Read the CV and fill in the empty fields" : "Choose a CV first"}>{busy ? "Reading CV…" : "Fill from CV"}</Button>;
}

/** Profile summary and CV re-check, at the top of the candidate drawer. */
export function CandidateAi({ id, hasCv, manage, onUpdated }: { id: number; hasCv: boolean; manage: boolean; onUpdated: () => void }) {
  const [sum, setSum] = useState<Summary | null>(null);
  const [ext, setExt] = useState<Extract | null>(null);
  const { busy, run } = useAction();
  return (
    <section className="rounded-lg border border-s1/25 bg-s1/[0.03] p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="mr-auto text-xs font-semibold uppercase tracking-wide text-ink2">AI assistance</h4>
        <Button icon="sparkle" disabled={busy} onClick={async () => { const r = await run(() => http.post<Summary>(`${V1}/ai/candidates/${id}/summary`)); if (r) setSum(r); }}>Summarise profile</Button>
        {manage && hasCv && <Button icon="doc" disabled={busy} onClick={async () => { const r = await run(() => http.post<Extract>(`${V1}/ai/candidates/${id}/extract`)); if (r) setExt(r); }}>Check CV for details</Button>}
      </div>
      {sum && (
        <div className="mt-3 space-y-2 text-[13px]">
          <ul className="space-y-0.5 text-ink">{sum.facts.map((f) => <li key={f}>{f}</li>)}</ul>
          {sum.profile.certifications.length > 0 && <div className="text-xs text-ink2">Certifications in CV: {sum.profile.certifications.join("; ")}</div>}
          <AiBlock ai={sum.ai} title="Profile summary" />
          <Method>Not used: {sum.not_used.join(", ")}. {sum.advisory}</Method>
        </div>
      )}
      {ext && (
        <div className="mt-3">
          {ext.suggestions.length === 0 ? <p className="text-xs text-ink2">The record already matches the CV.</p> : (
            <div className="space-y-1.5">
              <p className="text-xs text-ink2">Found in the CV but different from the record:</p>
              {ext.suggestions.map((s) => (
                <div key={s.field} className="flex flex-wrap items-center gap-2 rounded border border-line2 bg-panel px-2.5 py-1.5 text-xs">
                  <span className="w-28 shrink-0 font-medium text-ink">{label(s.field)}</span>
                  <span className="text-ink2 line-through">{String(s.current ?? "–")}</span>
                  <span className="text-ink">→ {s.added ? `add ${s.added.join(", ")}` : String(s.suggested)}</span>
                  <span className="min-w-0 flex-1 truncate text-ink3" title={s.source}>“{s.source}”</span>
                  <Button kind="ghost" disabled={busy} onClick={async () => {
                    const r = await run(() => http.patch(`${V1}/recruitment/candidates/${id}`, { [s.field]: s.suggested }), "Updated");
                    if (r) { setExt({ ...ext, suggestions: ext.suggestions.filter((x) => x.field !== s.field) }); onUpdated(); }
                  }}>Accept</Button>
                </div>
              ))}
            </div>
          )}
          <Method>{ext.method} Only fields you accept are saved.</Method>
        </div>
      )}
    </section>
  );
}

/** Match of one application against its job, with interview questions on demand. */
export function ApplicationMatch({ appId }: { appId: number }) {
  const [open, setOpen] = useState(false);
  const m = useApi<Match>(open ? `${V1}/ai/applications/${appId}/match` : null);
  const [qs, setQs] = useState<Questions | null>(null);
  const { busy, run } = useAction();
  if (!open) return <Button icon="target" onClick={() => setOpen(true)}>Match against job</Button>;
  if (!m.data) return <p className="text-xs text-ink2">{m.error ? m.error.message : "Matching…"}</p>;
  const d = m.data;
  return (
    <div className="rounded-md border border-line2 bg-sunken p-3 text-[13px]">
      <div className="flex items-center gap-3">
        <span className="text-xs font-semibold text-ink">Skills match</span>
        <div className="flex-1"><ScoreBar value={d.score} label="Match score" /></div>
      </div>
      <div className="mt-1 flex flex-wrap gap-3 text-[11px] text-ink2"><span>Skills {d.breakdown.skills}%</span><span>Experience {d.breakdown.experience}%</span><span>Requirements {d.breakdown.requirements}%</span><span>· {d.experience.detail}</span></div>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <div><div className="mb-1 text-[11px] text-ink2">Found</div><Chips items={d.matched_skills} tone="real" /></div>
        <div><div className="mb-1 text-[11px] text-ink2">Not found in CV or skills</div><Chips items={d.missing_skills} tone="warn" /></div>
      </div>
      {d.missing_qualifications.length > 0 && (
        <div className="mt-2"><div className="mb-0.5 text-[11px] text-ink2">Requirements not evidenced in the CV</div>
          <ul className="text-xs text-ink">{d.missing_qualifications.map((q) => <li key={q}>• {q}</li>)}</ul></div>
      )}
      {d.other_skills.length > 0 && <div className="mt-2 text-[11px] text-ink2">Other skills in the CV: {d.other_skills.join(", ")}</div>}
      <Method>{d.method} Not used: {d.not_used.join(", ")}. {d.advisory}</Method>
      <div className="mt-2">
        {!qs ? <Button icon="sparkle" disabled={busy} onClick={async () => { const r = await run(() => http.post<Questions>(`${V1}/ai/applications/${appId}/interview-questions`)); if (r) setQs(r); }}>{busy ? "Preparing…" : "Interview questions"}</Button> : (
          <div className="space-y-2">
            <div className="flex items-center gap-2"><span className="text-xs font-semibold text-ink">Interview questions</span><span className="ml-auto" /><CopyButton text={qs.questions.map((q, i) => `${i + 1}. ${q.question}`).join("\n")} /></div>
            <ol className="space-y-1.5 text-[13px]">
              {qs.questions.map((q, i) => <li key={i} className="flex gap-2"><span className="w-5 shrink-0 text-right text-ink2">{i + 1}.</span><span>{q.question} <Badge tone={q.kind === "gap" ? "warn" : "neutral"}>{KIND[q.kind] ?? q.kind}</Badge></span></li>)}
            </ol>
            <AiBlock ai={qs.ai} title="More ideas from the AI" />
          </div>
        )}
      </div>
    </div>
  );
}

/** Every applicant of a job ranked by the same transparent match. */
export function JobRanking({ jobId, onCandidate, onClose }: { jobId: number; onCandidate: (id: number) => void; onClose: () => void }) {
  const r = useApi<{ items: { application_id: number; candidate: { id: number; name: string }; stage: string; score: number; breakdown: Match["breakdown"]; missing_skills: string[] }[]; method: string; advisory: string }>(`${V1}/ai/jobs/${jobId}/ranking`);
  return (
    <Modal open wide onClose={onClose} title="Applicants by skills match" sub="Who to read first. The score explains itself; it is never a reason on its own to reject anyone.">
      {r.data ? (
        <>
          <SimpleTable rows={r.data.items} rowKey={(x) => x.application_id} onRow={(x) => { onClose(); onCandidate(x.candidate.id); }} columns={[
            { key: "n", label: "Candidate", render: (x) => x.candidate.name },
            { key: "s", label: "Stage", render: (x) => label(x.stage) },
            { key: "m", label: "Match", render: (x) => <div className="w-36"><ScoreBar value={x.score} label="Match score" /></div> },
            { key: "b", label: "Skills / exp. / req.", render: (x) => <span className="font-mono text-xs text-ink2">{x.breakdown.skills} / {x.breakdown.experience} / {x.breakdown.requirements}</span> },
            { key: "g", label: "Missing skills", render: (x) => <span className="text-xs text-ink2">{x.missing_skills.join(", ") || "–"}</span> },
          ]} />
          <Method>{r.data.method} {r.data.advisory}</Method>
        </>
      ) : <p className="text-[13px] text-ink2">{r.error ? r.error.message : "Ranking…"}</p>}
    </Modal>
  );
}
