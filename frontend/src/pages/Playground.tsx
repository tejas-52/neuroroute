import { useState } from "react";
import { api } from "../api";
import QueryDetail from "../components/QueryDetail";
import { Card, ErrorBox, Thinking } from "../components/ui";
import type { QueryResponse } from "../types";

const EXAMPLES: string[] = [
  "What is 18% of 4,250?",
  "What products does SpectoV offer?",
  "Compare FY 2024-25 and FY 2025-26 revenue growth and explain the drivers.",
  "What does the SpectoV privacy policy say about data retention?",
  "Which category does VentureXR fall under?",
  "Write a Python function is_palindrome(s) that ignores case and spaces, and test it.",
  "Show recent customer complaints and their categories.",
];

export default function Playground() {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"adaptive" | "fixed">("adaptive");
  const [maxUsd, setMaxUsd] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<QueryResponse | null>(null);

  async function run() {
    setBusy(true); setError(null);
    try {
      setRes(await api.query({ query, mode, budget: maxUsd ? { max_usd: Number(maxUsd) } : undefined }));
    } catch (e) { setError(String((e as Error).message)); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-4">
      <Card title="Your question" subtitle="Questions can be general, maths, code, or about the demo company SpectoV (its products, numbers and policies).">
        <label htmlFor="pg-q" className="sr-only">Your question</label>
        <textarea id="pg-q" value={query} onChange={(e) => setQuery(e.target.value)} rows={3}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run(); }}
          placeholder="e.g. Compare FY 2024-25 and FY 2025-26 revenue growth and explain the drivers."
          className="w-full rounded-lg border border-line p-3 text-sm outline-none focus:border-s1" />
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-ink2">Try:</span>
          {EXAMPLES.map((q) => <button key={q} title={q} onClick={() => setQuery(q)} className="rounded-full border border-line bg-stone-50 px-2.5 py-1 text-[11px] text-ink hover:border-s1 hover:bg-white">{q.length > 60 ? q.slice(0, 60) + "…" : q}</button>)}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3 text-xs">
          <div className="inline-flex overflow-hidden rounded-lg border border-line" role="radiogroup" aria-label="How to answer">
            {(["adaptive", "fixed"] as const).map((m) => (
              <button key={m} role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
                title={m === "adaptive" ? "Pick the cheapest model that can answer, check it, escalate if needed" : "Always use the largest model plus a checker, for comparison"}
                className={`px-3 py-1.5 ${mode === m ? "bg-ink text-white" : "bg-white text-ink"}`}>
                {m === "adaptive" ? "Smart routing (NeuroRoute)" : "Always largest model (for comparison)"}
              </button>
            ))}
          </div>
          <label className="flex items-center gap-1.5 text-ink2" title="Optional. NeuroRoute stops before spending more than this on one question.">Spending cap $
            <input value={maxUsd} onChange={(e) => setMaxUsd(e.target.value.replace(/[^0-9.]/g, ""))} inputMode="decimal" placeholder="none" className="w-24 rounded border border-line px-2 py-1" />
          </label>
          <button onClick={run} disabled={busy || !query.trim()} className="ml-auto rounded-lg bg-s1 px-4 py-2 font-semibold text-white disabled:opacity-50">
            {busy ? "Answering…" : "Ask"}
          </button>
        </div>
      </Card>
      <ErrorBox error={error} what="Couldn't answer that" onRetry={run} />
      {busy && <Thinking />}
      {!res && !busy && !error && (
        <div className="rounded-xl border border-dashed border-line px-6 py-10 text-center text-sm text-ink2">
          Ask a question to see the answer, which model NeuroRoute picked and why, the data it used, what it cost, and how sure it is.
          <div className="mt-1 text-xs">Tip: press Ctrl+Enter to ask.</div>
        </div>
      )}
      {res && !busy && <QueryDetail r={res} />}
    </div>
  );
}
