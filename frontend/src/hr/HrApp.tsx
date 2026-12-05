import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Icon, type IconName } from "../components/icons";
import { Badge } from "../components/ui";
import { useThemeMode } from "../components/themeMode";
import { ApiError, http, onSignedOut, V1, type Me } from "./api";
import { Button } from "../components/ui";
import { Field, Input, Loading, MeCtx, Modal, Toaster, downloadUrl, fmtDateTime, toast, useApi } from "./kit";
import { go, useRoute } from "./router";
import Login from "./Login";

const PAGES: Record<string, React.LazyExoticComponent<() => React.JSX.Element | null>> = {
  dashboard: lazy(() => import("./pages/Dashboard")),
  assistant: lazy(() => import("./pages/Assistant")),
  employees: lazy(() => import("./pages/Employees")),
  expertise: lazy(() => import("./pages/Expertise")),
  recruitment: lazy(() => import("./pages/Recruitment")),
  onboarding: lazy(() => import("./pages/Onboarding")),
  attendance: lazy(() => import("./pages/Attendance")),
  leave: lazy(() => import("./pages/Leave")),
  payroll: lazy(() => import("./pages/Payroll")),
  performance: lazy(() => import("./pages/Performance")),
  learning: lazy(() => import("./pages/Learning")),
  documents: lazy(() => import("./pages/Documents")),
  announcements: lazy(() => import("./pages/Announcements")),
  reports: lazy(() => import("./pages/Reports")),
  forecast: lazy(() => import("./pages/Forecast")),
  neuroroute: lazy(() => import("./pages/NeuroRoute")),
  ai: lazy(() => import("./pages/AiIntelligence")),
  settings: lazy(() => import("./pages/Settings")),
  profile: lazy(() => import("./pages/Profile")),
};
const ICONS: Record<string, IconName> = {
  dashboard: "home", assistant: "ask", employees: "users", expertise: "search", forecast: "up", recruitment: "briefcase", onboarding: "userplus", attendance: "clock", leave: "calendar",
  payroll: "wallet", performance: "target", learning: "book", documents: "doc", announcements: "megaphone", reports: "chart",
  neuroroute: "layers", ai: "sparkle", settings: "settings",
};
const GROUPS: Record<string, string> = { dashboard: "", assistant: "", employees: "People", expertise: "People", forecast: "Insights", recruitment: "People", onboarding: "People", attendance: "Time", leave: "Time",
  payroll: "Pay", performance: "Growth", learning: "Growth", documents: "Company", announcements: "Company", reports: "Insights", neuroroute: "Insights", ai: "Insights", settings: "Admin" };

