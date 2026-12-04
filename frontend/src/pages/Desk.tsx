import { useEffect, useMemo, useRef, useState } from "react";
import { desks } from "../api";
import PlainSteps from "../components/PlainSteps";
import QueryDetail from "../components/QueryDetail";
import { Badge, Card, ErrorBox, StatusPill, Term, Thinking, useLoad } from "../components/ui";
import { ROLE_COLOR, ROLE_HINT, confWord, ms, usd } from "../theme";
import type { DeskDoc, DeskDocChunks, DeskId, Persona, QueryResponse } from "../types";

const ACCESS_TONE: Record<string, string> = {
  all: "border-line bg-stone-50 text-ink2",
  agents: "border-line bg-stone-50 text-ink2",
  managers: "border-sky-300 bg-sky-50 text-sky-900",
  leads: "border-violet-300 bg-violet-50 text-violet-900",
  hr: "border-violet-300 bg-violet-50 text-violet-900",
};
/** Who can read a document, in words. */
const ACCESS_LABEL: Record<string, string> = {
  all: "everyone", agents: "support agents", managers: "managers", leads: "team leads", hr: "HR only",
};
const accessWord = (a: string) => ACCESS_LABEL[a] ?? a;
const tableWord = (t: string) => t.replace(/_/g, " ");
const RECORD_RE = /^(LVB|LVR|CLM|REV|HRP|PLAN|TCK|CUST|EMP|PRD)-/;

interface Turn { q: string; persona: Persona; res?: QueryResponse; fixed?: QueryResponse; error?: string }

