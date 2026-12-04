// HR Assistant: employees ask in plain language. Personal questions are answered from the asker's own records
// (shown as-is under "From your records"); policy questions quote the policy. Advisory, and it only sees what the asker may see.
import { useEffect, useRef, useState } from "react";
import { Icon } from "../components/icons";
import { Badge, Button } from "../components/ui";
import { http, V1 } from "./api";
import { AiNote, Input, Panel, useAction, useApi } from "./kit";
import { clean, type AiOut } from "./ai";

type Answer = AiOut & { records?: string[] };
type Turn = { q: string; a: Answer };

export default function PolicyAssistant({ compact = false, full = false }: { compact?: boolean; full?: boolean }) {
  const sugg = useApi<string[]>(`${V1}/ai/suggestions`);
  const [q, setQ] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState("");
  const { busy, run } = useAction();
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (turns.length && full) end.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [turns, full]);
  const ask = async (question: string) => {
    if (question.trim().length < 3 || busy) return;
    setPending(question);
    setQ("");
    const r = await run(() => http.post<Answer>(`${V1}/ai/ask`, { question }));
    setPending("");
    if (r) setTurns((t) => [...t.slice(full ? -19 : -2), { q: question, a: r }]);
  };
  const shown = full ? turns : turns.slice(-1);
  return (
    <Panel title="HR Assistant" sub="Ask about your leave, pay, appraisal, goals or any HR policy. Personal answers come from your own records; policy answers quote the policy."
      right={turns.length > 0 ? <Button kind="ghost" onClick={() => setTurns([])}>Clear</Button> : undefined}>
      {shown.length > 0 && (
        <div className={`mb-3 space-y-3 ${full ? "max-h-[60vh] overflow-y-auto pr-1" : ""}`}>
          {shown.map((t, i) => <TurnView key={i} t={t} />)}
          <div ref={end} />
        </div>
      )}
      {pending && <p className="mb-2 animate-pulse text-xs text-ink2" aria-live="polite">Looking up “{pending}”…</p>}
      <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="flex gap-2">
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. How many leave days do I have?" maxLength={500} aria-label="Your question" />
        <Button type="submit" kind="primary" icon="sparkle" disabled={busy || q.trim().length < 3}>{busy ? "Asking…" : "Ask"}</Button>
      </form>
      {!busy && !compact && (turns.length === 0 || full) && (sugg.data ?? []).length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {sugg.data!.map((s) => <button key={s} onClick={() => ask(s)} className="rounded-full border border-line bg-raised px-2.5 py-1 text-xs text-ink2 hover:text-ink">{s}</button>)}
        </div>
      )}
    </Panel>
  );
}

function TurnView({ t }: { t: Turn }) {
  const { q, a } = t;
  const records = a.records ?? [];
  // in demo mode the model restates the records card; don't show the same facts twice
  const text = records.length && /^Your records:/i.test(clean(a.answer)) ? "" : clean(a.answer);
  return (
    <div>
      <div className="mb-1.5 flex justify-end"><span className="max-w-[85%] rounded-lg bg-s1/15 px-3 py-1.5 text-[13px] text-ink">{q}</span></div>
      <div className="rounded-md border border-line2 bg-raised/40 p-3" aria-live="polite">
        {a.status === "error" ? <p className="text-[13px] text-crit-ink2">The assistant couldn't answer right now. Ask HR directly.</p>
          : text && <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-ink">{text}</p>}
        {records.length > 0 && (
          <div className="mt-2 rounded border border-line2 bg-panel p-2.5">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-ink"><Icon name="db" size={12} />From your records</div>
            <ul className="space-y-0.5 text-[13px] text-ink">
              {records.map((r) => <li key={r} className="pl-3 before:-ml-3 before:mr-1.5 before:text-ink2 before:content-['•']">{r}</li>)}
            </ul>
            <p className="mt-1 text-[11px] text-ink2">Quoted from the HR system, not generated. Payslip figures are from released payroll only.</p>
          </div>
        )}
        {a.confidence_level === "low" && <p className="mt-1 text-xs text-warn-ink">The assistant isn't sure. Please confirm with HR before relying on this.</p>}
        {a.citations.length > 0 && (
          <div className="mt-2 space-y-1.5">
            {a.citations.map((c) => (
              <div key={c.source_id} className="rounded border border-line2 bg-panel px-2.5 py-1.5 text-xs">
                <div className="flex items-center gap-1.5 font-medium text-ink">{c.title ?? c.source_id}{c.kind === "policy" && <Badge tone="neutral">Policy</Badge>}</div>
                {c.excerpt && <div className="mt-0.5 line-clamp-3 text-ink2">{c.excerpt}</div>}
              </div>
            ))}
          </div>
        )}
        {a.notes.map((n) => <p key={n} className="mt-1 text-[11px] text-ink2">{n}</p>)}
        <AiNote text={a.advisory} simulated={a.simulated} />
      </div>
    </div>
  );
}
