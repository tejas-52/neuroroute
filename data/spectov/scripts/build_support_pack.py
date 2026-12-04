"""Customer Support department pack for the Support Desk demo (all MOCK_SYNTHETIC).

Writes:
  data/spectov/support/docs/SUP-0xx.md          16 support knowledge-base articles (access: agents or leads)
  data/spectov/tables/22_open_tickets.csv        the live queue as of 2026-12-03 15:00 IST, with SLA due times
  data/spectov/tables/23_support_plans.csv       support plan per customer (plan, hours, renewal, monthly fee: leads only)
  data/spectov/support/support_pack.json         personas, counts, as-of time

Builds on the synthetic customers (12), products (04) and resolved tickets (14). SLA rules follow
DOC-013 (Illustrative Service Level Agreement). Fictional data; not SpectoV records.

Usage: python3 data/spectov/scripts/build_support_pack.py
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "tables"
OUT_DOCS = ROOT / "support" / "docs"
NOW = datetime(2026, 12, 3, 15, 0)
CREATED = "2026-12-03"
rng = random.Random(20261204)
BANNER = ("> **SYNTHETIC DOCUMENT.** Fictional support content created for the NeuroRoute Support Desk demo. "
          "It is not a SpectoV record and must not be attributed to SpectoVX Assistive Technology Private Limited.\n")

customers = list(csv.DictReader((TABLES / "12_customers.csv").open(encoding="utf-8")))
products = {r["record_id"]: r["name"] for r in csv.DictReader((TABLES / "04_products.csv").open(encoding="utf-8"))}
history = list(csv.DictReader((TABLES / "14_support_tickets.csv").open(encoding="utf-8")))
AGENTS = ["EMP-010", "EMP-011", "EMP-020"]
PERSONAS = [
    {"employee_id": "EMP-011", "role": "agent", "label": "Support agent", "blurb": "Customer Success Associate, works the ticket queue"},
    {"employee_id": "EMP-010", "role": "lead", "label": "Support lead", "blurb": "Heads Operations & Customer Success"},
]
HOLIDAYS = {date(2026, 10, 2), date(2026, 10, 20), date(2026, 11, 9), date(2026, 12, 25)}
DAY_START, DAY_END = time(9, 30), time(18, 30)


def base(record_id: str) -> dict:
    return {"record_id": record_id, "data_status": "MOCK_SYNTHETIC", "verification_status": "SYNTHETIC",
            "source_url": "", "document_id": "", "created_at": CREATED, "last_updated": CREATED}


def business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in HOLIDAYS


def add_business_hours(t: datetime, hours: float) -> datetime:
    """Add business hours (09:30-18:30 IST, Mon-Fri, company holidays excluded)."""
    left = timedelta(hours=hours)
    while True:
        if not business_day(t.date()) or t.time() >= DAY_END:
            t = datetime.combine(t.date() + timedelta(days=1), DAY_START)
            continue
        if t.time() < DAY_START:
            t = datetime.combine(t.date(), DAY_START)
        room = datetime.combine(t.date(), DAY_END) - t
        if left <= room:
            return t + left
        left -= room
        t = datetime.combine(t.date() + timedelta(days=1), DAY_START)


# DOC-013 severities; P1..P4 map to Severity 1..4. Severity 1 runs 24x7, the rest in business hours.
SLA = {"P1": ("24x7", 0.5, 4), "P2": ("business", 2, 9), "P3": ("business", 9, 45), "P4": ("business", 18, None)}


def sla_due(created: datetime, prio: str) -> tuple[str, str]:
    mode, first, resolve = SLA[prio]
    if mode == "24x7":
        return (created + timedelta(hours=first)).isoformat(timespec="minutes"), (created + timedelta(hours=resolve)).isoformat(timespec="minutes")
    return (add_business_hours(created, first).isoformat(timespec="minutes"),
            add_business_hours(created, resolve).isoformat(timespec="minutes") if resolve else "next release")


# ---------------------------------------------------------------- support plans
plans = []
for c in customers:
    premium = c["segment"] in ("University", "Enterprise", "Manufacturer") or rng.random() < 0.25
    since = date.fromisoformat(c["customer_since"])
    renewal = date(2027 if since.month <= 6 else 2026, since.month, min(since.day, 28))
    if renewal < date(2026, 12, 3):
        renewal = date(renewal.year + 1, renewal.month, renewal.day)
    plans.append(base(f"PLAN-{c['customer_id']}") | {
        "customer_id": c["customer_id"], "plan": "Premium" if premium else "Standard",
        "support_hours": "24x7 for P1 and P2; business hours otherwise" if premium else "24x7 for P1; business hours otherwise",
        "training_sessions_per_quarter": 2 if premium else 0, "renewal_date": renewal.isoformat(),
        "monthly_fee_inr": rng.choice([18000, 25000, 40000]) if premium else rng.choice([6000, 9000, 12000]),
        "success_manager_id": c["account_manager_id"],
    })
plan_of = {p["customer_id"]: p for p in plans}

# ---------------------------------------------------------------- open queue (reuses real ticket patterns)
patterns = {}
for t in history:
    patterns.setdefault((t["category"], t["subject"]), t)
pattern_list = sorted(patterns.values(), key=lambda t: t["ticket_id"])
queue = []
STATUSES = ["Open", "Open", "In progress", "In progress", "Waiting on customer"]
start_n = len(history)
active_customers = [c for c in customers if c["status"] == "Active"]
for i in range(40):
    p = rng.choice(pattern_list)
    cust = rng.choice(active_customers)
    created = NOW - timedelta(hours=rng.uniform(1, 24 * 12))
    prio = p["priority"] if rng.random() < 0.6 else rng.choice(["P1", "P2", "P3", "P4"])
    if p["category"] == "Accessibility" and "cannot" in p["subject"]:
        prio = min(prio, "P2")  # SUP-008: blocking accessibility issues are at least P2
    first_due, res_due = sla_due(created, prio)
    status = rng.choice(STATUSES)
    responded = status != "Open" or rng.random() < 0.4
    breached = (not responded and first_due < NOW.isoformat()) or (res_due != "next release" and res_due < NOW.isoformat())
    tid = f"TCK-{start_n + i + 1:04d}"
    queue.append(base(tid) | {
        "ticket_id": tid, "customer_id": cust["customer_id"], "product_id": p["product_id"], "category": p["category"],
        "priority": prio, "subject": p["subject"], "description": p["description"].replace(products.get(p["product_id"], "@@"), products.get(p["product_id"], "")),
        "sentiment": p["sentiment"], "status": status, "assigned_to": rng.choice(AGENTS),
        "opened_at": created.isoformat(timespec="minutes"), "first_response_due": first_due, "first_responded": "yes" if responded else "no",
        "resolution_due": res_due, "sla_breached": "yes" if breached else "no",
        "escalation_tier": 2 if prio in ("P1",) or (prio == "P2" and rng.random() < 0.4) else 1,
        "plan": plan_of[cust["customer_id"]]["plan"],
    })
# a few deterministic tickets for the demo workflows
demo = [
    ("CUST-001", "PRD-008", "Bug", "P1", "App crashes when opening a lesson",
     "Since this morning AR Flashcards crashes for every student when a lesson opens. 300 students affected; exams start Monday.", "Negative", "In progress", "EMP-011", 3),
    ("CUST-001", "PRD-008", "Billing", "P3", "Invoice amount looks wrong",
     "November invoice for AR Flashcards is higher than the quote. Please share the breakdown.", "Negative", "Open", "EMP-011", 30),
    ("CUST-002", "PRD-023", "Performance", "P2", "Timeouts during peak hours",
     "Knowledge Base Chatbot times out between 10:00 and 12:00 when all shifts log in.", "Negative", "Open", "EMP-020", 20),
    ("CUST-005", "PRD-009", "Accessibility", "P2", "Screen reader cannot read buttons",
     "The Inclusive Reading Companion toolbar buttons are announced as 'button' with no label in NVDA.", "Negative", "Open", "EMP-011", 6),
]
for cust_id, prod, cat, prio, subj, desc, sent, status, agent, hours_ago in demo:
    created = NOW - timedelta(hours=hours_ago)
    first_due, res_due = sla_due(created, prio)
    responded = status != "Open"
    tid = f"TCK-{start_n + len(queue) + 1:04d}"
    queue.append(base(tid) | {
        "ticket_id": tid, "customer_id": cust_id, "product_id": prod, "category": cat, "priority": prio, "subject": subj,
        "description": desc, "sentiment": sent, "status": status, "assigned_to": agent, "opened_at": created.isoformat(timespec="minutes"),
        "first_response_due": first_due, "first_responded": "yes" if responded else "no", "resolution_due": res_due,
        "sla_breached": "yes" if ((not responded and first_due < NOW.isoformat()) or (res_due != "next release" and res_due < NOW.isoformat())) else "no",
        "escalation_tier": 2 if prio in ("P1", "P2") else 1, "plan": plan_of[cust_id]["plan"],
    })


# ---------------------------------------------------------------- knowledge base
def doc(did: str, title: str, dtype: str, access: str, body: str, version: str = "1.0") -> tuple[str, str]:
    fm = (f"---\ndocument_id: {did}\ntitle: {title}\ndocument_type: {dtype}\ndata_status: MOCK_SYNTHETIC\ndepartment: Support\n"
          f"access: {access}\nversion: {version}\neffective_date: 2026-04-01\nowner: Operations & Customer Success\n"
          f"source_url: none\ncreated_at: {CREATED}\n---\n\n")
    return did, fm + f"# {title}\n\n" + BANNER + "\n" + body.strip() + "\n"


DOCS = [
    doc("SUP-001", "Ticket Triage and Priority Guide", "Guide", "agents", """
