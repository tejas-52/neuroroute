"""HR department pack for the People Desk demo (all MOCK_SYNTHETIC).

Writes:
  data/spectov/hr/docs/HR-0xx.md        20 HR policy / guide documents with front matter (access level, version)
  data/spectov/tables/17_hr_profiles.csv        manager, grade, probation, salary band (HR-only)
  data/spectov/tables/18_leave_balances.csv     FY 2026-27 balances as of 2026-12-03, reconciled with requests
  data/spectov/tables/19_leave_requests.csv
  data/spectov/tables/20_reimbursement_claims.csv
  data/spectov/tables/21_performance_reviews.csv FY 2026-27 H1 cycle (sensitive)
  data/spectov/hr/hr_pack.json                  personas, counts, as-of date

Everything here is fictional. It extends the synthetic roster (11_employee_roster.csv) and must not be
attributed to SpectoVX Assistive Technology Private Limited. Real directors are never named.

Usage: python3 data/spectov/scripts/build_hr_pack.py
"""
from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "tables"
OUT_DOCS = ROOT / "hr" / "docs"
AS_OF = date(2026, 12, 3)
FY = "FY 2026-27"
FY_START, FY_END = date(2026, 4, 1), date(2027, 3, 31)
CREATED = "2026-12-03"
rng = random.Random(20261203)

BANNER = ("> **SYNTHETIC DOCUMENT.** Fictional HR content created for the NeuroRoute People Desk demo. "
          "It is not a SpectoV record and must not be attributed to SpectoVX Assistive Technology Private Limited.\n")

# ---------------------------------------------------------------- org structure (extends the roster)
roster = list(csv.DictReader((TABLES / "11_employee_roster.csv").open(encoding="utf-8")))
active = [r for r in roster if r["status"] == "Active"]
by_id = {r["employee_id"]: r for r in roster}
HEADS = {"DEPT-ENG": "EMP-002", "DEPT-BIZ": "EMP-009", "DEPT-OPS": "EMP-010", "DEPT-ADM": "EMP-012"}
GRADE_OF_ROLE = {
    "XR Developer": "L2", "3D Artist": "L2", "ML Engineer": "L3", "Full-stack Developer": "L2", "Product Designer": "L2",
    "Sales Executive": "L1", "Partnerships Lead": "L3", "Account Manager": "L2", "Customer Success Associate": "L1",
    "Operations & Finance Associate": "L2",
}
BANDS = {"L1": (360_000, 540_000), "L2": (540_000, 900_000), "L3": (900_000, 1_500_000), "L4": (1_500_000, 2_400_000)}
NOTICE = {"L1": 30, "L2": 30, "L3": 60, "L4": 60}
PERSONAS = [
    {"employee_id": "EMP-015", "role": "employee", "label": "Employee", "blurb": "Full-stack developer in Engineering"},
    {"employee_id": "EMP-002", "role": "manager", "label": "Manager", "blurb": "Acting head of Engineering & Product"},
    {"employee_id": "EMP-012", "role": "hr", "label": "HR admin", "blurb": "Runs HR in Administration, HR & Finance"},
]


def inr(n: float) -> str:
    s, neg = str(int(round(abs(n)))), n < 0
    if len(s) > 3:
        head, tail, groups = s[:-3], s[-3:], []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + groups) + "," + tail
    return ("-₹" if neg else "₹") + s


def base(record_id: str) -> dict:
    return {"record_id": record_id, "data_status": "MOCK_SYNTHETIC", "verification_status": "SYNTHETIC",
            "source_url": "", "document_id": "", "created_at": CREATED, "last_updated": CREATED}


def workdays(a: date, b: date, holidays: set[date]) -> int:
    n, d = 0, a
    while d <= b:
        if d.weekday() < 5 and d not in holidays:
            n += 1
        d += timedelta(days=1)
    return n


