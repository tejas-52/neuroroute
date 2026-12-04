// Appraisal preparation: goals with weighted completion, strengths, skill gaps, learning suggestions and an editable
// draft for the reviewer. The rating and recommendation are always left to the reviewer.
import { useEffect, useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import { Modal, Panel, SimpleTable, label } from "../kit";
import { AiBlock, Chips, CopyButton, MarkdownView, Method, ScoreBar, type AiOut } from "../ai";

export type PerfSummary = {
  employee: Brief | null; cycle: { id: number; name: string } | null; weighted_completion_pct: number | null; measured_weight_pct: number;
  goals: { title: string; status: string; weight: number; progress_pct: number | null; measure: string | null }[];
  strengths: { skill: string; level: number }[]; skill_gaps: { skill: string; level: number; target: number }[];
  completed_courses: string[]; in_progress_courses: { course: string; progress_pct: number; mandatory: boolean }[]; certifications: string[];
  course_suggestions: { skill: string; course_id: number; course: string; hours: number }[];
  appraisal_draft: string; ai: AiOut; method: string; advisory: string;
};

/** Plain-text starting point for review comments (no rating, no recommendation). */
export const commentsFrom = (s: PerfSummary) => [
  s.weighted_completion_pct !== null ? `Goals: about ${s.weighted_completion_pct}% weighted completion on measurable goals.` : "Goals: progress isn't measurable from the goals recorded.",
  ...s.goals.map((g) => `- ${g.title}: ${label(g.status)}${g.progress_pct !== null ? ` (${g.progress_pct}%)` : ""}`),
  s.strengths.length ? `Strengths: ${s.strengths.map((x) => x.skill).join(", ")}.` : "",
  s.skill_gaps.length ? `To develop: ${s.skill_gaps.map((x) => x.skill).join(", ")}.` : "",
  s.course_suggestions.length ? `Suggested learning: ${[...new Set(s.course_suggestions.map((x) => x.course))].join(", ")}.` : "",
].filter(Boolean).join("\n");

export function PerfPrep({ employeeId, cycleId, onClose, onUse }: { employeeId: number; cycleId?: number; onClose: () => void; onUse?: (text: string) => void }) {
  const [s, setS] = useState<PerfSummary | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    http.post<PerfSummary>(`${V1}/ai/performance/summary`, { employee_id: employeeId, cycle_id: cycleId ?? null })
      .then((r) => { if (alive) setS(r); }).catch((e) => { if (alive) setErr(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, [employeeId, cycleId]);
  return (
    <Modal open wide onClose={onClose} title={`Appraisal preparation${s?.employee ? `: ${s.employee.name}` : ""}`} sub={s?.cycle?.name ?? "Goals, skills and learning from the records"}
      footer={<><Button kind="ghost" onClick={onClose}>Close</Button>{s && <CopyButton text={s.appraisal_draft} label="Copy draft" />}{s && onUse && <Button kind="primary" onClick={() => { onUse(commentsFrom(s)); onClose(); }}>Use as starting point</Button>}</>}>
      {!s ? <p className="text-[13px] text-ink2">{err || "Preparing…"}</p> : (
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <Panel title="Goals" sub={s.weighted_completion_pct !== null ? `Weighted completion of measurable goals (${s.measured_weight_pct}% of the total weight)` : "No measurable goals"}>
              {s.weighted_completion_pct !== null && <div className="mb-2"><ScoreBar value={s.weighted_completion_pct} label="Weighted goal completion" /></div>}
              <SimpleTable rows={s.goals} rowKey={(g) => g.title} empty="No goals recorded." columns={[
                { key: "t", label: "Goal", render: (g) => <span className="text-[13px]">{g.title}{g.measure ? <span className="block text-[11px] text-ink2">{g.measure}</span> : null}</span> },
                { key: "w", label: "Weight", render: (g) => `${g.weight}%`, align: "r" },
                { key: "s", label: "Status", render: (g) => <Badge tone={g.status === "completed" ? "real" : g.status === "on_track" ? "neutral" : "warn"}>{label(g.status)}{g.progress_pct !== null ? ` · ${g.progress_pct}%` : ""}</Badge> },
              ]} />
            </Panel>
            <Panel title="Skills and learning">
              <div className="space-y-2 text-[13px]">
                <div><div className="mb-1 text-[11px] text-ink2">Strengths (level 4+)</div><Chips items={s.strengths.map((x) => `${x.skill} ${x.level}/5`)} tone="real" /></div>
                <div><div className="mb-1 text-[11px] text-ink2">Development opportunities (below target)</div><Chips items={s.skill_gaps.map((x) => `${x.skill} ${x.level}→${x.target}`)} tone="warn" /></div>
                <div><div className="mb-1 text-[11px] text-ink2">Suggested courses</div>
                  {s.course_suggestions.length ? <ul className="text-[13px]">{s.course_suggestions.map((c) => <li key={`${c.course_id}-${c.skill}`}>• {c.course} <span className="text-ink2">({c.hours} h, for {c.skill})</span></li>)}</ul> : <span className="text-xs text-ink2">No matching course in the catalogue</span>}</div>
                <div className="text-xs text-ink2">Completed: {s.completed_courses.join(", ") || "none"}{s.certifications.length ? ` · Certifications: ${s.certifications.join(", ")}` : ""}</div>
              </div>
            </Panel>
          </div>
          <AiBlock ai={s.ai} title="Performance summary" />
          <Panel title="Appraisal report draft" sub="Editable starting point. The rating and recommendation are left for the reviewer.">
            <MarkdownView text={s.appraisal_draft} />
          </Panel>
          <Method>{s.method} {s.advisory}</Method>
        </div>
      )}
    </Modal>
  );
}
