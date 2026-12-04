import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon, Logo, type IconName } from "./components/icons";
import { Badge, useLoad } from "./components/ui";
import { useThemeMode } from "./components/themeMode";
import Benchmark from "./pages/Benchmark";
import Desk from "./pages/Desk";
import Executions from "./pages/Executions";
import HowItWorks from "./pages/HowItWorks";
import Overview from "./pages/Overview";
import Playground from "./pages/Playground";
import Rag from "./pages/Rag";
import Routing from "./pages/Routing";

const PeopleDesk = () => <Desk desk="hr" />;
const SupportDesk = () => <Desk desk="support" />;

type Page = { label: string; title: string; sub: string; icon: IconName; group?: string; el: () => React.JSX.Element };
// Page keys stay the same as before so existing links (#overview, #rag, ...) keep working; #cost and #performance open Benchmark.
const PAGES: Record<string, Page> = {
  how: { label: "Start here", icon: "start", title: "How NeuroRoute works", sub: "NeuroRoute answers each question with the cheapest AI model that can get it right, checks the answer, and only calls a bigger model when the check fails.", el: HowItWorks },
  playground: { label: "Ask anything", icon: "ask", group: "Try it", title: "Ask anything", sub: "Send a question and watch, step by step, how NeuroRoute routed it, what it cost and how sure it is.", el: Playground },
  hr: { label: "HR assistant", icon: "users", group: "Try it", title: "People Desk · HR assistant", sub: "Leave, claims, payroll and policies. Pick who you are first: each person only sees the data they are allowed to.", el: PeopleDesk },
  support: { label: "Support assistant", icon: "headset", group: "Try it", title: "Support Desk · customer support assistant", sub: "Tickets, SLA deadlines, customer plans and troubleshooting, as an agent or a team lead.", el: SupportDesk },
  overview: { label: "Overview", icon: "overview", group: "Operate", title: "Overview", sub: "Traffic on this server: volume, success, latency, cost, tokens, model mix and escalations.", el: Overview },
  executions: { label: "Executions", icon: "list", group: "Operate", title: "Executions", sub: "Every question sent to this server, with the full record of how it was answered.", el: Executions },
  routing: { label: "Models & routing", icon: "layers", group: "Operate", title: "Models & routing", sub: "Which models are available, which ones NeuroRoute picks, why, and how they perform.", el: Routing },
  benchmark: { label: "Benchmark", icon: "chart", group: "Evaluate", title: "Benchmark · fixed vs adaptive", sub: "NeuroRoute against a fixed pipeline that always uses the largest model, on held-out test questions.", el: Benchmark },
  rag: { label: "Documents", icon: "doc", group: "Evaluate", title: "Document search", sub: "When NeuroRoute looks things up in company documents, how well it finds them, and which ones it cites.", el: Rag },
};
const ALIAS: Record<string, string> = { cost: "benchmark", performance: "benchmark" };
const NAV = ["how", "playground", "hr", "support", "overview", "executions", "routing", "benchmark", "rag"];

const fromHash = (): string => {
  const raw = window.location.hash.slice(1).split(/[/?]/)[0];
  const k = ALIAS[raw] ?? raw;
  return k in PAGES ? k : "how";
};

