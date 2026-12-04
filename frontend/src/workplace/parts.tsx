// Shared pieces of the SpectoV Workplace desks: document library, viewer, upload and access chips.
import { useEffect, useRef, useState } from "react";
import { desks } from "../api";
import { Icon } from "../components/icons";
import { Badge, Button, Card, ErrorBox, Thinking, useLoad } from "../components/ui";
import type { DeskDoc, DeskDocChunks, DeskId, Persona } from "../types";

const ACCESS_TONE: Record<string, string> = {
  all: "border-line bg-raised text-ink2",
  agents: "border-line bg-raised text-ink2",
  managers: "border-s1/35 bg-s1/10 text-s1-ink",
  leads: "border-violet/40 bg-violet/10 text-violet-ink",
  hr: "border-violet/40 bg-violet/10 text-violet-ink",
};
/** Who can read a document, in words. */
const ACCESS_LABEL: Record<string, string> = {
  all: "everyone", agents: "support agents", managers: "managers", leads: "team leads", hr: "HR only",
};
export const accessWord = (a: string) => ACCESS_LABEL[a] ?? a;
export const tableWord = (t: string) => t.replace(/_/g, " ");
export const RECORD_RE = /^(LVB|LVR|CLM|REV|HRP|PLAN|TCK|CUST|EMP|PRD)-/;


export function AccessChip({ access, label }: { access: string; label?: string }) {
  return <span className={`rounded border px-1.5 py-px text-[10.5px] font-medium ${ACCESS_TONE[access] ?? ACCESS_TONE.all}`}>{label ?? accessWord(access)}</span>;
}

export function DocViewer({ desk, persona, id, onClose }: { desk: DeskId; persona: string; id: string; onClose: () => void }) {
  const d = useLoad<DeskDocChunks>(() => desks.doc(desk, persona, id), [desk, persona, id]);
  const closeBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeBtn.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={d.data?.title ?? id} className="nr-fade h-full w-full max-w-xl overflow-y-auto border-l border-line bg-panel p-6 shadow-[var(--nr-shadow-lg)]" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <div className="mono text-xs text-ink2">{id}</div>
            <h2 className="text-base font-semibold">{d.data?.title ?? "…"}</h2>
            {d.data && <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-ink2">
              <AccessChip access={d.data.access} label={`readable by ${accessWord(d.data.access)}`} />
              <span>v{d.data.version}</span>{d.data.effective_date && <span>· effective {d.data.effective_date}</span>}
              <span>· {d.data.chunks.length} sections</span>{d.data.data_status === "MOCK_SYNTHETIC" ? <Badge tone="sim">made-up demo document</Badge> : <Badge>{d.data.data_status}</Badge>}
            </div>}
          </div>
          <button ref={closeBtn} onClick={onClose} className="rounded-md border border-line bg-raised px-2 py-1 text-xs text-ink hover:border-line-hover">Close (Esc)</button>
        </div>
        <ErrorBox error={d.error} />
        <div className="space-y-3">
          {!d.data && !d.error && <Thinking label="Opening document…" detail="" />}
          {d.data?.chunks.map((c) => (
            <div key={c.chunk_id} className="rounded-md border border-line bg-sunken p-3">
              <div className="mb-1 flex justify-between text-[10px] text-ink2"><span className="font-semibold text-ink">{c.section}</span><span className="mono">{c.chunk_id}</span></div>
              <p className="whitespace-pre-wrap text-xs leading-relaxed text-ink">{c.text.split("\n").slice(1).join("\n")}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function Upload({ desk, persona, levels, onDone }: { desk: DeskId; persona: Persona; levels: string[]; onDone: () => void }) {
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
      <input type="file" accept=".md,.txt,.pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-xs text-ink2 file:mr-3 file:rounded file:border file:border-line file:bg-raised file:px-2 file:py-1 file:text-ink" />
      <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title (optional)" className="nr-input h-8 w-full px-2" />
      <label className="flex items-center gap-2 text-ink2">Who can read it
        <select value={access} onChange={(e) => setAccess(e.target.value)} className="nr-input h-7 px-2 text-ink">
          {levels.map((l) => <option key={l} value={l}>{accessWord(l)}</option>)}
        </select>
      </label>
      <Button kind="primary" icon="upload" onClick={go} disabled={!file || busy}>{busy ? "Indexing…" : "Add to knowledge base"}</Button>
      {msg && <div className="rounded border border-good/35 bg-good/10 px-2 py-1 text-good-ink2">{msg}</div>}
      <ErrorBox error={err} />
    </div>
  );
}

export function Library({ desk, persona, onOpen }: { desk: DeskId; persona: Persona; onOpen: (id: string) => void }) {
  const lib = useLoad<DeskDoc[]>(() => desks.docs(desk, persona.id), [desk, persona.id]);
  const [tab, setTab] = useState<"docs" | "upload">("docs");
  const readable = lib.data?.filter((d) => d.readable).length ?? 0;
  return (
    <Card title="Company documents" subtitle={lib.data ? `${persona.name} can open ${readable} of ${lib.data.length}. Locked ones are hidden from their answers too.` : undefined}
      right={persona.can_upload ? (
        <div className="inline-flex rounded-md border border-line bg-sunken p-0.5 text-[11px]" role="tablist">
          {(["docs", "upload"] as const).map((k) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`rounded-[4px] px-2 py-0.5 ${tab === k ? "bg-raised text-ink shadow-[0_0_0_1px_var(--color-node)]" : "text-ink2 hover:text-ink"}`}>{k === "docs" ? "Documents" : "Upload"}</button>)}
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
                className={`flex w-full items-start gap-2 rounded px-2 py-1.5 text-left ${d.readable ? "hover:bg-raised" : "cursor-not-allowed opacity-50"}`}>
                <span className="mono w-14 shrink-0 pt-px text-[10.5px] text-ink2">{d.document_id}</span>
                <span className="min-w-0 flex-1 text-xs">
                  <span className="flex items-center gap-1 truncate text-ink">{!d.readable && <Icon name="lock" size={11} className="shrink-0 text-ink3" />}{d.title}</span>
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

