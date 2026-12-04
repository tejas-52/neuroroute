import { useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, qs, type PageOf } from "../api";
import { Check, ConfirmButton, ErrorState, Field, Input, Loading, Modal, PageHeader, Panel, Select, TextArea, fmtDateTime, label, useAction, useApi, useFormState, useMe } from "../kit";
import { go, useRoute } from "../router";
import { useLookups } from "./Employees";

type Ann = { id: number; title: string; body: string; category: string; department: string | null; department_id: number | null; is_pinned: boolean;
  publish_at: string; expires_at: string | null; author: string | null; scheduled: boolean; is_sample: boolean };
const CATS = ["company", "department", "policy", "event", "important", "hr"];
const tone = (c: string) => (c === "important" ? "crit" : c === "policy" ? "warn" : c === "event" ? "real" : "neutral") as "crit" | "warn" | "real" | "neutral";

export default function Announcements() {
  const { can, me } = useMe();
  const route = useRoute();
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [edit, setEdit] = useState<Ann | "new" | null>(null);
  const r = useApi<PageOf<Ann>>(`${V1}/announcements${qs({ category: cat, q, page, page_size: 10 })}`);
  const manage = can("announcements.manage");
  const focus = route.parts[0] ? Number(route.parts[0]) : null;
  const items = r.data?.items ?? [];
  const pages = r.data ? Math.max(1, Math.ceil(r.data.total / r.data.page_size)) : 1;
  return (
    <div>
      <PageHeader title="Announcements" sample={me.organization.is_sample}
        sub={manage ? "Company-wide or for one department. Publishing notifies the people it's for. Scheduled posts stay hidden until their time." : "News and notices from HR and leadership."}
        actions={manage ? <Button kind="primary" icon="plus" onClick={() => setEdit("new")}>New announcement</Button> : undefined} />
      <div className="mb-3 flex flex-wrap gap-2">
        <Input className="!h-8 !w-64" placeholder="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <Select className="!h-8 !w-44" value={cat} onChange={(v) => { setCat(v); setPage(1); }} placeholder="All categories" options={CATS.map((c) => ({ value: c, label: c === "hr" ? "HR" : label(c) }))} />
      </div>
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.loading && !r.data ? <Loading /> : items.length === 0 ? <Panel><p className="text-[13px] text-ink2">No announcements.</p></Panel> : (
        <div className="space-y-3">
          {items.map((a) => (
            <article key={a.id} id={`ann-${a.id}`} className={`rounded-lg border bg-panel p-4 ${focus === a.id ? "border-s1" : "border-line"}`}>
              <div className="flex flex-wrap items-center gap-2">
                {a.is_pinned && <Badge tone="accent">Pinned</Badge>}
                <Badge tone={tone(a.category)}>{a.category === "hr" ? "HR" : label(a.category)}</Badge>
                {a.department && <Badge>{a.department}</Badge>}
                {a.scheduled && <Badge tone="warn">Scheduled</Badge>}
                {a.is_sample && <Badge tone="sim" title="Seeded sample announcement">Sample</Badge>}
                <span className="ml-auto text-xs text-ink2">{a.author} · {fmtDateTime(a.publish_at)}{a.expires_at ? ` · until ${fmtDateTime(a.expires_at)}` : ""}</span>
              </div>
              <h2 className="mt-2 cursor-pointer text-[15px] font-semibold text-ink hover:underline" onClick={() => go(`#/announcements/${a.id}`)}>{a.title}</h2>
              <p className="mt-1 whitespace-pre-wrap text-[13px] leading-relaxed text-ink2">{a.body}</p>
              {manage && <div className="mt-3 flex gap-2">
                <Button icon="edit" onClick={() => setEdit(a)}>Edit</Button>
                <ConfirmButton icon="trash" kind="ghost" title="Delete this announcement?" confirmLabel="Delete"
                  onConfirm={async () => { await http.del(`${V1}/announcements/${a.id}`); r.reload(); }}>Delete</ConfirmButton>
              </div>}
            </article>
          ))}
          {pages > 1 && <div className="flex items-center justify-end gap-2 text-xs text-ink2">
            <Button kind="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>Page {page} of {pages}<Button kind="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>}
        </div>
      )}
      {edit && <Editor a={edit === "new" ? null : edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); r.reload(); }} />}
    </div>
  );
}

const toLocal = (s: string | null) => (s ? s.slice(0, 16) : "");

function Editor({ a, onClose, onDone }: { a: Ann | null; onClose: () => void; onDone: () => void }) {
  const lk = useLookups().data;
  const f = useFormState({ title: a?.title ?? "", body: a?.body ?? "", category: a?.category ?? "company", department_id: a?.department_id ? String(a.department_id) : "",
    is_pinned: a?.is_pinned ?? false, publish_at: toLocal(a?.publish_at ?? null), expires_at: toLocal(a?.expires_at ?? null), notify: true });
  const { busy, run } = useAction();
  const save = async () => {
    const body = { title: f.v.title, body: f.v.body, category: f.v.category, department_id: f.v.department_id ? Number(f.v.department_id) : null, is_pinned: f.v.is_pinned,
      publish_at: f.v.publish_at ? new Date(f.v.publish_at).toISOString() : (a ? a.publish_at : null), expires_at: f.v.expires_at ? new Date(f.v.expires_at).toISOString() : null, notify: f.v.notify };
    const ok = a ? await run(() => http.patch(`${V1}/announcements/${a.id}`, body), "Saved") : await run(() => http.post(`${V1}/announcements`, body), "Published");
    if (ok) onDone();
  };
  return (
    <Modal open wide onClose={onClose} title={a ? "Edit announcement" : "New announcement"}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || f.v.title.length < 3 || f.v.body.length < 3 || (f.v.category === "department" && !f.v.department_id)} onClick={save}>{a ? "Save" : "Publish"}</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Title" required className="sm:col-span-2"><Input {...f.bind("title")} maxLength={200} /></Field>
        <Field label="Message" required className="sm:col-span-2"><TextArea rows={7} {...f.bind("body")} maxLength={10000} /></Field>
        <Field label="Category"><Select value={f.v.category} onChange={(v) => f.set("category", v)} options={CATS.map((c) => ({ value: c, label: c === "hr" ? "HR" : label(c) }))} /></Field>
        <Field label="Audience"><Select value={f.v.department_id} onChange={(v) => f.set("department_id", v)} placeholder="Everyone" options={(lk?.departments ?? []).map((d) => ({ value: d.id, label: d.name }))} /></Field>
        <Field label="Publish at" hint="Empty means now"><Input type="datetime-local" {...f.bind("publish_at")} /></Field>
        <Field label="Hide after"><Input type="datetime-local" {...f.bind("expires_at")} /></Field>
        <div className="flex flex-wrap gap-5 sm:col-span-2">
          <Check checked={!!f.v.is_pinned} onChange={(v) => f.set("is_pinned", v)}>Pin to the top</Check>
          {!a && <Check checked={!!f.v.notify} onChange={(v) => f.set("notify", v)}>Notify the audience now</Check>}
        </div>
      </div>
    </Modal>
  );
}