## Priority levels
Priorities map one-to-one to the severities in the service level agreement (DOC-013).
| Priority | Severity | Use when |
|---|---|---|
| P1 | Severity 1 | The product is down or unusable for all users of a customer |
| P2 | Severity 2 | A major feature is degraded, or a blocking accessibility issue |
| P3 | Severity 3 | A minor issue, or a workaround exists |
| P4 | Severity 4 | A question, how-to, training or feature request |

## Routing by category
- Bug, Performance: tier 1 tries the troubleshooting article for the product; if not fixed in 4 business hours, tier 2.
- Billing: tier 1 with the billing FAQ (SUP-007); refunds and credit notes need the support lead.
- Accessibility: follow SUP-008. Blocking issues are at least P2.
- Data/Privacy: follow SUP-009. Never confirm a deletion yourself.
- Feature request: SUP-010. How-to and training: SUP-016.

## Re-prioritising
Raise the priority when the impact grows (for example, an exam or launch date close by). Note the reason in the ticket.
"""),
    doc("SUP-002", "SLA Quick Reference for Agents", "Reference", "agents", """
## Response and resolution targets (from DOC-013)
| Priority | First response | Target resolution |
|---|---|---|
| P1 | 30 minutes, 24x7 | 4 hours |
| P2 | 2 business hours | 1 business day |
| P3 | 1 business day | 5 business days |
| P4 | 2 business days | Next release |

