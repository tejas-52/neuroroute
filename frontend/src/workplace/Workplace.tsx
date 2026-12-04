// SpectoV Workplace: the company assistant people actually use. Its own name, navigation and look.
// NeuroRoute runs underneath; its workings are on the separate engine pages (#how and onwards).
import { useEffect, useState } from "react";
import { api, desks } from "../api";
import { Icon } from "../components/icons";
import { useThemeMode } from "../components/themeMode";
import { useLoad } from "../components/ui";
import type { DeskId, DeskInfo } from "../types";
import Assistant, { DESK_COPY, WpMark } from "./Assistant";

export const WORKPLACE_KEYS = ["", "home", "hr", "support"];
const TABS: { key: string; label: string }[] = [{ key: "home", label: "Home" }, { key: "hr", label: "HR" }, { key: "support", label: "Support" }];

function keyOf() { const k = window.location.hash.slice(1).split(/[/?]/)[0]; return k === "" ? "home" : k; }

function Home() {
  const all = useLoad(desks.all);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  return (
    <div className="space-y-8">
      <div className="nr-rise pt-6 text-center sm:pt-10">
        <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-[28px]">{greet}. How can we help?</h1>
        <p className="mx-auto mt-2 max-w-xl text-[14px] text-ink2">Ask about your leave, claims and pay, or look up a customer ticket. Every answer shows where it came from, and you only ever see what you're allowed to.</p>
      </div>
      <div className="nr-stagger mx-auto grid max-w-4xl gap-4 md:grid-cols-2">
        {(["hr", "support"] as DeskId[]).map((d) => <DeskCard key={d} desk={d} info={all.data?.[d]} />)}
      </div>
      <div className="nr-rise mx-auto grid max-w-4xl gap-3 text-xs text-ink2 sm:grid-cols-3">
        {[["doc", "Answers with sources", "Open the policy or record an answer was built from."],
          ["lock", "Private by design", "Data you can't see is removed before the assistant reads anything."],
          ["clock", "Up to date", "Leave balances, tickets and SLA deadlines come straight from company systems."]].map(([i, t, s]) => (
          <div key={t} className="flex gap-2.5 rounded-lg border border-line2 px-3.5 py-3">
            <Icon name={i as "doc"} size={15} className="mt-px shrink-0 text-s1" />
            <span><b className="block font-medium text-ink">{t}</b>{s}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function DeskCard({ desk, info }: { desk: DeskId; info?: DeskInfo }) {
  const c = DESK_COPY[desk];
  const docs = info?.documents;
  const first = info?.personas[0];
  const me = useLoad(() => (first ? desks.me(desk, first.id) : Promise.resolve(null)), [first?.id]);
  return (
    <div className="flex flex-col rounded-xl border border-line bg-panel p-5">
      <div className="flex items-center gap-3">
        <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-s1/10 text-s1"><Icon name={c.icon} size={17} /></span>
        <div className="min-w-0 flex-1">
          <h2 className="text-[15px] font-semibold text-ink">{c.title}</h2>
          <p className="text-xs text-ink2">{c.blurb}</p>
        </div>
      </div>
      <ul className="mt-4 flex-1 space-y-1">
        {(me.data?.workflows ?? []).slice(0, 3).map((w) => (
          <li key={w.label}>
            <a href={`#${desk}?q=${encodeURIComponent(w.query)}`} className="group flex items-center gap-2 rounded-md px-2 py-1.5 text-[13px] text-ink2 transition-colors hover:bg-raised hover:text-ink">
              <Icon name="ask" size={13} className="shrink-0 text-ink3 group-hover:text-s1" /><span className="truncate">{w.query}</span>
            </a>
          </li>
        ))}
      </ul>
      <div className="mt-4 flex items-center justify-between border-t border-line2 pt-3 text-xs">
        <span className="text-ink2">{docs != null ? `${docs} company documents` : ""}</span>
        <a href={`#${desk}`} className="inline-flex items-center gap-1 font-medium text-s1 hover:underline">Open {c.short}<Icon name="chevron" size={12} /></a>
      </div>
    </div>
  );
}

export default function Workplace() {
  const [k, setK] = useState(keyOf);
  const theme = useThemeMode();
  const cfg = useLoad(api.configCached);
  const sim = cfg.data?.provider_mode === "mock";
  useEffect(() => {
    const on = () => { setK(keyOf()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => { document.title = `${k === "home" ? "Home" : DESK_COPY[k as DeskId]?.title ?? "Home"} · SpectoV Workplace`; }, [k]);
  const desk = k === "hr" || k === "support" ? (k as DeskId) : null;
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-line bg-panel/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1280px] items-center gap-4 px-4 sm:px-6">
          <a href="#home" className="flex items-center gap-2 text-s1">
            <WpMark size={22} />
            <span className="whitespace-nowrap text-[14px] font-semibold tracking-tight text-ink">SpectoV <span className="hidden font-normal text-ink2 sm:inline">Workplace</span></span>
          </a>
          <nav className="flex items-center gap-0.5 sm:ml-2 sm:gap-1" aria-label="Workplace">
            {TABS.map((t) => (
              <a key={t.key} href={`#${t.key}`} aria-current={k === t.key ? "page" : undefined}
                className={`relative rounded-md px-2.5 py-1.5 text-[13px] transition-colors ${k === t.key ? "text-ink" : "text-ink2 hover:text-ink"}`}>
                {t.label}
                {k === t.key && <span className="absolute inset-x-2.5 -bottom-[11px] h-[2px] rounded-full bg-s1" />}
              </a>
            ))}
          </nav>
          <span className="ml-auto hidden rounded-full border border-line px-2 py-0.5 text-[11px] text-ink2 md:inline" title="SpectoV is a made-up company. All names, records and policies are invented for this demo.">Demo company</span>
          <button onClick={theme.toggle} aria-label={`Switch to ${theme.mode === "dark" ? "light" : "dark"} theme`} title={`Switch to ${theme.mode === "dark" ? "light" : "dark"} theme`}
            className="ml-auto inline-flex h-8 w-8 items-center justify-center rounded-md border border-line text-ink2 transition-colors hover:border-line-hover hover:text-ink md:ml-0">
            <span key={theme.mode} className="nr-pop inline-flex"><Icon name={theme.mode === "dark" ? "sun" : "moon"} size={15} /></span>
          </button>
        </div>
      </header>

      <main id="main" className="flex-1">
        <div key={k} className="nr-page mx-auto max-w-[1280px] px-4 py-6 sm:px-6">
          {desk ? <Assistant desk={desk} /> : <Home />}
        </div>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-[1280px] flex-wrap items-center gap-x-4 gap-y-1 px-4 py-4 text-[11px] text-ink2 sm:px-6">
          <span>SpectoV is a made-up company; every name, record and policy here is invented.{cfg.data ? (sim ? " Answers come from simulated AI models in this demo." : " Answers come from real AI models.") : ""}</span>
          <a href="#how" className="ml-auto inline-flex items-center gap-1.5 text-ink2 transition-colors hover:text-ink">
            Powered by <b className="font-medium text-ink">NeuroRoute</b> · How it works<Icon name="chevron" size={11} />
          </a>
        </div>
      </footer>
    </div>
  );
}
