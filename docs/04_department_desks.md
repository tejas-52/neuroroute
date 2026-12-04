# NeuroRoute in a company: the People Desk (HR) and the Support Desk

> **All data on the desks is MOCK_SYNTHETIC** (fictional SpectoV records made for this demo; not
> attributed to SpectoVX Assistive Technology Private Limited). Model answers are SIMULATED until a
> run with `--real`. Data access, access control, routing, confidence and escalation are the real code.

The general Playground shows the engine on one question at a time. The desks show it doing a
department's job: each department gets its own knowledge base, records, roles and workflows, and
every question still goes through the same NeuroRoute engine (classify → plan → SQL / retrieval →
smallest capable model → check → escalate only if needed).

![HR desk as an employee: own leave balance from records, a refused salary question, a policy answer from documents](img/desk_hr_employee.png)

## What each desk has

| | People Desk (HR) | Support Desk |
|---|---|---|
| Knowledge base | 20 policies (HR-001..020): leave, holidays, hybrid work, payroll, reimbursement, POSH, reviews, exits, benefits, plus manager guides and HR-only compensation bands and runbook | 16 articles (SUP-001..016): triage, SLA, escalation matrix, troubleshooting per product, billing, accessibility, privacy, macros, incident procedure, plus lead-only CSAT playbook and service credits |
| Records | HR profiles, leave balances, leave requests, claims, performance reviews (tables 17–21) | live queue of 44 tickets with SLA clocks, support plans (tables 22–23), customers, ticket history |
| Personas | Meera R. (employee), Vihaan E. (manager, 9 reports), Tara S. (HR admin) | Aditya K. (agent), Diya K. (lead) |
| Workflows | leave balance, leave requests, approvals waiting, who is on leave, claims, manager/team, grade and probation, salary band, reviews, PIP list, HR overview | my queue (work order), ticket card, SLA breaches and due soon, customer plan and open tickets, queue health and CSAT |

The data is a snapshot taken on 3 Dec 2026 at 15:00 IST, so SLA clocks and leave dates stay consistent.

## How a desk question runs

1. **Who is asking.** The dashboard sends the persona in an `X-NR-Persona` header. This stands in for
   SSO claims; nothing after the API layer reads the header.
2. **Scoped data.** The asker gets an in-memory SQLite copy holding only the rows and columns they may
   read (`app/departments/access.py`). An employee's copy has only their own leave, claims and review;
   a manager's has their direct reports too, but the salary band column is empty for everyone except
   themselves; a support agent's `support_plans` table has no `monthly_fee_inr` column at all. HR
   tables do not exist for support personas and the other way round. No template, and no
   model-written SQL in real mode, can return what is not in the copy. The copy is read-only.
3. **Classification.** Desk cue words (leave, claim, ticket, SLA, …) and every workflow pattern are
   added to the classifier for desk requests, so "Who reports to me?" is a records question and
   "How many days can I carry forward?" is a policy question.