Business hours are 09:30 to 18:30 IST, Monday to Friday, excluding company holidays.

## Support plans
- **Premium:** 24x7 cover for P1 and P2, two training sessions a quarter, a named success manager.
- **Standard:** 24x7 cover for P1 only; everything else in business hours.

## SLA clock
The resolution clock pauses while a ticket is "Waiting on customer" and restarts when the customer replies.
A ticket past its first-response or resolution time is an SLA breach; tell the support lead at once.
"""),
    doc("SUP-003", "Escalation Matrix", "Process", "agents", """
## Tiers
- **Tier 1, support agents:** triage, known fixes from the knowledge base, customer communication.
- **Tier 2, product specialists:** configuration, data issues, reproducing bugs.
- **Tier 3, engineering:** code fixes, infrastructure, security incidents.

## When to escalate
| Situation | Escalate to | When |
|---|---|---|
| P1 ticket | Tier 2 and the support lead | Immediately |
| Not fixed by tier 1 | Tier 2 | After 4 business hours |
| Confirmed bug needing a code change | Tier 3 | With steps to reproduce and logs |
| Security or data exposure | Tier 3 and the data protection contact | Immediately |
| Angry customer or churn risk | Support lead | Same day |

Hand over with: ticket ID, customer, product, steps already tried, and the customer's deadline.
"""),
    doc("SUP-004", "Troubleshooting: App Crashes and Slow Loading (XR and AR apps)", "Troubleshooting", "agents", """
## Applies to
AR Flashcards (PRD-008), Virtual Lab Explorer (PRD-007), XR Classroom Builder (PRD-006), Spatial Skills Trainer (PRD-010).

## App crashes when opening a lesson
1. Ask for the app version, device model and OS version.
2. Known issue: version 4.2.0 crashes on Android 12 devices with less than 3 GB RAM when a lesson has more than 40 3D assets. Fix: update to 4.2.1, or turn on "Lite assets" in Settings → Performance.
3. Clear the app cache and re-download the lesson pack.
4. Still crashing: collect the crash log (Settings → Help → Send diagnostics) and escalate to tier 2.

