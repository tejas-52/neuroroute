# SpectoV HR system: architecture, security and status

The SpectoV HR system is the product. NeuroRoute, the adaptive inference engine, runs underneath it
as a background AI service. HR works fully without AI. Where AI helps (policy questions, interview
feedback summaries, candidate skill search, workforce-insight summaries) it advises; people decide.

All people, salaries and documents in the database are **fictional sample data**, labelled
"Sample data" in the interface.

![Sign-in with demo accounts](img/hr/sign_in.png)

## 1. Shape of the system

```
Browser (React, light theme by default)
  │  httpOnly session cookie + CSRF header
  ▼
FastAPI  /api/v1/*  ── app/hrms/api/*  (one router per module)
  │          │
  │          ├── rbac.py / security.py      permission checks on every request, org scoping
  │          ├── payroll_engine.py          pure Decimal payroll maths (no DB, no clock, no AI)
  │          └── ai_gateway.py ──────────►  NeuroRoute orchestrator (in process)
  │                                           model routing, confidence, escalation, budget
  ▼
HR database (SQLAlchemy 2 + Alembic)          NeuroRoute trace store (separate DB)
PostgreSQL in docker-compose; SQLite for local/tests
```

* `backend/app/hrms/models.py`: 55 tables (organisations, users, roles, employees, leave ledger,
  attendance, payroll runs and payslips, recruitment, onboarding, performance, learning, documents,
  announcements, notifications, audit log, AI request log).
* `backend/alembic/versions/0001_hr_system_initial_schema.py`: the schema. `python -m app.hrms.seed`
  runs `alembic upgrade head` and then seeds sample data if the database is empty.
* Seed: SpectoV with 116 employees (the original 20 ids kept, because engine benchmarks use them) and
  a second organisation, Northwind Labs (8 employees), that exists to prove isolation.

## 2. Roles and access control

Seven system roles, plus custom roles built from the same permission list (Settings → Roles).

| Role | Can do |
|---|---|
| Super Admin | Platform owner; every organisation, every setting. Cannot approve payroll. |
| Company Admin | Runs the organisation; everything except approving payroll. |
| HR Admin | All employee records including personal data and salary; leave, attendance, documents, workflows, recruitment, onboarding. |
| HR Executive | Day-to-day HR. Job and directory data, leave, attendance, recruitment, onboarding. No salary or personal data. |
| Department Manager | Their team's job records, leave and attendance approvals, team goals and reviews, interview feedback. |
| Finance / Payroll Manager | Payroll Manager prepares runs; Finance Manager approves and locks them (maker-checker). |
| Employee | Own profile, leave, attendance, payslips, goals, learning, documents; the company directory. |

How it is enforced:

* Every endpoint declares its permission with `require(...)`. The sidebar is built from the same
  permissions, but hiding a menu item is never the protection: a direct API call gets 403.
* `Principal.employee_scope()` limits rows to self, team (direct and indirect reports) or organisation.
* Every query goes through `scoped(model, principal)`, which adds `organization_id = :org`. Another
  organisation's record returns 404, not 403, so ids can't be probed.
* Field masking: an employee looking at a colleague gets directory fields only. Personal data,
  emergency contacts, bank details and compensation are added only for roles that hold the matching
  permission (`employee.personal.read`, `employee.salary.read`).
* Nobody can approve their own leave, correction, exit or payroll run. Role assignment is limited to
  roles whose permissions the assigner holds; Super Admin is never assignable.

## 3. Security

