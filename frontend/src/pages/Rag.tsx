import { api } from "../api";
import { HBars } from "../components/charts";
import { Card, Empty, ErrorBox, KpiStrip, PanelSkeleton, SectionTitle, SourceTag, Stat, useLoad } from "../components/ui";
import { ACCENT, WARN, num, pct } from "../theme";

const STATUS_ORDER = ["PUBLICLY_REPORTED", "OFFICIAL_FILING", "MOCK_SYNTHETIC", "PENDING_RETRIEVAL", "NOT_APPLICABLE", "UNKNOWN"];
const STATUS_WORD: Record<string, string> = {
  PUBLICLY_REPORTED: "Public source", OFFICIAL_FILING: "Official filing", MOCK_SYNTHETIC: "Made-up demo data",
  PENDING_RETRIEVAL: "Not yet verified", NOT_APPLICABLE: "Not applicable", UNKNOWN: "Unknown",
};

export default function Rag() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const r = m.data?.rag;
  const s = b.data?.summary;
  const sim = m.data ? m.data.overview.simulated_requests > 0 : undefined;
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} onRetry={m.reload} what="Couldn't load the numbers" />
      {!m.data && !m.error && <PanelSkeleton height={60} />}
      {r && r.retrieval_requests > 0 ? (
        <>
          <SectionTitle right={<SourceTag source="server" simulated={sim} />}>This server</SectionTitle>
          <KpiStrip cols={3}>
            <Stat label="Requests that searched documents" value={pct(r.retrieval_rate)} hint={`${r.retrieval_requests} requests`} />
            <Stat label="Avg match score of cited passages" value={num(r.avg_relevance)} help="0 to 1. Combines meaning-based search, keyword search (BM25) and exact id matches." />
            <Stat label="Distinct documents cited" value={r.top_documents.length} />
          </KpiStrip>
          <div className="grid gap-4 xl:grid-cols-2">
            <Card title="Most-cited documents"><HBars labelWidth={110} data={r.top_documents.map(([d, n]) => ({ name: d, value: n, color: ACCENT }))} /></Card>
            <Card title="Citations by source type" subtitle="Every answer that uses made-up demo data says so.">
              <HBars labelWidth={130} data={Object.entries(r.citation_data_status).sort((a, z) => STATUS_ORDER.indexOf(a[0]) - STATUS_ORDER.indexOf(z[0]))
                .map(([k, v]) => ({ name: STATUS_WORD[k] ?? k, value: v, color: k === "MOCK_SYNTHETIC" ? WARN : ACCENT }))} />
            </Card>
          </div>
        </>
      ) : m.data ? <Card><Empty action={{ label: "Ask a document question", href: `#playground?q=${encodeURIComponent("What does the SpectoV privacy policy say about data retention?")}` }} icon="doc">No document searches on this server yet.</Empty></Card> : null}

      {s && (
        <>
          <SectionTitle right={<SourceTag source="test" simulated={b.data!.meta.simulated} />}>On the test set</SectionTitle>
          <Card title="When documents were searched" subtitle="The fixed pipeline searches documents for every question; NeuroRoute only when the question needs them." pad={false}>
            <KpiStrip cols={4}>
              <Stat label="Fixed: searched" value={pct(s.fixed.retrieval_rate)} hint="of all questions" />
              <Stat label="NeuroRoute: searched" value={pct(s.adaptive.retrieval_rate)} hint="of all questions" />
              <Stat label="Fixed: found the right document" value={pct(s.fixed.rag_retrieval_accuracy)} />
              <Stat label="NeuroRoute: found the right document" value={pct(s.adaptive.rag_retrieval_accuracy)} hint="on document questions" />
            </KpiStrip>
          </Card>
        </>
      )}
    </div>
  );
}
