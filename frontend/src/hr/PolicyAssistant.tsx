// HR Assistant: employees ask in plain language. Personal questions are answered from the asker's own records
// (shown as-is under "From your records"); policy questions quote the policy. Advisory, and it only sees what the asker may see.
import { useEffect, useRef, useState } from "react";
import { Icon, type IconName } from "../components/icons";
import { Badge, Button } from "../components/ui";
import { http, V1 } from "./api";
import { AiNote, Input, Panel, toast, useAction, useApi } from "./kit";
import { clean, type AiOut } from "./ai";
import { setQuery } from "./router";

/** How NeuroRoute handled one answer. cost_usd and log_id come only for people who can open the engine console. */
type Route = { model: string | null; escalated: boolean; latency_ms: number | null; cost_usd?: number | null; log_id?: number };
type Answer = AiOut & { records?: string[]; route?: Route };
type Turn = { q: string; a: Answer; voice?: boolean };

export default function PolicyAssistant({ compact = false, full = false, initial }: { compact?: boolean; full?: boolean; initial?: string }) {
  const sugg = useApi<string[]>(`${V1}/ai/suggestions`);
  const [q, setQ] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState("");
  const { busy, run } = useAction();
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if ((turns.length || pending) && full) end.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [turns, pending, full]);
  const ask = async (question: string, voice = false) => {
    if (question.trim().length < 3 || busy) return;
    setPending(question);
    setQ("");
    const r = await run(() => http.post<Answer>(`${V1}/ai/ask`, { question, voice }));
    setPending("");
    if (r) setTurns((t) => [...t.slice(full ? -19 : -2), { q: question, a: r, voice }]);
  };
  // a question handed over from Ctrl+K search (#/assistant?q=…) is asked once
  const asked = useRef<string | null>(null);
  useEffect(() => { if (initial && asked.current !== initial) { asked.current = initial; setQuery("q", null); ask(initial); } /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [initial]);
  const shown = full ? turns : turns.slice(-1);
  if (full) return <FullChat turns={turns} pending={pending} busy={busy} q={q} setQ={setQ} ask={ask} clear={() => setTurns([])} sugg={sugg.data ?? []} end={end} />;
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
      {turns.length > 0 && <AiNote text={turns[turns.length - 1].a.advisory} simulated={turns[turns.length - 1].a.simulated} />}
      {!busy && !compact && (turns.length === 0 || full) && (sugg.data ?? []).length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {sugg.data!.map((s) => <button key={s} onClick={() => ask(s)} className="rounded-full border border-line bg-raised px-2.5 py-1 text-xs text-ink2 hover:text-ink">{s}</button>)}
        </div>
      )}
    </Panel>
  );
}

const SUGG_ICON: IconName[] = ["calendar", "wallet", "book", "target", "shield", "clock"];