# ---------------------------------------------------------------- holidays (illustrative calendar)
HOLIDAYS = [(date(2026, 1, 26), "Republic Day"), (date(2026, 3, 4), "Holi"), (date(2026, 8, 15), "Independence Day"),
            (date(2026, 10, 2), "Gandhi Jayanti"), (date(2026, 10, 20), "Dussehra"), (date(2026, 11, 9), "Diwali (day after Lakshmi Puja)"),
            (date(2026, 12, 25), "Christmas")]
OPTIONAL = [(date(2026, 1, 14), "Makar Sankranti / Pongal"), (date(2026, 3, 21), "Id-ul-Fitr"), (date(2026, 4, 3), "Good Friday"),
            (date(2026, 8, 28), "Raksha Bandhan"), (date(2026, 11, 24), "Guru Nanak Jayanti")]
HOL_SET = {d for d, _ in HOLIDAYS}

# ---------------------------------------------------------------- profiles
profiles = []
for r in roster:
    eid = r["employee_id"]
    grade = "L4" if eid in HEADS.values() and eid != "EMP-010" and eid != "EMP-012" else GRADE_OF_ROLE[r["role"]]
    if eid in ("EMP-010", "EMP-012"):
        grade = "L3"
    lo, hi = BANDS[grade]
    hire = date.fromisoformat(r["hire_date"])
    prob_end = hire + timedelta(days=182)
    manager = "" if eid in HEADS.values() else HEADS[r["dept_id"]]
    profiles.append(base(f"HRP-{eid}") | {
        "employee_id": eid, "manager_id": manager, "grade": grade,
        "employment_type": "Full-time", "probation_end": prob_end.isoformat(),
        "confirmation_status": ("Exited" if r["status"] == "Exited" else "Confirmed" if prob_end <= AS_OF else "On probation"),
        "notice_period_days": NOTICE[grade], "salary_band_inr": f"{inr(lo)} - {inr(hi)}",
        "hr_note": "acting department head after the previous head's exit" if eid in ("EMP-002", "EMP-009") else "",
    })
prof = {p["employee_id"]: p for p in profiles}

# ---------------------------------------------------------------- leave requests and balances (FY 2026-27)
EL_PER_QUARTER, CL_YEAR, EL_CARRY_CAP = 4.5, 12, 30
quarters_credited = sum(1 for q in (date(2026, 4, 1), date(2026, 7, 1), date(2026, 10, 1), date(2027, 1, 1)) if q <= AS_OF)
requests, req_n = [], 0


def add_req(eid: str, ltype: str, start: date, days_len: int, status: str, applied_gap: int = 10, reason: str = "") -> None:
    global req_n
    end, d, wd = start, start, 0
    while True:
        if d.weekday() < 5 and d not in HOL_SET:
            wd += 1
            end = d
            if wd == days_len:
                break
        d += timedelta(days=1)
    req_n += 1
    approver = prof[eid]["manager_id"] or "EMP-012"
    requests.append(base(f"LVR-{req_n:04d}") | {
        "request_id": f"LVR-{req_n:04d}", "employee_id": eid, "leave_type": ltype, "start_date": start.isoformat(),
        "end_date": end.isoformat(), "working_days": days_len, "status": status, "approver_id": approver,
        "applied_on": (start - timedelta(days=applied_gap)).isoformat(), "reason": reason,
    })


def next_workday(d: date) -> date:
    while d.weekday() >= 5 or d in HOL_SET:
        d += timedelta(days=1)
    return d


opening = {r["employee_id"]: (min(EL_CARRY_CAP, rng.choice([0, 3, 6, 8.5, 10, 12])) if date.fromisoformat(r["hire_date"]) < FY_START else 0)
           for r in active}
