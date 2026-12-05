import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Icon, type IconName } from "../components/icons";
import { Badge } from "../components/ui";
import { useThemeMode } from "../components/themeMode";
import { ApiError, http, onSignedOut, V1, type Me } from "./api";
import { Button } from "../components/ui";
import { Avatar, Field, Input, Loading, MeCtx, Modal, Toaster, downloadUrl, fmtDateTime, toast, useApi } from "./kit";
import { go, useRoute } from "./router";
import Login from "./Login";
import CommandPalette, { Kbd, openPalette } from "./CommandPalette";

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
  showcase: lazy(() => import("./pages/Showcase")),
  ai: lazy(() => import("./pages/AiIntelligence")),
  settings: lazy(() => import("./pages/Settings")),
  profile: lazy(() => import("./pages/Profile")),
};
const MissionControl = lazy(() => import("./pages/MissionControl"));
const ICONS: Record<string, IconName> = {
  dashboard: "home", assistant: "ask", employees: "users", expertise: "search", forecast: "up", recruitment: "briefcase", onboarding: "userplus", attendance: "clock", leave: "calendar",
  payroll: "wallet", performance: "target", learning: "book", documents: "doc", announcements: "megaphone", reports: "chart",
  neuroroute: "layers", showcase: "play", ai: "sparkle", settings: "settings",
};
const GROUPS: Record<string, string> = { dashboard: "", assistant: "", employees: "People", expertise: "People", forecast: "Insights", recruitment: "People", onboarding: "People", attendance: "Time", leave: "Time",
  payroll: "Pay", performance: "Growth", learning: "Growth", documents: "Company", announcements: "Company", reports: "Insights", neuroroute: "Insights", showcase: "Insights", ai: "Insights", settings: "Admin" };

