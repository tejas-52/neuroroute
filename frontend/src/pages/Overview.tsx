import { api } from "../api";
import { SeriesLine } from "../components/charts";
import { Badge, Card, Empty, ErrorBox, SimBanner, Stat, Thinking, useLoad } from "../components/ui";
import { ms, num, pct, usd } from "../theme";

/** The headline in one plain sentence, worded from the numbers (including when it's a tie or a loss). */
function Verdict({ cost, pts, lo, hi, speed, slow }: { cost: number; pts: number; lo: number; hi: number; speed: number; slow: number }) {
  const cheaper = cost < 0 ? `${Math.abs(cost).toFixed(0)}% cheaper` : `${cost.toFixed(0)}% more expensive`;
  const faster = `${speed < 0 ? `${Math.abs(speed).toFixed(0)}% faster` : `${speed.toFixed(0)}% slower`} on a typical question`
    + (Math.sign(slow) !== Math.sign(speed) && Math.abs(slow) >= 5 ? ` (though the slowest 5% take ${Math.abs(slow).toFixed(0)}% ${slow > 0 ? "longer" : "less time"})` : "");
  const quality = lo <= 0 && hi >= 0 ? "with no measurable difference in how many questions it gets right"
    : pts > 0 ? `and gets ${pts.toFixed(1)} points more questions right` : `but gets ${Math.abs(pts).toFixed(1)} points fewer questions right`;
  return <p className="mb-4 rounded-lg bg-stone-50 px-4 py-3 text-sm text-ink">In short: compared with always using the largest model, NeuroRoute is <b>{cheaper}</b> and <b>{faster}</b>, {quality}.</p>;
}

export default function Overview() {
  const m = useLoad(api.metrics);
  const b = useLoad(api.benchmark);
  const o = m.data?.overview;
  const cmp = b.data?.comparison;
  const ci = b.data?.paired_bootstrap;
  return (
    <div className="space-y-4">
      <ErrorBox error={m.error} onRetry={m.reload} what="Couldn't load the live numbers" />
      {!b.data && !b.error && <Thinking label="Loading results…" detail="" />}
      {b.data && cmp && ci && (
        <Card title="Test results: NeuroRoute vs always using the largest model"
          subtitle={`${b.data.meta.n_items} test questions the system never saw while being tuned · run ${b.data.meta.run_id}`}
          right={<Badge tone={b.data.meta.simulated ? "sim" : "real"}>{b.data.meta.simulated ? "SIMULATED" : "real models"}</Badge>}>
          <Verdict cost={cmp.cost_change_pct} pts={cmp.task_success_change_pts} lo={ci.task_success_diff[1] * 100} hi={ci.task_success_diff[2] * 100} speed={cmp.p50_latency_change_pct} slow={cmp.p95_latency_change_pct} />
          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4">
            <Stat label="Cost per question" value={`${cmp.cost_change_pct.toFixed(0)}%`} hint={`${usd(b.data.summary.fixed.avg_cost_usd, 6)} → ${usd(b.data.summary.adaptive.avg_cost_usd, 6)}`}
              help="Average spend per question, NeuroRoute compared with always using the largest model. Negative means cheaper." />
            <Stat label="Questions answered correctly" value={`${cmp.task_success_change_pts >= 0 ? "+" : ""}${cmp.task_success_change_pts.toFixed(1)} pts`}
              hint={`likely range ${(ci.task_success_diff[1] * 100).toFixed(1)} to ${(ci.task_success_diff[2] * 100).toFixed(1)} pts`}
              help="Change in the share of questions answered correctly, in percentage points. The likely range is a 95% confidence interval: if it includes 0, the difference could be chance." />
            <Stat label="Typical response time" value={`${cmp.p50_latency_change_pct.toFixed(0)}%`} hint={`slowest 5%: ${cmp.p95_latency_change_pct >= 0 ? "+" : ""}${cmp.p95_latency_change_pct.toFixed(0)}%`}
              help="Change in the median (p50) time to answer. The slowest 5% (p95) shows the worst cases." />
            <Stat label="Text processed per question" value={`${cmp.tokens_change_pct.toFixed(0)}%`} hint={`confidence error ${num(b.data.summary.fixed.ece, 3)} → ${num(b.data.summary.adaptive.ece, 3)}`}
              help="Tokens are the units models are billed by. Confidence error (ECE) measures how far stated confidence is from real accuracy; lower is better." />
          </div>
          <div className="mt-2"><SimBanner simulated={b.data.meta.simulated} what="Benchmark numbers" /></div>
        </Card>
      )}
      {!b.data && !b.error && null}
      {b.error && <Card title="Test results"><Empty>No test results yet. They appear here after the benchmark is run (<code>make bench</code>).</Empty></Card>}

      <h2 className="pt-2 text-sm font-semibold text-ink">Questions asked on this server <span className="font-normal text-ink2">· including the ones you ask in the assistants</span></h2>
      {o && o.total_requests > 0 ? (
        <>
          <SimBanner simulated={o.simulated_requests > 0} what={`${o.simulated_requests} of ${o.total_requests} requests`} />
          <div className="grid gap-3 md:grid-cols-4">
            <Stat label="Questions" value={o.total_requests} hint={`${pct(o.success_rate)} got an answer`} />
            <Stat label="Average cost" value={usd(o.avg_cost_usd, 6)} hint={`total ${usd(o.total_cost_usd, 4)}`} />
            <Stat label="Typical response time" value={ms(o.p50_latency_ms)} hint={`slowest 5%: ${ms(o.p95_latency_ms)}`} help="Median (p50) time to answer; the slowest 5% (p95) shows the worst cases." />
            <Stat label="Passed to a bigger model" value={pct(o.escalation_rate)} hint={`average confidence ${pct(o.avg_confidence, 0)}`} help="Escalation rate: how often the first model wasn't sure enough and a bigger model took over." />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Response time per question"><SeriesLine data={m.data!.series} dataKey="latency_ms" color="#257de0" fmt={(v) => `${v.toFixed(0)}`} label="time (ms)" /></Card>
            <Card title="Cost per question (USD)"><SeriesLine data={m.data!.series} dataKey="cost_usd" color="#f47230" fmt={(v) => v.toFixed(5)} label="cost" /></Card>
          </div>
        </>
      ) : m.data ? <Card><Empty action={{ label: "Ask a question", href: "#playground" }}>No questions asked on this server yet.</Empty></Card> : null}
    </div>
  );
}