/** The full-page assistant: an inviting empty state with suggested questions, a conversation, and a large composer. */
function FullChat({ turns, pending, busy, q, setQ, ask, clear, sugg, end }: { turns: Turn[]; pending: string; busy: boolean; q: string; setQ: (s: string) => void;
  ask: (s: string, voice?: boolean) => void; clear: () => void; sugg: string[]; end: React.RefObject<HTMLDivElement | null> }) {
  const empty = turns.length === 0 && !pending;
  const last = turns[turns.length - 1];
  return (
    <div className="flex flex-col">
      {empty ? (
        <div className="nr-rise flex flex-col items-center px-2 pb-6 pt-8 text-center">
          <span className="relative grid h-14 w-14 place-items-center rounded-2xl border border-s1/40 bg-s1/10 text-s1 shadow-[0_0_32px_-6px] shadow-s1/50">
            <Icon name="sparkle" size={22} />
          </span>
          <h2 className="mt-4 text-[22px] font-semibold tracking-[-0.02em] text-ink">What would you like to know?</h2>
          <p className="mt-1 max-w-md text-[13.5px] leading-relaxed text-ink2">Ask about your leave, pay, appraisal, goals or any HR policy. Each answer takes the cheapest route through NeuroRoute that still checks out.</p>
          {sugg.length > 0 && (
            <div className="mt-6 grid w-full gap-2 sm:grid-cols-2">
              {sugg.slice(0, 6).map((s, i) => (
                <button key={s} type="button" onClick={() => ask(s)} disabled={busy}
                  className="group flex items-start gap-3 rounded-xl border border-line bg-panel px-3.5 py-3 text-left transition-colors hover:border-s1/50 hover:bg-s1/[0.04] disabled:opacity-60">
                  <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg border border-line2 bg-sunken text-ink2 group-hover:text-s1"><Icon name={SUGG_ICON[i % SUGG_ICON.length]} size={13} /></span>
                  <span className="min-w-0 flex-1 pt-0.5 text-[13px] leading-snug text-ink">{s}</span>
                  <Icon name="chevron" size={12} className="mt-1.5 shrink-0 text-ink3 transition-transform group-hover:translate-x-0.5" />
                </button>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-5 pb-4">
          <div className="flex items-center justify-between">
            <span className="mono text-[10.5px] uppercase tracking-[0.08em] text-ink3">Conversation{turns.length ? ` · ${turns.length} ${turns.length === 1 ? "answer" : "answers"}` : ""}</span>
            <button type="button" onClick={clear} className="text-[12px] text-ink2 hover:text-ink">New conversation</button>
          </div>
          {turns.map((t, i) => <TurnView key={i} t={t} />)}
          {pending && (
            <div className="nr-rise space-y-2">
              <div className="flex justify-end"><span className="max-w-[85%] rounded-2xl rounded-br-md bg-s1 px-3.5 py-2 text-[13.5px] text-white">{pending}</span></div>
              <div className="flex items-center gap-3">
                <AiMark />
                <span className="flex items-center gap-2.5 rounded-xl border border-line bg-panel px-3.5 py-2.5 text-[12.5px] text-ink2" aria-live="polite">
                  <span className="wp-dots flex gap-1"><span /><span /><span /></span>NeuroRoute is picking the smallest model that can answer…
                </span>
              </div>
            </div>
          )}
          <div ref={end} />
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); ask(q); }}
        className="sticky bottom-3 rounded-2xl border border-line bg-panel p-2 shadow-[var(--nr-shadow-lg)] focus-within:border-s1/60">
        <textarea value={q} onChange={(e) => setQ(e.target.value)} rows={2} maxLength={500} aria-label="Your question"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(q); } }}
          placeholder="Ask anything, e.g. How many leave days do I have left?"
          className="nr-bare block w-full resize-none bg-transparent px-2 py-1.5 text-[14px] leading-relaxed text-ink outline-none placeholder:text-ink3" />
        <div className="flex items-center gap-2 px-1">
          <span className="inline-flex items-center gap-1.5 text-[11px] text-ink3"><Icon name="lock" size={11} />Reads only what you may see · advisory</span>
          <span className="ml-auto mono text-[10.5px] text-ink3">{q.length}/500</span>
          <MicButton disabled={busy} onText={(t) => ask(t, true)} onPartial={setQ} />
          <button type="submit" disabled={busy || q.trim().length < 3} aria-label="Ask"
            className="grid h-8 w-8 place-items-center rounded-full bg-s1 text-white transition-opacity hover:bg-s1-hover disabled:opacity-40"><Icon name="up" size={14} /></button>
        </div>
      </form>
      {last && <AiNote text={last.a.advisory} simulated={last.a.simulated} />}
    </div>
  );
}

const AiMark = () => <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg border border-s1/40 bg-s1/10 text-s1" aria-hidden><Icon name="sparkle" size={13} /></span>;

/** Speak the question: the browser's speech recognition turns it into text, which is then sent flagged as voice input. */
function MicButton({ onText, onPartial, disabled }: { onText: (t: string) => void; onPartial: (t: string) => void; disabled?: boolean }) {
  type Rec = { lang: string; interimResults: boolean; continuous: boolean; start: () => void; stop: () => void;
    onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
    onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null };
  const Ctor = (window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec }).SpeechRecognition
    ?? (window as unknown as { webkitSpeechRecognition?: new () => Rec }).webkitSpeechRecognition;
  const [on, setOn] = useState(false);
  const rec = useRef<Rec | null>(null);
  if (!Ctor) return null;  // browsers without speech recognition simply don't get the button
  const start = () => {
    const r = new Ctor(); rec.current = r;
    r.lang = "en-IN"; r.interimResults = true; r.continuous = false;
    let final = "";
    r.onresult = (e) => {
      let text = "";
      for (let i = 0; i < e.results.length; i++) { text += e.results[i][0].transcript; if (e.results[i].isFinal) final = text; }
      onPartial(text);
    };
    r.onerror = (e) => { if (e.error !== "no-speech" && e.error !== "aborted") toast(`Microphone: ${e.error}`, "crit"); };
    r.onend = () => { setOn(false); if (final.trim().length >= 3) onText(final.trim()); };
    setOn(true); r.start();
  };
  return (
    <button type="button" disabled={disabled} onClick={() => (on ? rec.current?.stop() : start())} aria-pressed={on}
      aria-label={on ? "Stop listening" : "Ask by voice"} title={on ? "Listening… click to stop" : "Ask by voice"}
      className={`relative grid h-8 w-8 place-items-center rounded-full border transition-colors disabled:opacity-40 ${on ? "border-crit/50 bg-crit/10 text-crit" : "border-line text-ink2 hover:text-ink"}`}>
      {on && <span className="absolute inset-0 animate-ping rounded-full border border-crit/40" aria-hidden />}
      <Icon name="mic" size={14} />
    </button>
  );
}