## Very slow loading
1. Check the school's bandwidth: lesson packs need at least 10 Mbps for a class of 30.
2. Turn on lesson pre-download for the next day's lessons.
3. If many customers report it at once, treat it as a possible incident (SUP-013).
"""),
    doc("SUP-005", "Troubleshooting: Login Fails and Adding Users", "Troubleshooting", "agents", """
## Login fails after update
1. Ask the user to sign out fully and sign in again; the 4.2 update resets saved sessions.
2. SSO customers: check that the identity provider certificate has not expired (admin console → Security → SSO).
3. Five failed attempts lock the account for 15 minutes; an admin can unlock it earlier.
4. Still failing: collect the time of the attempt and the user's email, and escalate to tier 2.

## How do I add new users?
Admins add users in the admin console → Users → Invite, one at a time or by CSV upload (up to 500 rows: name, email, role).
Invites expire after 7 days. The number of users is limited by the customer's licence; check the sales record before promising more seats.
"""),
    doc("SUP-006", "Troubleshooting: Knowledge Base Chatbot and Timeouts", "Troubleshooting", "agents", """
## Applies to
Knowledge Base Chatbot (PRD-023), Document Intelligence Assistant (PRD-022), Customer Support Copilot (PRD-024).

## Timeouts during peak hours
1. Check the status page for an incident.
2. Peak-hour timeouts usually mean the customer's plan concurrency limit (20 concurrent sessions on Standard, 100 on Premium) is reached. Confirm in the admin console → Usage.
3. Short-term fix: turn on answer caching for frequent questions. Long-term: plan upgrade (pass to the success manager).

## Wrong or outdated answers
1. Ask for the question and the answer received.
2. Check when the knowledge base was last re-indexed (admin console → Sources). Re-index after uploading new documents.
3. If the answer cites a document that does not contain it, escalate to tier 2 as a grounding bug.
"""),
    doc("SUP-007", "Billing and Invoices FAQ", "FAQ", "agents", """
## Invoice amount looks wrong
1. Compare the invoice with the sales record (quantity and unit price) and the quote.
2. Common causes: extra licences added mid-cycle (pro-rated), or GST at 18% not included in the quote.
3. Send the breakdown to the customer. If the invoice is wrong, the support lead raises a credit note with Finance.

## Payment not reflected
Bank transfers take up to 3 business days to reconcile. Ask for the UTR number and share it with Finance.

## Refunds
Annual licences can be refunded within 15 days of purchase. After that, only service credits under the SLA apply (DOC-013, SUP-015).
Agents never promise refunds or credits; the support lead approves them.
"""),
    doc("SUP-008", "Handling Accessibility Issues", "Guide", "agents", """
## Priority
An accessibility issue that blocks a user from completing a task (for example, a screen reader cannot read buttons) is at least **P2**. Cosmetic issues such as low contrast are P3.

## What to collect
Assistive technology and version (NVDA, JAWS, TalkBack, VoiceOver), browser or app version, and the screen.

## Known fixes
- Screen reader cannot read buttons in Inclusive Reading Companion (PRD-009): fixed in 2.8.3; ask the customer to update. Workaround: keyboard shortcuts (Alt+R read, Alt+P pause).
- Low contrast text: turn on the high-contrast theme (Settings → Display).

## Follow-up
Tag the ticket "a11y". Every accessibility bug is reviewed against WCAG 2.1 AA by the Accessibility Audit Service team (PRD-028).
"""),
    doc("SUP-009", "Data and Privacy Requests", "Process", "agents", """
## Request to delete student or user data
1. Confirm the request comes from the customer's registered admin.
2. Log it as Data/Privacy and pass it to the data protection contact the same day. Do not delete anything yourself.
3. Deletion is completed within 30 days and confirmed in writing (see DOC-014 and DOC-015).

## Where is data stored?
Customer data is stored in cloud data centres in India, encrypted at rest and in transit. Point customers to the Data Processing Policy (DOC-014) for details.

## Data export
Admins can export their data from the admin console → Data → Export (CSV and JSON).
"""),
    doc("SUP-010", "Feature Requests", "Process", "agents", """
## Handling
1. Thank the customer and restate the request in one sentence.
2. Log it on the product board with the customer name, plan and use case. Mark duplicates.
3. Close the ticket as "Feature request logged" with the macro in SUP-011.

