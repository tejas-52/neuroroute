import { api } from "../api";
import { GroupedBars, HBars, StackedShare } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, Stat, Table, useLoad } from "../components/ui";
import { ROLE_COLOR, ROLE_LABEL, ROLE_ORDER, SERIES, VARIANT_LABEL, pct } from "../theme";

export default function Routing() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const r = m.data?.routing;
  const roles = ROLE_ORDER.filter((k) => r && ((r.selected_role[k] ?? 0) + (r.final_role[k] ?? 0)) > 0);
  const variants = b.data ? Object.keys(b.data.summary) : [];
  const ad = b.data?.summary.adaptive;
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} onRetry={m.reload} what="Couldn't load the numbers" />
      {b.data && ad && (
        <Card title="Which model gave the final answer (test set)" subtitle="NeuroRoute spreads questions across model sizes; the fixed pipeline always uses the largest." right={<Badge tone={b.data.meta.simulated ? "sim" : "real"}>{b.data.meta.simulated ? "SIMULATED" : "real"}</Badge>}>
          <StackedShare data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, ...b.data!.summary[v].final_role_mix }))}
            series={ROLE_ORDER.filter((k) => variants.some((v) => b.data!.summary[v].final_role_mix[k])).map((k) => ({ key: k, label: ROLE_LABEL[k], color: ROLE_COLOR[k] }))} />
          <div className="mt-4 grid gap-3 md:grid-cols-4">
            <Stat label="Picked the right size first" value={pct(ad.routing_accuracy)} help="How often the first model chosen matched the size the question was labelled as needing." />
            <Stat label="Started too small" value={pct(ad.under_provisioned_rate)} hint="a bigger model can still take over" help="The first model was smaller than the label says the question needs." />
            <Stat label="Passed to a bigger model" value={pct(ad.escalation_rate)} help="Escalation rate: the first answer wasn't confident enough, so a bigger model took over." />
            <Stat label="Passed up unnecessarily" value={pct(ad.unnecessary_escalation_rate)} hint="the first answer was already right" />
          </div>
        </Card>
      )}
      {r && Object.keys(r.status).length ? (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="On this server: first model vs final model" subtitle="A gap between the two bars means questions were passed up to a bigger model.">
              <GroupedBars data={roles.map((k) => ({ name: ROLE_LABEL[k], selected: r.selected_role[k] ?? 0, final: r.final_role[k] ?? 0 }))}
                series={[{ key: "selected", label: "first try", color: SERIES[0] }, { key: "final", label: "final answer", color: SERIES[1] }]} />
            </Card>
            <Card title="On this server: data and tools used">
              <HBars data={Object.entries(r.tool_usage).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ name: k, value: v, color: SERIES[0] }))} />
            </Card>
          </div>
          <Card title="On this server: most common step sequences">
            <Table head={["steps", "questions"]} rows={r.top_paths.map(([p, n]) => [<code className="text-[11px]">{p}</code>, n])} />
          </Card>
        </>
      ) : m.data ? <Card><Empty action={{ label: "Ask a question", href: "#playground" }}>No questions asked on this server yet.</Empty></Card> : null}
    </div>
  );
}
