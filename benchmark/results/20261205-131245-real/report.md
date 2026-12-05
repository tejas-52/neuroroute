# NeuroRoute benchmark report

> Real models (Nebius). Costs are computed from token usage and the prices in config/models.yaml.

Run `20261205-131245-real` · split **val** (60 questions, never used for training or tuning) ·
provider mode **real** · 158.4s · total spend $0.5838.

## Headline: B (NeuroRoute) vs A (fixed pipeline)

- **Cost:** -48.2% per question (paired difference $-0.003093, 95% CI $-0.003841 to $-0.002311).
- **Task success:** -6.7 points (95% CI -13.3 to -1.7).
- **Accuracy:** -6.7 points (95% CI -13.3 to -1.7).
- **Latency:** p50 -43.4%, p95 +11.8%.
- **Tokens:** -16.9% per question.

Intervals come from a paired bootstrap over questions (2,000 resamples). An interval that contains 0 means
the difference is not distinguishable from noise on this sample.

## All variants

| metric | A: fixed pipeline | B: NeuroRoute (tuned) |
|---|---|---|
| task success (correct + flags synthetic data + cites evidence) | 75.0% | 68.3% |
| answer accuracy | 80.0% | 73.3% |
| avg cost / question (USD) | $0.006412 | $0.003319 |
| avg tokens / question | 2,896 | 2,407 |
| p50 latency (ms) | 6,187 | 3,504 |
| p95 latency (ms) | 20,239 | 22,625 |
| model calls / question | 1.98 | 2.17 |
| escalation rate | 0.0% | 30.0% |
| unnecessary escalations (first answer was already right) | 0.0% | 50.0% |
| first model matches benchmark tier | 25.0% | 36.7% |
| first model below benchmark tier | 0.0% | 26.7% |
| first model above benchmark tier | 75.0% | 36.7% |
| confidence ECE (lower is better) | 0.221 | 0.144 |
| Brier score | 0.206 | 0.203 |
| retrieval ran | 100.0% | 80.0% |
| RAG hit rate (right document retrieved, when retrieval ran) | 100.0% | 100.0% |



![cost vs success](charts/pareto_cost_vs_success.png)
![cost](charts/cost.png)
![latency](charts/latency.png)

## By complexity tier

| tier | n | A accuracy | B accuracy | A cost | B cost |
|---|---|---|---|---|---|
| 1 | 23 | 78.3% | 73.9% | $0.005439 | $0.002479 |
| 2 | 22 | 90.9% | 77.3% | $0.005680 | $0.002919 |
| 3 | 9 | 77.8% | 77.8% | $0.007614 | $0.003644 |
| 4 | 6 | 50.0% | 50.0% | $0.011017 | $0.007515 |

![accuracy by tier](charts/accuracy_by_tier.png)

## By question type

| question type | n | A success | B success | B cost vs A |
|---|---|---|---|---|
| complex_multi_step | 5 | 0.0% | 0.0% | 0.71× |
| document_retrieval | 7 | 71.4% | 71.4% | 0.46× |
| general_coding | 2 | 100.0% | 100.0% | 0.04× |
| general_factual | 1 | 100.0% | 100.0% | 0.03× |
| general_math | 4 | 100.0% | 100.0% | 0.20× |
| general_reasoning | 3 | 100.0% | 100.0% | 0.34× |
| general_summarization | 1 | 100.0% | 0.0% | 0.17× |
| multi_table_reasoning | 8 | 75.0% | 62.5% | 0.61× |
| numerical_reasoning | 7 | 100.0% | 100.0% | 0.41× |
| seed | 2 | 50.0% | 0.0% | 0.38× |
| simple_factual_retrieval | 7 | 85.7% | 71.4% | 0.36× |
| source_verification | 4 | 50.0% | 50.0% | 0.76× |
| temporal_reasoning | 4 | 50.0% | 50.0% | 0.63× |
| unanswerable | 5 | 100.0% | 100.0% | 0.69× |

Question types where B is more than 2 points below A: general_summarization, multi_table_reasoning, seed, simple_factual_retrieval.

## Routing and confidence

![routing mix](charts/routing_mix.png)
![reliability](charts/reliability.png)

## How to read this honestly

- "Task success" is strict: the answer must be correct, must flag MOCK_SYNTHETIC data when the evidence is
  synthetic, and must cite a correct source record or document.
- The ablations separate what each part adds: *untuned rules* is the hand-set policy with no calibration
  and default thresholds; *learned router* swaps the rule thresholds for the logistic-regression router
  trained on the train split.
- "First model below benchmark tier" counts questions that started on a smaller model than the benchmark's
  tier label suggests. The cascade can still recover them by escalating, so it is not an error rate.
- Rule fixes (entity lookup, SQL-to-RAG fallback, cue words) were made after inspecting errors on the
  train and validation splits. Early development probes used a stratified sample over all splits before
  the split protocol existed, so a small amount of indirect exposure of test questions cannot be ruled out.


## Tuned configuration used

```yaml
none (hand-set rules)
```
