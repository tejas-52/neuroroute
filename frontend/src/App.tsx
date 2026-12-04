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

const PAGES = {
  how: { label: "How it works", el: HowItWorks },
  hr: { label: "People Desk (HR)", el: PeopleDesk, group: "Department desks" },
  support: { label: "Support Desk", el: SupportDesk, group: "Department desks" },
  overview: { label: "Overview", el: Overview, group: "Engine" },
  playground: { label: "Playground", el: Playground },
  executions: { label: "Executions", el: Executions },
  routing: { label: "Routing", el: Routing },
  cost: { label: "Cost", el: Cost },
  performance: { label: "Performance", el: Performance },
  rag: { label: "RAG", el: Rag },
} as const;
type PageKey = keyof typeof PAGES;
const groupOf = (k?: PageKey): string | undefined => (k && "group" in PAGES[k] ? (PAGES[k] as { group: string }).group : undefined);

const fromHash = (): PageKey => {
  const h = window.location.hash.slice(1) as PageKey;
  return h in PAGES ? h : "how";
};

export default function App() {
  const [page, setPage] = useState<PageKey>(fromHash);
  const cfg = useLoad(api.config);
  useEffect(() => {
    const on = () => setPage(fromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const Page = PAGES[page].el;
  const c = cfg.data;
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-56 shrink-0 flex-col border-r border-line bg-panel px-4 py-6">
        <div className="mb-8 px-2">
          <div className="text-base font-bold tracking-tight">NeuroRoute</div>
          <div className="text-[11px] text-ink2">adaptive inference</div>
        </div>
        <nav className="space-y-0.5">
          {(Object.keys(PAGES) as PageKey[]).map((k, i, keys) => (
            <div key={k}>
            {groupOf(k) && groupOf(k) !== groupOf(keys[i - 1]) && <div className="mt-4 mb-1 px-3 text-[10px] font-semibold uppercase tracking-wider text-ink2">{groupOf(k)}</div>}
            <a href={`#${k}`} className={`block rounded-lg px-3 py-2 text-sm ${page === k ? "bg-stone-100 font-semibold text-ink" : "text-ink2 hover:bg-stone-50"}`}>
              {PAGES[k].label}
            </a>
            </div>
          ))}
        </nav>
        {c && (
          <div className="mt-auto space-y-1.5 px-2 text-[11px] text-ink2">
            <Badge tone={c.provider_mode === "mock" ? "sim" : "real"}>{c.provider_mode === "mock" ? "mock models (simulated)" : "real models"}</Badge>
            <div>policy: {c.routing_policy}{c.calibrated ? " · calibrated" : ""}</div>
            <div>thresholds: {c.confidence_thresholds.high} / {c.confidence_thresholds.low}</div>
            <div className="text-[10px]">({c.confidence_thresholds.source})</div>
            {c.fallback_reasons.length > 0 && <div className="text-amber-800" title={c.fallback_reasons.join("; ")}>fallback: {c.fallback_reasons[0]}</div>}
          </div>
        )}
      </aside>
      <main className="min-w-0 flex-1 px-8 py-6">
        <h1 className="mb-5 text-xl font-semibold tracking-tight">{PAGES[page].label}</h1>
        <Page />
      </main>
    </div>
  );
}