export default function HrApp() {
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<"loading" | "in" | "out">("loading");
  const load = useCallback(() => {
    http.get<Me>(`${V1}/auth/me`).then((m) => { setMe(m); setState("in"); })
      .catch((e) => { if (e instanceof ApiError && e.status === 401) setState("out"); else { setState("out"); } });
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => onSignedOut(() => { setMe(null); setState("out"); }), []);
  const route = useRoute();
  // Mission Control is a stage view of recorded benchmark data: full screen, and open without signing in
  if (route.section === "mission") return <Suspense fallback={<div className="min-h-screen bg-page" />}><MissionControl /></Suspense>;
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

  // The showcase is a full-screen presentation page: no sidebar or top bar, it has its own.
  if (section === "showcase") return <div className="nr-page"><Suspense fallback={<Loading />}><Page /></Suspense></div>;

  const signOut = async () => { try { await http.post(`${V1}/auth/logout`); } catch { /* already signed out */ } onSignOut(); go("/dashboard"); };
  // waiting approvals per page, shown as counts in the sidebar (from the dashboard summary, refreshed each minute)
  const dash = useApi<{ approvals: Record<string, number> }>(`${V1}/dashboard`);
  useEffect(() => { const t = setInterval(dash.reload, 60_000); return () => clearInterval(t); }, [dash.reload]);
  const counts: Record<string, number> = {};
  for (const [k, n] of Object.entries(dash.data?.approvals ?? {})) if (n > 0 && APPROVAL_NAV[k]) counts[APPROVAL_NAV[k]] = (counts[APPROVAL_NAV[k]] ?? 0) + n;
  const [rail, setRail] = useState(() => localStorage.getItem("nr-rail") === "1");
  const toggleRail = () => setRail((r) => { localStorage.setItem("nr-rail", r ? "0" : "1"); return !r; });
  const narrow = rail && !menu;   // the mobile menu is always full width
  const role = me.roles.map((r) => r.name).join(", ");
  let lastGroup = "";
  return (
    <div className="min-h-screen lg:flex">
      <a href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-raised focus:px-3 focus:py-2 focus:text-ink">Skip to content</a>
      <aside id="nav" aria-label="Main"
        className={`${menu ? "flex" : "hidden"} fixed inset-x-0 top-14 bottom-0 z-30 flex-col overflow-y-auto border-r border-line bg-panel [scrollbar-width:thin] lg:sticky lg:top-0 lg:flex lg:h-screen lg:shrink-0 lg:transition-[width] lg:duration-200 ${narrow ? "px-2 lg:w-[64px]" : "px-3 lg:w-[240px]"}`}>
        <a href="#/dashboard" className={`hidden h-14 shrink-0 items-center gap-2.5 lg:flex ${narrow ? "justify-center" : "px-1.5"}`} title={narrow ? "SpectoV HR system" : undefined}>
          <BrandMark />
          {!narrow && <span className="min-w-0">
            <span className="block truncate text-[14px] font-semibold tracking-[-0.02em] text-ink">SpectoV HR system</span>
            <span className="block truncate text-[11px] leading-tight text-ink2">{me.organization.name}</span>
          </span>}
        </a>
        <button type="button" onClick={openPalette} title="Search (Ctrl K)"
          className={`mt-1 flex h-8 shrink-0 items-center gap-2 rounded-md border border-line bg-sunken text-[12.5px] text-ink3 transition-colors hover:border-line-hover hover:text-ink2 ${narrow ? "justify-center" : "px-2.5"}`}>
          <Icon name="search" size={13} />{!narrow && <><span className="flex-1 text-left">Search or ask…</span><Kbd>Ctrl</Kbd><Kbd>K</Kbd></>}
        </button>
        <nav className="mt-3 space-y-px">
          {me.nav.map((n) => {
            const g = GROUPS[n.key] ?? "";
            const head = g && g !== lastGroup ? g : null;
            lastGroup = g || lastGroup;
            const active = section === n.key;
            const c = counts[n.key];
            return (
              <div key={n.key}>
                {head && (narrow ? <div className="mx-2 my-3 h-px bg-line2" aria-hidden />
                  : <div className="mono mb-1 mt-4 px-2 text-[10px] uppercase tracking-[0.1em] text-ink3">{head}</div>)}
                <a href={`#/${n.key}`} aria-current={active ? "page" : undefined} title={narrow ? `${n.label}${c ? ` (${c} waiting)` : ""}` : undefined}
                  className={`group relative flex h-8 items-center gap-2.5 rounded-md text-[13.5px] transition-colors ${narrow ? "justify-center" : "px-2"} ${active ? "bg-raised font-medium text-ink" : "text-ink2 hover:bg-raised/70 hover:text-ink"}`}>
                  {active && <span className="absolute inset-y-1.5 -left-2 w-[3px] rounded-r-full bg-s1" aria-hidden />}
                  <Icon name={ICONS[n.key] ?? "dot"} size={15} className={active ? "text-s1" : "text-ink3 group-hover:text-ink2"} />
                  {!narrow && <span className="min-w-0 flex-1 truncate">{n.label}</span>}
                  {c ? (narrow ? <span className="absolute right-1.5 top-1 h-1.5 w-1.5 rounded-full bg-s1" aria-label={`${c} waiting`} />
                    : <span className="num rounded-full bg-s1/15 px-1.5 text-[10.5px] font-semibold leading-[18px] text-s1-ink" aria-label={`${c} waiting`}>{c}</span>) : null}
                </a>
              </div>
            );
          })}
        </nav>
        <div className="sticky bottom-0 mt-auto space-y-2 bg-panel pb-3 pt-4 shadow-[0_-12px_12px_-4px_var(--color-panel)]">
          {me.organization.is_sample && !narrow && (
            <div className="flex items-center gap-2 rounded-md border border-warn/30 bg-warn/[0.06] px-2.5 py-1.5 text-[11px] text-ink2"
              title="Every person, salary and document here is fictional demo data.">
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-warn" /><span className="truncate"><b className="font-medium text-warn-ink">Sample organisation</b> · fictional data</span>
            </div>
          )}
          <div className={`flex items-center gap-2 rounded-lg border border-line2 bg-sunken/60 ${narrow ? "flex-col p-1.5" : "p-2"}`}>
            <a href={me.employee ? "#/profile" : "#/dashboard"} className="flex min-w-0 flex-1 items-center gap-2" title={narrow ? `${me.user.name} · ${role}` : undefined}>
              <Avatar name={me.user.name} size={28} />
              {!narrow && <span className="min-w-0">
                <span className="block truncate text-[12.5px] font-medium text-ink">{me.user.name}</span>
                <span className="block truncate text-[11px] text-ink2">{role}</span>
              </span>}
            </a>
            <button type="button" onClick={toggleRail} aria-label={rail ? "Expand sidebar" : "Collapse sidebar"} title={rail ? "Expand sidebar" : "Collapse sidebar"}
              className="hidden h-7 w-7 shrink-0 place-items-center rounded-md text-ink3 hover:bg-raised hover:text-ink lg:grid">
              <Icon name="chevron" size={13} className={rail ? "" : "rotate-180"} />
            </button>
          </div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-40 flex h-14 items-center gap-2 border-b border-line bg-panel/90 px-3 backdrop-blur sm:px-5">
          <button onClick={() => setMenu(!menu)} aria-expanded={menu} aria-controls="nav" aria-label={menu ? "Close menu" : "Open menu"}
            className="flex h-8 w-8 items-center justify-center rounded-md border border-line text-ink2 hover:text-ink lg:hidden"><Icon name={menu ? "x" : "menu"} /></button>
          <span className="lg:hidden"><BrandMark /></span>
          <nav aria-label="Breadcrumb" className="flex min-w-0 flex-1 items-center gap-1.5 truncate text-[13px] text-ink2">
            <span className="hidden truncate sm:inline">{me.organization.name}</span>
            <Icon name="chevron" size={11} className="hidden text-ink3 sm:block" />
            <span className="truncate font-medium text-ink">{navLabel}</span>
          </nav>
          <button type="button" onClick={openPalette} aria-label="Search" className="flex h-8 w-8 items-center justify-center rounded-md text-ink2 hover:bg-raised hover:text-ink lg:hidden"><Icon name="search" size={15} /></button>
          {me.is_platform_admin && <OrgSwitcher me={me} onMe={onMe} />}
          <Bell />
          <button onClick={theme.toggle} aria-label={`Switch to ${theme.mode === "dark" ? "light" : "dark"} theme`} title="Switch theme"
            className="flex h-8 w-8 items-center justify-center rounded-md text-ink2 hover:bg-raised hover:text-ink"><Icon name={theme.mode === "dark" ? "sun" : "moon"} size={15} /></button>
          <UserMenu me={me} onSignOut={signOut} />
        </header>
        <main id="main" tabIndex={-1} className="outline-none">
          <div key={section} className="nr-page mx-auto max-w-[1400px] px-4 py-5 sm:px-6 lg:px-8">
            <Suspense fallback={<Loading />}><Page /></Suspense>
          </div>
        </main>
      </div>
      <CommandPalette me={me} icons={ICONS} onTheme={theme.toggle} />
    </div>
  );
}

const APPROVAL_NAV: Record<string, string> = { leave: "leave", attendance_corrections: "attendance", exits: "onboarding", offers: "recruitment", payroll: "payroll" };

function BrandMark() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden>
      <rect width="24" height="24" rx="6" fill="var(--color-s1)" />
      <path d="M8 15.5c.9.8 2.2 1.3 3.8 1.3 2 0 3.4-1 3.4-2.5 0-3.4-7-1.9-7-5.3C8.2 7.6 9.6 6.7 11.6 6.7c1.4 0 2.6.4 3.4 1.2" stroke="white" strokeWidth="1.8" fill="none" strokeLinecap="round" />
    </svg>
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
      {open && <div className="nr-fade absolute right-0 top-10 z-50 w-[min(360px,calc(100vw-1.5rem))] rounded-lg border border-line bg-panel shadow-[var(--nr-shadow)]">{children(() => setOpen(false))}</div>}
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
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-s1/15 text-[11px] font-semibold text-s1-ink">{ini}</span>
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