| Control | Implementation |
|---|---|
| Passwords | Argon2id (`argon2-cffi`), minimum 10 characters, 5 failures lock the account for 15 minutes, per-IP sign-in rate limit |
| Sessions | Random token stored hashed server-side; `shr_session` httpOnly, SameSite=Strict cookie (`HR_SECURE_COOKIES=true` adds Secure); idle timeout `HR_SESSION_IDLE_MINUTES` (120), absolute `HR_SESSION_HOURS` (12); deactivation ends all sessions |
| CSRF | Double submit: `shr_csrf` cookie echoed in `X-CSRF-Token` on every write |
| Uploads | Extension allow-list, magic-byte check, size cap (`HR_MAX_UPLOAD_MB`), sanitised names, random storage keys outside the web root, SHA-256 checked on every download, `nosniff` and `no-store` headers |
| Audit | Every write and export is logged with actor, record, summary and changed fields; salary and personal values are logged as "changed" without their contents |
| Secrets | Only from environment variables (`.env.example` lists them). No key is stored in code or shown in the interface |
| Personal data | User menu → "Download my data" returns everything held about the signed-in person (subject access); retention period stored per organisation |
| Validation | Pydantic models on every input; dates, amounts and enums checked on the server |

## 4. Payroll

`payroll_engine.calculate()` is a pure function over `Decimal`: component rules (percent of CTC,
percent of basic, fixed, balance), loss of pay, PF with wage ceiling, ESI threshold, state professional
tax slabs, a simplified new-regime income tax projection with the 12 lakh rebate. Every number has a
line in the calculation trace, which the payslip shows. Rules are stored per organisation and labelled
as **sample statutory rules to verify before real use**.

A run moves draft → calculated → approved → locked. The person who prepared it cannot approve it.
Payslips become visible to employees only when the run is locked. No AI model reads or writes payroll
values; the AI gateway has no payroll data source at all.

## 5. NeuroRoute inside the HR system

All HR → AI calls go through `app/hrms/ai_gateway.py`:

* The engine receives only data the asker may see. Policy documents are filtered by
  `can_read_doc` before ranking; the only structured data source is the asker's *own* records: leave balances,
  holidays, released payslips, appraisal dates, goals, attendance, manager and courses (`own_record_lines`).
* The answer shown to the user has no model names, costs or raw scores: a confidence level, the cited
  policy passages, and the advisory note. In demo mode it also says that models are simulated.
* The full trace (execution graph, model calls, escalations, cost) is stored in `ai_request_logs` for
  the organisation, and a redacted copy (no question text tied to a person, no organisation name) goes
  to the engine's shared trace store.
* **AI Intelligence** (admins with `ai.console`): requests, cost, escalations, low-confidence answers,
  model calls by size, the execution graph of any request, workforce signals (computed by fixed rules)
  with an optional AI summary, and the guardrails. It links to the engine console (`/#how`,
  `/#benchmark`), which holds the routing evidence and the benchmark against a fixed pipeline.
* The engine console and its APIs require an admin sign-in (`/api/traces` and metrics: platform
  admins only).

### 5.1 AI features (`app/hrms/api/ai_features.py`, plus `/ai/ask`)

One rule throughout: numbers, scores, forecasts and letters are produced by plain code from records the
signed-in person may see, and each response says how. NeuroRoute only writes narrative text from those
facts (passed in as the only evidence). Nothing here hires, rejects, rates, approves or changes pay.