function AccessChip({ access, label }: { access: string; label?: string }) {
  return <span className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${ACCESS_TONE[access] ?? ACCESS_TONE.all}`}>{label ?? accessWord(access)}</span>;
}

/** The engine's route for one answer, in its own terms: data steps, model tiers, confidence decisions. */
function RouteStrip({ r }: { r: QueryResponse }) {
  const cls = r.routing.classification;
  const sql = r.tool_calls.filter((t) => t.tool === "sql");
  const ret = r.tool_calls.filter((t) => t.tool === "retrieve");
  const steps: { label: string; color?: string; title?: string }[] = [];
  steps.push({ label: `needs: ${cls?.data_need ?? "?"}`, title: Object.entries(cls?.evidence ?? {}).map(([k, v]) => `${k}: ${v.slice(0, 3).join(", ")}`).join("\n") });
  sql.forEach((t) => steps.push({ label: `SQL · ${String(t.detail.template ?? (t.ok ? "query" : "no match"))}`, title: String(t.detail.sql ?? t.error ?? "") }));
  ret.forEach((t) => steps.push({ label: `retrieve · ${String(t.detail.hits ?? 0)} chunks` }));
  r.model_calls.forEach((m) => steps.push({ label: m.role, color: ROLE_COLOR[m.role], title: ROLE_HINT[m.role] }));
  (r.routing.decisions ?? []).forEach((d) => steps.push({ label: `${d.action} @ ${d.confidence.toFixed(2)}`, title: d.reason }));
  return (
    <div className="flex flex-wrap items-center gap-1 text-[11px]">
      {steps.map((s, i) => (
        <span key={i} className="inline-flex items-center gap-1">
          {i > 0 && <span className="text-ink2">→</span>}
          <span title={s.title} className="inline-flex items-center gap-1 rounded-md border border-line bg-white px-1.5 py-0.5">
            {s.color && <span className="h-2 w-2 rounded-full" style={{ background: s.color }} />}{s.label}
          </span>
        </span>
      ))}
    </div>
  );
}

function AnswerCard({ t, onOpenDoc }: { t: Turn; onOpenDoc: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const r = t.res!;
  const docs = r.citations.filter((c) => !RECORD_RE.test(c.source_id));
  const recs = r.citations.filter((c) => RECORD_RE.test(c.source_id));
  const access = r.notes.filter((n) => n.startsWith("Access"));
  const answer = (r.answer ?? "").split("\n\nNote: the sources include MOCK_SYNTHETIC")[0];
  const synthetic = (r.answer ?? "").includes("MOCK_SYNTHETIC");
  return (
    <div className="rounded-xl border border-line bg-panel p-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <StatusPill status={r.status} />
        <span className="text-xs text-ink2"><Term help="How sure NeuroRoute is that this answer is right. High: 85% or more. Low answers are double-checked or passed to a bigger model.">{confWord(r.confidence)} confidence</Term>{r.confidence != null ? ` (${Math.round(r.confidence * 100)}%)` : ""}</span>
        <span className="text-xs text-ink2">· cost {usd(r.usage.cost_usd, 6)} · {ms(r.usage.latency_ms)}</span>
        {t.fixed && (
          <span className="text-xs text-ink2" title="The same question through the fixed pipeline, which always uses the largest model plus a checker">
            · largest model would cost {usd(t.fixed.usage.cost_usd, 6)}
            {t.fixed.usage.cost_usd > 0 && <b className="text-ink"> ({Math.round((1 - r.usage.cost_usd / t.fixed.usage.cost_usd) * 100)}% saved)</b>}
          </span>
        )}
        {r.simulated && <span className="ml-auto"><Badge tone="sim">demo: simulated model</Badge></span>}
      </div>
      <p className="whitespace-pre-wrap text-sm leading-relaxed">{answer || <i className="text-ink2">no answer</i>}</p>
      {access.length > 0 && (
        <div className="mt-3 space-y-1">
          {access.map((n, i) => (
            <div key={i} className="flex items-start gap-1.5 rounded-md border border-violet-200 bg-violet-50 px-2 py-1 text-[11px] text-violet-900">
              <span aria-hidden>🔒</span><span>{n.replace(/^Access( restricted)?: /, "")}</span>
            </div>
          ))}
        </div>
      )}
      {(docs.length > 0 || recs.length > 0) && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          <span className="text-[11px] text-ink2">Sources:</span>
          {docs.map((c) => (
            <button key={c.source_id} onClick={() => onOpenDoc(c.source_id)} title={c.title ?? ""}
              className="rounded border border-line bg-stone-50 px-1.5 py-0.5 text-[11px] text-ink hover:border-s1">
              📄 {c.source_id}{c.title ? ` · ${c.title.length > 34 ? c.title.slice(0, 34) + "…" : c.title}` : ""}
            </button>
          ))}
          {recs.slice(0, 8).map((c) => (
            <span key={c.source_id} title="A database record used for this answer" className="rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[11px] text-amber-900">▦ {c.source_id}</span>
          ))}
          {recs.length > 8 && <span className="text-[11px] text-ink2">+{recs.length - 8} records</span>}
        </div>
      )}
      {synthetic && <div className="mt-2 text-[10px] text-ink2">These sources are made-up demo records, not real company information.</div>}
      <div className="mt-3 border-t border-line pt-2">
        <PlainSteps r={r} />
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="mt-2 text-[11px] font-medium text-s1">{open ? "Hide" : "Show"} technical details (step graph, confidence signals, budget)</button>
        {open && <div className="mt-3 space-y-3"><RouteStrip r={r} /><QueryDetail r={r} compact /></div>}
      </div>
    </div>
  );
}

function DocViewer({ desk, persona, id, onClose }: { desk: DeskId; persona: string; id: string; onClose: () => void }) {
  const d = useLoad<DeskDocChunks>(() => desks.doc(desk, persona, id), [desk, persona, id]);
  const closeBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeBtn.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/20" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={d.data?.title ?? id} className="h-full w-full max-w-xl overflow-y-auto bg-panel p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <div className="text-xs text-ink2">{id}</div>
            <h2 className="text-base font-semibold">{d.data?.title ?? "…"}</h2>
            {d.data && <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-ink2">
              <AccessChip access={d.data.access} label={`readable by ${accessWord(d.data.access)}`} />
              <span>v{d.data.version}</span>{d.data.effective_date && <span>· effective {d.data.effective_date}</span>}
              <span>· {d.data.chunks.length} sections</span>{d.data.data_status === "MOCK_SYNTHETIC" ? <Badge tone="sim">made-up demo document</Badge> : <Badge>{d.data.data_status}</Badge>}
            </div>}
          </div>
          <button ref={closeBtn} onClick={onClose} className="rounded border border-line px-2 py-1 text-xs">Close (Esc)</button>
        </div>
        <ErrorBox error={d.error} />
        <div className="space-y-3">
          {!d.data && !d.error && <Thinking label="Opening document…" detail="" />}
          {d.data?.chunks.map((c) => (
            <div key={c.chunk_id} className="rounded-lg border border-line p-3">
              <div className="mb-1 flex justify-between text-[10px] text-ink2"><span className="font-semibold text-ink">{c.section}</span><span>{c.chunk_id}</span></div>
              <p className="whitespace-pre-wrap text-xs leading-relaxed">{c.text.split("\n").slice(1).join("\n")}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function Upload({ desk, persona, levels, onDone }: { desk: DeskId; persona: Persona; levels: string[]; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [access, setAccess] = useState(levels[levels.length - 1]);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function go() {
    if (!file) return;
    setBusy(true); setErr(null); setMsg(null);
    try {
      const buf = new Uint8Array(await file.arrayBuffer());
      let bin = "";
      for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
      const rec = await desks.upload(desk, persona.id, { filename: file.name, content_base64: btoa(bin), title, access });
      setMsg(`Added ${rec.document_id} (${rec.sections.length} sections). People who can read it can ask about it now.`);
      setFile(null); setTitle(""); onDone();
    } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  }
  return (
    <div className="space-y-2 text-xs">
      <p className="text-ink2">Add a Markdown, text, PDF or Word file (up to 5 MB). It is split into sections by its headings and becomes searchable straight away, only by the people you choose below.</p>
      <input type="file" accept=".md,.txt,.pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-xs" />
      <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title (optional)" className="w-full rounded border border-line px-2 py-1" />
      <label className="flex items-center gap-2 text-ink2">Who can read it
        <select value={access} onChange={(e) => setAccess(e.target.value)} className="rounded border border-line px-2 py-1 text-ink">
          {levels.map((l) => <option key={l} value={l}>{accessWord(l)}</option>)}
        </select>
      </label>
      <button onClick={go} disabled={!file || busy} className="rounded-lg bg-s1 px-3 py-1.5 font-semibold text-white disabled:opacity-50">{busy ? "Indexing…" : "Add to knowledge base"}</button>
      {msg && <div className="rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-emerald-900">{msg}</div>}
      <ErrorBox error={err} />
    </div>
  );
}

function Library({ desk, persona, onOpen }: { desk: DeskId; persona: Persona; onOpen: (id: string) => void }) {
  const lib = useLoad<DeskDoc[]>(() => desks.docs(desk, persona.id), [desk, persona.id]);
  const [tab, setTab] = useState<"docs" | "upload">("docs");
  const readable = lib.data?.filter((d) => d.readable).length ?? 0;
  return (
    <Card title="Company documents" subtitle={lib.data ? `${persona.name} can open ${readable} of ${lib.data.length}. Locked ones are hidden from their answers too.` : undefined}
      right={persona.can_upload ? (
        <div className="inline-flex overflow-hidden rounded-lg border border-line text-[11px]">
          {(["docs", "upload"] as const).map((k) => <button key={k} onClick={() => setTab(k)} className={`px-2 py-1 ${tab === k ? "bg-ink text-white" : "bg-white"}`}>{k === "docs" ? "Documents" : "Upload"}</button>)}
        </div>) : undefined}>
      <ErrorBox error={lib.error} onRetry={lib.reload} what="Couldn't load the documents" />
      {!lib.data && !lib.error && <Thinking label="Loading documents…" detail="" />}
      {tab === "upload" && persona.can_upload ? (
        <Upload desk={desk} persona={persona} levels={persona.can_read} onDone={() => { lib.reload(); setTab("docs"); }} />
      ) : (
        <ul className="max-h-[560px] space-y-1 overflow-y-auto pr-1">
          {lib.data?.map((d) => (
            <li key={d.document_id}>
              <button disabled={!d.readable} onClick={() => onOpen(d.document_id)} title={d.readable ? `Open ${d.title}` : `${persona.name} can't open this: it is for ${accessWord(d.access)}`}
                className={`flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left ${d.readable ? "hover:bg-stone-50" : "cursor-not-allowed opacity-55"}`}>
                <span className="w-14 shrink-0 text-[10px] text-ink2 num">{d.document_id}</span>
                <span className="min-w-0 flex-1 text-xs">
                  <span className="block truncate">{d.readable ? "" : "🔒 "}{d.title}</span>
                  <span className="text-[10px] text-ink2">v{d.version}{d.source === "upload" ? " · uploaded" : ""}{d.readable ? "" : " · locked for this person"}</span>
                </span>
                <AccessChip access={d.access} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function Desk({ desk }: { desk: DeskId }) {
  const all = useLoad(desks.all);
  const info = all.data?.[desk];
  const [personaId, setPersonaId] = useState<string | null>(null);
  const persona = useMemo(() => info?.personas.find((p) => p.id === personaId) ?? info?.personas[0] ?? null, [info, personaId]);
  const me = useLoad(() => (persona ? desks.me(desk, persona.id) : Promise.resolve(null)), [desk, persona?.id]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [compare, setCompare] = useState(false);
  const [busy, setBusy] = useState(false);
  const [doc, setDoc] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { setTurns([]); setPersonaId(null); }, [desk]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [turns.length, busy]);

  async function ask(text: string) {
    if (!persona || !text.trim()) return;
    setBusy(true); setQ("");
    const turn: Turn = { q: text, persona };
    try {
      const [res, fixed] = await Promise.all([
        desks.ask(desk, persona.id, text),
        compare ? desks.ask(desk, persona.id, text, "fixed") : Promise.resolve(undefined),
      ]);
      turn.res = res; turn.fixed = fixed;
    } catch (e) { turn.error = String((e as Error).message); }
    setTurns((t) => [...t, turn]); setBusy(false);
  }

  if (all.error) return <ErrorBox error={all.error} onRetry={all.reload} what="Couldn't open the desk" />;
  if (!info || !persona) return <Thinking label="Opening the desk…" detail="" />;
  const scope = me.data?.scope;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 text-xs text-ink2">{info.department} · SpectoV · {info.documents} company documents</p>
        <Badge tone="sim"><span title={`Snapshot ${info.as_of?.replace("T", " ") ?? ""}. Names, records and policies are invented for this demo.`}>Made-up demo company data</span></Badge>
      </div>

      <section aria-labelledby="who-h">
        <h2 id="who-h" className="mb-2 text-sm font-semibold"><span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-ink text-[11px] text-white">1</span>Who are you?
          <span className="ml-2 font-normal text-ink2">Each person sees different data. Switch to see the answers change.</span></h2>
        <div className="grid gap-3 md:grid-cols-3" role="radiogroup" aria-label="Choose a person">
          {info.personas.map((p) => (
            <button key={p.id} role="radio" aria-checked={p.id === persona.id} onClick={() => { setPersonaId(p.id); setTurns([]); }}
              className={`rounded-xl border p-3 text-left transition ${p.id === persona.id ? "border-s1 bg-sky-50/60 ring-1 ring-s1" : "border-line bg-panel hover:border-stone-300"}`}>
              <div className="flex items-center justify-between"><span className="text-sm font-semibold">{p.name} <span className="font-normal text-ink2">· {p.label}</span></span>
                {p.id === persona.id && <span className="text-[11px] font-semibold text-s1">✓ selected</span>}</div>
              <div className="text-[11px] text-ink2">{p.blurb}</div>
              <div className="mt-2 flex flex-wrap items-center gap-1"><span className="text-[10px] text-ink2">Can read docs for:</span>
                {p.can_read.map((a) => <AccessChip key={a} access={a} />)}{p.can_upload && <AccessChip access="hr" label="can add documents" />}</div>
            </button>
          ))}
        </div>
      </section>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-3">
          {scope && (
            <details className="rounded-xl border border-line bg-panel px-4 py-3 text-[11px] text-ink2">
              <summary className="cursor-pointer"><span className="font-semibold text-ink">🔒 What data can {persona.name} see?</span> <span className="underline decoration-dotted">Show</span></summary>
              <div className="mt-2">
                {Object.entries(scope.tables).map(([t, v]) => (
                  <span key={t} className="mr-3 inline-block" title={`Fields: ${v.columns.join(", ")}`}>{tableWord(t)}: <span className="num text-ink">{v.rows}</span> {v.rows === 1 ? "row" : "rows"}</span>
                ))}
                {scope.reports.length > 0 && <span className="mt-1 block">Direct reports: {scope.reports.join(", ")}</span>}
                <span className="mt-1 block">Anything outside this is removed before the AI sees it, so no question, however it is worded, can reveal it.</span>
              </div>
            </details>
          )}

          <Card title={<><span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-ink text-[11px] text-white">2</span>Ask a question as {persona.name}</>} subtitle={`${persona.label} · ${info.name}. Click a suggestion or type your own.`}>
            <div className="mb-3 flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-ink2">Try:</span>
              {me.data?.workflows.map((w) => (
                <button key={w.label} onClick={() => ask(w.query)} disabled={busy} title={w.query}
                  className="rounded-full border border-line bg-stone-50 px-2.5 py-1 text-[11px] text-ink hover:border-s1 hover:bg-white disabled:opacity-50">{w.label}</button>
              ))}
            </div>
            <div className="space-y-4">
              {turns.length === 0 && !busy && <div className="py-6 text-center text-xs text-ink2">No questions yet. Click one of the suggestions above to see a full answer with its sources.</div>}
              {turns.map((t, i) => (
                <div key={i} className="space-y-2 nr-fade">
                  <div className="flex justify-end"><div className="max-w-[80%] rounded-2xl rounded-br-sm bg-ink px-3 py-2 text-sm text-white">{t.q}</div></div>
                  {t.error ? <ErrorBox error={t.error} what="Couldn't answer that" onRetry={() => ask(t.q)} /> : <AnswerCard t={t} onOpenDoc={setDoc} />}
                </div>
              ))}
              {busy && <Thinking />}
              <div ref={end} />
            </div>
            <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="mt-4 flex flex-wrap items-center gap-2">
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Ask the ${info.name}…`} aria-label={`Your question for the ${info.name}`}
                className="min-w-0 flex-1 rounded-lg border border-line px-3 py-2 text-sm outline-none focus:border-s1" />
              <label className="order-last flex w-full items-center gap-1 text-[11px] text-ink2 sm:order-none sm:w-auto" title="Also run the same question through the fixed pipeline (largest model every time) and show how much NeuroRoute saved">
                <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} /> compare cost with largest model
              </label>
              <button disabled={busy || !q.trim()} className="rounded-lg bg-s1 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Ask</button>
            </form>
          </Card>
        </div>
        <Library desk={desk} persona={persona} onOpen={setDoc} />
      </div>
      {doc && <DocViewer desk={desk} persona={persona.id} id={doc} onClose={() => setDoc(null)} />}
    </div>
  );
}
