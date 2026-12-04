// Organisational knowledge finder: "Who has experience with AWS and Django?" Ranked from recorded skills, certifications,
// completed courses and job titles, with the evidence for each person. Work-profile data only.
import { useState } from "react";
import { Badge, Button, Empty } from "../../components/ui";
import { V1, qs } from "../api";
import { ErrorState, Input, Loading, PageHeader, Panel, Person, useApi, useMe } from "../kit";
import { Method } from "../ai";
import { setQuery, useRoute } from "../router";

type Ev = { kind: "skill" | "certification" | "course" | "role"; label: string; term: string };
type Item = { id: number; code: string; name: string; department: string | null; designation: string | null; covers: string[]; missing: string[]; score: number; years_here: number; work_email: string; evidence: Ev[] };
type R = { query: string; terms: string[]; items: Item[]; total: number; full_matches: number; method: string; note: string };

const EXAMPLES = ["Who in our organization has experience with AWS and Django?", "Someone who knows React and TypeScript", "Payroll and compliance", "Machine learning with PyTorch"];
const KIND: Record<Ev["kind"], string> = { skill: "Skill", certification: "Certification", course: "Course", role: "Role" };

export default function Expertise() {
  const { me } = useMe();
  const route = useRoute();
  const q = route.query.get("q") ?? "";
  const [text, setText] = useState(q);
  const r = useApi<R>(q.trim().length >= 2 ? `${V1}/ai/people/search${qs({ q })}` : null);
  const search = (v: string) => { setText(v); setQuery("q", v.trim()); };
  return (
    <div>
      <PageHeader title="Find expertise" sample={me.organization.is_sample}
        sub="Ask who knows about a topic. Results come from recorded skills, certifications, completed courses and job titles, never from reviews, pay or personal details." />
      <Panel>
        <form onSubmit={(e) => { e.preventDefault(); search(text); }} className="flex gap-2">
          <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Who has experience with AWS and Django?" aria-label="What expertise do you need?" maxLength={200} />
          <Button type="submit" kind="primary" icon="search" disabled={text.trim().length < 2}>Find people</Button>
        </form>
        {!q && <div className="mt-2 flex flex-wrap gap-1.5">{EXAMPLES.map((x) => <button key={x} onClick={() => search(x)} className="rounded-full border border-line bg-raised px-2.5 py-1 text-xs text-ink2 hover:text-ink">{x}</button>)}</div>}
      </Panel>
      {q && <div className="mt-3">
        {r.error ? <ErrorState error={r.error} onRetry={r.reload} /> : !r.data ? <Loading rows={6} /> : (
          <>
            <p className="mb-2 text-[13px] text-ink2">
              Looking for {r.data.terms.map((t) => <Badge key={t} tone="accent">{t}</Badge>)}: <strong className="font-medium text-ink">{r.data.full_matches}</strong> people cover every topic, {r.data.total} cover at least one.
            </p>
            {r.data.items.length === 0 ? <Empty icon="search">Nobody has these recorded as skills, certifications or courses. Try a broader word.</Empty> : (
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {r.data.items.map((p, i) => (
                  <div key={p.id} className="rounded-lg border border-line bg-panel p-3.5">
                    <div className="flex items-start justify-between gap-2">
                      <a href={`#/employees/${p.id}`} className="min-w-0 hover:underline"><Person p={p} sub={`${p.designation ?? ""} · ${p.department ?? ""}`} /></a>
                      <span className="shrink-0 font-mono text-[11px] text-ink2">#{i + 1}</span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1">
                      {p.covers.map((t) => <Badge key={t} tone="real">✓ {t}</Badge>)}
                      {p.missing.map((t) => <Badge key={t} tone="neutral">no record: {t}</Badge>)}
                    </div>
                    <ul className="mt-2 space-y-0.5 text-xs text-ink2">
                      {p.evidence.map((e, j) => <li key={j}><span className="text-ink">{KIND[e.kind]}:</span> {e.label}</li>)}
                    </ul>
                    <div className="mt-2 flex items-center justify-between text-[11px] text-ink2">
                      <span>{p.years_here} years at the company</span>
                      <a className="text-s1-ink hover:underline" href={`mailto:${p.work_email}`}>{p.work_email}</a>
                    </div>
                  </div>
                ))}
              </div>
            )}
            <Method>{r.data.method} {r.data.note}</Method>
          </>
        )}
      </div>}
    </div>
  );
}
