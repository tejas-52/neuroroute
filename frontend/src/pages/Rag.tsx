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
      <ErrorBox error={m.error} onRetry={m.reload} what="Couldn't load the numbers" />
      {s && (
        <Card title="Test set: when documents were searched" right={<Badge tone={b.data!.meta.simulated ? "sim" : "real"}>{b.data!.meta.simulated ? "SIMULATED" : "real"}</Badge>}
          subtitle="The fixed pipeline searches documents for every question; NeuroRoute only when the question needs them.">
          <div className="grid gap-3 md:grid-cols-4">
            <Stat label="Fixed pipeline: searched" value={pct(s.fixed.retrieval_rate)} hint="of all questions" />
            <Stat label="NeuroRoute: searched" value={pct(s.adaptive.retrieval_rate)} hint="of all questions" />
            <Stat label="Fixed pipeline: found the right document" value={pct(s.fixed.rag_retrieval_accuracy)} />
            <Stat label="NeuroRoute: found the right document" value={pct(s.adaptive.rag_retrieval_accuracy)} hint="on document questions" />
          </div>
        </Card>
      )}
      {r && r.retrieval_requests > 0 ? (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <Stat label="Questions that searched documents" value={pct(r.retrieval_rate)} hint={`${r.retrieval_requests} questions`} />
            <Stat label="Average match score of cited passages" value={num(r.avg_relevance)} help="0 to 1. Combines meaning-based search, keyword search (BM25) and exact ID matches." />
            <Stat label="Different documents cited" value={r.top_documents.length} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Most-cited documents"><HBars data={r.top_documents.map(([d, n]) => ({ name: d, value: n, color: SERIES[0] }))} /></Card>
            <Card title="Citations by source type" subtitle="MOCK_SYNTHETIC means made-up demo data; every answer that uses it says so.">
              <HBars data={Object.entries(r.citation_data_status).sort((a, b) => STATUS_ORDER.indexOf(a[0]) - STATUS_ORDER.indexOf(b[0]))
                .map(([k, v]) => ({ name: k, value: v, color: k === "MOCK_SYNTHETIC" ? SERIES[1] : SERIES[0] }))} />
            </Card>
          </div>
        </>
      ) : m.data ? <Card><Empty action={{ label: "Ask a document question", href: "#playground" }}>No document searches on this server yet. Try “What does the SpectoV privacy policy say about data retention?”</Empty></Card> : null}
    </div>
  );
}
