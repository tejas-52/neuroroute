# NeuroRoute benchmark report

> Real models (Nebius). Costs are computed from token usage and the prices in config/models.yaml.

Run `20261205-090830-real` · split **test** (241 questions, never used for training or tuning) ·
provider mode **real** · 291.2s · total spend $1.6217.

## Headline: B (NeuroRoute) vs A (fixed pipeline)

- **Cost:** -77.8% per question (paired difference $-0.004283, 95% CI $-0.004716 to $-0.003886).
- **Task success:** -11.6 points (95% CI -17.4 to -5.4).
- **Accuracy:** -12.9 points (95% CI -18.3 to -6.6).
- **Latency:** p50 -55.0%, p95 -41.2%.
- **Tokens:** -44.6% per question.

Intervals come from a paired bootstrap over questions (2,000 resamples). An interval that contains 0 means
the difference is not distinguishable from noise on this sample.

## All variants

| metric | A: fixed pipeline | B: NeuroRoute (tuned) |
|---|---|---|
| task success (correct + flags synthetic data + cites evidence) | 63.5% | 51.9% |
| answer accuracy | 68.0% | 55.2% |
| avg cost / question (USD) | $0.005506 | $0.001223 |
| avg tokens / question | 2,505 | 1,387 |
| p50 latency (ms) | 4,480 | 2,017 |
| p95 latency (ms) | 15,663 | 9,215 |
| model calls / question | 1.99 | 2.22 |
| escalation rate | 0.0% | 32.4% |
| unnecessary escalations (first answer was already right) | 0.0% | 43.6% |
| first model matches benchmark tier | 21.2% | 49.0% |
| first model below benchmark tier | 0.0% | 46.5% |
| first model above benchmark tier | 78.8% | 4.6% |
| confidence ECE (lower is better) | 0.120 | 0.295 |
| Brier score | 0.218 | 0.317 |
| retrieval ran | 100.0% | 41.9% |
| RAG hit rate (right document retrieved, when retrieval ran) | 97.5% | 98.4% |



![cost vs success](charts/pareto_cost_vs_success.png)
![cost](charts/cost.png)
![latency](charts/latency.png)

## By complexity tier

| tier | n | A accuracy | B accuracy | A cost | B cost |
|---|---|---|---|---|---|
| 1 | 105 | 73.3% | 66.7% | $0.004281 | $0.000653 |
| 2 | 85 | 76.5% | 63.5% | $0.005849 | $0.001016 |
| 3 | 25 | 36.0% | 16.0% | $0.006657 | $0.002331 |
| 4 | 26 | 50.0% | 19.2% | $0.008228 | $0.003135 |

![accuracy by tier](charts/accuracy_by_tier.png)

## By question type

| question type | n | A success | B success | B cost vs A |
|---|---|---|---|---|
| complex_multi_step | 19 | 21.1% | 0.0% | 0.40× |
| document_retrieval | 27 | 63.0% | 48.1% | 0.29× |
| general_coding | 4 | 0.0% | 0.0% | 0.03× |
| general_factual | 3 | 0.0% | 100.0% | 0.02× |
| general_math | 14 | 78.6% | 100.0% | 0.28× |
| general_reasoning | 6 | 33.3% | 100.0% | 0.43× |
| general_summarization | 2 | 50.0% | 100.0% | 0.02× |
| multi_table_reasoning | 36 | 47.2% | 22.2% | 0.13× |
| numerical_reasoning | 29 | 86.2% | 72.4% | 0.10× |
| seed | 7 | 85.7% | 71.4% | 0.03× |
| simple_factual_retrieval | 40 | 82.5% | 62.5% | 0.09× |
| source_verification | 14 | 64.3% | 64.3% | 0.18× |
| temporal_reasoning | 21 | 52.4% | 38.1% | 0.45× |
| unanswerable | 19 | 89.5% | 57.9% | 0.15× |

Question types where B is more than 2 points below A: complex_multi_step, document_retrieval, multi_table_reasoning, numerical_reasoning, seed, simple_factual_retrieval, temporal_reasoning, unanswerable.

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
