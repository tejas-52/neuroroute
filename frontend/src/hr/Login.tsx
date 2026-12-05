import { useState } from "react";
import { Icon } from "../components/icons";
import { Badge, Button } from "../components/ui";
import { http, V1, type Me } from "./api";
import { Field, Input, useApi } from "./kit";

type Demo = { enabled: boolean; password: string | null; password_note: string; accounts: { email: string; role: string; who: string }[] };
type Bench = { available: boolean; meta: { simulated: boolean; n_items: number }; comparison: { cost_change_pct: number; p50_latency_change_pct: number; task_success_change_pts: number } };

const Logo = ({ size = 32 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden><rect width="24" height="24" rx="6" fill="var(--color-s1)" /><path d="M8 15.5c.9.8 2.2 1.3 3.8 1.3 2 0 3.4-1 3.4-2.5 0-3.4-7-1.9-7-5.3C8.2 7.6 9.6 6.7 11.6 6.7c1.4 0 2.6.4 3.4 1.2" stroke="white" strokeWidth="1.8" fill="none" strokeLinecap="round" /></svg>
);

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
      <Pitch />
      <div className="flex flex-1 items-center justify-center px-5 py-10">
        <div className="w-full max-w-md">
          <form onSubmit={submit} aria-labelledby="signin-title">
            <div className="mb-7 flex items-center gap-2.5 lg:hidden">
              <Logo />
              <div><div className="text-[15px] font-semibold text-ink">SpectoV HR system</div><div className="text-xs text-ink2">Powered by NeuroRoute</div></div>
            </div>
            <h1 id="signin-title" className="text-xl font-semibold tracking-tight text-ink">Sign in</h1>
            <p className="mt-1 text-[13px] text-ink2">Use your work email.</p>
            <div className="mt-6 space-y-3.5">
              <Field label="Work email"><Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com" /></Field>
              <Field label="Password"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
              {error && <div role="alert" className="flex items-start gap-2 rounded-md border border-crit/35 bg-crit/[0.06] px-3 py-2 text-[13px] text-crit-ink2"><Icon name="alert" size={14} className="mt-0.5 shrink-0 text-crit" />{error}</div>}
              <Button type="submit" kind="primary" disabled={busy} className="h-10 w-full text-[13px]">{busy ? "Signing in…" : "Sign in"}</Button>
            </div>
            <p className="mt-4 text-[11px] leading-relaxed text-ink3">You are signed out after a period without activity. Five wrong passwords lock the account for 15 minutes.</p>
          </form>

          {d?.enabled && (
            <section className="mt-8 border-t border-line pt-6" aria-labelledby="demo-title">
              <div className="flex items-center gap-2"><h2 id="demo-title" className="text-[13px] font-semibold text-ink">Try a demo role</h2><Badge tone="warn">Sample data</Badge></div>
              <p className="mt-1 text-xs text-ink2">Fictional sample companies. One click signs in, so you can see what each role can and can't do.
                {d.password ? <> Password for all: <code className="mono rounded bg-raised px-1 text-ink">{d.password}</code></> : <> {d.password_note}.</>}</p>
              <ul className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {d.accounts.map((a) => (
                  <li key={a.email}>
                    <button type="button" disabled={busy} title={`${a.who} · ${a.email}`}
                      onClick={() => { setEmail(a.email); if (d.password) { setPassword(d.password); submit(undefined, { email: a.email, password: d.password }); } }}
                      className="group flex w-full items-center gap-2 rounded-md border border-line bg-panel px-2.5 py-1.5 text-left transition-colors hover:border-s1/50 hover:bg-s1/[0.04] disabled:opacity-60">
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[12.5px] font-medium text-ink">{a.role}</span>
                        <span className="block truncate text-[11px] text-ink2">{a.who.split(",")[0]}</span>
                      </span>
                      <Icon name="chevron" size={12} className="shrink-0 text-ink3 transition-transform group-hover:translate-x-0.5" />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

/** What the product is, before anyone signs in: the engine, a looping route, and the measured result. */
function Pitch() {
  const h = useApi<Bench>("/api/headline").data;
  const b = h?.available ? h : null;
  const pct = (x: number) => `${x < 0 ? "−" : "+"}${Math.abs(Math.round(x))}%`;
  return (
    <aside className="relative hidden overflow-hidden border-r border-line bg-panel lg:flex lg:w-[46%] lg:flex-col lg:justify-between lg:p-10 xl:p-14">
      <div className="pointer-events-none absolute inset-0 opacity-60" aria-hidden
        style={{ backgroundImage: "radial-gradient(circle at 1px 1px, var(--color-line2) 1px, transparent 0)", backgroundSize: "22px 22px" }} />
      <div className="relative flex items-center gap-2.5">
        <Logo />
        <div><div className="text-[15px] font-semibold text-ink">SpectoV HR system</div><div className="text-xs text-ink2">People, time, pay and growth in one place</div></div>
      </div>

      <div className="relative">
        <div className="inline-flex items-center gap-1.5 rounded-full border border-s1/40 bg-s1/10 px-2.5 py-0.5 text-[11px] font-medium text-s1-ink">
          <Icon name="layers" size={12} />Powered by NeuroRoute
        </div>
        <h2 className="mt-4 max-w-md text-[28px] font-semibold leading-[1.15] tracking-tight text-ink">
          Every AI answer takes the cheapest route that still checks out.
        </h2>
        <p className="mt-3 max-w-md text-[13.5px] leading-relaxed text-ink2">
          NeuroRoute scores each question, starts on the smallest model that should cope, checks the answer,
          and moves to a larger model only when the check is weak. Every step is recorded and can be replayed.
        </p>
        <MiniRoute />
      </div>

      <div className="relative">
        {b ? (
          <>
            <div className="grid max-w-md grid-cols-3 gap-3">
              <Stat value={pct(b.comparison.cost_change_pct)} label="cost per question" />
              <Stat value={pct(b.comparison.p50_latency_change_pct)} label="typical response time" />
              <Stat value={`${b.comparison.task_success_change_pts < 0 ? "−" : "+"}${Math.abs(b.comparison.task_success_change_pts).toFixed(1)} pts`} label="task success" muted />
            </div>
            <p className="mt-2 text-[11px] text-ink3">
              vs a fixed pipeline (largest model + checker every time), {b.meta.n_items} held-out questions,
              {b.meta.simulated ? " simulated models" : " real models on Nebius"}. The quality gap is reported, not hidden.
            </p>
            <a href="#/mission" className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-s1/50 bg-s1/10 px-3 py-1.5 text-[12.5px] font-medium text-s1-ink transition-colors hover:bg-s1/20">
              <Icon name="play" size={12} />Watch all {b.meta.n_items} questions get routed
            </a>
          </>
        ) : <div className="h-14" />}
      </div>
    </aside>
  );
}

function Stat({ value, label, muted }: { value: string; label: string; muted?: boolean }) {
  return (
    <div className="rounded-lg border border-line bg-page/70 px-3 py-2">
      <div className={`num text-xl font-semibold ${muted ? "text-ink" : "text-good"}`}>{value}</div>
      <div className="text-[11px] text-ink2">{label}</div>
    </div>
  );
}

/** A looping sketch of one route: question → NeuroRoute → small model → check → answer (static for reduced motion). */
function MiniRoute() {
  const tiers = [{ y: 34, label: "Small", c: "var(--color-good)" }, { y: 80, label: "Medium", c: "var(--color-s1)" }, { y: 126, label: "Large", c: "var(--color-violet)" }];
  const beam = (y: number) => `M 150 80 C 200 80, 205 ${y}, 250 ${y}`;
  return (
    <svg viewBox="0 0 420 160" className="mt-7 block h-auto w-full max-w-md" role="img"
      aria-label="A question goes to NeuroRoute, which sends it to the small model; the check passes and the answer goes out. Larger models stay unused.">
      <rect x="4" y="62" width="88" height="36" rx="8" fill="var(--color-page)" stroke="var(--color-line)" />
      <text x="48" y="84" textAnchor="middle" fontSize="11" fill="var(--color-ink2)">Question</text>
      <line x1="92" y1="80" x2="112" y2="80" stroke="var(--color-s1)" strokeWidth="1.5" className="nr-flow" />
      <circle cx="131" cy="80" r="19" fill="var(--color-page)" stroke="var(--color-s1)" strokeWidth="2" />
      <text x="131" y="84" textAnchor="middle" fontSize="9" fontWeight="600" fill="var(--color-s1-ink)">NR</text>
      <circle r="4.5" fill="var(--color-good)" className="motion-reduce:hidden">
        <animateMotion dur="3.2s" repeatCount="indefinite" keyPoints="0;0.4;0.4;1" keyTimes="0;0.45;0.6;1" calcMode="linear"
          path="M 92 80 L 150 80 C 200 80, 205 34, 250 34 L 328 34 C 350 34, 352 80, 372 80" />
      </circle>
      {tiers.map((t, k) => (
        <g key={t.label}>
          <path d={beam(t.y)} fill="none" stroke={k === 0 ? t.c : "var(--color-line2)"} strokeWidth={k === 0 ? 1.8 : 1}
            strokeDasharray={k === 0 ? undefined : "3 5"} />
          <rect x="250" y={t.y - 15} width="78" height="30" rx="7" fill="var(--color-page)" stroke={k === 0 ? t.c : "var(--color-line)"} opacity={k === 0 ? 1 : 0.55} />
          <text x="289" y={t.y + 4} textAnchor="middle" fontSize="10.5" fill={k === 0 ? "var(--color-ink)" : "var(--color-ink3)"}>{t.label}</text>
        </g>
      ))}
      <path d="M 328 34 C 350 34, 352 80, 372 80" fill="none" stroke="var(--color-good)" strokeWidth="1.8" />
      <rect x="372" y="66" width="44" height="28" rx="7" fill="var(--color-good)" opacity="0.15" stroke="var(--color-good)" />
      <text x="394" y="84" textAnchor="middle" fontSize="12" fill="var(--color-good)">✓</text>
    </svg>
  );
}
