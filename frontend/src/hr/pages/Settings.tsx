import { Fragment, useState } from "react";
import { Badge, Button } from "../../components/ui";
import { http, V1, type Brief } from "../api";
import {
  Check, ConfirmButton, DataTable, ErrorState, Field, Input, KVList, Loading, Modal, PageHeader, Panel, Person, Select, SimpleTable, Tabs, TextArea,
  fmtDateTime, label, toast, useAction, useApi, useFormState, useMe,
} from "../kit";
import { setQuery, useRoute } from "../router";
import { useLookups } from "./Employees";

type Org = { id: number; name: string; slug: string; legal_name: string | null; country: string; currency: string; timezone: string; fiscal_year_start_month: number;
  industry: string | null; website: string | null; data_retention_years: number; is_sample: boolean };
type Branch = { id: number; name: string; code: string; city: string | null; state: string | null; address: string | null; is_headquarters: boolean; employees: number };
type Dept = { id: number; name: string; code: string; description: string | null; parent_id: number | null; head: Brief | null; head_employee_id: number | null; cost_center: string | null; employees: number };
type Desig = { id: number; title: string; level: number; grade: string | null; department_id: number | null; employees: number };
type Structure = { branches: Branch[]; departments: Dept[]; designations: Desig[] };
type Role = { id: number; key: string; name: string; description: string | null; is_system: boolean; users: number; assignable: boolean; permissions: string[] };
type Roles = { roles: Role[]; modules: { module: string; permissions: { code: string; description: string }[] }[]; can_edit: boolean };
type U = { id: number; email: string; full_name: string; is_active: boolean; is_platform_admin: boolean; employee: Brief | null; roles: { id: number; key: string; name: string }[];
  last_login_at: string | null; locked: boolean; failed_logins: number };
type Step = { approver: "manager" | "hr"; label: string; min_days?: number | null };
type WF = { entity_type: string; name: string; steps: Step[]; is_active: boolean; customised: boolean; default_steps: Step[] };
type Audit = { id: number; at: string; user: string | null; action: string; entity_type: string; entity_id: string | null; summary: string; changes: Record<string, unknown> | null; ip: string | null };

export default function Settings() {
  const { can, me } = useMe();
  const route = useRoute();
  const tabs = [
    ...(can("org.manage") ? [{ key: "org", label: "Organisation" }, { key: "structure", label: "Structure" }] : []),
    ...(can("users.manage") ? [{ key: "users", label: "Users" }] : []),
    ...(can("roles.read") ? [{ key: "roles", label: "Roles & permissions" }] : []),
    ...(can("workflows.manage", "roles.read") ? [{ key: "workflows", label: "Approval workflows" }] : []),
    ...(can("audit.read") ? [{ key: "audit", label: "Audit log" }] : []),
  ];
  const tab = tabs.some((t) => t.key === route.query.get("tab")) ? route.query.get("tab")! : tabs[0]?.key;
  return (
    <div>
      <PageHeader title="Settings" sample={me.organization.is_sample} sub="Company profile, structure, who can sign in and what they may do, approval steps, and the record of every change." />
      <Tabs value={tab ?? ""} onChange={(v) => setQuery("tab", v === tabs[0]?.key ? null : v)} tabs={tabs} />
      {tab === "org" && <OrgTab />}
      {tab === "structure" && <StructureTab />}
      {tab === "users" && <UsersTab />}
      {tab === "roles" && <RolesTab />}
      {tab === "workflows" && <WorkflowsTab />}
      {tab === "audit" && <AuditTab />}
      {!tab && <Panel><p className="text-[13px] text-ink2">Your role has no settings to manage.</p></Panel>}
    </div>
  );
}

