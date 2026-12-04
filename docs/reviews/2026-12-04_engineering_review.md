# NeuroRoute: engineering review, top 5 fixes

Reviewed 4 Dec 2026 for the 02SNH-AI-02 judging (4 to 6 Dec). This was a read-only review: no code was changed. Paths are relative to `neuroroute/`. Ranked by impact on correctness, robustness, and how believable the results are to judges.

## 1. The mock benchmark is circular, so the headline gain isn't evidence yet

- `backend/app/evaluation/runner.py:64-65` hands the gold answer to the mock as `reference_answer`, and `models/mock.py:84-85` returns it.
- The mock *verifier* checks the candidate against that same gold answer (`mock.py:97-99`). In mock runs it acts as an oracle with a little noise added, not as a verifier.
- How hard a question is for the mock comes from NeuroRoute's own complexity score (`core/graph_executor.py:238` passes `ctx.cx.score` and `mock.py:114-115` turns it into P(correct)). So the router is graded in a world defined by its own estimate.
- The result: adaptive gets up to 3 draws with an oracle check, while fixed gets one draw with no retry on FAIL (`graph_executor.py:317-318`, `planner.py:245`). That's why "mostly T1" beats "always T3 + verify" on accuracy (85.9% vs 80.9%, `benchmark/results/20261203-211156-mock/report.md`). A judge who reads the code will spot this.

**Fix:** (a) Run `make bench-real --sample 60-100` on Nebius before the demo. At about $0.002 per question it costs only a few dollars, and it's the only number that counts. (b) In mock mode, set P(correct) from the item's labelled `complexity_tier`, not from `cx.score`, and stop passing `reference_answer` into verify calls. (c) Lead with cost at equal quality, and show the mock run only as a test of the control logic.

## 2. The real-model path will probably break on reasoning models, and no test covers it

- Verify calls are capped at `max_tokens=80` (`graph_executor.py:268`). GLM-5.3 and gpt-oss-120b spend tokens on reasoning first, so `content` comes back empty and `nebius.py:101-102` raises "empty answer". Every verify step would then fail.
- `finish_reason == "length"` is recorded but never checked (`nebius.py:118`), so a cut-off answer is scored as if it were complete.
- The verdict only counts when the reply *starts with* `VERDICT: PASS` (`graph_executor.py:271`). Real models often add something in front ("**VERDICT: PASS**", or a preamble), which reads as FAIL, and FAIL caps confidence at 0.45.
- `tests/test_models.py:28` only tests clean `finish_reason: stop` replies.

**Fix:** Give verify at least 512 tokens, or send a low reasoning effort where the model supports it. Fall back to `message.reasoning_content` when `content` is empty. Treat `length` as a failed step that escalates. Parse the verdict with `re.search(r"VERDICT:\s*(PASS|FAIL)")`. Record 3 or 4 real Nebius replies, including one reasoning reply and one truncated reply, and add them as test fixtures.

## 3. Thresholds and calibration fitted on the mock are applied to real models

- `orchestrator.py:63-67` loads `config/tuned/{calibration.json, routing_tuned.yaml, router_model.json}` whenever `nr_use_tuned` is on, whatever the provider mode. `evaluation/train.py:134-135` labels them "SIMULATED (mock models)" but nothing enforces that label.
- The isotonic map turns the *mock's* confidence into the *mock's* accuracy. Applied to real models, it makes the confidence numbers less accurate, and the ECE 0.19 → 0.02 claim doesn't carry over.

**Fix:** Store `provider_mode` in each tuned file and only load it when it matches the current mode. In real mode, use the defaults until the files are refit from rows of the real-model run.

## 4. Two confidence signals pass answers that weren't actually checked

