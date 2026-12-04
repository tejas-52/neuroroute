// SpectoV Workplace assistant: the product employees use. NeuroRoute answers underneath, but nothing about
// models, routing, confidence scores or cost is shown here; that lives on the NeuroRoute engine pages.
import { useEffect, useMemo, useRef, useState } from "react";
import { desks } from "../api";
import { Icon } from "../components/icons";
import { ErrorBox, useLoad } from "../components/ui";
import type { DeskId, DeskInfo, Persona, QueryResponse } from "../types";
import { AccessChip, DocViewer, Library, RECORD_RE, tableWord } from "./parts";

interface Turn { q: string; res?: QueryResponse; error?: string }

export const DESK_COPY: Record<DeskId, { title: string; short: string; blurb: string; icon: "users" | "headset" }> = {
  hr: { title: "HR help", short: "HR", blurb: "Leave, claims, payroll, benefits and company policies.", icon: "users" },
  support: { title: "Customer support", short: "Support", blurb: "Tickets, SLA deadlines, customer plans and troubleshooting.", icon: "headset" },
};

/** What to tell an employee when an answer is not a clean one. Plain words, no scores. */
const STATUS_NOTE: Record<string, string> = {
  low_confidence: "I couldn't fully confirm this. Please check the sources below before relying on it.",
  budget_exhausted: "I had to stop before finishing this one. Try asking a narrower question.",
  error: "Something went wrong while answering. Please try again.",
  not_implemented: "I can't help with this kind of request yet.",
};

/** The person this desk is used as. A stand-in for company sign-in in this demo. */
export function usePersona(desk: DeskId, info: DeskInfo | undefined) {
  const key = `wp-persona-${desk}`;
  const [id, setId] = useState<string | null>(() => { try { return localStorage.getItem(key); } catch { return null; } });
  const persona = useMemo(() => info?.personas.find((p) => p.id === id) ?? info?.personas[0] ?? null, [info, id]);
  const choose = (pid: string) => { setId(pid); try { localStorage.setItem(key, pid); } catch { /* ignore */ } };
  return { persona, choose };
}

function initials(name: string) { return name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase(); }

export function Avatar({ name, size = 28 }: { name: string; size?: number }) {
  return <span className="inline-flex shrink-0 items-center justify-center rounded-full bg-s1/15 font-medium text-s1-ink" style={{ width: size, height: size, fontSize: size * 0.38 }} aria-hidden>{initials(name)}</span>;
}

function PersonaSwitch({ personas, value, onChange }: { personas: Persona[]; value: Persona; onChange: (id: string) => void }) {
  return (
    <label className="flex min-w-0 items-center gap-2 rounded-md border border-line bg-panel py-1 pl-1.5 pr-2 text-xs" title="Demo sign-in: pick whose account to use. Each person only sees the data they are allowed to.">
      <Avatar name={value.name} size={24} />
      <span className="hidden text-ink2 sm:inline">Signed in as</span>
      <select value={value.id} onChange={(e) => onChange(e.target.value)} aria-label="Signed in as"
        className="min-w-0 cursor-pointer appearance-none bg-transparent pr-4 font-medium text-ink outline-none">
        {personas.map((p) => <option key={p.id} value={p.id} className="bg-panel">{p.name} · {p.label}</option>)}
      </select>
      <Icon name="down" size={12} className="-ml-4 pointer-events-none text-ink2" />
    </label>
  );
}

