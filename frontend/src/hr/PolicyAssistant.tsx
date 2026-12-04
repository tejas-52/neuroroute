// "Ask HR policies": the one place employees use AI directly. Answers are advisory, cite the policy passage, and see only what the asker may see.
import { useState } from "react";
import { Badge, Button } from "../components/ui";
import { http, V1 } from "./api";
import { AiNote, Input, Panel, useAction, useApi } from "./kit";

type Answer = { status: string; answer: string | null; confidence_level: "high" | "medium" | "low" | null; citations: { source_id: string; title: string | null; kind: string; excerpt?: string | null }[];
  notes: string[]; advisory: string; simulated: boolean; simulated_note?: string | null };

const clean = (s: string | null) => (s ?? "").replace(/^Based on the evidence:\s*/i, "").replace(/\n*Note: the sources include MOCK_SYNTHETIC[\s\S]*$/, "").trim();

export default function PolicyAssistant({ compact = false }: { compact?: boolean }) {
  const sugg = useApi<string[]>(`${V1}/ai/suggestions`);
  const [q, setQ] = useState("");
  const [a, setA] = useState<Answer | null>(null);
  const [asked, setAsked] = useState("");
  const { busy, run } = useAction();
  const ask = async (question: string) => {
    if (question.trim().length < 3) return;
    setAsked(question);
    const r = await run(() => http.post<Answer>(`${V1}/ai/ask`, { question }));
    if (r) setA(r);
  };
  return (
    <Panel title="Ask about HR policies" sub="Leave rules, holidays, benefits, conduct. Answers quote the policy they come from.">
      <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="flex gap-2">
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. How many casual leaves can I carry forward?" maxLength={500} aria-label="Your question" />
        <Button type="submit" kind="primary" icon="sparkle" disabled={busy || q.trim().length < 3}>{busy ? "Asking…" : "Ask"}</Button>
      </form>
      {!a && !busy && !compact && (sugg.data ?? []).length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {sugg.data!.map((s) => <button key={s} onClick={() => { setQ(s); ask(s); }} className="rounded-full border border-line bg-raised px-2.5 py-1 text-xs text-ink2 hover:text-ink">{s}</button>)}
        </div>
      )}
      {a && (
        <div className="mt-3 rounded-md border border-line2 bg-raised/40 p-3" aria-live="polite">
          <div className="mb-1 flex items-center gap-2 text-xs text-ink2">
            <span className="truncate">“{asked}”</span>
            {a.confidence_level && <Badge tone={a.confidence_level === "high" ? "real" : a.confidence_level === "medium" ? "neutral" : "warn"}>{a.confidence_level === "low" ? "Unsure" : `${a.confidence_level[0].toUpperCase()}${a.confidence_level.slice(1)} confidence`}</Badge>}
          </div>
          {a.status === "error" ? <p className="text-[13px] text-crit-ink2">The assistant couldn't answer right now. Ask HR directly.</p>
            : <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-ink">{clean(a.answer) || "No answer."}</p>}
          {a.confidence_level === "low" && <p className="mt-1 text-xs text-warn-ink">The assistant isn't sure. Please confirm with HR before relying on this.</p>}
          {a.citations.length > 0 && (
            <div className="mt-2 space-y-1.5">
              {a.citations.map((c) => (
                <div key={c.source_id} className="rounded border border-line2 bg-panel px-2.5 py-1.5 text-xs">
                  <div className="font-medium text-ink">{c.title ?? c.source_id}</div>
                  {c.excerpt && <div className="mt-0.5 line-clamp-3 text-ink2">{c.excerpt}</div>}
                </div>
              ))}
            </div>
          )}
          {a.notes.map((n) => <p key={n} className="mt-1 text-[11px] text-ink2">{n}</p>)}
          <AiNote text={a.advisory} simulated={a.simulated} />
        </div>
      )}
    </Panel>
  );
}