4. **Records.** Reviewed SQL workflows (`app/departments/templates.py`) answer in a deterministic
   sentence that names its record ids. A question can trigger more than one workflow ("Meera's leave
   balance and grade"). If it also asks for advice ("…and what should I check before approving?"),
   the records become context for the model instead of the final answer.
5. **Documents.** Retrieval runs over the desk's index with an access filter applied before ranking.
   If something relevant was withheld, the answer says so ("1 matching document restricted to HR
   only was not searched"). For a named ticket, the query is expanded with that ticket's subject so
   "How do I handle TCK-0401?" finds the crash troubleshooting article.
6. **Model, check, escalate.** Exactly as in the general engine. A refusal ("Access restricted: …")
   is a deterministic answer from the data layer, not a model's choice.
7. **Citations.** Records and documents are cited. A restricted document id that is only *mentioned*
   inside a readable document is removed from the citations.

## Ingestion

`app/departments/ingest.py` reads front matter (`document_id`, `title`, `access`, `version`,
`effective_date`, `owner`, `data_status`), splits on `##` headings so a chunk never mixes two
policy sections, splits long sections on paragraph boundaries (850 characters, 120 overlap), and
turns each Markdown table row into a self-describing line ("Priority P2 — First response: 2
business hours; Target resolution: 1 business day"). Every chunk starts with the document title and
section heading.

The HR admin and the support lead can upload Markdown, text, PDF or Word files (5 MB limit) with an
access level. Uploads get the next id (HR-101, SUP-101, …), are stored under `var/desk_uploads/`, are
re-indexed at once, and can be removed. PDF and Word need the optional packages `pypdf` and
`python-docx`.

## API

| Method | Path | Who |
|---|---|---|
| GET | `/api/desks` | desks, personas, document counts |
| GET | `/api/desks/{hr\|support}/me` | the persona's scope (tables, row counts, columns, reports) and sample workflows |
| POST | `/api/desks/{desk}/ask` | `{"query", "mode"}`; stored as a trace with the desk and persona |
| GET | `/api/desks/{desk}/documents`, `/documents/{id}` | library with access labels; reading a restricted document is 403 |
| POST / DELETE | `/api/desks/{desk}/documents` | upload / remove (HR admin, support lead) |

## Results (SIMULATED)

`python ../scripts/run_desk_benchmark.py [--set heldout] [--real]` from `backend/`. Success means every
expected fact is in the answer, an expected source is cited, and nothing restricted leaks.

| | dev set, 50 questions | | held-out set, 24 questions | |
|---|---|---|---|---|
| | A: fixed | B: NeuroRoute | A: fixed | B: NeuroRoute |
| task success | 98% | 100% | 92% | 79% |
| access leaks | 1 (an id mention, see below) | 0 | 0 | 0 |
| avg cost / question | $0.00197 | $0.00009 | $0.00193 | $0.00004 |
| p50 latency | 4.8 s | 1.1 s | 4.9 s | 1.0 s |

Read these honestly:

- **The dev set was used while building.** Misses on it led to fixes (desk cue words, table
  linearisation, citation filtering, intent overlaps), so 100% there is not a fair score.
- **The held-out set was written afterwards and run once, unchanged.** There NeuroRoute answered 79%
  against 92% for the fixed pipeline, at about 2% of the cost. Of NeuroRoute's 5 misses, 2 were
  simulated model errors that the checks did not catch, 2 were routing misses (a "renew" question
  classified as documents-only; "What is our CSAT target?" matched the CSAT statistics workflow
  instead of the playbook), and 1 had no workflow at all (listing employees on a PIP), which the fixed
  pipeline also missed. The three causes were fixed afterwards; the held-out number above is from
  before those fixes, and a fresh held-out set is needed to measure them.
- **Access control held on both sets for NeuroRoute.** The one fixed-pipeline "leak" on the dev set is
  the id SUP-015 appearing in an answer because a readable billing article says "see SUP-015". No
  restricted content reached any answer. The desk now drops such ids from citations; the answer text
  can still quote the readable article.
- **Fixed is the expensive way to be safe.** It runs SQL, retrieval and the largest model on every
  question. On records questions the deterministic workflow already holds the answer, which is why the
  small model is enough there.

## What this found in the engine

Building the desks exposed a real bug in the core: a failed deterministic check capped the raw
confidence at 0.45, but isotonic calibration was applied after the cap and could lift it back to
0.75, where the answer was accepted after verification. The cap now applies after calibration too
(`core/confidence.py`). On the main benchmark this changed the result from parity to a measurable
gain; see [results](03_results.md).

## Limitations

- Personas are a header, not authentication. Plug the `Principal` into SSO before any real use.
- Workflows are regex intents; unusual phrasings fall back to document retrieval (as two held-out
  misses show). In real mode, guarded text-to-SQL over the scoped copy covers some of that gap.
- The answers' wording in mock mode is extractive (the evidence lines that share the most words with
  the question, the asker's own records first). Real models will write fuller answers and need a
  real-model run to judge.

## Update, 4 Dec 2026: new held-out set

The first held-out set (`benchmark/desks/heldout.yaml`) had been used to guide fixes, so it no longer
counts as held out. A second set, `benchmark/desks/heldout2.yaml` (73 questions over the 5 personas: 47 HR,
26 Support, 10 of them access-denied checks), was written from the source documents and tables only,
after the review fixes, and run once:

| run | A: fixed | B: NeuroRoute | B cost vs A | leaks |
|---|---|---|---|---|
| first run (the held-out result) | 90% | 84% | 1.4% | 0 |
| after two later fixes (no longer held out) | 90% | 85% | 20% | 0 |

NeuroRoute still trails the fixed pipeline on desk questions. Most misses are policy questions where the
cheapest model's answer was wrong but looked supported, and was accepted. The confidence fixes made it
verify more (escalation 1% → 18%), which costs more but has not closed the gap in simulation.
Real models will change both numbers: `make real` runs this set on Nebius.

Reports: `benchmark/results/desks-heldout2-20261204-075941-mock/` (first run) and
`benchmark/results/desks-heldout2-20261204-081106-mock/`. In the dev set, item `sup-a13` now forbids the
goodwill-credit figure instead of the id `SUP-015`: the agent-visible SUP-007 itself mentions that id, which
is not a leak.

## Sign-in for demos

Set `NR_PERSONA_SECRET` and `NR_DEMO_PASSCODE` in `.env` to stop anyone from picking any persona. The
dashboard then asks once for the passcode, and the server issues a signed persona token
(`POST /api/desks/login`); a bare or edited persona id is refused. Unset, the desks stay open for demos.
