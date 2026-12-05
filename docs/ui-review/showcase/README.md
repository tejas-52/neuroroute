# NeuroRoute showcase (`#/showcase`)

A full-screen page for demos and judges, built on the NeuroRoute live page (`#/neuroroute`) and the same showcase API.
It hides the HR sidebar and top bar and has its own bar (Live, Judge mode, Escalation spotlight, full screen, exit).

| Part | What it shows | Source |
|---|---|---|
| Stage | Request card → NeuroRoute core (stage ring + complexity dial with the S/M/L tier thresholds) → model cards (the chosen one lights up, particles travel the beam) → confidence gauge (accept / escalate lines) → answer. Escalations draw an arrow between models. | Recorded trace of the request (replay) |
| Counters | Requests routed, share answered without the Large model, saved vs fixed (estimated), saved (measured pairs), average time, confidence, escalation rate | `/overview` |
| Money saved | Estimated total saved, and a **projection** at 10,000 requests/day × 30 days (labelled as a projection) | `/overview` |
| Race | The same question through NeuroRoute and the fixed pipeline; cost and time tick at the recorded pace, sped up | Pair of recorded runs |
| Judge mode | Easy → Medium → Hard script, each run both ways; the next starts when the replay ends | `/run` with `compare_fixed` |
| Escalation spotlight | Newest escalated request, replayed in slow motion | `/requests?escalated=true` |
| Leaderboard | Donut by final answers / calls / cost share, plus avg confidence and time per model | `/overview.leaderboard` |
| Heatmap | HR feature × complexity (simple/moderate/complex), avg score, share answered by Large | `/overview.heatmap` |
| Drive it yourself | Question + cost cap + **time cap** sliders; moving a slider re-runs the question and re-routes | `/run` (`max_usd`, `max_ms`) |
| Benchmark evidence | Newest benchmark run: a real-model run (`make real`) wins over simulated ones; until then it is marked simulated and shows the command | `/evidence` |
| History | Every AI request (up to 500 loaded), search + filters, new rows slide in, click to replay | `/requests` |

Honesty rules kept: estimated and measured savings are never mixed; simulated models are labelled; one race is called an example, not a benchmark.
Reduced motion: no particles or pulses, replays jump to the final state, the race shows the end result.

## Time cap (new engine behaviour)
`budget.max_ms` used to count only wall time, which is ~0 with simulated models. Now:
- `BudgetTracker` also charges each model call's reported time, and `remaining()["ms"]` uses the larger of wall time and charged model time.
- `can_afford(..., est_ms=)` refuses a step whose expected time would eat into the reserve.
- The planner prices a plan's time from `config/routing.yaml` `estimates.latency_ms` (planning estimates, close to the simulator; replace with measured medians after `make real`) and drops the check, then downgrades the model, exactly as it does for cost. Escalation checks the time budget too.
Default budget is 60 s, so requests without a time cap behave as before.

## Real numbers
On a laptop with `NEBIUS_API_KEY` in `.env`: `make real`. The evidence panel switches to the real run after a server restart.
Live runs are real automatically when the server itself runs with a working key (the "Simulated models" badge disappears).