// ---------------------------------------------------------------- organisation
function OrgTab() {
  const r = useApi<Org>(`${V1}/settings/organization`);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  return <OrgForm o={r.data} onSaved={r.reload} />;
}
function OrgForm({ o, onSaved }: { o: Org; onSaved: () => void }) {
  const { reloadMe } = useMe();
  const f = useFormState({ name: o.name, legal_name: o.legal_name ?? "", industry: o.industry ?? "", website: o.website ?? "", timezone: o.timezone, data_retention_years: String(o.data_retention_years) });
  const { busy, run } = useAction();
  return (
    <Panel title="Company profile" right={o.is_sample ? <Badge tone="sim">Sample organisation</Badge> : undefined}>
      <div className="grid max-w-3xl gap-3 sm:grid-cols-2">
        <Field label="Display name"><Input {...f.bind("name")} /></Field>
        <Field label="Legal name"><Input {...f.bind("legal_name")} /></Field>
        <Field label="Industry"><Input {...f.bind("industry")} /></Field>
        <Field label="Website"><Input {...f.bind("website")} /></Field>
        <Field label="Time zone"><Input {...f.bind("timezone")} /></Field>
        <Field label="Keep records for (years)" hint="After someone leaves; used for GDPR-style retention"><Input type="number" min={1} max={30} {...f.bind("data_retention_years")} /></Field>
      </div>
      <div className="mt-3"><KVList rows={[["Country", o.country], ["Currency", o.currency], ["Financial year starts", new Date(2000, o.fiscal_year_start_month - 1, 1).toLocaleString("en", { month: "long" })], ["Workspace id", o.slug]]} /></div>
      <div className="mt-4"><Button kind="primary" disabled={busy} onClick={async () => {
        if (await run(() => http.patch(`${V1}/settings/organization`, { ...f.v, legal_name: f.v.legal_name || null, industry: f.v.industry || null, website: f.v.website || null, data_retention_years: Number(f.v.data_retention_years) }), "Saved")) { onSaved(); reloadMe(); }
      }}>Save</Button></div>
    </Panel>
  );
}

// ---------------------------------------------------------------- structure
type Edit = { kind: "branch"; row: Branch | null } | { kind: "department"; row: Dept | null } | { kind: "designation"; row: Desig | null };
function StructureTab() {
  const r = useApi<Structure>(`${V1}/settings/structure`);
  const [edit, setEdit] = useState<Edit | null>(null);
  const { run } = useAction();
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  const s = r.data;
  const deptName = (id: number | null) => s.departments.find((d) => d.id === id)?.name ?? "–";
  const del = (path: string) => async () => { if (await run(() => http.del(path), "Deleted")) r.reload(); };
  return (
    <div className="space-y-4">
      <Panel title="Branches" pad={false} right={<Button icon="plus" onClick={() => setEdit({ kind: "branch", row: null })}>Add branch</Button>}>
        <SimpleTable rows={s.branches} rowKey={(b) => b.id} onRow={(b) => setEdit({ kind: "branch", row: b })} columns={[
          { key: "n", label: "Branch", render: (b) => <div>{b.name} {b.is_headquarters && <Badge tone="accent">HQ</Badge>}<div className="text-[11px] text-ink2">{b.address}</div></div> },
          { key: "c", label: "Code", render: (b) => <span className="num">{b.code}</span> },
          { key: "s", label: "State", render: (b) => b.state ?? "–" },
          { key: "e", label: "People", align: "r", render: (b) => <span className="num">{b.employees}</span> },
          { key: "x", label: "", align: "r", render: (b) => <ConfirmButton kind="ghost" icon="trash" disabled={b.employees > 0} title={`Delete ${b.name}?`} onConfirm={del(`${V1}/settings/branches/${b.id}`)}>{""}</ConfirmButton> },
        ]} />
      </Panel>
      <Panel title="Departments" pad={false} right={<Button icon="plus" onClick={() => setEdit({ kind: "department", row: null })}>Add department</Button>}>
        <SimpleTable rows={s.departments} rowKey={(d) => d.id} onRow={(d) => setEdit({ kind: "department", row: d })} columns={[
          { key: "n", label: "Department", render: (d) => <div>{d.name}<div className="text-[11px] text-ink2">{d.parent_id ? `Part of ${deptName(d.parent_id)}` : d.description}</div></div> },
          { key: "c", label: "Code", render: (d) => <span className="num">{d.code}</span> },
          { key: "h", label: "Head", render: (d) => d.head ? <Person p={d.head} /> : "–" },
          { key: "cc", label: "Cost centre", render: (d) => d.cost_center ?? "–" },
          { key: "e", label: "People", align: "r", render: (d) => <span className="num">{d.employees}</span> },
          { key: "x", label: "", align: "r", render: (d) => <ConfirmButton kind="ghost" icon="trash" disabled={d.employees > 0} title={`Delete ${d.name}?`} onConfirm={del(`${V1}/settings/departments/${d.id}`)}>{""}</ConfirmButton> },
        ]} />
      </Panel>
      <Panel title="Designations" pad={false} right={<Button icon="plus" onClick={() => setEdit({ kind: "designation", row: null })}>Add designation</Button>}>
        <SimpleTable rows={[...s.designations].sort((a, b) => a.level - b.level || a.title.localeCompare(b.title))} rowKey={(g) => g.id} onRow={(g) => setEdit({ kind: "designation", row: g })} columns={[
          { key: "t", label: "Title", render: (g) => g.title },
          { key: "l", label: "Level", render: (g) => <span className="num">L{g.level}{g.grade && g.grade !== `L${g.level}` ? ` · ${g.grade}` : ""}</span> },
          { key: "d", label: "Department", render: (g) => deptName(g.department_id) },
          { key: "e", label: "People", align: "r", render: (g) => <span className="num">{g.employees}</span> },
          { key: "x", label: "", align: "r", render: (g) => <ConfirmButton kind="ghost" icon="trash" disabled={g.employees > 0} title={`Delete ${g.title}?`} onConfirm={del(`${V1}/settings/designations/${g.id}`)}>{""}</ConfirmButton> },
        ]} />
      </Panel>
      <p className="text-xs text-ink2">Items with people assigned can't be deleted. Move the people first.</p>
      {edit && <StructureEditor e={edit} s={s} onClose={() => setEdit(null)} onDone={() => { setEdit(null); r.reload(); }} />}
    </div>
  );
}