- Code: `tests_passed` is just "exit code 0" (`tools/code_exec.py:58`), even when there are no asserts. `has_tests` is computed on the next line and then ignored. That flag becomes `check_pass = 1.0`, the top-weight signal (weight 3.0), at `graph_executor.py:304`. So code that simply runs counts as verified.
- "Not available" answers: the policy penalty only applies when no evidence came back (`graph_executor.py:295-298`). When evidence was retrieved and the model still says "I could not find enough information", nothing marks it down, so it doesn't escalate. That's the held-out miss `ho-m2` (`benchmark/results/desks-heldout-20261203-210915-mock/report.md`).

**Fix:** Set `check_pass` only when `has_tests` is true, and leave it as `None` otherwise. When `says_unavailable` is true and the evidence is non-empty with good retrieval scores, set `policy = 0.1` so the answer escalates.

## 5. The desks lose on held-out data, and the dev set is overfit

- Dev set: 100% vs 98%. Held-out set: **NeuroRoute 79% vs fixed 92%**, with only 4% escalation (Support 67% vs 89%). Both numbers are in `benchmark/results/desks-heldout-…/report.md`. The held-out set has only 24 questions, so one question moves the score about 4 points.
- That held-out set was already used to guide fixes, so it isn't held out any more.

**Fix:** Write a new held-out set of 60 or more questions, without looking at the engine's answers, and run it once. Apply fix 4 first, since low escalation is the main cause of these misses. If NeuroRoute still trails, present the desks as "same quality at 2% of the cost" only where the numbers back it.

## Also worth noting (smaller)

- The `X-NR-Persona` header is trusted as given (`api/routes_desk.py:40-48`), so anyone can send `EMP-012` and get HR-admin access. That's fine for a demo, but say so on stage, or sign the persona with a demo token.
- `code_exec` runs model-written code with network access (`tools/code_exec.py:44-48`). Only demo it inside the Docker image.
- There's still no git repo. Push to a private GitHub repo before judging so the work has history and a backup.

---

## Status, 4 Dec 2026: all items fixed

| # | Fix | Where |
|---|---|---|
| 1 | Simulator difficulty comes from the item's labelled tier; errors correlate across models and the judge; the judge has realistic, difficulty-dependent accuracy. Headline moved from "+3.3 pts quality" to **parity at −78% cost**. | `models/mock.py`, `config/mock_profiles.yaml`, `evaluation/runner.py` |
| 2 | Verify uses the role's own token limit; reasoning replies (`reasoning_content`) are handled; an empty reply after running out of tokens is retried once with a bigger budget; `finish_reason=length` marks the answer truncated and forces escalation; the verdict is parsed leniently. Recorded-shape fixtures added. Also found and fixed a **loop**: a failing verifier was re-inserted until the 40-node limit (18 verifier calls on one question). | `models/nebius.py`, `core/graph_executor.py`, `tests/test_real_replies.py` |
| 3 | Tuned files live in `config/tuned/<mode>/` and carry their mode; mock-fitted files never load for real models. `make train-real` fits real ones. | `core/planner.py`, `core/orchestrator.py`, `evaluation/train.py` |
| 4 | Code counts as a passed check only with asserts; "not available" despite evidence escalates; numbers must match their unit in the evidence; answers with no corroborating signal are never accepted outright; Platt calibration replaces isotonic (whose flat steps erased the ranking); database lookups behind derived questions are evidence, not answers. | `core/graph_executor.py`, `evaluation/train.py` |
| 5 | New 73-question held-out set, run once: NeuroRoute 84% vs fixed 90% at 1.4% of the cost, 0 leaks. | `benchmark/desks/heldout2.yaml` |
| + | Signed persona tokens (optional, `NR_PERSONA_SECRET`), code sandbox without network (`unshare -rn`, socket guard fallback), local git repo. | `api/routes_desk.py`, `tools/code_exec.py` |

Still open: a real-model run (`make real`, from a machine that reaches Nebius), the SQL template matcher's
precision (it sometimes answers the nearest field, which then passes its own hard check), and pushing the
repo to GitHub.
