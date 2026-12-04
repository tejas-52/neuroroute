import { useEffect, useState } from "react";
import { api } from "../api";
import QueryDetail from "../components/QueryDetail";
import { Icon } from "../components/icons";
import { Button, Card, ErrorBox, Segmented, Table, Thinking } from "../components/ui";
import { ROLE_LABEL, ms, usdAuto } from "../theme";
import type { QueryResponse } from "../types";

const EXAMPLES: { label: string; q: string }[] = [
  { label: "Percentage", q: "What is 18% of 4,250?" },
  { label: "Products", q: "What products does SpectoV offer?" },
  { label: "Revenue analysis", q: "Compare FY 2024-25 and FY 2025-26 revenue growth and explain the drivers." },
  { label: "Policy lookup", q: "What does the SpectoV privacy policy say about data retention?" },
  { label: "Category", q: "Which category does VentureXR fall under?" },
  { label: "Code + tests", q: "Write a Python function is_palindrome(s) that ignores case and spaces, and test it." },
  { label: "Complaints", q: "Show recent customer complaints and their categories." },
];

const queryFromHash = () => {
  const m = window.location.hash.match(/[?&]q=([^&]*)/);
  return m ? decodeURIComponent(m[1]) : "";
};

export default function Playground() {
  const [query, setQuery] = useState(queryFromHash);
  const [mode, setMode] = useState<"adaptive" | "fixed">("adaptive");
  const [compare, setCompare] = useState(false);
  const [maxUsd, setMaxUsd] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<QueryResponse | null>(null);
  const [other, setOther] = useState<QueryResponse | null>(null);

  useEffect(() => {
    const on = () => { const q = queryFromHash(); if (q) setQuery(q); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  async function run() {
    if (!query.trim()) return;
    setBusy(true); setError(null); setOther(null);
    const budget = maxUsd ? { max_usd: Number(maxUsd) } : undefined;
    try {
      const [a, b] = await Promise.all([
        api.query({ query, mode, budget }),
        compare ? api.query({ query, mode: mode === "adaptive" ? "fixed" : "adaptive", budget }) : Promise.resolve(null),
      ]);
      setRes(a); setOther(b);
    } catch (e) { setError(String((e as Error).message)); } finally { setBusy(false); }
  }

  const pair = res && other ? (res.mode === "adaptive" ? [res, other] : [other, res]) : null;
  return (
    <div className="space-y-4">
      <Card title="Question" subtitle="General knowledge, maths, code, or anything about the demo company SpectoV (products, numbers, policies).">
        <label htmlFor="pg-q" className="sr-only">Your question</label>
        <textarea id="pg-q" value={query} onChange={(e) => setQuery(e.target.value)} rows={3}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run(); }}
          placeholder="e.g. Compare FY 2024-25 and FY 2025-26 revenue growth and explain the drivers."
          className="nr-input w-full resize-y p-3 text-[13.5px] leading-relaxed" />
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-[11px] text-ink3">Examples</span>
          {EXAMPLES.map((x) => (
            <button key={x.q} title={x.q} onClick={() => setQuery(x.q)}
              className="rounded border border-line bg-raised px-2 py-0.5 text-[11px] text-ink2 transition-colors hover:border-[#36424F] hover:text-ink">{x.label}</button>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line2 pt-3 text-xs">
          <Segmented label="Pipeline" value={mode} onChange={setMode} options={[
            { value: "adaptive", label: "NeuroRoute", title: "Pick the cheapest model that can answer, check it, escalate if needed" },
            { value: "fixed", label: "Fixed pipeline", title: "Always the largest model plus a checker, for comparison" },
          ]} />
          <label className="flex cursor-pointer items-center gap-1.5 text-ink2" title="Also run the other pipeline on the same question and compare">
            <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} className="accent-[#4F8CFF]" /> Compare both
          </label>
          <label className="flex items-center gap-1.5 text-ink2" title="Optional. NeuroRoute stops before spending more than this on one question.">Spending cap
            <span className="relative"><span className="absolute left-2 top-1/2 -translate-y-1/2 text-ink3">$</span>
              <input value={maxUsd} onChange={(e) => setMaxUsd(e.target.value.replace(/[^0-9.]/g, ""))} inputMode="decimal" placeholder="none" aria-label="Spending cap in US dollars" className="nr-input h-7 w-24 pl-5 pr-2 text-xs" /></span>
          </label>
          <span className="ml-auto flex items-center gap-2">
            <span className="hidden text-[11px] text-ink3 sm:inline">Ctrl + Enter</span>
            <Button kind="primary" onClick={run} disabled={busy || !query.trim()}>{busy ? "Running…" : <>Run <Icon name="chevron" size={12} /></>}</Button>
          </span>
        </div>
      </Card>
      <ErrorBox error={error} what="Couldn't answer that" onRetry={run} />
      {busy && <Thinking />}
      {!res && !busy && !error && (
        <div className="rounded-md border border-dashed border-line px-6 py-10 text-center text-[13px] text-ink2">
          Run a question to see the answer, the execution graph with every routing decision, what it cost, and how sure NeuroRoute is.
        </div>
      )}
      {pair && !busy && (
        <Card title="Side by side" subtitle="The same question through both pipelines." pad={false}>
          <Table align={[undefined, "r", "r", "r", "r", undefined]} head={["Pipeline", "Cost", "Time", "Confidence", "Model calls", "Answered by"]} rows={pair.map((x) => [
            x.mode === "adaptive" ? <span className="text-s1">NeuroRoute</span> : "Fixed pipeline", usdAuto(x.usage.cost_usd), ms(x.usage.latency_ms),
            x.confidence != null ? `${Math.round(x.confidence * 100)}%` : "–", x.usage.model_calls, ROLE_LABEL[x.routing.final_role ?? ""] ?? x.routing.final_role ?? "–",
          ])} />
        </Card>
      )}
      {res && !busy && <QueryDetail r={res} />}
    </div>
  );
}
