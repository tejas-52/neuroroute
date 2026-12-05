# Demo script (3 minutes) and Q&A prep

Setup before going on stage:

- `make run` with `NEUROROUTE_MODE=real` and the Nebius ids in `.env` (check with `make check-nebius`).
  Without network, set `NEUROROUTE_MODE=mock`: the page then says "demo mode" and costs are estimates.
- Sign in once as `admin@spectov.example` and open **NeuroRoute live** (`/#/neuroroute`).
- Run the "Calculation + policy" preset once beforehand, so "Replay an escalation" has something to replay.
- Keep the fallback video (`docs/img/demo.mp4`, recorded from this script) open in a second tab.

## 0:00 to 0:25: the problem

> "Companies send every AI request to their biggest model, with retrieval and a checker, just in case.
> Most questions don't need it. 'How many leave days do I have?' does not need a 600-billion-parameter
> model. But you can't just use a small model, because when it's wrong, nobody notices."

## 0:25 to 1:10: the idea, shown live

Click the **Simple lookup** preset, tick **Also run the fixed pipeline**, press **Run**.

> "NeuroRoute plans a different execution graph for every request. This one is a lookup in my own
> records: the planner sends it to the smallest model, with the database, no retrieval, no judge.
> Confidence is high, so it stops there."

Point at the comparison: same answer, a fraction of the cost and time.

Click **Replay an escalation**.

> "Here the small model's answer had a weak confidence check: an unsupported number. So NeuroRoute
> escalated to a larger model and had an independent model from another family verify it. It only
> pays for the big model when the check says it has to."

## 1:10 to 1:40: the budget slider

With the "Hard comparison" preset loaded and run, drag **Cost cap per question** to Tight.

> "Budgets are part of the plan. With a tight cap the planner drops the second check and picks a
> cheaper route, and it tells you what it gave up."

## 1:40 to 2:20: the evidence

Click **Benchmark results**.

> "We tested this on 241 held-out questions on real models on Nebius, against the fixed pipeline:
> SQL plus retrieval plus the largest model plus a verifier, every time."

Read the headline row from `docs/03_results.md` (real run). Be exact about what the intervals say.

> "And we report where it loses: p95 latency is higher, because escalated questions run several
> models in a row."

## 2:20 to 2:50: it runs a real product

Switch to the HR dashboard. Open the HR Assistant as `employee@spectov.example`, ask "What is my
salary band?" as an employee who may not see it.

> "This is a full HR platform running on NeuroRoute: 14 modules, 7 roles, isolated organisations.
> The AI answers from the asker's own records only, and it never calculates or approves payroll."

## 2:50 to 3:00: close

> "Same quality, a fraction of the cost, and every decision explained. That's NeuroRoute."

## Questions judges are likely to ask

| Question | Answer |
|---|---|
| Are these numbers real? | The headline is a real-model run on Nebius (date and run id in `docs/03_results.md`). Earlier simulator numbers are kept and labelled SIMULATED. |
| Isn't the router just overfitted to your benchmark? | Fixed split by hash of the question id; training and tuning saw only train and validation. The desks have a held-out set written after the fixes and run once. |
| Why is p95 latency worse? | Escalated questions run models in sequence. That is the trade for the cost saving; the budget includes a time limit (`NR_BUDGET_MS_PER_REQUEST`). |
| How do you know the confidence score means anything? | Platt calibration fitted on train, ECE reported on test. Weak spots are in Limitations: we say where it doesn't separate right from wrong well yet. |
| What stops the small model from being confidently wrong? | Hard checks (SQL result, evidence-backed numbers with units, unit tests for code), an independent verifier from another model family when planned, and answers with no corroborating signal are never accepted outright. |
| Why not LangGraph? | Every request has its own graph shape, with nodes inserted at run time (escalation, verification, SQL→retrieval fallback). A static compiled graph hides that. |
| Data security? | Access is enforced in the data layer per role and organisation, not in the prompt. The assistant cannot see data the asker can't. |
