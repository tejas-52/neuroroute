import type { QueryResponse } from "../types";
import { ACTION_LABEL, ROLE_LABEL } from "../theme";

/** How the answer was produced, as short plain-language steps. */
export default function PlainSteps({ r }: { r: QueryResponse }) {
  const steps: string[] = [];
  r.tool_calls.filter((t) => t.tool === "sql").forEach((t) => steps.push(t.ok ? `Looked up company records${t.detail.template ? ` (${String(t.detail.template).replace(/_/g, " ")})` : ""}` : "Tried to look up records (no match)"));
  r.tool_calls.filter((t) => t.tool === "retrieve").forEach((t) => steps.push(`Searched the documents (${String(t.detail.hits ?? 0)} passages found)`));
  r.model_calls.forEach((m, i) => {
    const name = (ROLE_LABEL[m.role] ?? m.role).toLowerCase();
    const checking = m.role === "verifier" || r.graph.nodes[m.node_id]?.kind === "verify";
    steps.push(checking ? `The ${name} double-checked it` : i === 0 ? `The ${name} wrote an answer` : `Passed up to the ${name}`);
  });
  const last = (r.routing.decisions ?? []).at(-1);
  if (last) steps.push(`Confidence ${Math.round(last.confidence * 100)}%, so the answer was ${ACTION_LABEL[last.action] ?? last.action}`);
  return (
    <ol className="flex flex-wrap items-center gap-1 text-[11px] text-ink" aria-label="How it was answered">
      <li className="mr-1 font-medium text-ink2">How it was answered:</li>
      {steps.map((s, i) => (
        <li key={i} className="inline-flex items-center gap-1">
          {i > 0 && <span className="text-ink3" aria-hidden>→</span>}
          <span className="rounded border border-line bg-raised px-1.5 py-0.5 text-ink">{s}</span>
        </li>
      ))}
    </ol>
  );
}

