import { useState } from "react";
import { api } from "../api";
import QueryDetail from "../components/QueryDetail";
import { Card, Empty, ErrorBox, StatusPill, Table, useLoad } from "../components/ui";
import { ms, num, usd } from "../theme";

export default function Executions() {
  const list = useLoad(() => api.traces(200));
  const [sel, setSel] = useState<string | null>(null);
  const detail = useLoad(() => (sel ? api.trace(sel) : Promise.resolve(null)), [sel]);
  const rows = list.data ?? [];
  return (
    <div className="space-y-4">
      <ErrorBox error={list.error} />
      <Card title="Requests" subtitle="Every request is stored with its full graph, model calls and tool calls. Click one to inspect it."
        right={<button onClick={list.reload} className="rounded border border-line px-2 py-1 text-xs">Refresh</button>}>
        {rows.length ? <Table head={["time", "query", "mode", "status", "conf.", "complexity", "cost", "latency", "esc."]}
          onRow={(i) => setSel(rows[i].request_id)}
          rows={rows.map((t) => [new Date(t.created_at).toLocaleTimeString(), <span className={`block max-w-md truncate ${sel === t.request_id ? "font-semibold" : ""}`} title={t.query}>{t.query}</span>,
            t.mode, <StatusPill status={t.status} />, num(t.confidence), num(t.complexity), usd(t.cost_usd, 6), ms(t.latency_ms), t.escalations])} />
          : <Empty>No requests yet. Ask something in the Playground.</Empty>}
      </Card>
      <ErrorBox error={detail.error} />
      {detail.data && <QueryDetail r={detail.data} />}
    </div>
  );
}