function StructureEditor({ e, s, onClose, onDone }: { e: Edit; s: Structure; onClose: () => void; onDone: () => void }) {
  const lk = useLookups().data;
  const row = e.row as Record<string, unknown> | null;
  const init: Record<string, string | boolean> = e.kind === "branch"
    ? { name: "", code: "", city: "", state: "", address: "", is_headquarters: false }
    : e.kind === "department" ? { name: "", code: "", description: "", parent_id: "", head_employee_id: "", cost_center: "" }
      : { title: "", level: "1", grade: "", department_id: "" };
  for (const k of Object.keys(init)) if (row && row[k] !== undefined && row[k] !== null) init[k] = typeof row[k] === "boolean" ? (row[k] as boolean) : String(row[k]);
  const f = useFormState(init);
  const { busy, run } = useAction();
  const path = `${V1}/settings/${e.kind === "branch" ? "branches" : e.kind === "department" ? "departments" : "designations"}`;
  const body = () => {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(f.v)) out[k] = typeof v === "boolean" ? v : v === "" ? null : ["parent_id", "head_employee_id", "department_id", "level"].includes(k) ? Number(v) : v;
    return out;
  };
  const txt = (k: string) => ({ value: String(f.v[k] ?? ""), onChange: (ev: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => f.set(k, ev.target.value) });
  return (
    <Modal open onClose={onClose} title={`${e.row ? "Edit" : "Add"} ${e.kind}`}
      footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy}
        onClick={async () => { if (await run(() => (e.row ? http.put(`${path}/${(e.row as { id: number }).id}`, body()) : http.post(path, body())), "Saved")) onDone(); }}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        {e.kind === "branch" && <>
          <Field label="Name" required><Input {...txt("name")} /></Field>
          <Field label="Code" required hint="Letters, digits, - and _"><Input {...txt("code")} /></Field>
          <Field label="City"><Input {...txt("city")} /></Field>
          <Field label="State" hint="Two-letter code, used for professional tax"><Input {...txt("state")} /></Field>
          <Field label="Address" className="sm:col-span-2"><TextArea {...txt("address")} /></Field>
          <div className="sm:col-span-2"><Check checked={!!f.v.is_headquarters} onChange={(v) => f.set("is_headquarters", v)}>Headquarters</Check></div>
        </>}
        {e.kind === "department" && <>
          <Field label="Name" required><Input {...txt("name")} /></Field>
          <Field label="Code" required><Input {...txt("code")} /></Field>
          <Field label="Part of"><Select value={String(f.v.parent_id)} onChange={(v) => f.set("parent_id", v)} placeholder="Top level" options={s.departments.filter((d) => d.id !== (e.row as Dept | null)?.id).map((d) => ({ value: d.id, label: d.name }))} /></Field>
          <Field label="Head"><Select value={String(f.v.head_employee_id)} onChange={(v) => f.set("head_employee_id", v)} placeholder="None" options={(lk?.people ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))} /></Field>
          <Field label="Cost centre"><Input {...txt("cost_center")} /></Field>
          <Field label="Description" className="sm:col-span-2"><TextArea {...txt("description")} /></Field>
        </>}
        {e.kind === "designation" && <>
          <Field label="Title" required className="sm:col-span-2"><Input {...txt("title")} /></Field>
          <Field label="Level (1–8)"><Input type="number" min={1} max={8} {...txt("level")} /></Field>
          <Field label="Grade"><Input {...txt("grade")} /></Field>
          <Field label="Department" className="sm:col-span-2"><Select value={String(f.v.department_id)} onChange={(v) => f.set("department_id", v)} placeholder="Any" options={s.departments.map((d) => ({ value: d.id, label: d.name }))} /></Field>
        </>}
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- users
function useRoles() { return useApi<Roles>(`${V1}/settings/roles`); }