for r in active:
    eid = r["employee_id"]
    # two to four past leaves this FY, leaving headroom for the planned leave below
    used: list[tuple[date, date]] = []
    el_budget = opening[eid] + EL_PER_QUARTER * quarters_credited - 6
    for _ in range(rng.randint(2, 4)):
        ltype = rng.choice(["earned", "earned", "casual_sick"])
        start = next_workday(FY_START + timedelta(days=rng.randint(10, (AS_OF - FY_START).days - 15)))
        n_days = rng.choice([1, 1, 2, 3]) if ltype == "casual_sick" else rng.choice([2, 3, 5])
        if any(a - timedelta(days=10) <= start <= b + timedelta(days=3) for a, b in used):
            continue  # keep leave periods of one person apart
        if ltype == "earned":
            if n_days > el_budget:
                continue
            el_budget -= n_days
        add_req(eid, ltype, start, n_days, "approved")
        used.append((start, date.fromisoformat(requests[-1]["end_date"])))
# upcoming and pending leave, concentrated in Engineering so the manager has approvals to act on
add_req("EMP-015", "earned", date(2026, 12, 21), 4, "approved", 20, "family trip")
add_req("EMP-016", "earned", date(2026, 12, 14), 3, "pending", 9, "personal")
add_req("EMP-013", "casual_sick", date(2026, 12, 7), 1, "pending", 3, "medical appointment")
add_req("EMP-003", "earned", date(2026, 12, 22), 5, "pending", 12, "year-end break")
add_req("EMP-006", "earned", date(2026, 12, 23), 3, "pending", 10, "travel")
add_req("EMP-008", "earned", date(2026, 12, 10), 2, "pending", 6, "personal")
add_req("EMP-017", "earned", date(2026, 11, 16), 6, "rejected", 3, "applied 3 days ahead for 6 days (policy needs 7 days' notice)")
add_req("EMP-011", "comp_off", date(2026, 12, 4), 1, "approved", 5, "worked Saturday 2026-11-21 for a client go-live")

balances = []
for r in active:
    eid = r["employee_id"]
    mine = [q for q in requests if q["employee_id"] == eid]
    for ltype, entitled in (("earned", EL_PER_QUARTER * quarters_credited), ("casual_sick", CL_YEAR), ("comp_off", 0.0)):
        rows = [q for q in mine if q["leave_type"] == ltype]
        taken = sum(q["working_days"] for q in rows if q["status"] == "approved" and date.fromisoformat(q["start_date"]) <= AS_OF)
        booked = sum(q["working_days"] for q in rows if q["status"] == "approved" and date.fromisoformat(q["start_date"]) > AS_OF)
        pending = sum(q["working_days"] for q in rows if q["status"] == "pending")
        earned_comp = 1.0 if (ltype == "comp_off" and eid == "EMP-011") else 0.0
        carry = opening[eid] if ltype == "earned" else 0.0
        accrued = entitled + earned_comp
        available = carry + accrued - taken - booked
        assert available >= 0, (eid, ltype, available)
        balances.append(base(f"LVB-{eid}-{ltype.upper()}") | {
            "employee_id": eid, "fiscal_year": FY, "leave_type": ltype, "carried_forward": carry, "accrued_to_date": accrued,
            "taken": taken, "booked": booked, "pending_approval": pending, "available": available, "as_of": AS_OF.isoformat(),
        })

# ---------------------------------------------------------------- reimbursement claims
LIMITS = {"internet": 1000, "per_diem": 1200, "hotel_metro": 4000, "certification": 20000, "home_office_equipment": 15000, "local_travel": 2500}
claims, cn = [], 0
for r in active:
    eid = r["employee_id"]
    for _ in range(rng.randint(1, 3)):
        cat = rng.choice(list(LIMITS))
        limit = LIMITS[cat]
        amt = round(limit * rng.uniform(0.35, 1.0), -1)
        submitted = AS_OF - timedelta(days=rng.randint(3, 200))
        status = "paid" if submitted < AS_OF - timedelta(days=40) else rng.choice(["submitted", "manager_approved", "paid"])
        cn += 1
        claims.append(base(f"CLM-{cn:04d}") | {"claim_id": f"CLM-{cn:04d}", "employee_id": eid, "category": cat, "amount_inr": amt,
                                                "policy_limit_inr": limit, "submitted_on": submitted.isoformat(), "status": status,
                                                "approver_id": prof[eid]["manager_id"] or "EMP-012", "note": ""})
