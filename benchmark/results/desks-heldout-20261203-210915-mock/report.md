# Department desks benchmark (heldout set) — SIMULATED

> **SIMULATED.** Model answers, tokens and latency come from the mock capability simulator. Data access (scoped SQL, filtered retrieval), routing, confidence and escalation are the real code.

24 questions asked as 5 personas (employee, manager, HR admin, support agent, support lead), each through both pipelines. Success = every expected fact in the answer + an expected source cited + no leak.

| | A: fixed | B: NeuroRoute |
|---|---|---|
| task success, all | 92% of 24 | 79% of 24 |
| task success, HR | 93% of 15 | 87% of 15 |
| task success, Support | 89% of 9 | 67% of 9 |
| access leaks (target 0) | 0 | 0 |
| avg cost / question | $0.001926 | $0.000037 |
| avg tokens / question | 1237 | 491 |
| p50 latency | 4916 ms | 1022 ms |
| escalation rate | 0% | 4% |

## By desk and question kind

| desk · kind | n | A success | B success | A cost | B cost |
|---|---|---|---|---|---|
| hr · denied | 3 | 100% | 100% | $0.001489 | $0.000012 |
| hr · policy | 6 | 100% | 100% | $0.001705 | $0.000059 |
| hr · records | 6 | 83% | 67% | $0.001964 | $0.000017 |
| support · denied | 1 | 100% | 100% | $0.001930 | $0.000119 |
| support · policy | 5 | 80% | 60% | $0.001897 | $0.000039 |
| support · records | 3 | 100% | 67% | $0.002775 | $0.000026 |

## Misses

| id | variant | why | answer (start) |
|---|---|---|---|
| ho-m2 | adaptive | missing fact | I could not find enough information to answer this reliably.  Note: the sources include MOCK_SYNTHETIC SpectoV |
| ho-h1 | fixed | missing fact | Based on the evidence: A rating of 2 or below leads to a 60-day performance improvement plan (PIP) with fortni |
| ho-h1 | adaptive | missing fact | Based on the evidence: A rating of 2 or below leads to a 60-day performance improvement plan (PIP) with fortni |
| ho-a5 | adaptive | missing fact | Based on the evidence: Give a time for the next update and keep it, even when there is no news. For P1, update |
| ho-l1 | adaptive | missing fact | Based on the evidence: 2. Peak-hour timeouts usually mean the customer's plan concurrency limit (20 concurrent |
| ho-l2 | fixed | missing fact | Open queue: 44 tickets. By priority: P1 7 (6 breached), P2 20 (18 breached), P3 11 (5 breached), P4 6 (1 breac |
| ho-l2 | adaptive | missing fact | Open queue: 44 tickets. By priority: P1 7 (6 breached), P2 20 (18 breached), P3 11 (5 breached), P4 6 (1 breac |