function UsersTab() {
  const roles = useRoles().data;
  const [role, setRole] = useState("");
  const [active, setActive] = useState("");
  const [rk, setRk] = useState(0);
  const [edit, setEdit] = useState<U | "new" | null>(null);
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null);
  return (
    <>
      <DataTable<U> path={`${V1}/settings/users`} params={{ role, active }} reloadKey={rk} rowKey={(u) => u.id} onRow={setEdit} searchPlaceholder="Search name or email"
        toolbar={<>
          <Select className="!h-8 !w-44" value={role} onChange={setRole} placeholder="All roles" options={(roles?.roles ?? []).map((r) => ({ value: r.key, label: r.name }))} />
          <Select className="!h-8 !w-32" value={active} onChange={setActive} placeholder="Any status" options={[{ value: "true", label: "Active" }, { value: "false", label: "Inactive" }]} />
          <Button kind="primary" icon="plus" onClick={() => setEdit("new")}>Add user</Button>
        </>}
        columns={[
          { key: "n", label: "User", render: (u) => <div><div>{u.full_name}</div><div className="text-[11px] text-ink2">{u.email}</div></div> },
          { key: "e", label: "Employee record", render: (u) => u.employee ? <span className="text-xs">{u.employee.code} · {u.employee.designation}</span> : <span className="text-xs text-ink2">None</span> },
          { key: "r", label: "Roles", render: (u) => <div className="flex flex-wrap gap-1">{u.roles.map((r) => <Badge key={r.id} tone={r.key === "employee" ? "neutral" : "accent"}>{r.name}</Badge>)}{u.is_platform_admin && <Badge tone="warn">Platform</Badge>}</div> },
          { key: "l", label: "Last sign-in", render: (u) => <span className="text-xs text-ink2">{u.last_login_at ? fmtDateTime(u.last_login_at) : "Never"}</span> },
          { key: "s", label: "Status", render: (u) => u.locked ? <Badge tone="crit">Locked</Badge> : u.is_active ? <Badge tone="real">Active</Badge> : <Badge>Inactive</Badge> },
        ]} />
      {edit && roles && <UserModal u={edit === "new" ? null : edit} roles={roles.roles} onClose={() => setEdit(null)}
        onDone={(pw, email) => { setEdit(null); setRk((k) => k + 1); if (pw) setSecret({ email, password: pw }); }} />}
      {secret && <Modal open onClose={() => setSecret(null)} title="Temporary password" sub="Shown once. Share it securely; the user must change it after signing in."
        footer={<Button kind="primary" onClick={() => setSecret(null)}>Done</Button>}>
        <KVList rows={[["Email", secret.email], ["Password", <span className="num select-all rounded bg-raised px-1.5 py-0.5">{secret.password}</span>]]} />
        <Button className="mt-3" onClick={() => { navigator.clipboard?.writeText(secret.password); toast("Copied", "good"); }}>Copy password</Button>
      </Modal>}
    </>
  );
}