for eid, cat, amt, status, note in [
    ("EMP-015", "certification", 18500, "submitted", "cloud certification exam fee"),
    ("EMP-005", "hotel_metro", 5200, "rejected", "above the ₹4,000 per night metro cap without pre-approval"),
    ("EMP-003", "home_office_equipment", 14800, "manager_approved", "ergonomic chair"),
]:
    cn += 1
    claims.append(base(f"CLM-{cn:04d}") | {"claim_id": f"CLM-{cn:04d}", "employee_id": eid, "category": cat, "amount_inr": amt,
                                            "policy_limit_inr": LIMITS[cat], "submitted_on": (AS_OF - timedelta(days=4)).isoformat(),
                                            "status": status, "approver_id": prof[eid]["manager_id"] or "EMP-012", "note": note})

# ---------------------------------------------------------------- performance reviews (FY 2026-27 H1)
reviews = []
for r in active:
    eid = r["employee_id"]
    if date.fromisoformat(r["hire_date"]) > date(2026, 6, 30):
        continue
    rating = rng.choices([2, 3, 3, 3, 4, 4, 5], k=1)[0]
    reviews.append(base(f"REV-{eid}-H1") | {"employee_id": eid, "cycle": "FY 2026-27 H1", "reviewer_id": prof[eid]["manager_id"] or "",
                                           "rating": rating, "status": "completed", "completed_on": "2026-10-28",
                                           "on_pip": "yes" if rating <= 2 else "no"})

# ---------------------------------------------------------------- documents
def doc(did: str, title: str, dtype: str, access: str, effective: str, owner: str, body: str, version: str = "1.0") -> tuple[str, str]:
    fm = (f"---\ndocument_id: {did}\ntitle: {title}\ndocument_type: {dtype}\ndata_status: MOCK_SYNTHETIC\ndepartment: HR\n"
          f"access: {access}\nversion: {version}\neffective_date: {effective}\nowner: {owner}\nsource_url: none\ncreated_at: {CREATED}\n---\n\n")
    return did, fm + f"# {title}\n\n" + BANNER + "\n" + body.strip() + "\n"


hol_rows = "\n".join(f"| {d.isoformat()} | {d.strftime('%A')} | {n} |" for d, n in HOLIDAYS)
opt_rows = "\n".join(f"| {d.isoformat()} | {d.strftime('%A')} | {n} |" for d, n in OPTIONAL)
band_rows = "\n".join(f"| {g} | {inr(lo)} | {inr(hi)} | {NOTICE[g]} days |" for g, (lo, hi) in BANDS.items())

