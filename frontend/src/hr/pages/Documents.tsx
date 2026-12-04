import { useRef, useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import {
  Check, ConfirmButton, DataTable, ErrorState, Field, Input, KVList, Loading, Modal, PageHeader, Person, Select, SimpleTable, Tabs, TextArea,
  downloadUrl, fmtDate, fmtDateTime, useAction, useApi, useFormState, useMe,
} from "../kit";
import { setQuery, useRoute } from "../router";
import { useLookups } from "./Employees";
import { DocAi, GenerateLetter } from "./DocumentsAi";

type Doc = { id: number; title: string; category: string; category_label: string; description: string | null; employee: Brief | null; employee_id: number | null;
  access_level: string; version: number; expires_on: string | null; expiry_state: string | null; is_policy: boolean; filename: string | null; size_bytes: number | null;
  content_type: string | null; updated_at: string; uploaded_by: string | null; is_sample: boolean };
type DocDetail = Doc & { versions: { version: number; filename: string; size_bytes: number; uploaded_at: string; uploaded_by: string | null; note: string | null; sha256: string }[]; can_manage: boolean };

const CATS: Record<string, string> = { policy: "Company policy", contract: "Employment contract", offer_letter: "Offer letter", certificate: "Certificate", id_proof: "ID proof",
  payslip: "Payslip", resume: "Resume", form: "HR form", letter: "HR letter", other: "Other" };
const ACCESS: Record<string, string> = { everyone: "Everyone", managers: "Managers and HR", finance: "Finance and HR", hr: "HR only", self: "The employee and HR" };
const size = (b: number | null) => (b === null ? "–" : b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1048576).toFixed(1)} MB`);
const ACCEPT = ".pdf,.png,.jpg,.jpeg,.txt,.md,.csv,.docx,.xlsx";

export default function Documents() {
  const { can, me } = useMe();
  const route = useRoute();
  const manage = can("documents.manage");
  const tabs = [
    { key: "all", label: manage ? "All documents" : "Everything I can see" },
    { key: "mine", label: "My documents" },
    { key: "company", label: "Company documents" },
    ...(manage ? [{ key: "expiring", label: "Expiring soon" }] : []),
  ];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : "all";
  const [cat, setCat] = useState("");
  const [upload, setUpload] = useState(false);
  const [letter, setLetter] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [rk, setRk] = useState(0);
  return (
    <div>
      <PageHeader title="Documents" sample={me.organization.is_sample}
        sub={manage ? "Contracts, policies, ID proofs and certificates. Files are checked on upload, versioned, and served only to people allowed to see them." : "Your own documents and company policies. You can upload your certificates, ID proofs and forms."}
        actions={<>{can("documents.manage", "recruitment.manage") && <Button icon="sparkle" onClick={() => setLetter(true)}>Generate letter</Button>}<Button kind="primary" icon="plus" onClick={() => setUpload(true)}>Upload</Button></>} />
      {letter && <GenerateLetter onClose={() => setLetter(false)} onSaved={(id) => { setLetter(false); setRk((k) => k + 1); setOpen(id); }} />}
      <Tabs value={tab} onChange={(v) => setQuery("tab", v === "all" ? null : v)} tabs={tabs} />
      <DataTable<Doc> path={`${V1}/documents`} params={{ view: tab, category: cat }} reloadKey={rk} rowKey={(d) => d.id} onRow={(d) => setOpen(d.id)}
        searchPlaceholder="Search titles"
        toolbar={<Select className="!h-8 !w-44" value={cat} onChange={setCat} placeholder="All categories" options={Object.entries(CATS).map(([value, l]) => ({ value, label: l }))} />}
        empty={tab === "expiring" ? "Nothing expires in the next 30 days." : "No documents here."}
        columns={[
          { key: "t", label: "Document", sort: "title", render: (d) => <div><div className="flex items-center gap-1.5">{d.title}{d.is_sample && <Badge tone="sim" title="Seeded sample document">Sample</Badge>}</div><div className="text-[11px] text-ink2">{d.filename} · {size(d.size_bytes)}{d.version > 1 ? ` · v${d.version}` : ""}</div></div> },
          { key: "c", label: "Category", render: (d) => d.category_label },
          { key: "e", label: "Belongs to", render: (d) => d.employee ? <Person p={d.employee} /> : <span className="text-ink2">Company</span> },
          { key: "a", label: "Who can see", render: (d) => <span className="text-xs">{d.employee_id ? ACCESS.self : ACCESS[d.access_level] ?? d.access_level}</span> },
          { key: "x", label: "Expires", sort: "expires", render: (d) => d.expires_on ? <span className={d.expiry_state === "expired" ? "text-crit-ink2" : d.expiry_state === "expiring" ? "text-warn-ink" : ""}>{fmtDate(d.expires_on)}{d.expiry_state !== "valid" ? ` · ${d.expiry_state}` : ""}</span> : "–" },
          { key: "u", label: "Updated", sort: "updated", render: (d) => <span className="text-xs text-ink2">{fmtDate(d.updated_at)}</span> },
          { key: "d", label: "", align: "r", render: (d) => <Button kind="ghost" icon="download" title="Download" onClick={() => downloadUrl(`${V1}/documents/${d.id}/download`)} /> },
        ]} />
      {upload && <UploadModal onClose={() => setUpload(false)} onDone={() => { setUpload(false); setRk((k) => k + 1); }} />}
      {open && <DocDrawer id={open} onClose={() => setOpen(null)} onChanged={() => setRk((k) => k + 1)} />}
    </div>
  );
}

function UploadModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { can } = useMe();
  const manage = can("documents.manage");
  const lk = useLookups().data;
  const f = useFormState({ title: "", category: manage ? "policy" : "certificate", access_level: "everyone", employee_id: "", description: "", expires_on: "", is_policy: false });
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const { busy, run } = useAction();
  const cats = manage ? Object.entries(CATS) : Object.entries(CATS).filter(([k]) => ["certificate", "id_proof", "form", "other"].includes(k));
  const submit = async () => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("title", f.v.title);
    fd.append("category", f.v.category);
    if (manage) {
      fd.append("access_level", f.v.access_level);
      if (f.v.employee_id) fd.append("employee_id", f.v.employee_id);
      fd.append("is_policy", String(f.v.is_policy || f.v.category === "policy"));
    }
    if (f.v.description) fd.append("description", f.v.description);
    if (f.v.expires_on) fd.append("expires_on", f.v.expires_on);
    if (await run(() => http.upload(`${V1}/documents`, fd), "Uploaded")) onDone();
  };
  return (
    <Modal open wide onClose={onClose} title="Upload a document" sub="PDF, Word, Excel, CSV, text or an image, up to 10 MB. The file's content must match its extension."
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !file || f.v.title.length < 2} onClick={submit}>Upload</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="File" required className="sm:col-span-2">
          <input ref={fileRef} type="file" accept={ACCEPT} onChange={(e) => { const x = e.target.files?.[0] ?? null; setFile(x); if (x && !f.v.title) f.set("title", x.name.replace(/\.[^.]+$/, "")); }}
            className="block w-full text-[13px] file:mr-3 file:rounded file:border file:border-line file:bg-raised file:px-3 file:py-1.5 file:text-[13px] file:text-ink" />
        </Field>
        <Field label="Title" required className="sm:col-span-2"><Input {...f.bind("title")} maxLength={200} /></Field>
        <Field label="Category"><Select value={f.v.category} onChange={(v) => f.set("category", v)} options={cats.map(([value, l]) => ({ value, label: l }))} /></Field>
        <Field label="Expires on" hint="For ID proofs, visas and certificates"><Input type="date" {...f.bind("expires_on")} /></Field>
        {manage && <>
          <Field label="Belongs to" hint="Leave empty for a company document"><Select value={f.v.employee_id} onChange={(v) => f.set("employee_id", v)} placeholder="Company document" options={(lk?.people ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))} /></Field>
          <Field label="Who can see it" hint={f.v.employee_id ? "Personal documents are visible to the employee and HR only" : undefined}>
            <Select disabled={!!f.v.employee_id} value={f.v.employee_id ? "self" : f.v.access_level} onChange={(v) => f.set("access_level", v)} options={Object.entries(ACCESS).filter(([k]) => k !== "self" || f.v.employee_id).map(([value, l]) => ({ value, label: l }))} />
          </Field>
          {!f.v.employee_id && <div className="sm:col-span-2"><Check checked={!!f.v.is_policy || f.v.category === "policy"} onChange={(v) => f.set("is_policy", v)}>Company policy (searchable by the policy assistant for the people who can see it)</Check></div>}
        </>}
        <Field label="Description" className="sm:col-span-2"><TextArea {...f.bind("description")} maxLength={1000} /></Field>
      </div>
    </Modal>
  );
}

function DocDrawer({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const r = useApi<DocDetail>(`${V1}/documents/${id}`);
  const [editing, setEditing] = useState(false);
  const [versioning, setVersioning] = useState(false);
  const { run } = useAction();
  const d = r.data;
  return (
    <Modal open wide onClose={onClose} title={d?.title ?? "Document"} sub={d ? `${d.category_label} · version ${d.version}` : undefined}
      footer={d ? <>
        {d.can_manage && <ConfirmButton title="Delete this document?" body="All versions and the stored files are removed. This can't be undone." confirmLabel="Delete"
          onConfirm={async () => { if (await run(() => http.del(`${V1}/documents/${d.id}`), "Document deleted")) { onChanged(); onClose(); } }}>Delete</ConfirmButton>}
        <span className="flex-1" />
        {d.can_manage && <Button onClick={() => setEditing(true)} icon="edit">Edit details</Button>}
        {d.can_manage && <Button onClick={() => setVersioning(true)}>Upload new version</Button>}
        {d.content_type && ["application/pdf", "text/plain", "text/markdown", "image/png", "image/jpeg"].includes(d.content_type) && <Button onClick={() => window.open(`${V1}/documents/${d.id}/download?inline=true`, "_blank", "noopener")}>View</Button>}
        <Button kind="primary" icon="download" onClick={() => downloadUrl(`${V1}/documents/${d.id}/download`)}>Download</Button>
      </> : undefined}>
      <ErrorState error={r.error} onRetry={r.reload} />
      {!d ? <Loading /> : <>
        <KVList rows={[
          ["Belongs to", d.employee ? <Person p={d.employee} /> : "Company"],
          ["Who can see it", d.employee_id ? ACCESS.self : ACCESS[d.access_level] ?? d.access_level],
          ["Expires", d.expires_on ? `${fmtDate(d.expires_on)} (${d.expiry_state})` : "–"],
          ["Description", d.description],
          ["Policy assistant", d.is_policy ? "Included" : "Not included"],
        ]} />
        <DocAi doc={d} onChanged={() => { r.reload(); onChanged(); }} />
        <div className="mt-4 text-[13px] font-medium">Versions</div>
        <SimpleTable rows={d.versions} rowKey={(v) => v.version}
          columns={[
            { key: "v", label: "Version", render: (v) => <span className="num">v{v.version}</span> },
            { key: "f", label: "File", render: (v) => <div><div>{v.filename}</div><div className="text-[11px] text-ink2">{size(v.size_bytes)} · sha256 {v.sha256}…</div></div> },
            { key: "u", label: "Uploaded", render: (v) => <div className="text-xs">{fmtDateTime(v.uploaded_at)}<div className="text-ink2">{v.uploaded_by}{v.note ? ` · ${v.note}` : ""}</div></div> },
            { key: "d", label: "", align: "r", render: (v) => <Button kind="ghost" icon="download" title="Download this version" onClick={() => downloadUrl(`${V1}/documents/${d.id}/download?version=${v.version}`)} /> },
          ]} />
        <p className="mt-2 text-[11px] text-ink2">Every download is checked against the stored checksum. Uploads, edits and deletions are recorded in the audit log.</p>
        {editing && <EditDoc d={d} onClose={() => setEditing(false)} onDone={() => { setEditing(false); r.reload(); onChanged(); }} />}
        {versioning && <NewVersion d={d} onClose={() => setVersioning(false)} onDone={() => { setVersioning(false); r.reload(); onChanged(); }} />}
      </>}
    </Modal>
  );
}

function EditDoc({ d, onClose, onDone }: { d: DocDetail; onClose: () => void; onDone: () => void }) {
  const f = useFormState({ title: d.title, description: d.description ?? "", category: d.category, access_level: d.access_level, expires_on: d.expires_on ?? "" });
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title="Edit document details"
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy}
        onClick={async () => { if (await run(() => http.patch(`${V1}/documents/${d.id}`, { ...f.v, description: f.v.description || null, expires_on: f.v.expires_on || null, ...(d.employee_id ? { access_level: undefined } : {}) }), "Saved")) onDone(); }}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Title" className="sm:col-span-2"><Input {...f.bind("title")} /></Field>
        <Field label="Category"><Select value={f.v.category} onChange={(v) => f.set("category", v)} options={Object.entries(CATS).map(([value, l]) => ({ value, label: l }))} /></Field>
        <Field label="Expires on"><Input type="date" {...f.bind("expires_on")} /></Field>
        {!d.employee_id && <Field label="Who can see it" className="sm:col-span-2"><Select value={f.v.access_level} onChange={(v) => f.set("access_level", v)} options={Object.entries(ACCESS).filter(([k]) => k !== "self").map(([value, l]) => ({ value, label: l }))} /></Field>}
        <Field label="Description" className="sm:col-span-2"><TextArea {...f.bind("description")} /></Field>
      </div>
    </Modal>
  );
}

function NewVersion({ d, onClose, onDone }: { d: DocDetail; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState("");
  const { busy, run } = useAction();
  return (
    <Modal open onClose={onClose} title={`New version of ${d.title}`} sub={`Becomes v${d.version + 1}. Earlier versions stay downloadable.`}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !file}
        onClick={async () => { const fd = new FormData(); fd.append("file", file!); if (note) fd.append("note", note); if (await run(() => http.upload(`${V1}/documents/${d.id}/versions`, fd), "New version uploaded")) onDone(); }}>Upload</Button></>}>
      <Field label="File"><input type="file" accept={ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-[13px]" /></Field>
      <Field label="What changed" className="mt-3"><Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} /></Field>
    </Modal>
  );
}

