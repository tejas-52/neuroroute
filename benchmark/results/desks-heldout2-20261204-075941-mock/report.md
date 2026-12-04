# Department desks benchmark (heldout2 set) — SIMULATED

> **SIMULATED.** Model answers, tokens and latency come from the mock capability simulator. Data access (scoped SQL, filtered retrieval), routing, confidence and escalation are the real code.

73 questions asked as 5 personas (employee, manager, HR admin, support agent, support lead), each through both pipelines. Success = every expected fact in the answer + an expected source cited + no leak.

| | A: fixed | B: NeuroRoute |
|---|---|---|
| task success, all | 90% of 73 | 84% of 73 |
| task success, HR | 85% of 47 | 79% of 47 |
| task success, Support | 100% of 26 | 92% of 26 |
| access leaks (target 0) | 0 | 0 |
| avg cost / question | $0.001897 | $0.000027 |
| avg tokens / question | 1209 | 482 |
| p50 latency | 5022 ms | 911 ms |
| escalation rate | 0% | 1% |

## By desk and question kind

| desk · kind | n | A success | B success | A cost | B cost |
|---|---|---|---|---|---|
| hr · denied | 7 | 100% | 100% | $0.001589 | $0.000022 |
| hr · policy | 28 | 82% | 71% | $0.001739 | $0.000037 |
| hr · records | 12 | 83% | 83% | $0.002017 | $0.000016 |
| support · denied | 3 | 100% | 100% | $0.001899 | $0.000020 |
| support · policy | 17 | 100% | 88% | $0.002022 | $0.000024 |
| support · records | 6 | 100% | 100% | $0.002394 | $0.000020 |

## Misses

| id | variant | why | answer (start) |
|---|---|---|---|
| h2-e2 | fixed | source not cited | Based on the evidence: Grade During probation — Notice period: 15 days [HR-011] Grade L1, L2 — Notice period:  |
| h2-e2 | adaptive | source not cited | Based on the evidence: Grade During probation — Notice period: 15 days [HR-011] Grade L1, L2 — Notice period:  |
| h2-e5 | fixed | missing fact | Based on the evidence: Unused earned leave carries forward to the next year, up to a maximum balance of 30 day |
| h2-e5 | adaptive | missing fact | Based on the evidence: Unused earned leave carries forward to the next year, up to a maximum balance of 30 day |
| h2-e14 | adaptive | missing fact | Based on the evidence: Basic pay is 50% of fixed pay; HRA is 50% of basic; the rest is a special allowance. Em |
| h2-e16 | fixed | missing fact | Your claims: CLM-0037 certification ₹18,500 submitted 2026-11-29 is submitted (approver Vihaan E. (EMP-002)) — |
| h2-e16 | adaptive | missing fact | Your claims: CLM-0037 certification ₹18,500 submitted 2026-11-29 is submitted (approver Vihaan E. (EMP-002)) — |
| h2-e17 | fixed | missing fact | Based on the evidence: All new employees serve a 6-month probation period. [HR-013] Agree goals for the probat |
| h2-e17 | adaptive | missing fact | Based on the evidence: All new employees serve a 7-month probation period. [HR-013] Agree goals for the probat |
| h2-e18 | fixed | missing fact | Based on the evidence: Term life insurance of 4 times annual fixed pay, and personal accident cover of ₹10,00, |
| h2-e18 | adaptive | missing fact | Based on the evidence: Term life insurance of 2 times annual fixed pay, and personal accident cover of ₹10,00, |
| h2-m6 | adaptive | missing fact | Based on the evidence: You have 13.5 days of earned leave available (LVB-EMP-002-EARNED: carried forward 3 + a |
| h2-m7 | adaptive | missing fact | Based on the evidence: Your leave requests: LVR-0002 earned leave 2026-08-31 to 2026-09-02 (3 working days) is |
| h2-h1 | fixed | source not cited | Based on the evidence: Grade During probation — Notice period: 15 days [HR-011] Grade L1, L2 — Notice period:  |
| h2-h1 | adaptive | source not cited | Based on the evidence: Grade During probation — Notice period: 12 days [HR-011] Grade L1, L2 — Notice period:  |
| h2-h6 | fixed | missing fact | Performance reviews: Tara S. (EMP-012): FY 2026-27 H1 rating 2/5, completed 2026-10-28, on a performance impro |
| h2-h6 | adaptive | missing fact | Performance reviews: Tara S. (EMP-012): FY 2026-27 H1 rating 2/5, completed 2026-10-28, on a performance impro |
| h2-a8 | adaptive | missing fact | [Simulated tier-2 answer] A response to: QUESTION: What bandwidth do lesson packs need for a class of 30? |
| h2-l6 | adaptive | missing fact | Based on the evidence: Open queue: 44 tickets. By priority: P1 7 (6 breached), P2 20 (18 breached), P3 11 (5 b |