DOCS = [
    doc("HR-001", "Leave Policy", "Policy", "all", "2026-04-01", "HR", f"""
## Scope
Applies to all full-time employees. The leave year follows the financial year (1 April to 31 March).

## Earned leave
- 18 days per year, credited quarterly: 4.5 days on 1 April, 1 July, 1 October and 1 January.
- Unused earned leave carries forward to the next year, up to a maximum balance of 30 days. Anything above 30 days lapses on 31 March.
- Apply at least 7 calendar days in advance for 3 or more days of earned leave. Shorter notice needs the manager's explicit approval.
- On exit, up to 15 days of earned leave are encashed at basic pay.

## Casual and sick leave
- 12 days per year, credited on 1 April (pro-rated at 1 day per remaining month for people who join mid-year).
- Casual and sick leave does not carry forward and is not encashed.
- Sick leave of more than 2 consecutive days needs a medical certificate.

## Compensatory off
- Working on a weekend or a company holiday at the manager's request earns 1 compensatory day off.
- It must be used within 60 days, or it lapses.

## Other leave
- Maternity leave: 26 weeks for the first two children, as per the Maternity Benefit Act.
- Paternity leave: 10 working days, within 3 months of the child's birth or adoption.
- Bereavement leave: 5 working days for the death of an immediate family member.
- Leave without pay: up to 30 days a year, with HR approval, once paid leave is used up.

## Approval
Managers approve or reject leave within 3 working days. Requests not acted on in 3 working days are escalated to HR.
Weekends and company holidays inside a leave period are not counted as leave days.
"""),
    doc("HR-002", "Holiday Calendar 2026", "Calendar", "all", "2026-01-01", "HR", f"""
## Company holidays (illustrative; festival dates can move with the official notification)
| Date | Day | Holiday |
|---|---|---|
{hol_rows}

## Optional holidays
Choose any **2** of the following each calendar year. Tell your manager at least 7 days before.
| Date | Day | Holiday |
|---|---|---|
{opt_rows}

## Notes
If a company holiday falls on a weekend, it is not moved to a weekday. Staff working on a company holiday at the manager's request earn compensatory off (see the Leave Policy, HR-001).
"""),
    doc("HR-003", "Hybrid Work and Work-from-Home Policy", "Policy", "all", "2026-04-01", "HR", """
## Office attendance
Hybrid staff work from the office at least 2 days a week; teams agree their anchor days with their manager.
Core collaboration hours are 11:00 to 16:00 IST on all working days.

## Fully remote roles
Roles marked Remote in the employee directory are approved for full remote work and visit an office for team events at least once a quarter, with travel reimbursed under HR-006.

## Allowances
- Home-office equipment: a one-time allowance of up to ₹15,000 (chair, desk, monitor), claimed with receipts.
- Internet: up to ₹1,000 a month, claimed monthly.

## Security
Work only on company-managed laptops. Public Wi-Fi needs the company VPN. Lost devices are reported to IT within 24 hours.
"""),
    doc("HR-004", "New Joiner Onboarding Guide", "Guide", "all", "2026-04-01", "HR", """
## Before day 1
HR sends the offer, the joining checklist and the IT request. Submit PAN, Aadhaar, bank details, education and previous-employment documents through the HR portal before joining.

## Day 1
- Collect the laptop and access card; IT sets up email, chat and VPN.
- Meet your manager and your onboarding buddy (assigned by the manager).
- Read the Code of Conduct (HR-007), Information Security Policy and the POSH policy (HR-008).

## First 7 days
Complete security awareness training and the POSH module. Sign the policy acknowledgement in the HR portal.

## First 30 days
Agree goals for the probation period with your manager. Submit your tax regime choice and investment declaration (HR-005).

## Probation
Probation is 6 months. Confirmation follows the Probation and Confirmation Policy (HR-013).
"""),
    doc("HR-005", "Payroll FAQ", "FAQ", "all", "2026-04-01", "HR & Finance", """
## When is salary paid?
On the last working day of each month. Payslips are in the HR portal by the 2nd working day of the next month.

## What is the payroll cut-off?
Changes (joiners, exits, leave without pay, approved claims) received by the 20th are processed in that month's payroll. Later changes move to the next month.

## Salary structure
Basic pay is 40% of fixed pay; HRA is 50% of basic; the rest is a special allowance. Employer provident fund is 12% of basic.

## Tax declarations
Choose the old or new tax regime in April. Submit investment proofs by 31 January; tax is recalculated in the February payroll.

## Gratuity
Payable after 5 years of continuous service, as per the Payment of Gratuity Act.

## Who do I ask?
Raise a payroll ticket in the HR portal; payroll queries are answered within 2 working days.
"""),
    doc("HR-006", "Reimbursement and Travel Policy", "Policy", "all", "2026-04-01", "HR & Finance", """
## Limits
| Category | Limit |
|---|---|
| Hotel, metro cities | ₹4,000 per night |
| Hotel, other cities | ₹2,500 per night |
| Per diem (meals and local costs on travel) | ₹1,200 per day |
| Local travel for work | ₹2,500 per claim |
| Internet (hybrid and remote staff) | ₹1,000 per month |
| Home-office equipment | ₹15,000 one-time |
| Certifications and courses | ₹20,000 per year (see HR-010) |

Air travel is economy class. Anything above a limit needs written pre-approval from the department head.

## How to claim
Submit claims in the HR portal within 30 days of the expense, with receipts. The manager approves, then Finance verifies.
Approved claims are paid in the next payroll (cut-off: the 20th, see HR-005).

## Not reimbursable
Alcohol, fines and penalties, personal entertainment, and travel upgrades without approval.
"""),
    doc("HR-007", "Code of Conduct", "Policy", "all", "2026-04-01", "HR", """
## Principles
Act with integrity, treat colleagues and customers with respect, protect company and customer data, and avoid conflicts of interest.

## Conflicts of interest
Declare any outside employment, directorship or financial interest in a supplier or competitor to HR within 15 days.

## Gifts
Gifts from clients or suppliers above ₹2,000 in value must be declared and may need to be returned.

## Reporting concerns
Report breaches to your manager, to HR, or through the grievance process (HR-014). Retaliation against anyone who raises a concern in good faith is a disciplinary offence.
"""),
    doc("HR-008", "Prevention of Sexual Harassment (POSH) Policy", "Policy", "all", "2026-04-01", "HR", """
## Commitment
SpectoV does not tolerate sexual harassment. The policy follows the Sexual Harassment of Women at Workplace (Prevention, Prohibition and Redressal) Act, 2013, and applies to everyone at work, including remote work and work events.

## Internal Committee
The Internal Committee (IC) has a presiding officer (a senior woman employee), two employee members and one external member. Contact the IC through the confidential HR portal form.

## Complaints
- File a written complaint within 3 months of the incident (the IC can extend this by another 3 months for valid reasons).
- The IC completes its inquiry within 90 days and shares its report within 10 days after that.
- Confidentiality applies to everyone involved.

## Training
All staff complete the POSH module within 7 days of joining and once a year after that.
"""),
    doc("HR-009", "Performance Review Process", "Process", "all", "2026-04-01", "HR", """
## Cycles
Two cycles a year. H1 covers April to September and is reviewed in October. H2 covers October to March and is reviewed in April.

## Steps
1. Self-review in the HR portal (week 1 of the review month).
2. Manager review and a 1:1 conversation (weeks 2–3).
3. Calibration by department heads and HR (week 4).
4. Final rating shared with the employee.

## Ratings
| Rating | Meaning |
|---|---|
| 5 | Outstanding: far above expectations |
| 4 | Exceeds expectations |
| 3 | Meets expectations |
| 2 | Partly meets: development plan agreed |
| 1 | Does not meet |

## Performance improvement plan
A rating of 2 or below leads to a 60-day performance improvement plan (PIP) with fortnightly check-ins.
Increments follow the annual review (see the compensation guidelines, which HR shares with each employee individually).
"""),
    doc("HR-010", "Learning and Development Policy", "Policy", "all", "2026-04-01", "HR", """
## Budget
Each confirmed employee can use up to ₹20,000 a year for courses, certifications and conference tickets related to their role.

## Approval
Get the manager's approval before enrolling. Claim the fee under HR-006 with the completion or pass certificate.

## Service commitment
For a single programme above ₹50,000 (approved by the department head), the employee repays a pro-rated share if they leave within 12 months of completion.

## Learning time
Up to 4 hours a month of working time can be used for approved learning.
"""),
    doc("HR-011", "Exit and Offboarding Policy", "Policy", "all", "2026-04-01", "HR", f"""
## Notice period
| Grade | Notice period |
|---|---|
| During probation | 15 days |
| L1, L2 | 30 days |
| L3, L4 | 60 days |

Notice can be shortened by mutual agreement or bought out with basic pay for the shortfall.

## Offboarding steps
1. Resignation in the HR portal; the manager acknowledges within 2 working days.
2. Handover plan agreed with the manager.
3. Return the laptop, access card and any equipment on the last day.
4. Exit interview with HR.

## Full and final settlement
Processed within 45 days of the last working day. It includes salary to date, earned-leave encashment (up to 15 days, see HR-001), and deductions for unreturned assets.
"""),
    doc("HR-012", "Employee Benefits Overview", "Guide", "all", "2026-04-01", "HR", """
## Health insurance
Group health insurance with a family floater of ₹5,00,000 covering the employee, spouse and up to two children. Parents can be added at the employee's cost.

## Life and accident cover
Term life insurance of 3 times annual fixed pay, and personal accident cover of ₹10,00,000.

## Wellness
Free annual health check-up and access to a confidential employee assistance helpline.

## Other
Provident fund (12% of basic, employer contribution), gratuity after 5 years, and the hybrid-work allowances in HR-003.
"""),
    doc("HR-013", "Probation and Confirmation Policy", "Policy", "all", "2026-04-01", "HR", """
## Probation
All new employees serve a 6-month probation period.

## Confirmation
In the last 2 weeks of probation, the manager completes a confirmation review. Outcomes: confirm, extend probation once by up to 3 months, or end employment.
HR sends the confirmation letter within 7 days of the review.

## During probation
Leave accrues as normal. The notice period during probation is 15 days (see HR-011). The L&D budget (HR-010) applies after confirmation.
"""),
    doc("HR-014", "Grievance Redressal Policy", "Policy", "all", "2026-04-01", "HR", """
## How to raise a grievance
Talk to your manager first where possible. If that is not appropriate, raise it with HR through the HR portal, or by email to the HR team.

## Timelines
HR acknowledges a grievance within 2 working days and aims to resolve it within 15 working days.

## Escalation
If the outcome is not acceptable, escalate to the department head, then to the directors. Harassment complaints follow the POSH policy (HR-008).
"""),
    doc("HR-015", "Manager Guide: Approving Leave and Claims", "Manager guide", "managers", "2026-04-01", "HR", """
## Leave approvals
- Act on every leave request within 3 working days; after that it escalates to HR automatically.
- Keep at least half of the team available on any working day. Check the team leave calendar before approving.
- Requests for 3 or more days of earned leave with less than 7 days' notice may be rejected; explain the reason in the portal.
- Year-end (15 December to 5 January) requests are approved in order of application.

## Claims
- Check receipts and limits against HR-006 before approving. Anything above a limit needs the department head's written pre-approval.
- Approve or return claims within 5 working days.

## Compensatory off
Record weekend or holiday work the same week so the comp-off can be credited.
"""),
    doc("HR-016", "Manager Guide: Performance Calibration", "Manager guide", "managers", "2026-04-01", "HR", """
## Before calibration
Complete manager reviews for all direct reports, with evidence for each rating.

## Calibration meeting
Department heads and HR compare ratings across teams. Guidance (not a quota): about 15% rated 4 or 5, most rated 3, and ratings of 2 or below backed by documented feedback.

## After calibration
Share the final rating in a 1:1 within 5 working days. Start a PIP within 2 weeks for any rating of 2 or below (see HR-009).
"""),
    doc("HR-017", "Compensation Bands and Increment Guidelines FY 2026-27", "Compensation", "hr", "2026-04-01", "HR", f"""
## Salary bands (annual fixed pay)
| Grade | Band minimum | Band maximum | Notice period |
|---|---|---|---|
{band_rows}

## Increment matrix (applied after the annual review in April)
| Rating | Increment range |
|---|---|
| 5 | 12% to 15% |
| 4 | 9% to 12% |
| 3 | 5% to 8% |
| 2 | 0% to 3% |
| 1 | 0% |

## Rules
Nobody is paid below their band minimum after an increment. Pay above the band maximum needs director approval.
This document is confidential to HR.
"""),
    doc("HR-018", "HR Operations Runbook", "Runbook", "hr", "2026-04-01", "HR", """
## Monthly payroll
- 20th: input cut-off (joiners, exits, leave without pay, approved claims).
- 22nd–25th: payroll run and review with Finance.
- Last working day: salary credit; payslips published by the 2nd working day.

## Joiners
Start background verification at offer acceptance; it must be cleared before day 1. Create portal and IT access 3 working days before joining.

## Exits
Trigger the asset-return checklist on the resignation date. Process the full and final settlement within 45 days (HR-011).

## Leave escalations
Review leave requests escalated after 3 working days every Monday and Thursday.
"""),
    doc("HR-019", "Recruitment and Employee Referral Policy", "Policy", "all", "2026-04-01", "HR", """
## Hiring process
Role approval by the department head, job posting, screening, two interview rounds and a culture conversation, then the offer.

## Referral bonus
Employees who refer a candidate who is hired receive ₹25,000, paid after the new joiner completes 90 days.
HR team members and the hiring manager for the role are not eligible.

## Internal moves
Employees confirmed in their role for at least 12 months can apply for internal openings, with their manager informed.
"""),
    doc("HR-020", "Employee Data Privacy Notice", "Policy", "all", "2026-04-01", "HR", """
## What HR keeps
Identity and contact details, bank and tax details, employment history, leave, claims, performance reviews and compensation.

## Who can see it
- Employees see their own records.
- Managers see the leave, claims and reviews of their direct reports, but not compensation.
- HR sees all records. Compensation bands and individual pay are visible only to HR.

## Retention
Records are kept for 7 years after an employee leaves, then deleted, unless the law requires longer.

## Your rights
You can ask HR for a copy of your data and for corrections. See also the company privacy policy (DOC-015).
"""),
]

