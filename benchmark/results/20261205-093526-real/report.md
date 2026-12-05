# NeuroRoute benchmark report

> Real models (Nebius). Costs are computed from token usage and the prices in config/models.yaml.

Run `20261205-093526-real` · split **test** (241 questions, never used for training or tuning) ·
provider mode **real** · 379.9s · total spend $1.8919.

## Headline: B (NeuroRoute) vs A (fixed pipeline)

- **Cost:** -61.0% per question (paired difference $-0.003442, 95% CI $-0.003852 to $-0.003039).
- **Task success:** -2.1 points (95% CI -7.5 to +3.3).
- **Accuracy:** -2.1 points (95% CI -7.9 to +3.3).
- **Latency:** p50 -56.2%, p95 -37.9%.
- **Tokens:** -17.9% per question.

Intervals come from a paired bootstrap over questions (2,000 resamples). An interval that contains 0 means
the difference is not distinguishable from noise on this sample.

## All variants

| metric | A: fixed pipeline | B: NeuroRoute (tuned) |
|---|---|---|
| task success (correct + flags synthetic data + cites evidence) | 63.1% | 61.0% |
| answer accuracy | 67.2% | 65.1% |
| avg cost / question (USD) | $0.005646 | $0.002204 |
| avg tokens / question | 2,562 | 2,104 |
| p50 latency (ms) | 5,479 | 2,402 |
| p95 latency (ms) | 23,602 | 14,655 |
| model calls / question | 1.98 | 2.15 |
| escalation rate | 0.0% | 27.8% |
| unnecessary escalations (first answer was already right) | 0.0% | 49.3% |
| first model matches benchmark tier | 21.2% | 50.2% |
| first model below benchmark tier | 0.0% | 28.6% |
| first model above benchmark tier | 78.8% | 21.2% |
| confidence ECE (lower is better) | 0.118 | 0.167 |
| Brier score | 0.209 | 0.247 |
| retrieval ran | 100.0% | 87.6% |
| RAG hit rate (right document retrieved, when retrieval ran) | 97.5% | 97.4% |



![cost vs success](charts/pareto_cost_vs_success.png)
![cost](charts/cost.png)
![latency](charts/latency.png)

## By complexity tier

| tier | n | A accuracy | B accuracy | A cost | B cost |
|---|---|---|---|---|---|
| 1 | 105 | 72.4% | 75.2% | $0.004278 | $0.001090 |
| 2 | 85 | 75.3% | 70.6% | $0.005924 | $0.002046 |
| 3 | 25 | 40.0% | 32.0% | $0.006360 | $0.003215 |
| 4 | 26 | 46.2% | 38.5% | $0.009576 | $0.006252 |

![accuracy by tier](charts/accuracy_by_tier.png)

## By question type

| question type | n | A success | B success | B cost vs A |
|---|---|---|---|---|
| complex_multi_step | 19 | 21.1% | 15.8% | 0.69× |
| document_retrieval | 27 | 55.6% | 51.9% | 0.15× |
| general_coding | 4 | 0.0% | 100.0% | 0.02× |
| general_factual | 3 | 0.0% | 100.0% | 0.02× |
| general_math | 14 | 85.7% | 100.0% | 0.26× |
| general_reasoning | 6 | 0.0% | 83.3% | 0.33× |
| general_summarization | 2 | 0.0% | 100.0% | 0.02× |
| multi_table_reasoning | 36 | 47.2% | 38.9% | 0.39× |
| numerical_reasoning | 29 | 86.2% | 79.3% | 0.49× |
| seed | 7 | 100.0% | 57.1% | 0.14× |
| simple_factual_retrieval | 40 | 85.0% | 75.0% | 0.35× |
| source_verification | 14 | 64.3% | 57.1% | 0.19× |
| temporal_reasoning | 21 | 57.1% | 42.9% | 0.45× |
| unanswerable | 19 | 89.5% | 73.7% | 0.40× |

Question types where B is more than 2 points below A: complex_multi_step, document_retrieval, multi_table_reasoning, numerical_reasoning, seed, simple_factual_retrieval, source_verification, temporal_reasoning, unanswerable.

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