function TurnView({ t }: { t: Turn }) {
  const { q, a } = t;
  const records = a.records ?? [];
  // in demo mode the model restates the records card; don't show the same facts twice
  const text = records.length && /^Your records:/i.test(clean(a.answer)) ? "" : clean(a.answer);
  return (
    <div className="nr-rise">
      <div className="mb-2 flex justify-end"><span className="max-w-[85%] rounded-2xl rounded-br-md bg-s1 px-3.5 py-2 text-[13.5px] text-white">{t.voice && <Icon name="mic" size={12} className="mr-1.5 inline -translate-y-px opacity-80" />}{q}</span></div>
      <div className="flex items-start gap-3">
      <AiMark />
      <div className="min-w-0 flex-1 rounded-xl rounded-tl-md border border-line bg-panel p-3.5" aria-live="polite">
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
        {a.citations.length > 0 && <Sources items={a.citations} />}
        {a.notes.map((n) => <p key={n} className="mt-1 text-[11px] text-ink2">{n}</p>)}
        {a.route && a.status !== "error" && <RouteChip r={a.route} />}
      </div>
      </div>
    </div>
  );
}

/** Numbered source chips; one opens to show the passage the answer rests on. */
function Sources({ items }: { items: AiOut["citations"] }) {
  const [open, setOpen] = useState<number | null>(null);
  const c = open != null ? items[open] : null;
  return (
    <div className="mt-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] text-ink2">Sources</span>
        {items.map((s, i) => (
          <button key={s.source_id} type="button" onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}
            className={`inline-flex max-w-[260px] items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] transition-colors ${open === i ? "border-s1/60 bg-s1/10 text-ink" : "border-line bg-panel text-ink2 hover:border-line-hover hover:text-ink"}`}>
            <span className="num grid h-4 w-4 shrink-0 place-items-center rounded-full bg-s1/15 text-[10px] font-semibold text-s1-ink">{i + 1}</span>
            <span className="min-w-0 truncate" title={s.title ?? s.source_id}>{s.title ?? s.source_id}</span>
            {s.kind === "policy" && <span className="shrink-0 whitespace-nowrap text-ink3">· policy</span>}
          </button>
        ))}
      </div>
      {c && (
        <div className="mt-1.5 rounded border border-line2 bg-panel px-2.5 py-1.5 text-xs">
          <div className="font-medium text-ink">{c.title ?? c.source_id}</div>
          {c.excerpt ? <div className="mt-0.5 text-ink2">{c.excerpt}</div> : <div className="mt-0.5 text-ink3">No passage preview for this source.</div>}
        </div>
      )}
    </div>
  );
}

/** The route this answer took through NeuroRoute, in one line. */
function RouteChip({ r }: { r: Route }) {
  const secs = r.latency_ms != null ? `${(r.latency_ms / 1000).toFixed(1)} s` : null;
  const cost = r.cost_usd != null ? (r.cost_usd < 0.001 ? `$${r.cost_usd.toFixed(5)}` : `$${r.cost_usd.toFixed(4)}`) : null;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-x-2.5 gap-y-1 border-t border-line2 pt-2.5 text-[11px] text-ink2">
      <span className="mono inline-flex items-center gap-1.5 text-[10.5px] uppercase tracking-[0.08em] text-ink3">
        <span className={`h-1.5 w-1.5 rounded-full ${r.escalated ? "bg-warn" : "bg-s1"} shadow-[0_0_6px] ${r.escalated ? "shadow-warn" : "shadow-s1"}`} />Route</span>
      {r.model && <span className="mono text-ink">{r.model}</span>}
      {r.escalated && <Badge tone="warn" title="The first answer's check was weak, so a larger model answered">Escalated</Badge>}
      {secs && <span className="mono num">{secs}</span>}
      {cost && <span className="mono num">{cost}</span>}
      {r.log_id != null && (
        <a href={`#/neuroroute?play=${r.log_id}`} className="ml-auto inline-flex items-center gap-1 text-s1-ink underline-offset-2 hover:underline">
          <Icon name="replay" size={11} />Replay this route
        </a>
      )}
    </div>
  );
}