| Feature | Where | How it works | Who |
|---|---|---|---|
| HR Assistant | HR Assistant page, dashboard | Personal questions ("How many leave days do I have?", "What is my salary this month?", "When is my next appraisal?") are answered from the asker's own records, shown verbatim under "From your records" (payslips: locked runs only). Policy questions cite the policy section. | Everyone (`ai.use`) |
| CV extraction | Recruitment → Add candidate → Fill from CV; candidate → Check CV for details | `textextract.py`: PDF (pypdf), Word and text; regex + the organisation's skill vocabulary; each value comes with the text it came from. Nothing saved until the recruiter accepts (`PATCH /recruitment/candidates/{id}`). | `recruitment.manage` |
| Skills match, missing qualifications | Candidate → Match against job; Job → Rank applicants | Score = 60% job skills found + 20% experience vs minimum + 20% requirement lines evidenced. Name, gender, age, photo, location and employers are not used. | `recruitment.read` |
| Interview questions, profile summary | Candidate drawer | Question list built from matched and missing skills and unmet requirements; AI adds ideas and a profile summary from the CV. Never recommends hire or reject. | `recruitment.read` |
| Performance summary, appraisal draft | Performance → Prepare my summary / review → Prepare with AI | Weighted goal completion (lower-is-better goals are not guessed), strengths, skill gaps, matching courses, an editable draft with the rating and recommendation left blank. Visibility follows the review rules. | Self, manager of the person, `performance.manage` |
| Predictive analytics | Predictive analytics page | Headcount history + 6-month linear trend; 12-month attrition overall and by department; weekly unplanned absence with trend; next-quarter hires = open roles + notice exits + expected exits; training needs from skill gaps, mandatory courses, expiring certifications; retention signals as transparent points. Names only for `employee.personal.read`; others see department totals. AI briefing uses aggregates only. | `reports.read` (managers: their team) |
| Letters | Documents → Generate letter | Offer letter, employment contract, experience letter from fixed templates and records. Pay is filled in only with salary access. Saved only on request, as an HR-only document titled DRAFT. No model writes legal or pay terms. | Offer: `recruitment.manage`; others: `documents.manage` |
| Certificate extraction, document summary | Document → Extract certificate details / Summarise | Name, issuer, dates and credential id by pattern; "Add to certifications" for HR or the owner. Summaries for anyone who can read the document. | `documents.self` + document access |
| Find expertise | Find expertise page | Topics in the question matched against recorded skills (with level, verified flag), certifications, completed courses and job titles; people covering every topic first, with the evidence. No reviews, pay or personal data. | `directory.read` |

Every feature is logged in `ai_request_logs` (features with no model call as `provider_mode=local`), so
AI Intelligence shows all AI use.

### 5.2 NeuroRoute live (`app/hrms/api/showcase.py`, page `#/neuroroute`)

The page that shows the engine at work, for admins (`ai.console`) and for demos.

* **Centrepiece.** The question enters on the left, the NeuroRoute circle in the middle lights its stages
  (classify, complexity, plan, data, model, check, confidence, decision), a beam goes to the model it
  picked (Small, Medium, Large, Checker, with model names and prices), escalations are drawn as an arrow
  between tiers, and the answer card shows cost, time and confidence. Every step comes from the
  request's stored trace (`executed_path`, `model_calls`, `decisions`), so it is a replay of a real
  run, labelled with its request number. A step list below narrates it and can be clicked; the full
  execution graph opens underneath. Under reduced motion it shows the end state straight away.
* **Live.** While "Live" is on, the page polls `/requests?after_id=` every 3 seconds and plays any new
  AI request made anywhere in the HR system.
* **Try it.** Example questions of rising difficulty, a cost cap slider (moving it after a run re-runs
  the same question at the new cap, so the re-routing shows at once: e.g. Medium + check without a cap,
  Small alone at $0.0005), and "also run the fixed pipeline" for a side-by-side result.
* **Savings.** Two numbers, kept apart: *estimated* (actual cost vs the engine's planning-time estimate
  of a fixed pipeline, which runs high) and *measured* (questions run both ways on this page). One
  question is an example, not a benchmark; the benchmark page has the measured result over many.
* **Complexity → model** chart and a filterable **history** (feature, complexity, escalated only) with
  the route, the reason, confidence, cost and time. Click a row to replay it. "Replay an escalation"
  finds the latest escalated request.
* Runs started here use the admin's own data access (readable policies and own records) and are
  logged as feature `showcase`. Org isolation as everywhere: another organisation gets 404.

## 6. Status

Honest status on 4 December 2026. "Complete" means it works end to end in the interface and API and
is covered by tests or a manual click-through; it does not mean production-ready.

