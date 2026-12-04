import { api } from "../api";
import { HBars } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, Stat, useLoad } from "../components/ui";
import { SERIES, num, pct } from "../theme";

const STATUS_ORDER = ["PUBLICLY_REPORTED", "OFFICIAL_FILING", "MOCK_SYNTHETIC", "NOT_APPLICABLE", "UNKNOWN"];

export default function Rag() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const r = m.data?.rag;
  const s = b.data?.summary;
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} />
      {s && (
        <Card title="Benchmark: retrieval decisions" right={<Badge tone={b.data!.meta.simulated ? "sim" : "real"}>{b.data!.meta.simulated ? "SIMULATED" : "real"}</Badge>}
          subtitle="The fixed pipeline always retrieves; NeuroRoute retrieves only when the question needs documents.">
          <div className="grid gap-3 md:grid-cols-4">
            <Stat label="A: retrieval ran" value={pct(s.fixed.retrieval_rate)} />
            <Stat label="B: retrieval ran" value={pct(s.adaptive.retrieval_rate)} />
            <Stat label="B: right document found" value={pct(s.adaptive.rag_retrieval_accuracy)} hint="when retrieval ran on a document question" />
            <Stat label="A: right document found" value={pct(s.fixed.rag_retrieval_accuracy)} />
          </div>
        </Card>
      )}
      {r && r.retrieval_requests > 0 ? (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <Stat label="live retrieval rate" value={pct(r.retrieval_rate)} hint={`${r.retrieval_requests} requests used retrieval`} />
            <Stat label="avg relevance of cited chunks" value={num(r.avg_relevance)} hint="hybrid score: dense + BM25 + exact-ID boost" />
            <Stat label="distinct documents cited" value={r.top_documents.length} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Most-cited documents"><HBars data={r.top_documents.map(([d, n]) => ({ name: d, value: n, color: SERIES[0] }))} /></Card>
            <Card title="Citations by data status" subtitle="MOCK_SYNTHETIC sources are flagged in every answer that uses them">
              <HBars data={Object.entries(r.citation_data_status).sort((a, b) => STATUS_ORDER.indexOf(a[0]) - STATUS_ORDER.indexOf(b[0]))
                .map(([k, v]) => ({ name: k, value: v, color: k === "MOCK_SYNTHETIC" ? SERIES[1] : SERIES[0] }))} />
            </Card>
          </div>
        </>
      ) : <Card><Empty>No live retrieval yet. Ask a document question in the Playground.</Empty></Card>}
    </div>
  );
}
