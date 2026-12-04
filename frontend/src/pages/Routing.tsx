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
      <ErrorBox error={m.error} />
      {b.data && ad && (
        <Card title="Which model gave the final answer (benchmark)" right={<Badge tone={b.data.meta.simulated ? "sim" : "real"}>{b.data.meta.simulated ? "SIMULATED" : "real"}</Badge>}>
          <StackedShare data={variants.map((v) => ({ name: VARIANT_LABEL[v] ?? v, ...b.data!.summary[v].final_role_mix }))}
            series={ROLE_ORDER.filter((k) => variants.some((v) => b.data!.summary[v].final_role_mix[k])).map((k) => ({ key: k, label: ROLE_LABEL[k], color: ROLE_COLOR[k] }))} />
          <div className="mt-4 grid gap-3 md:grid-cols-4">
            <Stat label="first model matches tier label" value={pct(ad.routing_accuracy)} />
            <Stat label="started below tier label" value={pct(ad.under_provisioned_rate)} hint="the cascade can still recover these" />
            <Stat label="escalation rate" value={pct(ad.escalation_rate)} />
            <Stat label="unnecessary escalations" value={pct(ad.unnecessary_escalation_rate)} hint="first answer was already right" />
          </div>
        </Card>
      )}
      {r && Object.keys(r.status).length ? (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Live: first model vs final model" subtitle="a gap between the two is escalation at work">
              <GroupedBars data={roles.map((k) => ({ name: ROLE_LABEL[k], selected: r.selected_role[k] ?? 0, final: r.final_role[k] ?? 0 }))}
                series={[{ key: "selected", label: "first model", color: SERIES[0] }, { key: "final", label: "final answer", color: SERIES[1] }]} />
            </Card>
            <Card title="Live: tool and data usage">
              <HBars data={Object.entries(r.tool_usage).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ name: k, value: v, color: SERIES[0] }))} />
            </Card>
          </div>
          <Card title="Live: most common execution paths">
            <Table head={["path", "requests"]} rows={r.top_paths.map(([p, n]) => [<code className="text-[11px]">{p}</code>, n])} />
          </Card>
        </>
      ) : <Card><Empty>No live requests yet.</Empty></Card>}
    </div>
  );
}
