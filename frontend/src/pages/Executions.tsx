import { useState } from "react";
import { api } from "../api";
import QueryDetail from "../components/QueryDetail";
import { Card, Empty, ErrorBox, StatusPill, Table, useLoad } from "../components/ui";
import { ms, usd } from "../theme";

export default function Executions() {
  const list = useLoad(() => api.traces(200));
  const [sel, setSel] = useState<string | null>(null);
  const detail = useLoad(() => (sel ? api.trace(sel) : Promise.resolve(null)), [sel]);
  const rows = list.data ?? [];
  return (
    <div className="space-y-4">
      <ErrorBox error={list.error} onRetry={list.reload} what="Couldn't load the history" />
      <Card title="Questions" subtitle="Click a row (or press Enter on it) to see exactly how it was answered."
        right={<button onClick={list.reload} className="rounded border border-line px-2 py-1 text-xs">Refresh</button>}>
        {rows.length ? <Table head={["time", "question", "how", "result", "sure", "difficulty", "cost", "time taken", "passed up"]}
          onRow={(i) => setSel(rows[i].request_id)}
          rows={rows.map((t) => [new Date(t.created_at).toLocaleTimeString(), <span className={`block max-w-md truncate ${sel === t.request_id ? "font-semibold" : ""}`} title={t.query}>{t.query}</span>,
            t.mode === "adaptive" ? "smart" : "largest", <StatusPill status={t.status} />, t.confidence != null ? `${Math.round(t.confidence * 100)}%` : "–", t.complexity != null ? `${Math.round(t.complexity * 100)}/100` : "–", usd(t.cost_usd, 6), ms(t.latency_ms), t.escalations])} />
          : list.data ? <Empty action={{ label: "Ask a question", href: "#playground" }}>No questions yet.</Empty> : null}
      </Card>
      <ErrorBox error={detail.error} what="Couldn't open that question" />
      {detail.data && <QueryDetail r={detail.data} />}
    </div>
  );
}