## Frequently requested
- Offline mode: on the roadmap for H1 2027 for AR Flashcards and Virtual Lab Explorer; no firm date. Do not promise one.
- Hindi language support: available today in Speech Interaction Module (PRD-014); other products are under review.
"""),
    doc("SUP-011", "Reply Macros", "Templates", "agents", """
## Acknowledgement
"Hi {name}, thanks for reporting this. I'm looking into {issue} now and will update you by {time}. — {agent}, SpectoV Support"

## Workaround
"Hi {name}, while we work on a permanent fix, you can {workaround}. I'll keep this ticket open until the fix is confirmed."

## Escalated
"Hi {name}, I've passed this to our product specialists with all the details. Next update by {time}."

## Feature request logged
"Hi {name}, thank you for the suggestion. I've logged it for our product team with your use case. We can't share a date yet, but we'll update you if it's scheduled."

## Closure
"Hi {name}, glad this is resolved. If anything comes up again, reply to this ticket within 7 days to reopen it."
"""),
    doc("SUP-012", "Customer Communication Guide", "Guide", "agents", """
## Tone
Plain, warm and specific. Acknowledge the impact before explaining. No blame, no jargon.

## Updates
Give a time for the next update and keep it, even when there is no news. For P1, update every 30 minutes.

## Difficult conversations
For angry customers: acknowledge, apologise for the impact, say what happens next, and involve the support lead if a refund, credit or contract question comes up.
"""),
    doc("SUP-013", "Major Incident Procedure", "Process", "agents", """
## What counts as a major incident
Any P1, or the same P2 problem reported by 3 or more customers within 1 hour.

## Steps
1. The support lead declares the incident and opens an incident channel.
2. Post on the status page within 15 minutes, then update every 30 minutes.
3. Link all related tickets to the master incident ticket.
4. After the fix, send a resolution note to affected customers.
5. Engineering shares a root-cause analysis within 5 business days.
"""),
    doc("SUP-014", "Support Lead Playbook: Queue Health and CSAT", "Playbook", "leads", """
## Daily
Review SLA breaches and tickets due within 2 hours; rebalance the queue so no agent holds more than 12 open tickets.

## Weekly review
- CSAT target: average of at least 4.0 out of 5; follow up personally on every rating of 1 or 2 within 2 business days.
- First-contact resolution target: 60% for How-to tickets.
- Look for repeat issues (3 or more tickets on the same subject in a week) and raise a problem ticket with tier 3.

## Churn risk
A Premium customer with 2 or more negative tickets in 30 days is flagged to the success manager.
"""),
    doc("SUP-015", "Service Credits and Goodwill Approvals", "Policy", "leads", """
## Service credits (from DOC-013)
- Uptime below 99.5% but at least 99.0%: 5% of the monthly fee.
- Uptime below 99.0%: 10% of the monthly fee.
- Credits are capped at 25% of the monthly fee.

## Goodwill credits
The support lead can approve a goodwill credit of up to 10% of one month's fee for a serious service failure that is not covered by the SLA. Anything more needs the department head and Finance.

## Rules
Agents never promise credits or refunds. Record every credit in the ticket with the calculation.
"""),
    doc("SUP-016", "Training Sessions and How-to Requests", "Guide", "agents", """
## Training sessions
Premium customers get 2 remote training sessions of 60 minutes per quarter. Standard customers can buy sessions through their success manager.
Book sessions at least 3 business days ahead; share the agenda and the recording link afterwards.

## How-to tickets
Answer from the product help centre first and link the article. If the same customer asks 3 or more how-to questions in a month, offer a training session.
"""),
]

OUT_DOCS.mkdir(parents=True, exist_ok=True)
for did, text in DOCS:
    (OUT_DOCS / f"{did}.md").write_text(text, encoding="utf-8")


def write_csv(name: str, rows: list[dict]) -> None:
    with (TABLES / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


write_csv("22_open_tickets", queue)
write_csv("23_support_plans", plans)
assert all(t["customer_id"] in plan_of for t in queue)
assert len({t["ticket_id"] for t in queue} | {t["ticket_id"] for t in history}) == len(queue) + len(history)
summary = {"as_of": NOW.isoformat(timespec="minutes"), "personas": PERSONAS,
           "counts": {"documents": len(DOCS), "open_tickets": len(queue), "support_plans": len(plans),
                      "breached": sum(t["sla_breached"] == "yes" for t in queue)},
           "access_levels": {"agents": "support agents and leads", "leads": "support leads only"}, "data_status": "MOCK_SYNTHETIC"}
(ROOT / "support" / "support_pack.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary["counts"]))
