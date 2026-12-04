import { useState } from "react";
import { api } from "../api";
import QueryDetail from "../components/QueryDetail";
import { Card, ErrorBox } from "../components/ui";
import type { QueryResponse } from "../types";

const EXAMPLES = [
  "What is 18% of 4,250?",
  "What products does SpectoV offer?",
  "Compare FY 2024-25 and FY 2025-26 revenue growth and explain the drivers.",
  "What does the SpectoV privacy policy say about data retention?",
  "Which category does VentureXR fall under?",
  "Write a Python function is_palindrome(s) that ignores case and spaces, and test it.",
  "Show recent customer complaints and their categories.",
];

export default function Playground() {
  const [query, setQuery] = useState(EXAMPLES[2]);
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
      <Card title="Ask NeuroRoute" subtitle="Each question gets its own execution graph. Compare the adaptive route with the fixed pipeline on the same question.">
        <textarea value={query} onChange={(e) => setQuery(e.target.value)} rows={3}
          className="w-full rounded-lg border border-line p-3 text-sm outline-none focus:border-s1" />
        <div className="mt-2 flex flex-wrap gap-1.5">
          {EXAMPLES.map((q) => <button key={q} onClick={() => setQuery(q)} className="rounded-full border border-line bg-stone-50 px-2.5 py-1 text-[11px] text-ink2 hover:bg-stone-100">{q.length > 48 ? q.slice(0, 48) + "…" : q}</button>)}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3 text-xs">
          <div className="inline-flex overflow-hidden rounded-lg border border-line">
            {(["adaptive", "fixed"] as const).map((m) => (
              <button key={m} onClick={() => setMode(m)} className={`px-3 py-1.5 ${mode === m ? "bg-ink text-white" : "bg-white text-ink"}`}>
                {m === "adaptive" ? "B: NeuroRoute" : "A: fixed pipeline"}
              </button>
            ))}
          </div>
          <label className="flex items-center gap-1.5 text-ink2">max USD
            <input value={maxUsd} onChange={(e) => setMaxUsd(e.target.value)} placeholder="default" className="w-24 rounded border border-line px-2 py-1" />
          </label>
          <button onClick={run} disabled={busy || !query.trim()} className="ml-auto rounded-lg bg-s1 px-4 py-2 font-semibold text-white disabled:opacity-50">
            {busy ? "Running…" : "Run"}
          </button>
        </div>
      </Card>
      <ErrorBox error={error} />
      {res && <QueryDetail r={res} />}
    </div>
  );
}