function UserModal({ u, roles, onClose, onDone }: { u: U | null; roles: Role[]; onClose: () => void; onDone: (pw: string | null, email: string) => void }) {
  const { me } = useMe();
  const lk = useLookups().data;
  const [sel, setSel] = useState<number[]>(u ? u.roles.map((r) => r.id) : roles.filter((r) => r.key === "employee").map((r) => r.id));
  const f = useFormState({ email: u?.email ?? "", full_name: u?.full_name ?? "", employee_id: u?.employee ? String(u.employee.id) : "" });
  const { busy, run } = useAction();
  const self = u?.id === me.user.id;
  const save = async () => {
    if (u) { if (await run(() => http.patch(`${V1}/settings/users/${u.id}`, { full_name: f.v.full_name, role_ids: sel }), "User updated")) onDone(null, u.email); return; }
    const r = await run(() => http.post<{ id: number; temporary_password: string }>(`${V1}/settings/users`, { email: f.v.email, full_name: f.v.full_name, employee_id: f.v.employee_id ? Number(f.v.employee_id) : null, role_ids: sel }), "User created");
    if (r) onDone(r.temporary_password, f.v.email);
  };
  return (
    <Modal open wide onClose={onClose} title={u ? u.full_name : "Add a user"} sub={self ? "You can't change your own roles or deactivate yourself." : "You can only grant roles whose permissions you hold yourself."}
      footer={<>
        {u && !self && <>
          {u.locked && <Button disabled={busy} onClick={async () => { if (await run(() => http.patch(`${V1}/settings/users/${u.id}`, { unlock: true }), "Unlocked")) onDone(null, u.email); }}>Unlock</Button>}
          <ConfirmButton title={`${u.is_active ? "Deactivate" : "Reactivate"} ${u.full_name}?`} body={u.is_active ? "They are signed out everywhere and can't sign in. Their records stay." : undefined}
            onConfirm={async () => { if (await run(() => http.patch(`${V1}/settings/users/${u.id}`, { is_active: !u.is_active }), u.is_active ? "Deactivated" : "Reactivated")) onDone(null, u.email); }}>{u.is_active ? "Deactivate" : "Reactivate"}</ConfirmButton>
          <ConfirmButton title="Reset this user's password?" body="A new temporary password is generated and their sessions end."
            onConfirm={async () => { const r = await run(() => http.post<{ temporary_password: string }>(`${V1}/settings/users/${u.id}/reset-password`)); if (r) onDone(r.temporary_password, u.email); }}>Reset password</ConfirmButton>
        </>}
        <span className="flex-1" />
        <Button kind="ghost" onClick={onClose}>Cancel</Button>
        <Button kind="primary" disabled={busy || self || !sel.length || f.v.full_name.length < 2 || (!u && !f.v.email)} onClick={save}>{u ? "Save" : "Create"}</Button>
      </>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Full name" required><Input {...f.bind("full_name")} disabled={self} /></Field>
        <Field label="Email" required><Input type="email" {...f.bind("email")} disabled={!!u} /></Field>
        {!u && <Field label="Employee record" className="sm:col-span-2"><Select value={f.v.employee_id} onChange={(v) => f.set("employee_id", v)} placeholder="None (an admin-only account)" options={(lk?.people ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.code})` }))} /></Field>}
      </div>
      <div className="mt-4 text-[13px] font-medium">Roles</div>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        {roles.map((r) => (
          <label key={r.id} className={`flex gap-2 rounded-md border border-line2 p-2.5 text-[13px] ${!r.assignable || self ? "opacity-50" : "cursor-pointer hover:border-line-hover"}`}>
            <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[var(--color-s1)]" disabled={!r.assignable || self} checked={sel.includes(r.id)} onChange={(e) => setSel((s) => (e.target.checked ? [...s, r.id] : s.filter((x) => x !== r.id)))} />
            <span><b className="font-medium">{r.name}</b>{!r.is_system && <Badge>Custom</Badge>}<span className="block text-xs text-ink2">{r.description}</span></span>
          </label>
        ))}
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- roles
function RolesTab() {
  const r = useRoles();
  const [edit, setEdit] = useState<Role | "new" | null>(null);
  const [only, setOnly] = useState("");
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  const d = r.data;
  const shown = only ? d.roles.filter((x) => x.key === only) : d.roles;
  return (
    <div className="space-y-4">
      <Panel title="Roles" pad={false} right={d.can_edit && <Button icon="plus" onClick={() => setEdit("new")}>Custom role</Button>}
        sub="Every permission is checked on the server for each request. Hiding a menu item is never the only protection.">
        <SimpleTable rows={d.roles} rowKey={(x) => x.id} onRow={(x) => !x.is_system && d.can_edit && setEdit(x)} columns={[
          { key: "n", label: "Role", render: (x) => <div>{x.name} {!x.is_system && <Badge>Custom</Badge>}<div className="text-[11px] text-ink2">{x.description}</div></div> },
          { key: "p", label: "Permissions", align: "r", render: (x) => <span className="num">{x.permissions.length}</span> },
          { key: "u", label: "Users", align: "r", render: (x) => <span className="num">{x.users}</span> },
        ]} />
      </Panel>
      <Panel title="Permission matrix" pad={false} right={<Select className="!h-8 !w-48" value={only} onChange={setOnly} placeholder="All roles" options={d.roles.map((x) => ({ value: x.key, label: x.name }))} />}>
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]">
            <thead className="sticky top-0 bg-panel"><tr className="border-b border-line2 text-left text-ink2"><th className="px-3 py-2 font-medium">Permission</th>{shown.map((x) => <th key={x.id} className="px-2 py-2 text-center font-medium">{x.name}</th>)}</tr></thead>
            <tbody>{d.modules.map((m) => (<Fragment key={m.module}>
              <tr className="bg-raised/50"><td colSpan={shown.length + 1} className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink2">{label(m.module)}</td></tr>
              {m.permissions.map((p) => (
                <tr key={p.code} className="border-b border-line2">
                  <td className="px-3 py-1.5"><div>{p.description}</div><div className="num text-[10px] text-ink2">{p.code}</div></td>
                  {shown.map((x) => <td key={x.id} className="px-2 py-1.5 text-center">{x.permissions.includes(p.code) ? <span className="text-good" aria-label="yes">●</span> : <span className="text-line" aria-label="no">·</span>}</td>)}
                </tr>))}
            </Fragment>))}</tbody>
          </table>
        </div>
      </Panel>
      {edit && <RoleModal role={edit === "new" ? null : edit} modules={d.modules} onClose={() => setEdit(null)} onDone={() => { setEdit(null); r.reload(); }} />}
    </div>
  );
}

function RoleModal({ role, modules, onClose, onDone }: { role: Role | null; modules: Roles["modules"]; onClose: () => void; onDone: () => void }) {
  const { can } = useMe();
  const [name, setName] = useState(role?.name ?? "");
  const [desc, setDesc] = useState(role?.description ?? "");
  const [perms, setPerms] = useState<string[]>(role?.permissions ?? ["directory.read"]);
  const { busy, run } = useAction();
  return (
    <Modal open wide onClose={onClose} title={role ? `Edit ${role.name}` : "New custom role"} sub="A custom role can only include permissions you hold yourself. Payroll approval and platform permissions can't be given to custom roles."
      footer={<>
        {role && <ConfirmButton title={`Delete ${role.name}?`} body={role.users ? `${role.users} user(s) have this role. Remove it from them first.` : undefined} disabled={role.users > 0}
          onConfirm={async () => { if (await run(() => http.del(`${V1}/settings/roles/${role.id}`), "Role deleted")) onDone(); }}>Delete</ConfirmButton>}
        <span className="flex-1" />
        <Button kind="ghost" onClick={onClose}>Cancel</Button>
        <Button kind="primary" disabled={busy || name.length < 2} onClick={async () => {
          const body = { name, description: desc || null, permissions: perms };
          if (await run(() => (role ? http.put(`${V1}/settings/roles/${role.id}`, body) : http.post(`${V1}/settings/roles`, body)), "Role saved")) onDone();
        }}>Save</Button>
      </>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" required><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Description"><Input value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
      </div>
      <div className="mt-3 space-y-3">{modules.map((m) => (
        <div key={m.module}>
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-ink2">{label(m.module)}</div>
          <div className="grid gap-1 sm:grid-cols-2">{m.permissions.map((p) => {
            const locked = !can(p.code) || p.code === "payroll.approve" || p.code === "platform.manage";
            return <label key={p.code} className={`flex gap-2 text-[12px] ${locked ? "opacity-50" : "cursor-pointer"}`}>
              <input type="checkbox" disabled={locked} className="mt-0.5 h-3.5 w-3.5 accent-[var(--color-s1)]" checked={perms.includes(p.code)} onChange={(e) => setPerms((s) => (e.target.checked ? [...s, p.code] : s.filter((x) => x !== p.code)))} />
              <span>{p.description}</span></label>;
          })}</div>
        </div>))}</div>
    </Modal>
  );
}

// ---------------------------------------------------------------- workflows
function WorkflowsTab() {
  const { can } = useMe();
  const r = useApi<WF[]>(`${V1}/settings/workflows`);
  const [edit, setEdit] = useState<WF | null>(null);
  if (r.error) return <ErrorState error={r.error} onRetry={r.reload} />;
  if (!r.data) return <Loading />;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      {r.data.map((w) => (
        <Panel key={w.entity_type} title={w.name} sub={w.customised ? "Customised" : "Default"} right={can("workflows.manage") ? <Button icon="edit" onClick={() => setEdit(w)}>Edit</Button> : undefined}>
          <ol className="space-y-2">{w.steps.map((s, i) => (
            <li key={i} className="flex items-center gap-2 text-[13px]"><span className="num flex h-5 w-5 items-center justify-center rounded-full bg-raised text-[11px]">{i + 1}</span>
              {s.label}{s.min_days ? <span className="text-xs text-ink2">only when {s.min_days}+ days</span> : null}</li>))}</ol>
          <p className="mt-3 text-[11px] text-ink2">Nobody can approve their own request. If an approver is missing, HR takes the step.</p>
        </Panel>
      ))}
      {edit && <WorkflowModal w={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); r.reload(); }} />}
    </div>
  );
}

function WorkflowModal({ w, onClose, onDone }: { w: WF; onClose: () => void; onDone: () => void }) {
  const [steps, setSteps] = useState<Step[]>(w.steps.map((s) => ({ ...s })));
  const { busy, run } = useAction();
  const upd = (i: number, patch: Partial<Step>) => setSteps((ss) => ss.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  return (
    <Modal open onClose={onClose} title={`Edit ${w.name}`} sub="Applies to new requests. Requests already in progress keep their steps."
      footer={<>
        <Button kind="ghost" onClick={() => setSteps(w.default_steps.map((s) => ({ ...s })))}>Restore default</Button>
        <span className="flex-1" />
        <Button kind="ghost" onClick={onClose}>Cancel</Button>
        <Button kind="primary" disabled={busy || !steps.length} onClick={async () => {
          const res = await run(() => http.put<{ note: string }>(`${V1}/settings/workflows/${w.entity_type}`, { steps: steps.map((s, i) => ({ ...s, min_days: i === 0 ? null : s.min_days || null })), is_active: true }), "Workflow saved");
          if (res) onDone();
        }}>Save</Button>
      </>}>
      <div className="space-y-2">{steps.map((s, i) => (
        <div key={i} className="grid grid-cols-[24px_1fr_130px_110px_auto] items-center gap-2">
          <span className="num text-xs text-ink2">{i + 1}</span>
          <Input value={s.label} onChange={(e) => upd(i, { label: e.target.value })} aria-label="Step name" />
          <Select value={s.approver} onChange={(v) => upd(i, { approver: v as Step["approver"] })} options={[{ value: "manager", label: "Manager" }, { value: "hr", label: "HR" }]} aria-label="Approver" />
          {i === 0 ? <span className="text-xs text-ink2">Always</span> : <Input type="number" min={0.5} step={0.5} placeholder="Always" value={s.min_days ?? ""} onChange={(e) => upd(i, { min_days: e.target.value ? Number(e.target.value) : null })} aria-label="Only from this many days" />}
          <Button kind="ghost" icon="trash" title="Remove step" disabled={steps.length === 1} onClick={() => setSteps((ss) => ss.filter((_, j) => j !== i))} />
        </div>))}</div>
      {steps.length < 4 && <Button className="mt-2" icon="plus" onClick={() => setSteps((ss) => [...ss, { approver: "hr", label: "HR" }])}>Add step</Button>}
      {w.entity_type === "leave" && <p className="mt-2 text-xs text-ink2">The number is the minimum leave length (in days) for that step to apply.</p>}
    </Modal>
  );
}

// ---------------------------------------------------------------- audit
function AuditTab() {
  const [action, setAction] = useState("");
  const [entity, setEntity] = useState("");
  const [facets, setFacets] = useState<{ actions: string[]; entity_types: string[] } | null>(null);
  const f = useApi<{ facets: { actions: string[]; entity_types: string[] } }>(facets ? null : `${V1}/settings/audit?page_size=1`);
  if (!facets && f.data) setFacets(f.data.facets);
  const [open, setOpen] = useState<Audit | null>(null);
  return (
    <>
      <DataTable<Audit> path={`${V1}/settings/audit`} params={{ action, entity_type: entity }} rowKey={(a) => a.id} onRow={setOpen} searchPlaceholder="Search summaries"
        toolbar={<>
          <Select className="!h-8 !w-40" value={action} onChange={setAction} placeholder="All actions" options={(facets?.actions ?? []).map((a) => ({ value: a, label: label(a) }))} />
          <Select className="!h-8 !w-44" value={entity} onChange={setEntity} placeholder="All records" options={(facets?.entity_types ?? []).map((a) => ({ value: a, label: label(a) }))} />
        </>}
        columns={[
          { key: "t", label: "When", render: (a) => <span className="text-xs">{fmtDateTime(a.at)}</span> },
          { key: "u", label: "Who", render: (a) => a.user ?? "System" },
          { key: "a", label: "Action", render: (a) => <Badge>{label(a.action)}</Badge> },
          { key: "e", label: "Record", render: (a) => <span className="text-xs text-ink2">{label(a.entity_type)}{a.entity_id ? ` #${a.entity_id}` : ""}</span> },
          { key: "s", label: "Summary", render: (a) => <span className="line-clamp-2">{a.summary}</span> },
        ]} />
      {open && <Modal open onClose={() => setOpen(null)} title={label(open.action)} sub={fmtDateTime(open.at)}>
        <KVList rows={[["Who", open.user ?? "System"], ["Record", `${label(open.entity_type)}${open.entity_id ? ` #${open.entity_id}` : ""}`], ["Summary", open.summary], ["From", open.ip]]} />
        {open.changes && <pre className="mt-3 max-h-64 overflow-auto rounded bg-raised p-2 text-[11px]">{JSON.stringify(open.changes, null, 2)}</pre>}
        <p className="mt-2 text-[11px] text-ink2">Sensitive values (salary, personal data) are recorded as changed without their contents.</p>
      </Modal>}
    </>
  );
}