export default function App() {
  const [page, setPage] = useState<string>(fromHash);
  const [menu, setMenu] = useState(false);
  const cfg = useLoad(api.configCached);
  const theme = useThemeMode();
  useEffect(() => {
    const on = () => {
      const next = fromHash();
      setPage((cur) => { if (cur !== next) window.scrollTo(0, 0); return next; });
      setMenu(false);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => { document.title = `${PAGES[page].label} · NeuroRoute`; }, [page]);
  const P = PAGES[page];
  const Page = P.el;
  const c = cfg.data;
  const sim = c?.provider_mode === "mock";
  return (
    <div className="min-h-screen lg:flex">
      <a href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-raised focus:px-3 focus:py-2 focus:text-ink">Skip to content</a>

      {/* small screens: top bar with a menu button */}
      <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b border-line bg-panel/95 px-3 backdrop-blur lg:hidden">
        <button onClick={() => setMenu(!menu)} aria-expanded={menu} aria-controls="nav" aria-label={menu ? "Close menu" : "Open menu"}
          className="flex h-8 w-8 items-center justify-center rounded-md border border-line text-ink2 hover:text-ink"><Icon name={menu ? "x" : "menu"} /></button>
        <Logo size={20} />
        <div className="min-w-0 flex-1 truncate text-[13px] font-medium">NeuroRoute <span className="font-normal text-ink2">/ {P.label}</span></div>
        {c && <Badge tone={sim ? "sim" : "real"}>{sim ? "simulated" : "live"}</Badge>}
        <ThemeButton mode={theme.mode} onToggle={theme.toggle} />
      </header>

      <aside id="nav" aria-label="Main"
        className={`${menu ? "flex" : "hidden"} fixed inset-x-0 top-12 bottom-0 z-20 flex-col overflow-y-auto border-r border-line bg-panel px-3 pb-4 lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-[228px] lg:shrink-0 lg:pt-0`}>
        <a href="#how" className="hidden h-14 items-center gap-2.5 px-2 lg:flex">
          <Logo size={22} />
          <span>
            <span className="block text-[13px] font-semibold tracking-tight text-ink">NeuroRoute</span>
            <span className="block text-[11px] leading-tight text-ink2">Adaptive inference routing</span>
          </span>
        </a>
        <nav className="mt-3 space-y-px lg:mt-1">
          {NAV.map((k, i) => {
            const g = PAGES[k].group, pg = i ? PAGES[NAV[i - 1]].group : undefined;
            const active = page === k;
            return (
              <div key={k}>
                {g && g !== pg && <div className="mb-1 mt-4 px-2 text-[10px] font-medium uppercase tracking-[0.1em] text-ink3">{g}</div>}
                <a href={`#${k}`} aria-current={active ? "page" : undefined}
                  className={`group flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px] transition-colors ${active ? "bg-raised text-ink shadow-[inset_2px_0_0_var(--color-s1)]" : "text-ink2 hover:bg-raised/60 hover:text-ink"}`}>
                  <Icon name={PAGES[k].icon} size={15} className={active ? "text-s1" : "text-ink3 group-hover:text-ink2"} />
                  {PAGES[k].label}
                </a>
              </div>
            );
          })}
        </nav>
        {c && (
          <div className="mt-8 space-y-2 rounded-md border border-line bg-sunken p-2.5 text-[11px] text-ink2 lg:mt-auto">
            <div className="flex items-center gap-2">
              <span className={`h-1.5 w-1.5 rounded-full ${sim ? "bg-warn" : "bg-good"}`} />
              <span className="font-medium text-ink">{sim ? "Demo mode" : "Live"}</span>
              <span className="ml-auto mono text-ink3">{c.provider_mode}</span>
            </div>
            <p className="leading-snug">{sim ? "Routing and checks are real; model replies, costs and timings are simulated." : "Answers, costs and timings come from real model calls."}</p>
            {c.fallback_reasons.length > 0 && <p className="text-warn-ink" title={c.fallback_reasons.join("; ")}>Fell back to demo mode: {c.fallback_reasons[0]}</p>}
            <details>
              <summary className="cursor-pointer hover:text-ink">Routing settings</summary>
              <div className="mono mt-1.5 space-y-0.5 text-[10.5px]">
                <div>policy {c.routing_policy}{c.calibrated ? " · calibrated" : ""}</div>
                <div>accept ≥ {c.confidence_thresholds.high} · escalate &lt; {c.confidence_thresholds.low}</div>
                <div>max escalations {c.max_escalations}</div>
                <div className="text-ink3">{c.confidence_thresholds.source}</div>
              </div>
            </details>
          </div>
        )}
      </aside>

      <main id="main" tabIndex={-1} className="min-w-0 flex-1 outline-none">
        <div className="border-b border-line px-4 py-4 sm:px-6 lg:px-8">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-lg font-semibold tracking-tight text-ink">{P.title}</h1>
            {c && <span className="hidden lg:inline"><Badge tone={sim ? "sim" : "real"} title={sim ? "Model replies, tokens, costs and timings are simulated" : undefined}>{sim ? "Simulated models" : "Real models"}</Badge></span>}
            <span className="ml-auto hidden lg:inline-flex"><ThemeButton mode={theme.mode} onToggle={theme.toggle} labelled /></span>
          </div>
          <p className="mt-1 max-w-3xl text-[13px] text-ink2">{P.sub}</p>
        </div>
        <div key={page} className="nr-page mx-auto max-w-[1440px] px-4 py-5 sm:px-6 lg:px-8"><Page /></div>
      </main>
    </div>
  );
}

/** Light / dark switch. The icon shows the theme you will switch to. */
function ThemeButton({ mode, onToggle, labelled }: { mode: "dark" | "light"; onToggle: () => void; labelled?: boolean }) {
  const next = mode === "dark" ? "light" : "dark";
  return (
    <button onClick={onToggle} aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`}
      className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-panel px-2 text-xs text-ink2 transition-colors hover:border-line-hover hover:text-ink">
      <span key={mode} className="nr-pop inline-flex"><Icon name={next === "light" ? "sun" : "moon"} size={15} /></span>
      {labelled && <span>{next === "light" ? "Light" : "Dark"}</span>}
    </button>
  );
}