| Area | Status | Notes |
|---|---|---|
| Sign-in, sessions, CSRF, lockout | Complete | No SSO or MFA yet |
| Roles, permissions, org isolation | Complete | Custom roles supported. Isolation is in application queries; PostgreSQL row-level security is not set up |
| Dashboard (per role) | Complete | |
| Employees (directory, profiles, lifecycle, salary revisions, CSV export, org chart data) | Complete | |
| Leave (types, balances ledger, apply with preview, approvals, calendar, holidays) | Complete | Accrual is seeded per year; no monthly accrual job |
| Attendance (web check-in/out, shifts, late/overtime rules, corrections, monthly register) | Complete | No biometric or geo-fencing integration |
| Payroll (structures, rules, adjustments, runs, maker-checker, payslips, bank file) | Complete | Sample statutory rules; verify before real use |
| Recruitment (jobs, pipeline, candidates with CV upload, interviews, feedback, offers, hire) | Complete | No careers page or email to candidates |
| Onboarding and exits (checklists, templates, equipment, resignation, clearance, settlement) | Complete | |
| Documents (upload, versions, access levels, expiry, secure download) | Complete | Files are not encrypted at rest |
| Announcements and notifications | Complete | In-app notifications only; no email or push |
| Reports (6 reports, date range, CSV) | Partial | Fixed set, no report builder; managers have no team-level reports yet |
| Settings (company, structure, users, roles, workflows, audit log) | Complete | Workflows: configurable steps for leave, attendance correction and exit, not a general builder |
| Performance (cycles, weighted goals, self and manager reviews) | Partial | No 360 feedback or calibration |
| Learning (catalogue, enrolment, progress, skills matrix, certifications, plans) | Partial | No hosted course content or quizzes |
| Personal data (download my data, retention setting) | Partial | No automated anonymisation after the retention period |
| AI: policy assistant, feedback summary, candidate search, workforce insights, AI Intelligence | Complete in demo mode | Runs on simulated models in this environment; real models need `NEBIUS_API_KEY` |
| AI: HR Assistant on own records, CV extraction, skills match, interview questions, candidate summary | Complete (narrative parts in demo mode) | CV extraction is rule-based: scanned (image) CVs are not read; layouts with unusual headings may miss fields |
| AI: performance summaries and appraisal drafts | Complete (narrative in demo mode) | Goals measured "lower is better" (e.g. latency) are shown but not scored without a baseline |
| AI: predictive analytics | Complete | Simple linear and rate-based estimates, no machine-learned model; sample data has only 2 leavers, so attrition figures are thin |
| AI: letters, certificate extraction, document summaries | Complete | Templates are samples for Legal to replace; no e-signature or sending |
| AI: knowledge finder | Complete | Only as good as recorded skills, which are mostly self-reported |
| NeuroRoute live (showcase page) | Complete in demo mode | Costs and times are simulated in this environment; the narrow-screen view shows the step list, not the diagram |

Tests: `make test` runs 210 backend tests (168 engine + 42 HR). `make test-hr` runs the HR tests; set
`HR_TEST_DATABASE_URL` to an empty PostgreSQL database to run them on PostgreSQL (passes on 16).

Plan deviation: the frontend uses a small hash router and fetch hooks of its own
(`frontend/src/hr/router.ts`, `kit.tsx`) instead of react-router, TanStack Query and zod. Server-side
validation is the authority either way.

## 7. Screens

| | |
|---|---|
| ![HR admin dashboard](img/hr/hr_admin_dashboard.png) | ![Employee dashboard with the policy assistant](img/hr/employee_dashboard.png) |
| ![Payroll runs, maker-checker](img/hr/finance_payroll_runs.png) | ![Recruitment](img/hr/recruitment.png) |
| ![AI Intelligence](img/hr/ai_intelligence.png) | ![Roles and permission matrix](img/hr/roles_matrix.png) |
| ![HR Assistant](img/hr/ai_assistant.png) | ![Predictive analytics](img/hr/ai_forecast.png) |
| ![Candidate match and interview questions](img/hr/ai_candidate.png) | ![Find expertise](img/hr/ai_expertise.png) |
| ![Letter generation](img/hr/ai_letter.png) | ![Fill from CV](img/hr/ai_cv_fill.png) |
| ![NeuroRoute live: an escalation replayed](img/hr/ai_neuroroute_live.png) | ![NeuroRoute live: try it, complexity chart, history](img/hr/ai_neuroroute_history.png) |
