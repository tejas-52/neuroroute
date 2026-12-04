import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import QueryDetail from "../components/QueryDetail";
import { Icon } from "../components/icons";
import { Button, Card, Empty, ErrorBox, PanelSkeleton, Segmented, SourceTag, StatusPill, Table, useLoad, type SortState } from "../components/ui";
import { ms, usdAuto } from "../theme";
import type { TraceRow } from "../types";

const idFromHash = () => window.location.hash.match(/^#executions\/([^?]+)/)?.[1] ?? null;
// the server stores UTC timestamps without a zone suffix
export const utc = (iso: string) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z");
export const ago = (iso: string) => {
  const s = (Date.now() - utc(iso).getTime()) / 1000;
  return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : utc(iso).toLocaleDateString();
};

export default function Executions() {
  const list = useLoad(() => api.traces(200));
  const [sel, setSel] = useState<string | null>(idFromHash);
  const detail = useLoad(() => (sel ? api.trace(sel) : Promise.resolve(null)), [sel]);
  const [text, setText] = useState("");
  const [mode, setMode] = useState<"all" | "adaptive" | "fixed">("all");
  const [esc, setEsc] = useState<"all" | "yes" | "no">("all");
  const [sort, setSort] = useState<SortState>(null);

  useEffect(() => {
    const on = () => setSel(idFromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const open = (id: string) => { setSel(id); history.replaceState(null, "", `#executions/${id}`); };

  const rows = useMemo(() => {
    let r: TraceRow[] = list.data ?? [];
    if (text) r = r.filter((t) => t.query.toLowerCase().includes(text.toLowerCase()) || t.request_id.startsWith(text));
    if (mode !== "all") r = r.filter((t) => t.mode === mode);
    if (esc !== "all") r = r.filter((t) => (esc === "yes" ? t.escalations > 0 : t.escalations === 0));
    if (sort) {
      const key: ((t: TraceRow) => number | string)[] = [(t) => t.created_at, (t) => t.query, (t) => t.mode, (t) => t.status, (t) => t.confidence ?? -1, (t) => t.complexity ?? -1, (t) => t.cost_usd, (t) => t.latency_ms, (t) => t.escalations];
      const f = key[sort.key];
      r = [...r].sort((a, b) => (f(a) > f(b) ? 1 : f(a) < f(b) ? -1 : 0) * sort.dir);
    }
    return r;
  }, [list.data, text, mode, esc, sort]);
  const simulated = (list.data ?? []).some((t) => t.provider_mode === "mock");

  return (
    <div className="space-y-4">
      <ErrorBox error={list.error} onRetry={list.reload} what="Couldn't load the history" />
      <Card title="Requests" subtitle={list.data ? `${rows.length} of ${list.data.length} shown · newest first unless sorted` : undefined} pad={false}
        right={<><SourceTag source="server" simulated={list.data ? simulated : undefined} /><Button kind="ghost" icon="refresh" onClick={list.reload} title="Refresh">Refresh</Button></>}>
        <div className="flex flex-wrap items-center gap-2 border-b border-line2 px-4 py-2.5">
          <span className="relative min-w-0 flex-1 sm:max-w-xs">
            <Icon name="search" size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink3" />
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter by question or request id" aria-label="Filter requests" className="nr-input h-8 w-full pl-8 pr-2 text-xs" />
          </span>
          <Segmented size="sm" label="Pipeline" value={mode} onChange={setMode} options={[{ value: "all", label: "All" }, { value: "adaptive", label: "NeuroRoute" }, { value: "fixed", label: "Fixed" }]} />
          <Segmented size="sm" label="Escalated" value={esc} onChange={setEsc} options={[{ value: "all", label: "Any" }, { value: "yes", label: "Escalated" }, { value: "no", label: "Not escalated" }]} />
        </div>
        {!list.data && !list.error && <div className="p-4"><PanelSkeleton rows={6} /></div>}
        {list.data && (rows.length ? (
          <Table dense maxHeight={420} sort={sort} onSort={setSort} sortable={[true, true, true, true, true, true, true, true, true]}
            align={[undefined, undefined, undefined, undefined, "r", "r", "r", "r", "r"]}
            head={["Time", "Question", "Pipeline", "Result", "Confidence", "Difficulty", "Cost", "Latency", "Esc."]}
            selected={rows.findIndex((t) => t.request_id === sel)}
            onRow={(i) => open(rows[i].request_id)}
            rows={rows.map((t) => [
              <span className="whitespace-nowrap text-ink2" title={utc(t.created_at).toLocaleString()}>{ago(t.created_at)}</span>,
              <span className="block max-w-[22rem] truncate" title={t.query}>{t.query}</span>,
              t.mode === "adaptive" ? <span className="text-s1">NeuroRoute</span> : <span className="text-ink2">Fixed</span>,
              <StatusPill status={t.status} />, t.confidence != null ? `${Math.round(t.confidence * 100)}%` : "–", t.complexity != null ? `${Math.round(t.complexity * 100)}` : "–",
              usdAuto(t.cost_usd), ms(t.latency_ms), t.escalations ? <span className="text-warn">{t.escalations}</span> : <span className="text-ink3">0</span>,
            ])} />
        ) : list.data.length ? <Empty icon="search">No requests match these filters.</Empty>
          : <Empty action={{ label: "Ask a question", href: "#playground" }} icon="list">No questions yet. Every question asked here or in the assistants appears in this list.</Empty>)}
      </Card>
      <ErrorBox error={detail.error} what="Couldn't open that request" />
      {sel && detail.loading && !detail.data && <PanelSkeleton height={240} />}
      {detail.data && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink2">
            <span>Request</span><span className="mono text-ink">{detail.data.request_id}</span><span>·</span><span>{utc(detail.data.created_at).toLocaleString()}</span>
            <a className="ml-auto inline-flex items-center gap-1 text-s1 hover:underline" href={`#playground?q=${encodeURIComponent(detail.data.query)}`}>Run again in Ask anything <Icon name="chevron" size={11} /></a>
          </div>
          <QueryDetail r={detail.data} />
        </div>
      )}
    </div>
  );
}