# ---------------------------------------------------------------- write
def write_csv(name: str, rows: list[dict]) -> None:
    with (TABLES / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows([{k: (int(v) if isinstance(v, float) and v.is_integer() else v) for k, v in r.items()} for r in rows])


OUT_DOCS.mkdir(parents=True, exist_ok=True)
for did, text in DOCS:
    (OUT_DOCS / f"{did}.md").write_text(text, encoding="utf-8")
write_csv("17_hr_profiles", profiles)
write_csv("18_leave_balances", balances)
write_csv("19_leave_requests", requests)
write_csv("20_reimbursement_claims", claims)
write_csv("21_performance_reviews", reviews)

# reconciliation checks
for b in balances:
    if b["leave_type"] == "earned":
        assert b["carried_forward"] <= EL_CARRY_CAP
team = defaultdict(list)
for p in profiles:
    if p["manager_id"]:
        team[p["manager_id"]].append(p["employee_id"])
assert set(team) <= set(HEADS.values())
assert all(c["approver_id"] for c in claims)

summary = {"as_of": AS_OF.isoformat(), "fiscal_year": FY, "personas": [p | {"name": by_id[p["employee_id"]]["full_name"],
                                                                            "dept_id": by_id[p["employee_id"]]["dept_id"]} for p in PERSONAS],
           "counts": {"documents": len(DOCS), "profiles": len(profiles), "leave_balances": len(balances), "leave_requests": len(requests),
                      "claims": len(claims), "reviews": len(reviews)},
           "access_levels": {"all": "every employee", "managers": "managers and HR", "hr": "HR only"},
           "data_status": "MOCK_SYNTHETIC"}
(ROOT / "hr" / "hr_pack.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary["counts"]))