export default function HrApp() {
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<"loading" | "in" | "out">("loading");
  const load = useCallback(() => {
    http.get<Me>(`${V1}/auth/me`).then((m) => { setMe(m); setState("in"); })
      .catch((e) => { if (e instanceof ApiError && e.status === 401) setState("out"); else { setState("out"); } });
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => onSignedOut(() => { setMe(null); setState("out"); }), []);
  if (state === "loading") return <div className="flex min-h-screen items-center justify-center text-ink2">Loading…</div>;
  if (state === "out" || !me) return <><Login onSignedIn={(m) => { setMe(m); setState("in"); }} /><Toaster /></>;
  return (
    <MeCtx.Provider value={{ me, reloadMe: load }}>
      <Shell me={me} onSignOut={() => { setMe(null); setState("out"); }} onMe={setMe} />
      <Toaster />
    </MeCtx.Provider>
  );
}

function Shell({ me, onSignOut, onMe }: { me: Me; onSignOut: () => void; onMe: (m: Me) => void }) {
  const route = useRoute();
  const theme = useThemeMode();
  const [menu, setMenu] = useState(false);
  const allowed = new Set(me.nav.map((n) => n.key));
  const section = route.section === "profile" ? "profile" : allowed.has(route.section) ? route.section : "dashboard";
  const Page = PAGES[section];
  const navLabel = me.nav.find((n) => n.key === section)?.label ?? (section === "profile" ? "My profile" : "Dashboard");
  useEffect(() => { document.title = `${navLabel} · SpectoV HR system`; setMenu(false); window.scrollTo(0, 0); }, [section, navLabel]);
  useEffect(() => { if (route.section !== section && route.section !== "dashboard" && route.section) toast("That page isn't available for your role.", "info"); }, [route.section, section]);

  const signOut = async () => { try { await http.post(`${V1}/auth/logout`); } catch { /* already signed out */ } onSignOut(); go("/dashboard"); };
  // Ledger masthead: top-level links plus one menu per group, in the order the server sends the nav.
  const groups: { name: string; items: Me["nav"] }[] = [];
  for (const n of me.nav) {
    const g = GROUPS[n.key] ?? "";
    const last = groups[groups.length - 1];
    if (g && last && last.name === g) last.items.push(n);
    else groups.push({ name: g, items: [n] });
  }
  const today = new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return (
    <div className="min-h-screen">
      <a href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:bg-raised focus:px-3 focus:py-2 focus:text-ink">Skip to content</a>
      <header className="sticky top-0 z-40 border-b border-ink bg-page/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1400px] items-center gap-3 px-4 sm:px-6 lg:gap-6 lg:px-8">
          <button onClick={() => setMenu(!menu)} aria-expanded={menu} aria-controls="nav-mobile" aria-label={menu ? "Close menu" : "Open menu"}
            className="flex h-9 w-9 items-center justify-center border border-ink/70 text-ink xl:hidden"><Icon name={menu ? "x" : "menu"} /></button>
          <a href="#/dashboard" className="shrink-0" aria-label="SpectoV HR system, dashboard"><Wordmark /></a>
          <nav aria-label="Main" className="hidden min-w-0 items-center gap-0.5 xl:flex">
            {groups.map((g) => g.name
              ? <NavGroup key={g.name} name={g.name} items={g.items} section={section} />
              : g.items.map((n) => <NavLink key={n.key} k={n.key} label={n.label} active={section === n.key} />))}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            {me.is_platform_admin && <OrgSwitcher me={me} onMe={onMe} />}
            <Bell />
            <button onClick={theme.toggle} aria-label={`Switch to ${theme.mode === "dark" ? "paper" : "night"} edition`} title={theme.mode === "dark" ? "Paper edition" : "Night edition"}
              className="flex h-8 w-8 items-center justify-center text-ink2 hover:bg-raised hover:text-ink"><Icon name={theme.mode === "dark" ? "sun" : "moon"} size={15} /></button>
            <UserMenu me={me} onSignOut={signOut} />
          </div>
        </div>
        {menu && (
          <nav id="nav-mobile" aria-label="Main" className="max-h-[calc(100vh-3.5rem)] overflow-y-auto border-t border-line bg-page px-4 pb-6 sm:px-6 xl:hidden">
            {groups.map((g, i) => (
              <div key={g.name || `top-${i}`} className="border-b border-line2 py-3">
                {g.name && <div className="kicker mb-1.5">{g.name}</div>}
                <div className="grid grid-cols-2 gap-x-4 sm:grid-cols-3">
                  {g.items.map((n) => (
                    <a key={n.key} href={`#/${n.key}`} aria-current={section === n.key ? "page" : undefined}
                      className={`py-1.5 text-[14px] ${section === n.key ? "font-semibold text-s1-ink" : "text-ink"}`}>{n.label}</a>
                  ))}
                </div>
              </div>
            ))}
          </nav>
        )}
      </header>
      <div className="mx-auto max-w-[1400px] px-4 sm:px-6 lg:px-8">
        <div className="kicker flex flex-wrap justify-between gap-x-6 gap-y-1 border-b border-ink py-2">
          <span>{today}</span>
          <span className="hidden sm:inline">{navLabel}</span>
          <span>{me.organization.name}{me.organization.is_sample ? " · sample organisation" : ""}</span>
        </div>
      </div>
      <main id="main" tabIndex={-1} className="outline-none">
        <div key={section} className="nr-page mx-auto max-w-[1400px] px-4 py-7 sm:px-6 lg:px-8">
          <Suspense fallback={<Loading />}><Page /></Suspense>
          {me.organization.is_sample && (
            <p className="kicker mt-10 border-t border-ink pt-2.5">Sample organisation · every person, salary and document here is fictional demo data · AI assist by NeuroRoute</p>
          )}
        </div>
      </main>
    </div>
  );
}

function NavLink({ k, label, active }: { k: string; label: string; active: boolean }) {
  return (
    <a href={`#/${k}`} aria-current={active ? "page" : undefined}
      className={`relative whitespace-nowrap px-2.5 py-2 text-[13px] transition-colors ${active ? "font-semibold text-ink after:absolute after:inset-x-2.5 after:-bottom-[9px] after:h-[2px] after:bg-s1" : "text-ink2 hover:text-ink"}`}>{label}</a>
  );
}

function NavGroup({ name, items, section }: { name: string; items: Me["nav"]; section: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const active = items.some((n) => n.key === section);
  useEffect(() => { setOpen(false); }, [section]);
  useEffect(() => {
    if (!open) return;
    const on = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", on); document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", on); document.removeEventListener("keydown", key); };
  }, [open]);
  if (items.length === 1) return <NavLink k={items[0].key} label={items[0].label} active={active} />;
  return (
    <div ref={ref} className="relative">
      <button aria-expanded={open} onClick={() => setOpen(!open)}
        className={`relative flex items-center gap-1 whitespace-nowrap px-2.5 py-2 text-[13px] transition-colors ${active ? "font-semibold text-ink after:absolute after:inset-x-2.5 after:-bottom-[9px] after:h-[2px] after:bg-s1" : "text-ink2 hover:text-ink"}`}>
        {name}<Icon name="down" size={11} />
      </button>
      {open && (
        <div className="nr-fade absolute left-0 top-11 z-50 min-w-[220px] border border-ink bg-panel py-1 shadow-[var(--nr-shadow)]">
          <div className="kicker px-3 pb-1 pt-2">{name}</div>
          {items.map((n) => (
            <a key={n.key} href={`#/${n.key}`} aria-current={section === n.key ? "page" : undefined}
              className={`flex items-center gap-2.5 px-3 py-2 text-[13.5px] hover:bg-raised ${section === n.key ? "font-semibold text-s1-ink" : "text-ink"}`}>
              <Icon name={ICONS[n.key] ?? "dot"} size={14} className="text-ink3" />{n.label}
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

function Wordmark() {
  return (
    <span className="display flex items-baseline whitespace-nowrap text-[23px] font-semibold leading-none text-ink">
      SpectoV<span className="text-s1">.</span><i className="ml-1.5 text-[17px] font-normal">HR</i>
    </span>
  );
}

function Popover({ button, children, label }: { button: ReactNode; children: (close: () => void) => ReactNode; label: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const on = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", on); document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", on); document.removeEventListener("keydown", key); };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button aria-label={label} aria-expanded={open} onClick={() => setOpen(!open)} className="flex h-8 items-center gap-2 rounded-md px-1.5 text-ink2 hover:bg-raised hover:text-ink">{button}</button>
      {open && <div className="nr-fade absolute right-0 top-10 z-50 w-[min(360px,calc(100vw-1.5rem))] border border-ink bg-panel shadow-[var(--nr-shadow)]">{children(() => setOpen(false))}</div>}
    </div>
  );
}

type Notif = { id: number; kind: string; title: string; body: string | null; link: string | null; read: boolean; created_at: string };
function Bell() {
  const { data, reload } = useApi<{ unread: number; items: Notif[] }>(`${V1}/notifications`);
  useEffect(() => { const t = setInterval(reload, 60_000); return () => clearInterval(t); }, [reload]);
  const unread = data?.unread ?? 0;
  return (
    <Popover label={`Notifications${unread ? `, ${unread} unread` : ""}`} button={
      <span className="relative"><Icon name="bell" size={16} />{unread > 0 && <span className="absolute -right-1.5 -top-1.5 min-w-4 rounded-full bg-crit px-1 text-center text-[10px] font-semibold leading-4 text-white">{unread > 9 ? "9+" : unread}</span>}</span>
    }>
      {(close) => (
        <div>
          <div className="flex items-center border-b border-line2 px-3 py-2.5">
            <b className="text-[13px] font-semibold text-ink">Notifications</b>
            {unread > 0 && <button className="ml-auto text-xs text-s1-ink hover:underline" onClick={async () => { await http.post(`${V1}/notifications/read-all`); reload(); }}>Mark all read</button>}
          </div>
          <ul className="max-h-[420px] overflow-y-auto">
            {data?.items.length ? data.items.map((n) => (
              <li key={n.id}>
                <button className={`flex w-full gap-2.5 border-b border-line2 px-3 py-2.5 text-left last:border-0 hover:bg-raised ${n.read ? "" : "bg-s1/[0.04]"}`}
                  onClick={async () => { if (!n.read) await http.post(`${V1}/notifications/${n.id}/read`).catch(() => null); reload(); close(); if (n.link) go(n.link); }}>
                  <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-s1"}`} />
                  <span className="min-w-0">
                    <span className="block text-[13px] text-ink">{n.title}</span>
                    {n.body && <span className="block truncate text-xs text-ink2">{n.body}</span>}
                    <span className="block text-[11px] text-ink3">{fmtDateTime(n.created_at)}</span>
                  </span>
                </button>
              </li>
            )) : <li className="px-3 py-8 text-center text-[13px] text-ink2">You're all caught up.</li>}
          </ul>
        </div>
      )}
    </Popover>
  );
}

function UserMenu({ me, onSignOut }: { me: Me; onSignOut: () => void }) {
  const [pw, setPw] = useState(false);
  const role = me.roles.map((r) => r.name).join(", ");
  const ini = me.user.name.split(" ").map((s) => s[0]).slice(0, 2).join("");
  return (
    <>
      <Popover label="Account menu" button={<>
        <span className="display flex h-8 w-8 items-center justify-center rounded-full bg-ink text-[13px] text-page">{ini}</span>
        <span className="hidden text-left md:block"><span className="block max-w-[160px] truncate text-xs font-medium text-ink">{me.user.name}</span><span className="block max-w-[160px] truncate text-[11px] text-ink2">{role}</span></span>
        <Icon name="down" size={12} className="hidden md:block" />
      </>}>
        {(close) => (
          <div className="py-1 text-[13px]">
            <div className="border-b border-line2 px-3 py-2.5">
              <div className="font-medium text-ink">{me.user.name}</div>
              <div className="text-xs text-ink2">{me.user.email}</div>
              <div className="mt-1.5 flex flex-wrap gap-1">{me.roles.map((r) => <Badge key={r.key}>{r.name}</Badge>)}</div>
            </div>
            {me.employee && <MenuItem icon="users" onClick={() => { close(); go("/profile"); }}>My profile</MenuItem>}
            <MenuItem icon="lock" onClick={() => { close(); setPw(true); }}>Change password</MenuItem>
            <MenuItem icon="download" onClick={() => { close(); downloadUrl(`${V1}/privacy/my-data`); }}>Download my data</MenuItem>
            <MenuItem icon="logout" onClick={() => { close(); onSignOut(); }}>Sign out</MenuItem>
          </div>
        )}
      </Popover>
      <PasswordDialog open={pw} onClose={() => setPw(false)} />
    </>
  );
}
function MenuItem({ icon, children, onClick }: { icon: IconName; children: ReactNode; onClick: () => void }) {
  return <button onClick={onClick} className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-ink hover:bg-raised"><Icon name={icon} size={14} className="text-ink2" />{children}</button>;
}

function PasswordDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [cur, setCur] = useState(""); const [next, setNext] = useState(""); const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try { await http.post(`${V1}/auth/change-password`, { current_password: cur, new_password: next }); toast("Password changed", "good"); onClose(); setCur(""); setNext(""); }
    catch (e) { toast((e as Error).message, "crit"); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Change password" footer={<><Button kind="ghost" onClick={onClose}>Cancel</Button><Button kind="primary" disabled={busy || !cur || next.length < 10} onClick={submit}>Change password</Button></>}>
      <div className="space-y-3">
        <Field label="Current password"><Input type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} /></Field>
        <Field label="New password" hint="At least 10 characters, with letters and numbers. Other sessions are signed out."><Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}

function OrgSwitcher({ me, onMe }: { me: Me; onMe: (m: Me) => void }) {
  const { data } = useApi<{ id: number; name: string }[]>(`${V1}/auth/organizations`);
  if (!data || data.length < 2) return null;
  return (
    <select aria-label="Organisation" className="nr-input hidden h-8 max-w-[180px] px-2 text-xs sm:block" value={me.organization.id}
      onChange={async (e) => { const m = await http.post<Me>(`${V1}/auth/switch-organization`, { organization_id: Number(e.target.value) }); onMe(m); toast(`Switched to ${m.organization.name}`, "good"); go("/dashboard"); }}>
      {data.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
    </select>
  );
}
