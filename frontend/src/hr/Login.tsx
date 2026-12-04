import { useState } from "react";
import { Icon } from "../components/icons";
import { Badge, Button } from "../components/ui";
import { http, V1, type Me } from "./api";
import { Field, Input, useApi } from "./kit";

type Demo = { enabled: boolean; password: string | null; password_note: string; accounts: { email: string; role: string; who: string }[] };

export default function Login({ onSignedIn }: { onSignedIn: (m: Me) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const demo = useApi<Demo>(`${V1}/auth/demo-accounts`);
  const submit = async (e?: React.FormEvent, creds?: { email: string; password: string }) => {
    e?.preventDefault();
    setBusy(true); setError(null);
    try { onSignedIn(await http.post<Me>(`${V1}/auth/login`, creds ?? { email, password })); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  };
  const d = demo.data;
  return (
    <div className="flex min-h-screen flex-col bg-page lg:flex-row">
      <div className="flex flex-1 items-center justify-center px-5 py-10">
        <form onSubmit={submit} className="w-full max-w-sm" aria-labelledby="signin-title">
          <div className="mb-8 flex items-center gap-2.5">
            <svg width="32" height="32" viewBox="0 0 24 24" aria-hidden><rect width="24" height="24" rx="6" fill="var(--color-s1)" /><path d="M8 15.5c.9.8 2.2 1.3 3.8 1.3 2 0 3.4-1 3.4-2.5 0-3.4-7-1.9-7-5.3C8.2 7.6 9.6 6.7 11.6 6.7c1.4 0 2.6.4 3.4 1.2" stroke="white" strokeWidth="1.8" fill="none" strokeLinecap="round" /></svg>
            <div><div className="text-[15px] font-semibold text-ink">SpectoV HR system</div><div className="text-xs text-ink2">People, time, pay and growth in one place</div></div>
          </div>
          <h1 id="signin-title" className="text-xl font-semibold tracking-tight text-ink">Sign in</h1>
          <p className="mt-1 text-[13px] text-ink2">Use your work email.</p>
          <div className="mt-6 space-y-3.5">
            <Field label="Work email"><Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com" /></Field>
            <Field label="Password"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
            {error && <div role="alert" className="flex items-start gap-2 rounded-md border border-crit/35 bg-crit/[0.06] px-3 py-2 text-[13px] text-crit-ink2"><Icon name="alert" size={14} className="mt-0.5 shrink-0 text-crit" />{error}</div>}
            <Button type="submit" kind="primary" disabled={busy} className="h-10 w-full text-[13px]">{busy ? "Signing in…" : "Sign in"}</Button>
          </div>
          <p className="mt-6 text-[11px] leading-relaxed text-ink3">You are signed out after a period without activity. Five wrong passwords lock the account for 15 minutes.</p>
        </form>
      </div>
      {d?.enabled && (
        <div className="border-t border-line bg-panel px-5 py-8 lg:w-[440px] lg:border-l lg:border-t-0 lg:py-10">
          <div className="flex items-center gap-2"><h2 className="text-[13px] font-semibold text-ink">Demo accounts</h2><Badge tone="warn">Sample data</Badge></div>
          <p className="mt-1 text-xs text-ink2">This server runs with fictional sample companies. Pick a role to see what it can and can't do.
            {d.password ? <> Password for all: <code className="mono rounded bg-raised px-1 text-ink">{d.password}</code></> : <> {d.password_note}.</>}</p>
          <ul className="mt-4 space-y-1.5">
            {d.accounts.map((a) => (
              <li key={a.email}>
                <button type="button" disabled={busy}
                  onClick={() => { setEmail(a.email); if (d.password) { setPassword(d.password); submit(undefined, { email: a.email, password: d.password }); } }}
                  className="flex w-full items-center gap-3 rounded-md border border-line bg-page px-3 py-2 text-left transition-colors hover:border-s1/50 hover:bg-s1/[0.04]">
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium text-ink">{a.role}</span>
                    <span className="block truncate text-[11px] text-ink2">{a.who} · {a.email}</span>
                  </span>
                  <Icon name="chevron" size={13} className="text-ink3" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