function Answer({ r, onOpenDoc }: { r: QueryResponse; onOpenDoc: (id: string) => void }) {
  const docs = r.citations.filter((c) => !RECORD_RE.test(c.source_id));
  const recs = r.citations.filter((c) => RECORD_RE.test(c.source_id));
  const access = r.notes.filter((n) => n.startsWith("Access"));
  const answer = (r.answer ?? "").split("\n\nNote: the sources include MOCK_SYNTHETIC")[0];
  const note = STATUS_NOTE[r.status];
  return (
    <div className="flex gap-3">
      <span className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line bg-raised text-s1"><WpMark size={14} /></span>
      <div className="min-w-0 flex-1 space-y-2.5">
        <p className="whitespace-pre-wrap text-[14px] leading-relaxed text-ink">{answer || <i className="text-ink2">I don't have an answer for that.</i>}</p>
        {note && <p className="flex items-start gap-1.5 text-xs text-warn-ink"><Icon name="info" size={13} className="mt-px shrink-0" />{note}</p>}
        {access.map((n, i) => (
          <div key={i} className="flex items-start gap-1.5 rounded-md border border-line bg-sunken px-2.5 py-1.5 text-xs text-ink2">
            <Icon name="lock" size={12} className="mt-0.5 shrink-0 text-ink2" /><span>{n.replace(/^Access( restricted)?: /, "")}</span>
          </div>
        ))}
        {(docs.length > 0 || recs.length > 0) && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] text-ink2">Sources</span>
            {docs.map((c) => (
              <button key={c.source_id} onClick={() => onOpenDoc(c.source_id)} title={`Open ${c.title ?? c.source_id}`}
                className="inline-flex items-center gap-1 rounded-full border border-line bg-panel px-2 py-0.5 text-[11px] text-ink transition-colors hover:border-s1/60">
                <Icon name="doc" size={11} className="text-ink2" />{c.title ? (c.title.length > 38 ? c.title.slice(0, 38) + "…" : c.title) : c.source_id}
              </button>
            ))}
            {recs.length > 0 && (
              <span className="inline-flex items-center gap-1 rounded-full border border-line bg-panel px-2 py-0.5 text-[11px] text-ink2" title={recs.map((c) => c.source_id).join(", ")}>
                <Icon name="db" size={11} />{recs.length} {recs.length === 1 ? "company record" : "company records"}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** The SpectoV mark: a simple speech-bubble monogram, deliberately unlike the NeuroRoute logo. */
export function WpMark({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden>
      <path d="M4 3.5h12a1.5 1.5 0 0 1 1.5 1.5v7.5A1.5 1.5 0 0 1 16 14h-6.5L5.5 17v-3H4a1.5 1.5 0 0 1-1.5-1.5V5A1.5 1.5 0 0 1 4 3.5z" fill="currentColor" fillOpacity="0.14" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
      <path d="M12.2 6.9c-.5-.6-1.3-.9-2.2-.9-1.2 0-2 .6-2 1.4 0 1.9 4.2 1 4.2 2.9 0 .9-.9 1.5-2.2 1.5-1 0-1.8-.4-2.3-1" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
    </svg>
  );
}

function Typing() {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 text-xs text-ink2">
      <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line bg-raised text-s1"><WpMark size={14} /></span>
      <span className="wp-dots inline-flex gap-1" aria-hidden><span /><span /><span /></span>
      <span>Looking through company records and documents…</span>
    </div>
  );
}

export default function Assistant({ desk }: { desk: DeskId }) {
  const all = useLoad(desks.all);
  const info = all.data?.[desk];
  const { persona, choose } = usePersona(desk, info);
  const me = useLoad(() => (persona ? desks.me(desk, persona.id) : Promise.resolve(null)), [desk, persona?.id]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [doc, setDoc] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const asked = useRef(false);
  const copy = DESK_COPY[desk];

  useEffect(() => { setTurns([]); }, [desk, persona?.id]);
  useEffect(() => { if (turns.length || busy) end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [turns.length, busy]);

  async function ask(text: string) {
    if (!persona || !text.trim() || busy) return;
    setBusy(true); setQ("");
    const turn: Turn = { q: text };
    try { turn.res = await desks.ask(desk, persona.id, text); } catch (e) { turn.error = String((e as Error).message); }
    setTurns((t) => [...t, turn]); setBusy(false);
  }

  // A question handed over from the home page (#hr?q=...) is asked once the person is known.
  useEffect(() => {
    if (asked.current || !persona) return;
    const m = window.location.hash.match(/\?q=(.*)$/);
    if (m) { asked.current = true; ask(decodeURIComponent(m[1])); history.replaceState(null, "", `#${desk}`); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [persona]);

  if (all.error) return <ErrorBox error={all.error} onRetry={all.reload} what="Couldn't open the assistant" />;
  if (!info || !persona) return <div className="py-16 text-center text-xs text-ink2">Opening…</div>;
  const scope = me.data?.scope;
  const first = persona.name.split(" ")[0];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-panel text-s1"><Icon name={copy.icon} size={17} /></span>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-ink">{copy.title}</h1>
            <p className="text-xs text-ink2">{copy.blurb}</p>
          </div>
        </div>
        <PersonaSwitch personas={info.personas} value={persona} onChange={choose} />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section className="flex min-h-[560px] flex-col rounded-xl border border-line bg-panel" aria-label="Conversation">
          <div className="flex-1 space-y-6 p-5 sm:p-6">
            {turns.length === 0 && !busy && (
              <div className="nr-rise mx-auto max-w-xl py-8 text-center">
                <Avatar name={persona.name} size={40} />
                <h2 className="mt-3 text-[17px] font-semibold tracking-tight text-ink">Hi {first}, what can I help with?</h2>
                <p className="mt-1 text-[13px] text-ink2">Answers come from {persona.can_read.length > 1 ? "your records and the company documents you can open" : "your own records and the company documents"}, with sources.</p>
                <div className="nr-stagger mt-5 grid gap-2 sm:grid-cols-2">
                  {me.data?.workflows.map((w) => (
                    <button key={w.label} onClick={() => ask(w.query)} disabled={busy}
                      className="rounded-lg border border-line bg-sunken px-3 py-2.5 text-left transition-colors hover:border-s1/50 hover:bg-raised">
                      <span className="block text-[13px] font-medium text-ink">{w.label}</span>
                      <span className="mt-0.5 line-clamp-2 block text-[11.5px] text-ink2">{w.query}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {turns.map((t, i) => (
              <div key={i} className="nr-rise space-y-4">
                <div className="flex justify-end gap-3">
                  <div className="max-w-[80%] rounded-2xl rounded-tr-sm bg-s1 px-3.5 py-2 text-[13.5px] text-white">{t.q}</div>
                </div>
                {t.error ? <ErrorBox error={t.error} what="Couldn't answer that" onRetry={() => ask(t.q)} /> : <Answer r={t.res!} onOpenDoc={setDoc} />}
              </div>
            ))}
            {busy && <Typing />}
            <div ref={end} />
          </div>
          <div className="border-t border-line2 p-3 sm:p-4">
            {turns.length > 0 && me.data && (
              <div className="mb-2 flex flex-wrap gap-1.5">
                {me.data.workflows.map((w) => (
                  <button key={w.label} onClick={() => ask(w.query)} disabled={busy}
                    className="rounded-full border border-line px-2.5 py-0.5 text-[11px] text-ink2 transition-colors hover:border-line-hover hover:text-ink disabled:opacity-50">{w.label}</button>
                ))}
              </div>
            )}
            <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="flex items-center gap-2">
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={desk === "hr" ? "Ask HR anything…" : "Ask about a ticket, customer or SLA…"} aria-label="Your question"
                className="nr-input h-10 min-w-0 flex-1 rounded-lg px-3.5 text-[13.5px]" />
              <button type="submit" disabled={busy || !q.trim()} aria-label="Send"
                className="inline-flex h-10 w-10 items-center justify-center rounded-lg bg-s1 text-white transition-colors hover:bg-s1-hover disabled:opacity-40">
                <Icon name="up" size={16} strokeWidth={2} />
              </button>
            </form>
          </div>
        </section>

        <aside className="space-y-4">
          {scope && (
            <details className="rounded-md border border-line bg-panel px-4 py-3 text-[11px] text-ink2">
              <summary className="flex cursor-pointer items-center gap-1.5"><Icon name="lock" size={12} /><span className="font-medium text-ink">What {first} can see</span><span className="ml-auto underline decoration-dotted">Show</span></summary>
              <div className="mt-2 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1"><span>Documents for:</span>{persona.can_read.map((a) => <AccessChip key={a} access={a} />)}</div>
                <div>{Object.entries(scope.tables).map(([t, v]) => (
                  <span key={t} className="mr-3 inline-block" title={`Fields: ${v.columns.join(", ")}`}>{tableWord(t)}: <span className="num text-ink">{v.rows}</span></span>
                ))}</div>
                {scope.reports.length > 0 && <div>Direct reports: {scope.reports.join(", ")}</div>}
                <div>Anything outside this is removed before the assistant reads it, so no question can reveal it.</div>
              </div>
            </details>
          )}
          <Library desk={desk} persona={persona} onOpen={setDoc} />
        </aside>
      </div>
      {doc && <DocViewer desk={desk} persona={persona.id} id={doc} onClose={() => setDoc(null)} />}
    </div>
  );
}
