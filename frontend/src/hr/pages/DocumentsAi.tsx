// Document automation: letters drafted from HR records (offer, contract, experience), certificate field extraction
// and document summaries. Drafts are saved only on request, marked DRAFT, and never sent automatically.
import { useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import { Field, Input, Modal, Select, TextArea, label, useAction, useApi, useMe } from "../kit";
import { AiBlock, MarkdownView, Method, type AiOut } from "../ai";

type Kind = "offer_letter" | "contract" | "experience_letter";
type Draft = { kind: Kind; title: string; markdown: string; employee_id: number | null; sources: string[]; salary_included: boolean; method: string; advisory: string };
type F = { value: string; source: string };

export function GenerateLetter({ onClose, onSaved }: { onClose: () => void; onSaved: (id: number) => void }) {
  const { can } = useMe();
  const kinds = [
    ...(can("recruitment.manage") ? [{ value: "offer_letter", label: "Offer letter (from an offer)" }] : []),
    ...(can("documents.manage") ? [{ value: "contract", label: "Employment contract" }, { value: "experience_letter", label: "Experience letter" }] : []),
  ];
  const [kind, setKind] = useState<Kind>((kinds[0]?.value as Kind) ?? "contract");
  const [target, setTarget] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [text, setText] = useState("");
  const [edit, setEdit] = useState(false);
  const offers = useApi<{ id: number; candidate: { name: string }; job: string; status: string }[]>(kind === "offer_letter" ? `${V1}/recruitment/offers` : null);
  const emps = useApi<{ items: (Brief & { status: string })[] }>(kind !== "offer_letter" ? `${V1}/employees?page_size=200${kind === "experience_letter" ? "&status=all" : ""}` : null);
  const people = [...(emps.data?.items ?? [])].sort((x, y) => Number(y.status === "exited") - Number(x.status === "exited"));
  const { busy, run } = useAction();
  const generate = async () => {
    const body = kind === "offer_letter" ? { kind, offer_id: Number(target) } : { kind, employee_id: Number(target) };
    const r = await run(() => http.post<Draft>(`${V1}/ai/documents/draft`, body));
    if (r) { setDraft(r); setText(r.markdown); setEdit(false); }
  };
  const save = async () => {
    if (!draft) return;
    const body = { kind, title: draft.title, markdown: text, ...(kind === "offer_letter" ? { offer_id: Number(target) } : { employee_id: Number(target) }) };
    const r = await run(() => http.post<{ id: number; title: string }>(`${V1}/ai/documents/save-draft`, body), "Saved to Documents as a PDF draft (HR only)");
    if (r) onSaved(r.id);
  };
  const pdf = async () => {
    if (!draft) return;
    const body = { kind, title: draft.title, markdown: text, ...(kind === "offer_letter" ? { offer_id: Number(target) } : { employee_id: Number(target) }) };
    await run(() => http.download(`${V1}/ai/documents/draft-pdf`, body, "letter.pdf"), "PDF downloaded");
  };
  return (
    <Modal open wide onClose={onClose} title="Generate a letter" sub="Filled in from HR records with a fixed template. Review and edit, then download it as a PDF or save it to Documents as a PDF draft."
      footer={<><Button kind="ghost" onClick={onClose}>Close</Button>
        {draft && <Button onClick={() => setEdit(!edit)} icon="edit">{edit ? "Preview" : "Edit text"}</Button>}
        {draft && <Button onClick={pdf} icon="download" disabled={busy}>Download PDF</Button>}
        {draft && <Button kind="primary" disabled={busy} onClick={save}>Save PDF to Documents</Button>}</>}>
      <div className="grid gap-3 sm:grid-cols-[1fr_1.4fr_auto] sm:items-end">
        <Field label="Letter"><Select value={kind} onChange={(v) => { setKind(v as Kind); setTarget(""); setDraft(null); }} options={kinds} /></Field>
        {kind === "offer_letter"
          ? <Field label="Offer"><Select value={target} onChange={setTarget} placeholder="Choose an offer" options={(offers.data ?? []).map((o) => ({ value: o.id, label: `${o.candidate.name} · ${o.job} (${label(o.status)})` }))} /></Field>
          : <Field label="Employee"><Select value={target} onChange={setTarget} placeholder={kind === "experience_letter" ? "Leavers first, then current staff" : "Choose an employee"}
              options={people.map((e) => ({ value: e.id, label: `${e.name} · ${e.code}${e.status === "exited" ? " (left)" : ""}` }))} /></Field>}
        <Button icon="sparkle" kind="primary" disabled={!target || busy} onClick={generate}>{busy && !draft ? "Generating…" : "Generate"}</Button>
      </div>
      {draft && (
        <div className="mt-4">
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-ink2">
            <Badge tone="warn">Draft</Badge>{draft.title}
            {!draft.salary_included && <Badge tone="neutral">Pay left blank: needs salary access</Badge>}
            <span className="ml-auto">From: {draft.sources.join(" · ")}</span>
          </div>
          <div className="max-h-[50vh] overflow-y-auto rounded-md border border-line2 bg-panel p-4">
            {edit ? <TextArea rows={22} value={text} onChange={(e) => setText(e.target.value)} className="font-mono !text-xs" /> : <MarkdownView text={text} />}
          </div>
          <Method>{draft.method} {draft.advisory}</Method>
        </div>
      )}
    </Modal>
  );
}

/** AI actions inside a document: summary for anyone who can read it; certificate extraction for certificates. */
export function DocAi({ doc, onChanged }: { doc: { id: number; category: string; employee_id: number | null; content_type: string | null }; onChanged: () => void }) {
  const textual = !!doc.content_type && /^(text\/|application\/pdf|application\/vnd.openxmlformats-officedocument.wordprocessingml)/.test(doc.content_type);
  const [sum, setSum] = useState<{ ai: AiOut; sections: string[]; dates_found: string[]; words: number } | null>(null);
  const [ext, setExt] = useState<{ fields: Record<string, F>; can_apply: boolean; method: string; note: string } | null>(null);
  const [vals, setVals] = useState<Record<string, string>>({});
  const { busy, run } = useAction();
  if (!textual) return null;
  return (
    <section className="mt-4 rounded-lg border border-s1/25 bg-s1/[0.03] p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="mr-auto text-xs font-semibold uppercase tracking-wide text-ink2">AI assistance</h4>
        <Button icon="sparkle" disabled={busy} onClick={async () => { const r = await run(() => http.post<NonNullable<typeof sum>>(`${V1}/ai/documents/${doc.id}/summary`)); if (r) setSum(r); }}>Summarise</Button>
        {doc.category === "certificate" && <Button icon="doc" disabled={busy} onClick={async () => {
          const r = await run(() => http.post<NonNullable<typeof ext>>(`${V1}/ai/documents/${doc.id}/extract`));
          if (r) { setExt(r); setVals(Object.fromEntries(Object.entries(r.fields).map(([k, v]) => [k, String(v.value)]))); }
        }}>Extract certificate details</Button>}
      </div>
      {sum && (
        <div className="mt-3 space-y-2">
          <div className="text-xs text-ink2">{sum.words} words{sum.dates_found.length ? ` · dates mentioned: ${sum.dates_found.join(", ")}` : ""}{sum.sections.length ? ` · sections: ${sum.sections.slice(0, 6).join(", ")}${sum.sections.length > 6 ? "…" : ""}` : ""}</div>
          <AiBlock ai={sum.ai} title="Summary" />
        </div>
      )}
      {ext && (
        <div className="mt-3">
          {Object.keys(ext.fields).length === 0 ? <p className="text-xs text-ink2">No certificate details were found in this file.</p> : (
            <div className="grid gap-2 sm:grid-cols-2">
              {(["name", "issuer", "issued_on", "expires_on", "credential_id"] as const).filter((k) => k in ext.fields).map((k) => (
                <Field key={k} label={label(k)} hint={<span title={ext.fields[k].source}>From: “{ext.fields[k].source.slice(0, 70)}…”</span>}>
                  <Input type={k.endsWith("_on") ? "date" : "text"} value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
                </Field>
              ))}
            </div>
          )}
          {ext.can_apply && vals.name && <div className="mt-2"><Button kind="primary" disabled={busy} onClick={async () => {
            const body = { name: vals.name, issuer: vals.issuer || null, issued_on: vals.issued_on || null, expires_on: vals.expires_on || null };
            if (await run(() => http.post(`${V1}/ai/documents/${doc.id}/extract/apply`, body), "Added to certifications")) { setExt(null); onChanged(); }
          }}>Add to certifications</Button></div>}
          <Method>{ext.method} {ext.note}</Method>
        </div>
      )}
    </section>
  );
}
