import { useMemo, useState } from "react";
import ExecutionGraph, { walkToResponse, type WalkItem } from "../components/ExecutionGraph";
import { Icon, type IconName } from "../components/icons";
import { Card, ErrorBox, PanelSkeleton, SourceTag, useLoad } from "../components/ui";
import { ACTION_LABEL, DATA_NEED_LABEL, ROLE_COLOR, ROLE_LABEL, ROLE_SHORT, usdAuto } from "../theme";

interface Item extends WalkItem { key: string; group: string; title: string }
interface Walkthrough { items: Item[]; thresholds: { high: number | null; low: number | null }; simulated: boolean }

const ICON: Record<string, IconName> = { fact: "info", calc: "calc", code: "code", sql: "db", rag: "doc", multi: "plan" };

async function loadWalk(): Promise<Walkthrough> {
  const r = await fetch("/api/demo/walkthrough");
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export default function HowItWorks() {
  const w = useLoad(loadWalk);
  const [active, setActive] = useState(0);
  const item = w.data?.items[active];
  const resp = useMemo(() => (item ? walkToResponse(item) : null), [item]);
  const groups = w.data ? [...new Set(w.data.items.map((i) => i.group))] : [];

  return (
    <div className="space-y-4">
      <Welcome />

      <Card title="Watch a question get routed"
        subtitle="Six example questions, each run through the real NeuroRoute pipeline when this page loads. Pick one to replay its execution."
        right={w.data && <SourceTag source="replay" simulated={w.data.simulated} />} pad={false}>
        <ErrorBox error={w.error} onRetry={w.reload} what="Couldn't run the examples" />
        {!w.data && !w.error && <div className="p-4"><PanelSkeleton height={260} /></div>}
        {w.data && item && resp && (
          <div>
            <div className="flex flex-wrap gap-x-6 gap-y-2 border-b border-line2 px-4 py-3" role="radiogroup" aria-label="Example questions">
              {groups.map((g) => (
                <div key={g} className="flex min-w-0 flex-wrap items-center gap-1">
                  <span className="mr-1 w-full text-[10px] font-medium uppercase tracking-[0.1em] text-ink3 sm:w-auto">{g}</span>
                  {w.data!.items.map((it, i) => it.group !== g ? null : (
                    <button key={it.key} role="radio" aria-checked={i === active} onClick={() => setActive(i)} title={it.query}
                      className={`flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-left transition-colors ${i === active ? "border-s1/60 bg-s1/[0.08]" : "border-line bg-sunken hover:border-line-hover hover:bg-raised"}`}>
                      <Icon name={ICON[it.key] ?? "dot"} size={13} className={i === active ? "text-s1" : "text-ink3"} />
                      <span className={`text-[12.5px] ${i === active ? "text-ink" : "text-ink2"}`}>{it.title}</span>
                      <span className="inline-flex items-center gap-1 text-[10.5px] text-ink3">
                        {it.final_role && <span className="h-2 w-[3px] rounded-sm" style={{ background: ROLE_COLOR[it.final_role] }} />}
                        {ROLE_SHORT[it.final_role ?? ""] ?? "–"}{it.escalations ? <span className="text-warn">↑</span> : null}
                      </span>
                    </button>
                  ))}
                </div>
              ))}
            </div>
            <div className="min-w-0 space-y-3 p-4">
              <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
                <p className="min-w-0 flex-1 text-[14px] leading-snug text-ink">“{item.query}”</p>
                <a href={`#playground?q=${encodeURIComponent(item.query)}`} className="inline-flex shrink-0 items-center gap-1 text-xs text-s1 hover:underline">Run it yourself with full detail <Icon name="chevron" size={11} /></a>
              </div>
              <Summary item={item} />
              <ExecutionGraph key={item.key} r={resp} limited />
            </div>
          </div>
        )}
      </Card>

      <div className="grid gap-px overflow-hidden rounded-md border border-line bg-line md:grid-cols-3">
        {[
          ["1", "Understand the question", "NeuroRoute classifies the task, rates its difficulty, and works out whether it needs company records, documents, a calculator or code."],
          ["2", "Pick the cheapest fit", "Easy questions go to a small, fast model; hard ones to a large one. Only the data steps that are needed run."],
          ["3", "Check, then escalate if needed", "Independent checks score the answer. If confidence is high it goes out; if not, a checker reviews it or a bigger model takes over, within the budget."],
        ].map(([n, t, d]) => (
          <div key={n} className="bg-panel p-4">
            <div className="flex items-center gap-2 text-[13px] font-medium text-ink"><span className="mono flex h-5 w-5 items-center justify-center rounded border border-line text-[11px] text-ink2">{n}</span>{t}</div>
            <p className="mt-1.5 text-xs leading-relaxed text-ink2">{d}{n === "3" && w.data?.simulated ? " In this demo the models are simulated, so costs and times are illustrative." : ""}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function Summary({ item }: { item: Item }) {
  const saved = item.fixed_estimate_usd ? 1 - item.cost_usd / item.fixed_estimate_usd : null;
  const parts: [string, React.ReactNode][] = [
    ["Needs", DATA_NEED_LABEL[item.data_need ?? ""] ?? item.data_need ?? "–"],
    ["Difficulty", item.complexity != null ? `${Math.round(item.complexity * 100)}/100${item.severity ? ` · ${item.severity}` : ""}` : "–"],
    ["Started with", (ROLE_LABEL[item.selected_role ?? ""] ?? item.selected_role ?? "–")],
    ["Decision", item.decisions.map((d) => `${ACTION_LABEL[d.action] ?? d.action} at ${Math.round(d.confidence * 100)}%`).join(", then ") || "–"],
    ["Cost vs largest model", <>{usdAuto(item.cost_usd)}{saved != null && <span className={saved >= 0 ? "text-good" : "text-crit"}> ({saved >= 0 ? "−" : "+"}{Math.abs(saved * 100).toFixed(Math.abs(saved) > 0.99 ? 1 : 0)}%)</span>}</>],
  ];
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-line bg-line sm:grid-cols-3 xl:grid-cols-5">
      {parts.map(([k, v], i) => (
        // with five items, the last one fills the gap left on 2- and 3-column rows
        <div key={k} className={`bg-panel px-3 py-2 ${parts.length === 5 && i === 4 ? "col-span-2 xl:col-span-1" : ""}`}>
          <dt className="text-[11px] text-ink2">{k}</dt>
          <dd className="num mt-0.5 truncate text-[13px] text-ink" title={typeof v === "string" ? v : undefined}>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

// ---------------------------------------------------------------- what this is, and where to start
function Welcome() {
  const cards: { href: string; icon: IconName; title: string; text: string }[] = [
    { href: "#/ai", icon: "external", title: "SpectoV HR system", text: "The HR product NeuroRoute serves in the background: policy answers, interview summaries, workforce briefings." },
    { href: "#playground", icon: "ask", title: "Ask anything", text: "Any question, with the full execution graph, cost and confidence for each step." },
    { href: "#executions", icon: "list", title: "Executions", text: "Every question this server answered, including HR system ones (their text stays in the HR system), with how it was routed." },
  ];
  return (
    <section aria-labelledby="welcome-h" className="rounded-md border border-line bg-panel">
      <div className="grid gap-4 p-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:items-center">
        <div>
          <h2 id="welcome-h" className="text-[17px] font-semibold tracking-tight text-ink">Large models are slow and expensive. Most questions don't need one.</h2>
          <p className="mt-2 text-[13px] leading-relaxed text-ink2">
            NeuroRoute sends each question to the smallest model that can answer it well, fetches only the company data it needs, and measures how sure it is.
            When it isn't sure, it double-checks or hands the question to a bigger model. The <a href="#benchmark" className="text-s1 hover:underline">Benchmark</a> shows how close it gets to always using the largest model, and at what cost.
          </p>
        </div>
        <div className="grid gap-2 sm:grid-cols-3">
          {cards.map((c) => (
            <a key={c.href} href={c.href} className="group flex flex-col rounded-md border border-line bg-sunken p-3 transition-colors hover:border-line-hover hover:bg-raised">
              <span className="flex items-center gap-2 text-[13px] font-medium text-ink"><Icon name={c.icon} size={14} className="text-s1" />{c.title}
                <Icon name="chevron" size={12} className="ml-auto text-ink3 transition-transform group-hover:translate-x-0.5 group-hover:text-ink" /></span>
              <span className="mt-1.5 text-xs leading-snug text-ink2">{c.text}</span>
            </a>
          ))}
        </div>
      </div>
    </section>
  );
}
