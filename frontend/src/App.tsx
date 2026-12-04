import { useEffect, useState } from "react";
import { api } from "./api";
import { Badge, useLoad } from "./components/ui";
import Cost from "./pages/Cost";
import Desk from "./pages/Desk";
import Executions from "./pages/Executions";
import HowItWorks from "./pages/HowItWorks";
import Overview from "./pages/Overview";
import Performance from "./pages/Performance";
import Playground from "./pages/Playground";
import Rag from "./pages/Rag";
import Routing from "./pages/Routing";

const PeopleDesk = () => <Desk desk="hr" />;
const SupportDesk = () => <Desk desk="support" />;

// Page keys stay the same as before so existing links (#overview, #rag, ...) keep working.
const PAGES = {
  how: { label: "Start here", title: "How NeuroRoute works", sub: "NeuroRoute answers each question with the cheapest AI model that can get it right, checks the answer, and only calls a bigger model when the check fails.", el: HowItWorks },
  hr: { label: "HR assistant", title: "People Desk (HR assistant)", sub: "Ask about leave, claims, payroll and policies. Pick who you are first: each person only sees the data they are allowed to.", el: PeopleDesk, group: "Try it" },
  support: { label: "Support assistant", title: "Support Desk (customer support assistant)", sub: "Ask about tickets, SLA deadlines, customer plans and troubleshooting steps, as an agent or a team lead.", el: SupportDesk, group: "Try it" },
  playground: { label: "Ask anything", title: "Ask anything", sub: "Type any question and see, step by step, how NeuroRoute chose to answer it, what it cost, and how sure it is.", el: Playground, group: "Try it" },
  overview: { label: "Results summary", title: "Results summary", sub: "Does smart routing beat always using the biggest model? The headline numbers from the test set and from this server's traffic.", el: Overview, group: "Results" },
  cost: { label: "Cost savings", title: "Cost savings", sub: "How much NeuroRoute spends compared with a fixed pipeline that always uses the largest model.", el: Cost, group: "Results" },
  performance: { label: "Speed & accuracy", title: "Speed & accuracy", sub: "How fast and how often right each approach is, and whether NeuroRoute's confidence scores can be trusted.", el: Performance, group: "Results" },
  routing: { label: "Which model answered", title: "Which model answered", sub: "How often each model size was picked first, and how often a question had to be passed up to a bigger model.", el: Routing, group: "Under the hood" },
  rag: { label: "Document search", title: "Document search", sub: "When NeuroRoute looks things up in company documents, and which documents it cites.", el: Rag, group: "Under the hood" },
  executions: { label: "Request history", title: "Request history", sub: "Every question sent to this server, with the full record of how it was answered. Click a row to open it.", el: Executions, group: "Under the hood" },
} as const;
type PageKey = keyof typeof PAGES;
const groupOf = (k?: PageKey): string | undefined => (k && "group" in PAGES[k] ? (PAGES[k] as { group: string }).group : undefined);

const fromHash = (): PageKey => {
  const h = window.location.hash.slice(1) as PageKey;
  return h in PAGES ? h : "how";
};

export default function App() {
  const [page, setPage] = useState<PageKey>(fromHash);
  const [menu, setMenu] = useState(false);
  const cfg = useLoad(api.config);
  useEffect(() => {
    const on = () => { setPage(fromHash()); setMenu(false); window.scrollTo(0, 0); };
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
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-ink focus:px-3 focus:py-2 focus:text-white">Skip to content</a>

      {/* small screens: top bar with a menu button */}
      <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-line bg-panel px-4 py-3 lg:hidden">
        <button onClick={() => setMenu(!menu)} aria-expanded={menu} aria-controls="nav" aria-label={menu ? "Close menu" : "Open menu"}
          className="rounded-lg border border-line px-2.5 py-1.5 text-sm">{menu ? "✕" : "☰"}</button>
        <div className="min-w-0 flex-1 truncate text-sm font-semibold">NeuroRoute <span className="font-normal text-ink2">· {P.label}</span></div>
        {c && sim && <Badge tone="sim">demo</Badge>}
      </header>

      <aside id="nav" aria-label="Main"
        className={`${menu ? "block" : "hidden"} fixed inset-x-0 top-[57px] bottom-0 z-20 overflow-y-auto border-r border-line bg-panel px-4 py-6 lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-60 lg:shrink-0 lg:flex-col`}>
        <a href="#how" className="mb-6 hidden px-2 lg:block">
          <div className="text-base font-bold tracking-tight">NeuroRoute</div>
          <div className="text-[11px] text-ink2">the right AI model for each question</div>
        </a>
        <nav className="space-y-0.5">
          {(Object.keys(PAGES) as PageKey[]).map((k, i, keys) => (
            <div key={k}>
              {groupOf(k) && groupOf(k) !== groupOf(keys[i - 1]) && <div className="mt-4 mb-1 px-3 text-[10px] font-semibold uppercase tracking-wider text-ink2">{groupOf(k)}</div>}
              <a href={`#${k}`} aria-current={page === k ? "page" : undefined}
                className={`block rounded-lg px-3 py-2 text-sm ${page === k ? "bg-stone-100 font-semibold text-ink" : "text-ink2 hover:bg-stone-50 hover:text-ink"}`}>
                {PAGES[k].label}
              </a>
            </div>
          ))}
        </nav>
        {c && (
          <div className="mt-8 space-y-1.5 px-2 text-[11px] text-ink2 lg:mt-auto">
            <Badge tone={sim ? "sim" : "real"}>{sim ? "Demo mode: simulated AI models" : "Live: real AI models"}</Badge>
            <p className="leading-snug">{sim ? "Routing and checks are real; model replies, costs and timings are simulated." : "Answers, costs and timings come from real model calls."}</p>
            {c.fallback_reasons.length > 0 && <p className="text-amber-800" title={c.fallback_reasons.join("; ")}>Fell back to demo mode: {c.fallback_reasons[0]}</p>}
            <details className="pt-1">
              <summary className="cursor-pointer">Technical settings</summary>
              <div className="mt-1 space-y-0.5">
                <div>routing policy: {c.routing_policy}{c.calibrated ? " · calibrated" : ""}</div>
                <div>accept confidence ≥ {c.confidence_thresholds.high}, escalate below {c.confidence_thresholds.low}</div>
                <div className="text-[10px]">({c.confidence_thresholds.source})</div>
              </div>
            </details>
          </div>
        )}
      </aside>

      <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-5 outline-none sm:px-8 sm:py-6">
        <div className="mb-5 max-w-4xl">
          <h1 className="text-xl font-semibold tracking-tight">{P.title}</h1>
          <p className="mt-1 text-sm text-ink2">{P.sub}</p>
        </div>
        <Page />
      </main>
    </div>
  );
}
