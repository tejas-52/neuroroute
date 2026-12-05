"""Seed data for the SpectoV HR system.

Everything created here is SAMPLE data (is_sample = True, shown with a "Sample data" badge).
SpectoV's 20 synthetic employees from data/spectov keep their ids (EMP-001..EMP-020) so the
NeuroRoute benchmarks that use them stay valid; about 100 more sample employees are generated
around them, deterministically (fixed random seed), relative to "today".

A second, small organisation ("Northwind Labs") exists only to prove tenant isolation.

    python -m app.hrms.seed            # create tables if needed and seed an empty database
    python -m app.hrms.seed --reset    # drop everything and reseed
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import random
import re
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import today as hr_today
from app.hrms.db import PROJECT_ROOT, Base, get_engine, get_sessionmaker
from app.hrms.models import (Announcement, Application, ApprovalAction, ApprovalWorkflow, AssetAllocation, Attendance,
                             AttendanceCorrection, Branch, Candidate, Certification, ChecklistTask, ChecklistTemplate,
                             Course, Department, Designation, DevelopmentPlan, Document, DocumentVersion,
                             EmergencyContact, Employee, EmployeeCompensation, EmployeeProfile, EmployeeSkill,
                             EmploymentHistory, Enrollment, ExitRequest, Holiday, Interview, InterviewFeedback, JobPosting,
                             LeaveLedger, LeaveRequest, LeaveType, Notification, Offer, Organization, PayrollRun,
                             Payslip, PerformanceCycle, PerformanceGoal, PerformanceReview, Permission, Role,
                             RolePermission, SalaryComponent, SalaryStructure, Shift, Skill, User, UserRole)
from app.hrms.payroll_engine import DEFAULT_CONFIG
from app.hrms.rbac import PERMISSIONS, ROLE_INFO, ROLE_PERMISSIONS
from app.hrms.security import hash_password

DATA = PROJECT_ROOT / "data" / "spectov"
D = Decimal
DEMO_PASSWORD = os.environ.get("HR_DEMO_PASSWORD", "SpectoV-demo-2026")

SURNAME = {"A": "Arora", "B": "Bhatia", "C": "Chopra", "D": "Desai", "E": "Iyer", "G": "Gupta", "H": "Hegde", "K": "Kapoor",
           "M": "Malhotra", "P": "Patel", "R": "Rao", "S": "Sharma", "T": "Thakur", "V": "Verma"}
FIRST_M = ["Aarav", "Vivaan", "Aditya", "Arjun", "Sai", "Reyansh", "Krishna", "Ishaan", "Rohan", "Kabir", "Ayaan", "Dhruv",
           "Karan", "Nikhil", "Rahul", "Siddharth", "Varun", "Yash", "Pranav", "Manish", "Harsh", "Akash", "Tanmay", "Neel"]
FIRST_F = ["Ananya", "Diya", "Saanvi", "Aadhya", "Kiara", "Myra", "Anika", "Navya", "Ira", "Riya", "Meera", "Priya",
           "Sneha", "Kavya", "Nisha", "Pooja", "Shreya", "Tanya", "Isha", "Neha", "Aditi", "Radhika", "Swati", "Zara"]
LAST = ["Sharma", "Verma", "Gupta", "Mehta", "Iyer", "Nair", "Reddy", "Rao", "Kapoor", "Malhotra", "Bose", "Das", "Joshi",
        "Kulkarni", "Patil", "Singh", "Chauhan", "Mishra", "Pandey", "Saxena", "Agarwal", "Bansal", "Menon", "Pillai"]

DEPTS = [  # code, name, original dept id
    ("ENG", "Engineering & Product", "DEPT-ENG"), ("SAL", "Business & Sales", "DEPT-BIZ"),
    ("OPS", "Operations & Customer Success", "DEPT-OPS"), ("HR", "People & HR", None),
    ("FIN", "Finance", "DEPT-ADM"), ("LEG", "Leadership", None),
]
DESIGNATIONS = [  # title, level, grade, dept code, base CTC
    ("Chief Executive Officer", 8, "L8", "LEG", 4200000), ("Head of Engineering", 6, "L6", "ENG", 3400000),
    ("Engineering Manager", 5, "L5", "ENG", 2600000), ("Senior Software Engineer", 4, "L4", "ENG", 1900000),
    ("Full-stack Developer", 3, "L3", "ENG", 1200000), ("ML Engineer", 3, "L3", "ENG", 1350000),
    ("XR Developer", 3, "L3", "ENG", 1250000), ("3D Artist", 2, "L2", "ENG", 750000),
    ("Product Designer", 3, "L3", "ENG", 1150000), ("QA Engineer", 2, "L2", "ENG", 700000),
    ("Software Engineer Intern", 1, "L1", "ENG", 300000),
    ("Head of Sales", 6, "L6", "SAL", 3000000), ("Partnerships Lead", 4, "L4", "SAL", 1700000),
    ("Account Manager", 3, "L3", "SAL", 1000000), ("Sales Executive", 2, "L2", "SAL", 650000),
    ("Head of Operations", 6, "L6", "OPS", 2700000), ("Customer Success Manager", 4, "L4", "OPS", 1300000),
    ("Customer Success Associate", 2, "L2", "OPS", 500000), ("Support Engineer", 2, "L2", "OPS", 600000),
    ("HR Manager", 5, "L5", "HR", 1800000), ("HR Executive", 3, "L3", "HR", 750000),
    ("Talent Acquisition Specialist", 3, "L3", "HR", 800000),
    ("Finance Manager", 5, "L5", "FIN", 2000000), ("Payroll Executive", 3, "L3", "FIN", 800000),
    ("Operations & Finance Associate", 2, "L2", "FIN", 600000),
]


def _rng() -> random.Random:
    return random.Random(20261204)


def _storage_dir() -> Path:
    d = Path(os.environ.get("HR_STORAGE_DIR", PROJECT_ROOT / "var" / "hr_storage"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_bytes(data: bytes) -> tuple[str, str]:
    key = secrets.token_hex(16)
    (_storage_dir() / key).write_bytes(data)
    return key, hashlib.sha256(data).hexdigest()


def _csv(name: str) -> list[dict[str, str]]:
    with (DATA / "tables" / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ------------------------------------------------------------------ catalogue
def seed_permissions(db: Session) -> None:
    have = set(db.scalars(select(Permission.code)).all())
    for code, (module, desc) in PERMISSIONS.items():
        if code not in have:
            db.add(Permission(code=code, module=module, description=desc))
    db.flush()


def seed_roles(db: Session, org: Organization) -> dict[str, Role]:
    roles = {}
    for key, (name, desc) in ROLE_INFO.items():
        r = Role(organization_id=org.id, key=key, name=name, description=desc, is_system=True)
        r.permissions = [RolePermission(permission_code=c) for c in sorted(ROLE_PERMISSIONS[key])]
        db.add(r)
        roles[key] = r
    db.flush()
    return roles


def seed_workflows(db: Session, org: Organization) -> None:
    for et, wf in domain.DEFAULT_WORKFLOWS.items():
        db.add(ApprovalWorkflow(organization_id=org.id, entity_type=et, name=wf["name"], steps=wf["steps"]))


def seed_leave_types(db: Session, org: Organization) -> dict[str, LeaveType]:
    spec = [
        ("earned", "Earned leave", True, "18", "quarterly", "30", None, 7, True, False, None, None, "blue",
         "18 days a year, credited 4.5 days each quarter. Carries forward up to 30 days. 7 days' notice for 3+ days."),
        ("casual_sick", "Casual & sick leave", True, "12", "annual", "0", None, 0, True, False, 2, None, "teal",
         "12 days a year, credited on 1 April (pro-rated for joiners). Medical certificate after 2 consecutive sick days."),
        ("comp_off", "Compensatory off", True, "0", "none", "0", None, 0, True, False, None, None, "violet",
         "Earned for working a weekend or holiday at the manager's request. Use within 60 days."),
        ("maternity", "Maternity leave", True, "182", "none", "0", 182, 0, False, True, None, "Female", "pink",
         "26 weeks for the first two children."),
        ("paternity", "Paternity leave", True, "10", "none", "0", 10, 0, False, True, None, "Male", "indigo",
         "10 working days within 3 months of birth or adoption."),
        ("bereavement", "Bereavement leave", True, "5", "none", "0", 5, 0, False, True, None, None, "slate",
         "5 working days for the death of an immediate family member."),
        ("unpaid", "Leave without pay", False, "30", "none", "0", 30, 0, True, True, None, None, "amber",
         "Up to 30 days a year with HR approval, once paid leave is used up. Deducted from salary."),
    ]
    out = {}
    for code, name, paid, quota, accr, cf, maxc, notice, half, neg, doc, gender, color, desc in spec:
        # 'none' accrual types (maternity etc.) are granted on request and not balance-checked
        t = LeaveType(organization_id=org.id, code=code, name=name, is_paid=paid, annual_quota=D(quota),
                      accrual=accr,
                      carry_forward_max=D(cf), max_consecutive_days=maxc, min_notice_days=notice, allow_half_day=half,
                      allow_negative=neg, requires_document_after_days=doc, applies_to_gender=gender, color=color,
                      description=desc, is_sample=True)
        db.add(t)
        out[code] = t
    db.flush()
    return out


def seed_holidays(db: Session, org: Organization, years: list[int]) -> None:
    fixed = [(1, 26, "Republic Day"), (8, 15, "Independence Day"), (10, 2, "Gandhi Jayanti"), (12, 25, "Christmas"),
             (5, 1, "Labour Day")]
    var = {2026: [(3, 4, "Holi"), (10, 20, "Dussehra"), (11, 9, "Diwali")],
           2027: [(3, 22, "Holi"), (10, 9, "Dussehra"), (10, 29, "Diwali")],
           2025: [(3, 14, "Holi"), (10, 2, "Dussehra"), (10, 21, "Diwali")]}
    optional = {2026: [(1, 14, "Makar Sankranti / Pongal"), (3, 21, "Id-ul-Fitr"), (4, 3, "Good Friday"),
                       (8, 28, "Raksha Bandhan"), (11, 24, "Guru Nanak Jayanti")]}
    seen = set()
    for y in years:
        for m, d, n in fixed + var.get(y, []):
            if (y, m, d) in seen:
                continue
            seen.add((y, m, d))
            db.add(Holiday(organization_id=org.id, date=date(y, m, d), name=n, is_sample=True))
        for m, d, n in optional.get(y, []):
            db.add(Holiday(organization_id=org.id, date=date(y, m, d), name=n, is_optional=True, is_sample=True))
    db.flush()


def seed_structure(db: Session, org: Organization) -> SalaryStructure:
    s = SalaryStructure(organization_id=org.id, name="Standard (India)", is_sample=True,
                        description="Basic 40% of CTC, HRA 50% of basic, the rest special allowance. Employer PF inside CTC.")
    s.components = [
        SalaryComponent(code="BASIC", name="Basic", calc="percent_of_ctc", value=D(40), sort_order=1),
        SalaryComponent(code="HRA", name="House rent allowance", calc="percent_of_basic", value=D(50), sort_order=2),
        SalaryComponent(code="SPECIAL", name="Special allowance", calc="balance", value=D(0), sort_order=3),
    ]
    intern = SalaryStructure(organization_id=org.id, name="Internship stipend", is_sample=True,
                             description="A single fixed stipend; no statutory deductions apply below the thresholds.")
    intern.components = [SalaryComponent(code="BASIC", name="Basic", calc="percent_of_ctc", value=D(60), sort_order=1),
                         SalaryComponent(code="SPECIAL", name="Stipend allowance", calc="balance", value=D(0), sort_order=2)]
    db.add_all([s, intern])
    db.flush()
    return s


# ------------------------------------------------------------------ people
def _phone(r: random.Random) -> str:
    return f"+91 {r.choice('6789')}{r.randint(100000000, 999999999)}"


def seed_spectov(db: Session) -> dict[str, Any]:
    r = _rng()
    t0 = hr_today()
    org = Organization(name="SpectoV", slug="spectov", legal_name="SpectoV (sample organisation)", country="IN",
                       currency="INR", timezone="Asia/Kolkata", fiscal_year_start_month=4, industry="Assistive technology",
                       website="https://example.com", is_sample=True,
                       settings={"payroll": {k: v for k, v in DEFAULT_CONFIG.items()}, "attendance": {"geo_fencing": False}})
    db.add(org)
    db.flush()
    roles = seed_roles(db, org)
    seed_workflows(db, org)
    branches = {
        "NOI": Branch(organization_id=org.id, name="Noida HQ", code="NOI", city="Noida", state="UP", is_headquarters=True,
                      address="Sector 62, Noida, Uttar Pradesh", is_sample=True),
        "BLR": Branch(organization_id=org.id, name="Bengaluru", code="BLR", city="Bengaluru", state="KA",
                      address="Indiranagar, Bengaluru, Karnataka", is_sample=True),
    }
    db.add_all(branches.values())
    shifts = {
        "general": Shift(organization_id=org.id, name="General", start_time=time(9, 30), end_time=time(18, 30),
                         grace_minutes=10, break_minutes=60, is_default=True, is_sample=True),
        "early": Shift(organization_id=org.id, name="Early", start_time=time(7, 0), end_time=time(16, 0),
                       grace_minutes=10, break_minutes=60, is_sample=True),
        "support": Shift(organization_id=org.id, name="Customer support", start_time=time(12, 0), end_time=time(21, 0),
                         grace_minutes=5, break_minutes=60, working_days="Mon,Tue,Wed,Thu,Fri,Sat", is_sample=True),
    }
    db.add_all(shifts.values())
    depts = {c: Department(organization_id=org.id, code=c, name=n, is_sample=True, cost_center=f"CC-{c}")
             for c, n, _ in DEPTS}
    db.add_all(depts.values())
    db.flush()
    desig = {}
    for title, lvl, grade, dc, _ in DESIGNATIONS:
        desig[title] = Designation(organization_id=org.id, title=title, level=lvl, grade=grade,
                                   department_id=depts[dc].id, is_sample=True)
    db.add_all(desig.values())
    db.flush()
    base_ctc = {t: c for t, _, _, _, c in DESIGNATIONS}
    dept_of_title = {t: dc for t, _, _, dc, _ in DESIGNATIONS}
    leave_types = seed_leave_types(db, org)
    seed_holidays(db, org, [t0.year - 1, t0.year, t0.year + 1])
    structure = seed_structure(db, org)
    intern_structure = db.scalar(select(SalaryStructure).where(SalaryStructure.organization_id == org.id,
                                                               SalaryStructure.name == "Internship stipend"))

    # --- the original 20 (data/spectov/tables/11_employee_roster.csv + 17_hr_profiles.csv)
    roster = _csv("11_employee_roster.csv")
    profiles = {p["employee_id"]: p for p in _csv("17_hr_profiles.csv")}
    orig_dept = {o: c for c, _, o in DEPTS if o}
    emps: dict[str, Employee] = {}
    spec: list[dict[str, Any]] = []
    for row in roster:
        first, initial = row["full_name"].split(" ")[0], row["full_name"].split(" ")[1].rstrip(".")
        prof = profiles.get(row["employee_id"], {})
        exited = row["status"] == "Exited"
        spec.append(dict(code=row["employee_id"], first=first, last=SURNAME.get(initial, "Kumar"), title=row["role"],
                         dept=orig_dept.get(row["dept_id"], "ENG"), gender=row["gender"],
                         work_mode="hybrid" if "Hybrid" in row["work_mode"] else ("remote" if row["location"] == "Remote" else "office"),
                         join=date.fromisoformat(row["hire_date"]),
                         exit=date.fromisoformat(row["exit_date"]) if row["exit_date"] else None,
                         status="exited" if exited else "active", mgr=prof.get("manager_id") or None,
                         notice=int(prof.get("notice_period_days") or 30), branch="NOI",
                         emp_type="full_time"))
    # SpectoV's people-ops person becomes the HR manager in the HR system
    for s in spec:
        if s["code"] == "EMP-012":
            s.update(title="HR Manager", dept="HR")
        if s["code"] == "EMP-002":
            s.update(title="Engineering Manager")
        if s["code"] == "EMP-009":
            s.update(title="Head of Sales")
        if s["code"] == "EMP-010":
            s.update(title="Head of Operations")

    # --- generated sample employees around them
    def gen(code: str, title: str, *, join: date, mgr: str | None, branch: str = "NOI", status: str = "active",
            gender: str | None = None, emp_type: str = "full_time", first: str | None = None, last: str | None = None):
        g = gender or r.choice(["Male", "Female"])
        spec.append(dict(code=code, first=first or r.choice(FIRST_M if g == "Male" else FIRST_F),
                         last=last or r.choice(LAST), title=title, dept=dept_of_title[title], gender=g,
                         work_mode=r.choice(["office", "office", "hybrid", "hybrid", "remote"]), join=join, exit=None,
                         status=status, mgr=mgr, notice=60 if DESIGNATIONS[[d[0] for d in DESIGNATIONS].index(title)][1] >= 4 else 30,
                         branch=branch, emp_type=emp_type))

    n = 21
    def nxt() -> str:
        nonlocal n
        c = f"EMP-{n:03d}"
        n += 1
        return c

    ceo = nxt(); gen(ceo, "Chief Executive Officer", join=date(2024, 6, 3), mgr=None, gender="Male", first="Arjun", last="Mehta")
    hoe = nxt(); gen(hoe, "Head of Engineering", join=date(2024, 7, 1), mgr=ceo, gender="Female", first="Nandini", last="Rao")
    fin = nxt(); gen(fin, "Finance Manager", join=date(2024, 8, 12), mgr=ceo, gender="Male", first="Rahul", last="Bansal")
    pay = nxt(); gen(pay, "Payroll Executive", join=date(2025, 1, 6), mgr=fin, gender="Female", first="Sneha", last="Kulkarni")
    hrx = nxt(); gen(hrx, "HR Executive", join=date(2025, 3, 17), mgr="EMP-012", gender="Female", first="Priya", last="Nair")
    ta = nxt(); gen(ta, "Talent Acquisition Specialist", join=date(2025, 6, 2), mgr="EMP-012", gender="Male")
    em2 = nxt(); gen(em2, "Engineering Manager", join=date(2024, 10, 7), mgr=hoe, branch="BLR", gender="Male", first="Karthik", last="Iyer")
    csm = nxt(); gen(csm, "Customer Success Manager", join=date(2025, 2, 3), mgr="EMP-010", branch="BLR")
    leads = {"ENG": ["EMP-002", em2], "SAL": ["EMP-009"], "OPS": ["EMP-010", csm], "FIN": [fin], "HR": ["EMP-012"]}
    plan = ([("ENG", t) for t in ["Senior Software Engineer"] * 6 + ["Full-stack Developer"] * 12 + ["ML Engineer"] * 6
             + ["XR Developer"] * 5 + ["3D Artist"] * 4 + ["Product Designer"] * 4 + ["QA Engineer"] * 6]
            + [("SAL", t) for t in ["Account Manager"] * 7 + ["Sales Executive"] * 8 + ["Partnerships Lead"] * 2]
            + [("OPS", t) for t in ["Customer Success Associate"] * 10 + ["Support Engineer"] * 8]
            + [("FIN", "Operations & Finance Associate")] * 2 + [("HR", "HR Executive")])
    start_span = (t0 - date(2024, 6, 1)).days
    for i, (dc, title) in enumerate(plan):
        join = date(2024, 6, 1) + timedelta(days=int(start_span * (r.random() ** 0.8)))
        if join > t0 - timedelta(days=2):
            join = t0 - timedelta(days=r.randint(30, 300))
        gen(nxt(), title, join=join, mgr=r.choice(leads[dc]), branch="BLR" if r.random() < 0.35 else "NOI")
    # recent joiners (onboarding in progress), two interns, an exited and a notice-period employee
    j1 = nxt(); gen(j1, "Full-stack Developer", join=t0 - timedelta(days=4), mgr="EMP-002", status="probation", gender="Female", first="Aditi", last="Joshi")
    j2 = nxt(); gen(j2, "Account Manager", join=t0 - timedelta(days=11), mgr="EMP-009", status="probation", gender="Male", first="Varun", last="Saxena")
    j3 = nxt(); gen(j3, "Support Engineer", join=t0 + timedelta(days=10), mgr="EMP-010", status="probation", branch="BLR", gender="Female", first="Kavya", last="Menon")
    i1 = nxt(); gen(i1, "Software Engineer Intern", join=t0 - timedelta(days=60), mgr=em2, status="probation", emp_type="intern", branch="BLR")
    i2 = nxt(); gen(i2, "Software Engineer Intern", join=t0 - timedelta(days=60), mgr="EMP-002", status="probation", emp_type="intern")
    lv = nxt(); gen(lv, "QA Engineer", join=date(2024, 9, 2), mgr="EMP-002", status="notice", gender="Male", first="Manish", last="Pandey")
    ex = nxt(); gen(ex, "Sales Executive", join=date(2024, 12, 2), mgr="EMP-009", status="exited", gender="Female")
    spec[-1]["exit"] = t0 - timedelta(days=40)
    spec[-1]["exit_reason"] = "Higher studies"

    # create employee rows
    for s in spec:
        desg = desig[s["title"]]
        prob_end = s["join"] + timedelta(days=180)
        status = s["status"]
        if status == "active" and prob_end > t0:
            status = "probation"
        e = Employee(organization_id=org.id, employee_code=s["code"], first_name=s["first"], last_name=s["last"],
                     work_email=f"{s['first'].lower()}.{s['last'].lower()}.{s['code'][-3:]}@spectov.example",
                     work_phone=_phone(r), gender=s["gender"],
                     date_of_birth=date(r.randint(1978, 2003), r.randint(1, 12), r.randint(1, 28)),
                     department_id=depts[s["dept"]].id, designation_id=desg.id, branch_id=branches[s["branch"]].id,
                     shift_id=shifts["support"].id if s["dept"] == "OPS" and r.random() < 0.5 else shifts["general"].id,
                     employment_type=s["emp_type"], work_mode=s["work_mode"], status=status, join_date=s["join"],
                     probation_end_date=prob_end, confirmation_date=prob_end if status in ("active", "notice") or (status == "exited" and prob_end < (s["exit"] or t0)) else None,
                     notice_period_days=s["notice"], exit_date=s["exit"], exit_reason=s.get("exit_reason"), is_sample=True)
        db.add(e)
        emps[s["code"]] = e
    db.flush()
    for s in spec:
        e = emps[s["code"]]
        if s["mgr"] and s["mgr"] in emps:
            e.manager_id = emps[s["mgr"]].id
    for c, heads in {"ENG": hoe, "SAL": "EMP-009", "OPS": "EMP-010", "HR": "EMP-012", "FIN": fin, "LEG": ceo}.items():
        depts[c].head_employee_id = emps[heads].id
    emps["EMP-002"].manager_id = emps[hoe].id
    for code in ("EMP-009", "EMP-010", "EMP-012", hoe, fin):
        emps[code].manager_id = emps[ceo].id
    db.flush()

    # profiles, contacts, history, compensation
    states = {"NOI": "Uttar Pradesh", "BLR": "Karnataka"}
    for s in spec:
        e = emps[s["code"]]
        db.add(EmployeeProfile(employee_id=e.id, personal_email=f"{e.first_name.lower()}{r.randint(10, 99)}@mail.example",
                               personal_phone=_phone(r), address_line=f"{r.randint(1, 400)}, Block {r.choice('ABCDEFG')}",
                               city="Noida" if s["branch"] == "NOI" else "Bengaluru", state=states[s["branch"]],
                               postal_code=str(r.randint(110001, 560100)), country="IN",
                               marital_status=r.choice(["Single", "Married"]), nationality="Indian",
                               national_id=f"{''.join(r.choice('ABCDEFGHJKLMNPQRSTUVWXYZ') for _ in range(5))}{r.randint(1000, 9999)}{r.choice('ABCDEFGH')}",
                               bank_name=r.choice(["HDFC Bank", "ICICI Bank", "State Bank of India", "Axis Bank"]),
                               bank_account=str(r.randint(10**11, 10**12 - 1)), bank_ifsc=f"{r.choice(['HDFC', 'ICIC', 'SBIN', 'UTIB'])}0{r.randint(100000, 999999)}"))
        rel = r.choice(["Spouse", "Father", "Mother", "Sibling"])
        db.add(EmergencyContact(employee_id=e.id, name=f"{r.choice(FIRST_M + FIRST_F)} {e.last_name}", relationship_=rel,
                                phone=_phone(r), is_primary=True))
        db.add(EmploymentHistory(organization_id=org.id, employee_id=e.id, effective_date=e.join_date, event_type="joined",
                                 summary=f"Joined as {s['title']}", to_value=s["title"]))
        if e.confirmation_date and e.confirmation_date <= t0:
            db.add(EmploymentHistory(organization_id=org.id, employee_id=e.id, effective_date=e.confirmation_date,
                                     event_type="confirmed", summary="Confirmed after probation", from_value="probation",
                                     to_value="active"))
        if e.exit_date:
            db.add(EmploymentHistory(organization_id=org.id, employee_id=e.id, effective_date=e.exit_date, event_type="exit",
                                     summary="Exited the company", from_value="active", to_value="exited"))
        ctc = D(base_ctc[s["title"]]) * D(str(round(r.uniform(0.88, 1.18), 2)))
        ctc = (ctc / 1000).quantize(D(1)) * 1000
        st = intern_structure if s["emp_type"] == "intern" else structure
        if e.join_date < t0 - timedelta(days=400):
            old = (ctc / D("1.09") / 1000).quantize(D(1)) * 1000
            rev = date(t0.year if t0.month >= 4 else t0.year - 1, 4, 1)
            db.add(EmployeeCompensation(organization_id=org.id, employee_id=e.id, structure_id=st.id, annual_ctc=old,
                                        effective_from=e.join_date, effective_to=rev - timedelta(days=1),
                                        reason="Joining offer", is_sample=True))
            db.add(EmployeeCompensation(organization_id=org.id, employee_id=e.id, structure_id=st.id, annual_ctc=ctc,
                                        effective_from=rev, reason="Annual increment", is_sample=True))
            db.add(EmploymentHistory(organization_id=org.id, employee_id=e.id, effective_date=rev, event_type="salary_revision",
                                     summary="Annual salary revision"))
        else:
            db.add(EmployeeCompensation(organization_id=org.id, employee_id=e.id, structure_id=st.id, annual_ctc=ctc,
                                        effective_from=e.join_date, reason="Joining offer", is_sample=True))
    db.flush()

    # --- users: demo accounts per role, plus a login for every current employee
    common_hash = hash_password(DEMO_PASSWORD)
    demo = {
        "superadmin@spectov.example": (None, ["super_admin"], "Platform Admin"),
        "admin@spectov.example": (ceo, ["company_admin", "employee"], None),
        "hr.admin@spectov.example": ("EMP-012", ["hr_admin", "manager", "employee"], None),
        "hr.exec@spectov.example": (hrx, ["hr_executive", "employee"], None),
        "manager@spectov.example": ("EMP-002", ["manager", "employee"], None),
        "finance@spectov.example": (fin, ["finance_manager", "manager", "employee"], None),
        "payroll@spectov.example": (pay, ["finance_manager", "employee"], None),
        "employee@spectov.example": ("EMP-015", ["employee"], None),
    }
    taken: set[int] = set()
    users: dict[str, User] = {}
    for email, (code, role_keys, name) in demo.items():
        e = emps.get(code) if code else None
        u = User(organization_id=org.id, email=email, full_name=name or e.full_name, password_hash=common_hash,
                 employee_id=e.id if e else None, is_platform_admin="super_admin" in role_keys)
        u.roles = [UserRole(role_id=roles[k].id) for k in role_keys]
        db.add(u)
        users[email] = u
        if e:
            taken.add(e.id)
    mgr_ids = {e.manager_id for e in emps.values() if e.manager_id}
    for e in emps.values():
        if e.id in taken or e.status == "exited":
            continue
        keys = ["employee"] + (["manager"] if e.id in mgr_ids else [])
        u = User(organization_id=org.id, email=e.work_email, full_name=e.full_name, password_hash=common_hash,
                 employee_id=e.id)
        u.roles = [UserRole(role_id=roles[k].id) for k in keys]
        db.add(u)
    db.flush()
    ctx = dict(org=org, emps=emps, users=users, depts=depts, desig=desig, branches=branches, shifts=shifts,
               leave_types=leave_types, structure=structure, r=r, t0=t0, codes=dict(ceo=ceo, hoe=hoe, fin=fin, pay=pay,
               hrx=hrx, ta=ta, em2=em2, j1=j1, j2=j2, j3=j3, i1=i1, lv=lv, ex=ex))
    seed_leave(db, ctx)
    seed_attendance(db, ctx)
    seed_payroll(db, ctx)
    seed_recruitment(db, ctx)
    seed_onboarding(db, ctx)
    seed_performance(db, ctx)
    seed_learning(db, ctx)
    seed_expertise(db, ctx["org"])
    seed_documents(db, ctx)
    seed_announcements(db, ctx)
    return ctx


# ------------------------------------------------------------------ leave
def seed_leave(db: Session, ctx: dict[str, Any]) -> None:
    org, emps, lts, r, t0 = ctx["org"], ctx["emps"], ctx["leave_types"], ctx["r"], ctx["t0"]
    fy = domain.fiscal_year(t0)
    fy_start, _ = domain.fy_bounds(fy)
    el, cs = lts["earned"], lts["casual_sick"]
    approver = ctx["users"]["hr.admin@spectov.example"]
    for e in emps.values():
        if e.status == "exited" or e.join_date > t0:
            continue
        # earned: carry-forward + quarterly credits since the later of FY start / joining
        if e.join_date < fy_start:
            db.add(LeaveLedger(organization_id=org.id, employee_id=e.id, leave_type_id=el.id, year=fy,
                               entry_type="carry_forward", days=D(r.choice([0, 1.5, 3, 4.5, 6, 7.5, 9, 12])),
                               note="Carried forward from last year", is_sample=True))
        for qm in (4, 7, 10, 1):
            qd = date(fy if qm >= 4 else fy + 1, qm, 1)
            if qd <= t0 and qd >= e.join_date - timedelta(days=90):
                share = D("4.5") if qd >= e.join_date else D("1.5")
                db.add(LeaveLedger(organization_id=org.id, employee_id=e.id, leave_type_id=el.id, year=fy,
                                   entry_type="accrual", days=share, note=f"Quarterly credit {qd:%b %Y}", is_sample=True))
        months_left = 12 if e.join_date < fy_start else max(1, 12 - ((e.join_date.year - fy_start.year) * 12 + e.join_date.month - 4))
        db.add(LeaveLedger(organization_id=org.id, employee_id=e.id, leave_type_id=cs.id, year=fy, entry_type="accrual",
                           days=D(months_left), note="Annual credit" if months_left == 12 else f"Pro-rated: {months_left} months",
                           is_sample=True))
    db.flush()
    # history: approved past leave, upcoming approved, pending, rejected
    active = [e for e in emps.values() if e.status in ("active", "notice") and e.join_date < fy_start]
    for e in r.sample(active, min(70, len(active))):
        for _ in range(r.randint(1, 3)):
            lt = r.choice([el, el, cs, cs, cs])
            start = fy_start + timedelta(days=r.randint(0, max(1, (t0 - fy_start).days - 10)))
            length = 1 if lt is cs else r.randint(1, 4)
            end = start + timedelta(days=length - 1)
            days = domain.leave_days(db, e, start, end, False)
            if days <= 0 or domain.balance(db, e.id, lt.id, fy)["available"] < days:
                continue
            if _overlaps(db, e.id, start, end):
                continue
            req = LeaveRequest(organization_id=org.id, employee_id=e.id, leave_type_id=lt.id, start_date=start,
                               end_date=end, days=days, reason=r.choice(["Family function", "Personal work", "Unwell",
                                                                         "Travel home", "Medical appointment", "Rest"]),
                               status="approved", current_step=2, decided_at=datetime.combine(start - timedelta(days=2), time(11)),
                               is_sample=True, created_at=datetime.combine(start - timedelta(days=5), time(10)))
            db.add(req)
            db.flush()
            db.add(LeaveLedger(organization_id=org.id, employee_id=e.id, leave_type_id=lt.id, year=fy, entry_type="debit",
                               days=-days, leave_request_id=req.id, note="Approved leave", is_sample=True))
            db.add(ApprovalAction(organization_id=org.id, entity_type="leave", entity_id=req.id, step=1, action="approved",
                                  actor_user_id=None, comment=None))
    db.flush()
    # pending requests for the demo manager (EMP-002) and HR, upcoming approved, one rejected
    team2 = [e for e in emps.values() if e.manager_id == emps["EMP-002"].id and e.status in ("active", "probation")]
    upcoming = [(t0 + timedelta(days=d)) for d in (6, 9, 13, 18, 20, 27)]
    for i, e in enumerate(team2[:6]):
        start = upcoming[i]
        while start.weekday() >= 5:
            start += timedelta(days=1)
        lt = el if i % 2 == 0 else cs
        end = start + timedelta(days=(2 if lt is el else 0))
        days = domain.leave_days(db, e, start, end, False)
        if days <= 0 or _overlaps(db, e.id, start, end) or domain.balance(db, e.id, lt.id, fy)["available"] < days:
            continue
        status = "pending" if i < 4 else "approved"
        req = LeaveRequest(organization_id=org.id, employee_id=e.id, leave_type_id=lt.id, start_date=start, end_date=end,
                           days=days, reason=["Sister's wedding", "Visiting parents", "Doctor's appointment",
                                              "Moving house", "Year-end break", "Personal"][i],
                           status=status, current_step=1 if status == "pending" else 2, is_sample=True,
                           decided_at=None if status == "pending" else datetime.combine(t0 - timedelta(days=1), time(15)))
        db.add(req)
        db.flush()
        db.add(ApprovalAction(organization_id=org.id, entity_type="leave", entity_id=req.id, step=0, action="submitted",
                              actor_user_id=None))
        if status == "approved":
            db.add(LeaveLedger(organization_id=org.id, employee_id=e.id, leave_type_id=lt.id, year=fy, entry_type="debit",
                               days=-days, leave_request_id=req.id, note="Approved leave", is_sample=True))
    # a long request waiting at the HR step (manager already approved)
    other = [e for e in active if e.manager_id != emps["EMP-002"].id][:3]
    for e in other[:1]:
        start = t0 + timedelta(days=21)
        while start.weekday() >= 5:
            start += timedelta(days=1)
        end = start + timedelta(days=7)
        days = domain.leave_days(db, e, start, end, False)
        if domain.balance(db, e.id, el.id, fy)["available"] >= days:
            req = LeaveRequest(organization_id=org.id, employee_id=e.id, leave_type_id=el.id, start_date=start,
                               end_date=end, days=days, reason="Annual vacation", status="pending", current_step=2,
                               is_sample=True)
            db.add(req)
            db.flush()
            db.add(ApprovalAction(organization_id=org.id, entity_type="leave", entity_id=req.id, step=1, action="approved",
                                  comment="Fine by me, cover arranged"))
    meera = emps["EMP-015"]
    start = t0 - timedelta(days=20)
    while start.weekday() >= 5:
        start += timedelta(days=1)
    req = LeaveRequest(organization_id=org.id, employee_id=meera.id, leave_type_id=el.id, start_date=start, end_date=start,
                       days=D(1), reason="Personal", status="rejected", current_step=1, is_sample=True,
                       decided_at=datetime.combine(start - timedelta(days=3), time(12)))
    db.add(req)
    db.flush()
    db.add(ApprovalAction(organization_id=org.id, entity_type="leave", entity_id=req.id, step=1, action="rejected",
                          actor_user_id=approver.id, comment="Release week, please pick another day"))
    db.flush()


def _overlaps(db: Session, emp_id: int, start: date, end: date) -> bool:
    return bool(db.scalar(select(LeaveRequest.id).where(LeaveRequest.employee_id == emp_id,
                                                        LeaveRequest.status.in_(("pending", "approved")),
                                                        LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)))


# ------------------------------------------------------------------ attendance
def seed_attendance(db: Session, ctx: dict[str, Any]) -> None:
    org, emps, r, t0, shifts = ctx["org"], ctx["emps"], ctx["r"], ctx["t0"], ctx["shifts"]
    start = date(t0.year, t0.month, 1) - timedelta(days=95)
    start = date(start.year, start.month, 1)
    hol = domain.holidays_between(db, org.id, start, t0, None)
    leave_days: dict[int, set[date]] = {}
    for req in db.scalars(select(LeaveRequest).where(LeaveRequest.organization_id == org.id,
                                                     LeaveRequest.status == "approved")).all():
        d = req.start_date
        while d <= req.end_date:
            leave_days.setdefault(req.employee_id, set()).add(d)
            d += timedelta(days=1)
    sh_by_id = {s.id: s for s in shifts.values()}
    rows = []
    for e in emps.values():
        sh = sh_by_id.get(e.shift_id) or shifts["general"]
        punctual = r.uniform(0.6, 0.97)
        last = min(t0 - timedelta(days=1), e.exit_date or t0)
        for d in domain.working_days(max(start, e.join_date), last, hol, sh.working_days):
            if d in leave_days.get(e.id, ()):
                rows.append(Attendance(organization_id=org.id, employee_id=e.id, date=d, status="on_leave", source="system",
                                       is_sample=True))
                continue
            if r.random() < 0.015:
                rows.append(Attendance(organization_id=org.id, employee_id=e.id, date=d, status="absent", source="system",
                                       is_sample=True))
                continue
            st = datetime.combine(d, sh.start_time)
            ci = st + timedelta(minutes=(r.randint(-25, sh.grace_minutes) if r.random() < punctual else r.randint(12, 75)))
            dur = 9 * 60 + r.randint(-40, 50) + (r.randint(60, 150) if r.random() < 0.08 else 0)
            co = ci + timedelta(minutes=dur)
            m = domain.compute_day(ci, co, sh)
            rows.append(Attendance(organization_id=org.id, employee_id=e.id, date=d, check_in=ci, check_out=co,
                                   status=m.status, worked_minutes=m.worked, late_minutes=m.late,
                                   overtime_minutes=m.overtime, source="web", is_sample=True))
    db.add_all(rows)
    db.flush()
    # a few correction requests for the demo manager to act on
    team2 = [e for e in emps.values() if e.manager_id == emps["EMP-002"].id and e.status == "active"][:2]
    for i, e in enumerate(team2):
        d = t0 - timedelta(days=3 + i * 2)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        db.add(AttendanceCorrection(organization_id=org.id, employee_id=e.id, date=d,
                                    requested_check_in=datetime.combine(d, time(9, 25)),
                                    requested_check_out=datetime.combine(d, time(18, 40)),
                                    reason=["Forgot to check out after the client call", "Badge reader was down in the morning"][i]))


# ------------------------------------------------------------------ payroll
def seed_payroll(db: Session, ctx: dict[str, Any]) -> None:
    from app.hrms.payroll_service import calculate_run  # late import: payroll_service imports models/domain
    org, t0, users = ctx["org"], ctx["t0"], ctx["users"]
    first = date(t0.year, t0.month, 1)
    months = []
    d = first
    for _ in range(3):
        d = (d - timedelta(days=1)).replace(day=1)
        months.append((d.year, d.month))
    months.reverse()  # oldest first
    prep, appr = users["payroll@spectov.example"], users["finance@spectov.example"]
    for i, (y, m) in enumerate(months):
        run = PayrollRun(organization_id=org.id, year=y, month=m, status="draft", prepared_by_user_id=prep.id, is_sample=True)
        db.add(run)
        db.flush()
        calculate_run(db, run, org)
        if i < len(months) - 1:
            run.status = "locked"
            run.approved_by_user_id = appr.id
            run.approved_at = datetime.combine(date(y, m, 1) + timedelta(days=27), time(16))
            run.locked_at = run.approved_at
        # the latest month stays "calculated", waiting for Finance approval
    db.flush()


# ------------------------------------------------------------------ recruitment
CANDIDATE_SKILLS = {
    "Senior Software Engineer": ["Python", "FastAPI", "PostgreSQL", "React", "AWS", "Docker", "System design"],
    "ML Engineer": ["Python", "PyTorch", "Computer vision", "MLOps", "NLP", "TensorFlow"],
    "Account Manager": ["Enterprise sales", "CRM", "Negotiation", "Education sector", "Account planning"],
    "Support Engineer": ["Troubleshooting", "Linux", "SQL", "Customer communication", "Zendesk"],
    "Product Designer": ["Figma", "Accessibility", "User research", "Prototyping", "Design systems"],
    "HR Executive": ["HR operations", "Payroll", "Onboarding", "Employee relations", "Excel"],
}


def seed_recruitment(db: Session, ctx: dict[str, Any]) -> None:
    org, emps, desig, depts, r, t0, codes = ctx["org"], ctx["emps"], ctx["desig"], ctx["depts"], ctx["r"], ctx["t0"], ctx["codes"]
    jobs_spec = [
        ("Senior Software Engineer", "ENG", "EMP-002", 2, "open", 4, 1700000, 2400000),
        ("ML Engineer", "ENG", codes["em2"], 1, "open", 2, 1300000, 2000000),
        ("Account Manager", "SAL", "EMP-009", 2, "open", 3, 900000, 1400000),
        ("Support Engineer", "OPS", "EMP-010", 2, "open", 1, 500000, 750000),
        ("Product Designer", "ENG", codes["hoe"], 1, "on_hold", 3, 1000000, 1500000),
        ("HR Executive", "HR", "EMP-012", 1, "closed", 2, 600000, 850000),
    ]
    stages = ["applied", "applied", "screening", "screening", "interview", "interview", "offer", "rejected", "hired"]
    feedback_txt = {
        "strong_hire": ("Excellent problem solving and clear communication; designed a clean solution and explained trade-offs.", "None significant."),
        "hire": ("Solid fundamentals and relevant experience; good culture fit.", "Limited exposure to large-scale systems."),
        "no_hire": ("Friendly and motivated.", "Struggled with the core exercise; gaps in fundamentals for this level."),
        "strong_no_hire": ("Punctual.", "Could not explain own past project; communication concerns."),
    }
    for title, dc, mgr, openings, status, exp, smin, smax in jobs_spec:
        skills = CANDIDATE_SKILLS[title]
        job = JobPosting(organization_id=org.id, title=title, department_id=depts[dc].id, designation_id=desig[title].id,
                         hiring_manager_id=emps[mgr].id, branch_id=ctx["branches"]["BLR" if r.random() < 0.4 else "NOI"].id,
                         openings=openings, status=status, min_experience_years=exp, salary_min=D(smin), salary_max=D(smax),
                         skills=", ".join(skills[:5]), posted_at=t0 - timedelta(days=r.randint(10, 50)),
                         closes_at=t0 + timedelta(days=r.randint(10, 40)) if status == "open" else None,
                         description=f"SpectoV is hiring a {title} to help build assistive technology used by thousands of "
                                     f"learners. You will work with a small, senior team and own work end to end.",
                         requirements="\n".join([f"{exp}+ years of relevant experience",
                                                 f"Strong skills in {', '.join(skills[:3])}",
                                                 "Clear written and spoken communication",
                                                 "Interest in accessibility and inclusive design"]), is_sample=True)
        db.add(job)
        db.flush()
        for k in range(r.randint(5, 9)):
            g = r.choice(["Male", "Female"])
            name = f"{r.choice(FIRST_M if g == 'Male' else FIRST_F)} {r.choice(LAST)}"
            cskills = r.sample(skills, k=min(len(skills), r.randint(2, 5)))
            yrs = D(str(round(max(0.5, exp + r.uniform(-2, 4)), 1)))
            resume = (f"{name}\n{cskills[0]} professional with {yrs} years of experience.\n"
                      f"Skills: {', '.join(cskills)}.\nExperience: {r.choice(['Infosys', 'Zoho', 'Freshworks', 'Byju', 'Swiggy', 'Razorpay', 'a seed-stage startup'])}"
                      f" — {title}. Delivered {r.choice(['a customer portal', 'an analytics pipeline', 'a sales territory expansion', 'a support knowledge base'])}.\n"
                      f"Education: {r.choice(['B.Tech', 'MBA', 'B.Des', 'BCA', 'M.Tech'])}.")
            cand = Candidate(organization_id=org.id, full_name=name,
                             email=f"{name.lower().replace(' ', '.')}.{job.id}{k}@candidate.example", phone=_phone(r),
                             location=r.choice(["Noida", "Delhi", "Bengaluru", "Gurugram", "Pune", "Remote"]),
                             current_company=r.choice(["Infosys", "Zoho", "Freshworks", "Swiggy", "Razorpay", "Startup"]),
                             current_title=title, experience_years=yrs, skills=", ".join(cskills),
                             source=r.choice(["careers_page", "referral", "linkedin", "job_board", "agency"]),
                             resume_text=resume, is_sample=True)
            db.add(cand)
            db.flush()
            stage = r.choice(stages) if status != "closed" else r.choice(["rejected", "rejected", "hired"])
            app = Application(organization_id=org.id, job_id=job.id, candidate_id=cand.id, stage=stage,
                              rating=r.randint(2, 5) if stage not in ("applied",) else None,
                              applied_at=job.posted_at + timedelta(days=r.randint(0, 9)),
                              stage_changed_at=datetime.combine(t0 - timedelta(days=r.randint(0, 8)), time(12)),
                              rejection_reason="Experience not a match for this level" if stage == "rejected" else None,
                              is_sample=True)
            db.add(app)
            db.flush()
            if stage in ("interview", "offer", "hired", "rejected") and r.random() < 0.85:
                rounds = ["Technical screen", "Hiring manager"] if stage != "interview" else ["Technical screen"]
                for ri, rn in enumerate(rounds):
                    past = stage != "interview" or ri == 0 and r.random() < 0.5
                    when = datetime.combine(t0 + timedelta(days=(-r.randint(3, 15) if past else r.randint(1, 6))),
                                            time(r.choice([10, 11, 14, 15, 16])))
                    interviewer = emps[mgr] if ri == 1 else r.choice([e for e in emps.values() if e.department_id == depts[dc].id and e.status == "active"])
                    iv = Interview(organization_id=org.id, application_id=app.id, round_name=rn, scheduled_at=when,
                                   interviewer_id=interviewer.id, status="completed" if past else "scheduled",
                                   mode=r.choice(["video", "onsite"]), is_sample=True)
                    db.add(iv)
                    db.flush()
                    if past:
                        rec = ("strong_hire" if stage in ("offer", "hired") else r.choice(["hire", "no_hire"])) if stage != "rejected" else r.choice(["no_hire", "strong_no_hire"])
                        s, c = feedback_txt[rec]
                        db.add(InterviewFeedback(organization_id=org.id, interview_id=iv.id, reviewer_id=interviewer.id,
                                                 rating={"strong_hire": 5, "hire": 4, "no_hire": 2, "strong_no_hire": 1}[rec],
                                                 recommendation=rec, strengths=s, concerns=c, is_sample=True))
            if stage in ("offer", "hired"):
                db.add(Offer(organization_id=org.id, application_id=app.id, designation_id=desig[title].id,
                             annual_ctc=D(r.randint(smin // 1000, smax // 1000) * 1000),
                             joining_date=t0 + timedelta(days=r.randint(15, 45)),
                             status="accepted" if stage == "hired" else r.choice(["approved", "sent"]),
                             sent_at=datetime.combine(t0 - timedelta(days=2), time(10)), is_sample=True))
    db.flush()


# ------------------------------------------------------------------ onboarding / offboarding
ONBOARDING_TASKS = [
    ("Send welcome email and first-day plan", "induction", "hr", -3), ("Collect signed offer letter and ID proofs", "documents", "hr", 0),
    ("Collect bank details and tax declaration", "documents", "finance", 3), ("Issue laptop and accessories", "it", "it", 0),
    ("Create email, Slack and tool accounts", "it", "it", 0), ("Issue access card", "it", "it", 1),
    ("Company induction session", "induction", "hr", 2), ("Meet your buddy and team", "induction", "manager", 1),
    ("Set 30-60-90 day goals", "induction", "manager", 10), ("Complete POSH and code-of-conduct training", "training", "employee", 14),
]
OFFBOARDING_TASKS = [
    ("Exit interview", "exit", "hr", -5), ("Knowledge transfer to the team", "handover", "manager", -3),
    ("Return laptop and accessories", "clearance", "it", 0), ("Revoke system access", "clearance", "it", 0),
    ("Return access card", "clearance", "hr", 0), ("Finance clearance (advances, claims)", "clearance", "finance", 0),
    ("Final settlement calculation", "settlement", "finance", 15), ("Issue relieving and experience letters", "documents", "hr", 15),
]


def seed_onboarding(db: Session, ctx: dict[str, Any]) -> None:
    org, emps, r, t0, codes = ctx["org"], ctx["emps"], ctx["r"], ctx["t0"], ctx["codes"]
    db.add(ChecklistTemplate(organization_id=org.id, kind="onboarding", name="Standard onboarding", is_default=True,
                             tasks=[{"title": t, "category": c, "owner": o, "due_offset_days": d} for t, c, o, d in ONBOARDING_TASKS],
                             is_sample=True))
    db.add(ChecklistTemplate(organization_id=org.id, kind="offboarding", name="Standard offboarding", is_default=True,
                             tasks=[{"title": t, "category": c, "owner": o, "due_offset_days": d} for t, c, o, d in OFFBOARDING_TASKS],
                             is_sample=True))
    for code in (codes["j1"], codes["j2"], codes["j3"], codes["i1"]):
        e = emps[code]
        for t, c, o, dd in ONBOARDING_TASKS:
            due = e.join_date + timedelta(days=dd)
            done = due < t0 - timedelta(days=1) and r.random() < 0.85
            db.add(ChecklistTask(organization_id=org.id, employee_id=e.id, kind="onboarding", title=t, category=c, owner=o,
                                 due_date=due, status="done" if done else "pending",
                                 completed_at=datetime.combine(due, time(17)) if done else None, is_sample=True))
        if e.join_date <= t0:
            db.add(AssetAllocation(organization_id=org.id, employee_id=e.id, asset_type="laptop",
                                   asset_tag=f"LT-{r.randint(1000, 9999)}", description="MacBook Air 13\" M3, 16 GB",
                                   issued_on=e.join_date, is_sample=True))
    for e in emps.values():
        if e.status in ("active", "probation", "notice") and e.join_date <= t0 and r.random() < 0.6:
            db.add(AssetAllocation(organization_id=org.id, employee_id=e.id, asset_type=r.choice(["laptop", "laptop", "monitor"]),
                                   asset_tag=f"AS-{r.randint(10000, 99999)}", description=r.choice(["Dell Latitude 5440", "MacBook Air M2", "LG 27\" monitor"]),
                                   issued_on=e.join_date, is_sample=True))
    # notice-period employee: exit request + clearance in progress
    lv = emps[codes["lv"]]
    last_day = t0 + timedelta(days=17)
    db.add(ExitRequest(organization_id=org.id, employee_id=lv.id, exit_type="resignation", submitted_on=t0 - timedelta(days=13),
                       requested_last_day=last_day, approved_last_day=last_day, reason_category="career_growth",
                       reason="Moving to a product role closer to home.", status="clearance", is_sample=True,
                       approved_by_user_id=ctx["users"]["hr.admin@spectov.example"].id))
    for t, c, o, dd in OFFBOARDING_TASKS:
        due = last_day + timedelta(days=dd)
        done = c == "exit" or (c == "handover" and r.random() < 0.5)
        db.add(ChecklistTask(organization_id=org.id, employee_id=lv.id, kind="offboarding", title=t, category=c, owner=o,
                             due_date=due, status="done" if done else "pending",
                             completed_at=datetime.combine(t0 - timedelta(days=2), time(15)) if done else None, is_sample=True))
    ex = emps[codes["ex"]]
    db.add(ExitRequest(organization_id=org.id, employee_id=ex.id, exit_type="resignation", submitted_on=ex.exit_date - timedelta(days=30),
                       requested_last_day=ex.exit_date, approved_last_day=ex.exit_date, reason_category="higher_studies",
                       reason="Leaving for a master's programme.", status="completed", exit_interview_done=True,
                       exit_interview_notes="Positive about the team; wants to return after studies.",
                       settlement_status="paid", settlement_amount=D("48250"), is_sample=True))
    db.flush()


# ------------------------------------------------------------------ performance
GOALS = {
    "ENG": [("Ship the accessible reader v2", "project", None, None, None), ("Reduce p95 API latency", "kpi", "p95 latency", 300, "ms"),
            ("Raise unit test coverage", "kpi", "coverage", 80, "%"), ("Mentor a new joiner", "development", None, None, None)],
    "SAL": [("Close new annual contract value", "kpi", "ACV", 4000000, "INR"), ("Add new institutional accounts", "kpi", "accounts", 6, "count"),
            ("Improve forecast accuracy", "kpi", "accuracy", 90, "%")],
    "OPS": [("Keep CSAT above target", "kpi", "CSAT", 4.5, "/5"), ("First response within SLA", "kpi", "SLA met", 95, "%"),
            ("Publish 10 help-centre articles", "project", "articles", 10, "count")],
    "HR": [("Cut time-to-hire", "kpi", "days", 30, "days"), ("Launch the new HR system", "project", None, None, None)],
    "FIN": [("Close books by day 5", "kpi", "close day", 5, "day"), ("Zero payroll errors", "kpi", "errors", 0, "count")],
    "LEG": [("Grow revenue", "kpi", "growth", 40, "%")],
}


def seed_performance(db: Session, ctx: dict[str, Any]) -> None:
    org, emps, r, t0, depts = ctx["org"], ctx["emps"], ctx["r"], ctx["t0"], ctx["depts"]
    fy = domain.fiscal_year(t0)
    h1 = PerformanceCycle(organization_id=org.id, name=f"H1 {domain.fy_label(fy)}", start_date=date(fy, 4, 1),
                          end_date=date(fy, 9, 30), status="closed", self_review_due=date(fy, 10, 10),
                          manager_review_due=date(fy, 10, 25), is_sample=True)
    h2 = PerformanceCycle(organization_id=org.id, name=f"H2 {domain.fy_label(fy)}", start_date=date(fy, 10, 1),
                          end_date=date(fy + 1, 3, 31), status="goal_setting", self_review_due=date(fy + 1, 4, 10),
                          manager_review_due=date(fy + 1, 4, 25), is_sample=True)
    db.add_all([h1, h2])
    db.flush()
    code_of = {d.id: c for c, d in depts.items()}
    for e in emps.values():
        if e.status == "exited" or e.join_date > t0:
            continue
        dc = code_of.get(e.department_id, "ENG")
        for title, cat, metric, target, unit in r.sample(GOALS[dc], k=min(3, len(GOALS[dc]))):
            tv = D(str(target)) if target is not None else None
            cv = (tv * D(str(round(r.uniform(0.3, 1.05), 2)))).quantize(D("0.01")) if tv else None
            db.add(PerformanceGoal(organization_id=org.id, employee_id=e.id, cycle_id=h2.id, title=title, category=cat,
                                   metric=metric, target_value=tv, current_value=cv, unit=unit, weight=r.choice([20, 30, 40]),
                                   status=r.choice(["on_track", "on_track", "at_risk", "not_started", "behind"]),
                                   due_date=date(fy + 1, 3, 31), is_sample=True))
        if e.join_date < date(fy, 7, 1):
            mr = r.choices([2, 3, 3, 4, 4, 4, 5], k=1)[0]
            db.add(PerformanceReview(organization_id=org.id, employee_id=e.id, cycle_id=h1.id, reviewer_id=e.manager_id,
                                     self_rating=min(5, mr + r.choice([0, 0, 1])), self_comments="Delivered my main goals; want more ownership next half.",
                                     manager_rating=mr, manager_comments={2: "Below expectations on delivery; agreed a support plan.",
                                                                          3: "Meets expectations. Reliable delivery.",
                                                                          4: "Exceeds expectations on key goals.",
                                                                          5: "Outstanding impact across the team."}[mr],
                                     recommendation={2: "development", 3: "retain", 4: "retain", 5: "promotion"}[mr],
                                     status="completed", completed_at=datetime.combine(date(fy, 10, 24), time(12)), is_sample=True))
    db.flush()


# ------------------------------------------------------------------ learning
COURSES = [
    ("POSH awareness", "Compliance", "Internal", 1.5, True, "Compliance"), ("Code of conduct", "Compliance", "Internal", 1, True, "Compliance"),
    ("Information security basics", "Compliance", "Internal", 2, True, "Security"),
    ("Accessible design fundamentals", "Product", "W3C WAI", 6, False, "Accessibility, Figma"),
    ("Advanced Python", "Engineering", "Coursera", 20, False, "Python"), ("React and TypeScript", "Engineering", "Frontend Masters", 16, False, "React, TypeScript"),
    ("Applied machine learning", "Engineering", "Coursera", 30, False, "Machine learning, PyTorch"),
    ("Consultative selling", "Sales", "Internal", 8, False, "Enterprise sales, Negotiation"),
    ("Customer empathy in support", "Operations", "Internal", 4, False, "Customer communication"),
    ("First-time manager programme", "Leadership", "Internal", 12, False, "People management, Feedback"),
]
SKILLS = ["Python", "React", "TypeScript", "PostgreSQL", "Machine learning", "PyTorch", "Accessibility", "Figma",
          "Enterprise sales", "Negotiation", "Customer communication", "SQL", "People management", "Feedback", "Security",
          "Compliance", "Excel", "Unity / XR", "3D modelling", "Payroll"]
DEPT_SKILLS = {"ENG": ["Python", "React", "TypeScript", "PostgreSQL", "Machine learning", "PyTorch", "Accessibility", "Unity / XR", "3D modelling", "Figma"],
               "SAL": ["Enterprise sales", "Negotiation", "Customer communication", "Excel"],
               "OPS": ["Customer communication", "SQL", "Excel"], "HR": ["Payroll", "Excel", "Compliance", "Feedback"],
               "FIN": ["Payroll", "Excel", "Compliance"], "LEG": ["People management", "Feedback"]}


CERT_ISSUER = {"AWS Certified Developer": "Amazon Web Services", "Google UX Design": "Google", "Salesforce Admin": "Salesforce",
               "ITIL Foundation": "Axelos"}
# Extra engineering expertise, assigned with its own random stream so the rest of the sample data stays the same.
EXPERTISE = {"AWS": 0.35, "Django": 0.25, "FastAPI": 0.3, "Docker": 0.4, "Kubernetes": 0.15}


def seed_expertise(db: Session, org: Organization) -> int:
    """Adds the EXPERTISE skills to sample engineers (idempotent). Returns how many skill records it added."""
    have = {s.name: s for s in db.scalars(select(Skill).where(Skill.organization_id == org.id))}
    if all(k in have for k in EXPERTISE):
        return 0
    for name in EXPERTISE:
        if name not in have:
            have[name] = Skill(organization_id=org.id, name=name, category="technical")
            db.add(have[name])
    db.flush()
    eng = db.scalar(select(Department.id).where(Department.organization_id == org.id, Department.code == "ENG"))
    r = random.Random(20261204)
    added = 0
    for e in db.scalars(select(Employee).where(Employee.organization_id == org.id, Employee.department_id == eng,
                                               Employee.is_sample.is_(True)).order_by(Employee.id)):
        if e.status == "exited":
            continue
        for name, share in EXPERTISE.items():
            if r.random() < share:
                lvl = r.randint(2, 5)
                db.add(EmployeeSkill(employee_id=e.id, skill_id=have[name].id, level=lvl, target_level=min(5, lvl + r.choice([0, 1])),
                                     verified=r.random() < 0.5))
                added += 1
    for c in db.scalars(select(Certification).where(Certification.organization_id == org.id, Certification.is_sample.is_(True))):
        if c.name in CERT_ISSUER:
            c.issuer = CERT_ISSUER[c.name]
    # an uploaded certificate that isn't in the person's certifications yet, to show certificate extraction
    emp_id = db.scalar(select(User.employee_id).where(User.email == "employee@spectov.example"))
    if emp_id:
        e = db.get(Employee, emp_id)
        body = (f"CERTIFICATE OF COMPLETION\n\nThis is to certify that {e.full_name} has successfully completed "
                "AWS Certified Cloud Practitioner.\nIssued by Amazon Web Services on 14 August 2025\n"
                "Valid until: 14 August 2028\nCredential ID: AWS-CCP-55120\n\n(Sample certificate for the SpectoV HR system demo.)\n").encode()
        key, sha = store_bytes(body)
        d = Document(organization_id=org.id, title=f"Certificate — AWS Cloud Practitioner — {e.full_name}", category="certificate",
                     employee_id=e.id, access_level="self", is_sample=True)
        d.versions = [DocumentVersion(version=1, storage_key=key, filename="aws-cloud-practitioner.txt", content_type="text/plain",
                                      size_bytes=len(body), sha256=sha)]
        db.add(d)
    db.flush()
    return added


def seed_learning(db: Session, ctx: dict[str, Any]) -> None:
    org, emps, r, t0, depts = ctx["org"], ctx["emps"], ctx["r"], ctx["t0"], ctx["depts"]
    courses = []
    for title, cat, prov, hrs, mand, skills in COURSES:
        c = Course(organization_id=org.id, title=title, category=cat, provider=prov, duration_hours=D(str(hrs)),
                   is_mandatory=mand, skills=skills, mode="online", pass_score=70 if mand else None,
                   description=f"{title}: a {hrs}-hour {'mandatory ' if mand else ''}course on {skills.lower()}.", is_sample=True)
        db.add(c)
        courses.append(c)
    skills = {}
    for s in SKILLS:
        skills[s] = Skill(organization_id=org.id, name=s, category="behavioural" if s in ("Feedback", "People management", "Customer communication", "Negotiation") else "technical")
        db.add(skills[s])
    db.flush()
    code_of = {d.id: c for c, d in depts.items()}
    for e in emps.values():
        if e.status == "exited" or e.join_date > t0:
            continue
        for c in courses:
            if c.is_mandatory or r.random() < 0.12:
                done = r.random() < (0.75 if c.is_mandatory else 0.4)
                prog = 100 if done else r.choice([0, 10, 35, 60, 80])
                db.add(Enrollment(organization_id=org.id, course_id=c.id, employee_id=e.id,
                                  status="completed" if done else ("in_progress" if prog else "enrolled"), progress_pct=prog,
                                  due_date=t0 + timedelta(days=r.randint(-10, 45)) if c.is_mandatory else None,
                                  completed_at=datetime.combine(t0 - timedelta(days=r.randint(5, 120)), time(16)) if done else None,
                                  score=r.randint(72, 98) if done and c.pass_score else None, is_sample=True))
        for s in r.sample(DEPT_SKILLS[code_of.get(e.department_id, "ENG")], k=min(3, len(DEPT_SKILLS[code_of.get(e.department_id, "ENG")]))):
            lvl = r.randint(1, 5)
            db.add(EmployeeSkill(employee_id=e.id, skill_id=skills[s].id, level=lvl, target_level=min(5, lvl + r.choice([0, 1, 1, 2])),
                                 verified=r.random() < 0.5))
        if r.random() < 0.15:
            cert = r.choice(list(CERT_ISSUER))
            r.random()  # keeps the random stream (and so the rest of the sample data) as it was
            db.add(Certification(organization_id=org.id, employee_id=e.id, name=cert, issuer=CERT_ISSUER[cert],
                                 issued_on=t0 - timedelta(days=r.randint(60, 700)),
                                 expires_on=t0 + timedelta(days=r.randint(-20, 400)), is_sample=True))
        if r.random() < 0.1:
            db.add(DevelopmentPlan(organization_id=org.id, employee_id=e.id, title="Grow into a senior role",
                                   actions="Lead one cross-team project; complete the advanced course; present at an internal tech talk.",
                                   target_date=t0 + timedelta(days=180), is_sample=True))
    db.flush()


# ------------------------------------------------------------------ documents
def _front_matter(text: str) -> tuple[dict[str, str], str]:
    text = text.replace("\r\n", "\n")  # a Windows checkout turns these files into CRLF
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        text = text[m.end():]
    return meta, text


def seed_documents(db: Session, ctx: dict[str, Any]) -> None:
    org, emps, r, t0, users = ctx["org"], ctx["emps"], ctx["r"], ctx["t0"], ctx["users"]
    uploader = users["hr.admin@spectov.example"].id
    level = {"all": "everyone", "managers": "managers", "hr": "hr"}
    for path in sorted((DATA / "hr" / "docs").glob("HR-*.md")):
        raw = path.read_bytes()
        meta, _ = _front_matter(raw.decode("utf-8"))
        key, sha = store_bytes(raw)
        doc = Document(organization_id=org.id, title=meta.get("title", path.stem), category="policy",
                       description=f"{meta.get('document_type', 'Policy')} · effective {meta.get('effective_date', '')}",
                       access_level=level.get(meta.get("access", "all"), "hr"), is_policy=True, source_ref=path.stem,
                       created_by_user_id=uploader, is_sample=True)
        doc.versions = [DocumentVersion(version=1, storage_key=key, filename=path.name, content_type="text/markdown",
                                        size_bytes=len(raw), sha256=sha, uploaded_by_user_id=uploader, note="Initial version")]
        db.add(doc)
    # employee-specific documents: offer letter + contract for a handful, with an expiring ID proof
    for e in list(emps.values())[:40]:
        if e.status == "exited":
            continue
        for cat, title in (("offer_letter", "Offer letter"), ("contract", "Employment contract")):
            body = (f"SAMPLE DOCUMENT — {title}\n\nEmployee: {e.full_name} ({e.employee_code})\nJoining date: {e.join_date:%d %b %Y}\n\n"
                    "This is generated sample content for the SpectoV HR system demo.\n").encode()
            key, sha = store_bytes(body)
            d = Document(organization_id=org.id, title=f"{title} — {e.full_name}", category=cat, employee_id=e.id,
                         access_level="self", created_by_user_id=uploader, is_sample=True)
            d.versions = [DocumentVersion(version=1, storage_key=key, filename=f"{cat}_{e.employee_code}.txt",
                                          content_type="text/plain", size_bytes=len(body), sha256=sha, uploaded_by_user_id=uploader)]
            db.add(d)
    for e in r.sample([x for x in emps.values() if x.status != "exited"], 12):
        body = f"SAMPLE — work permit / ID proof for {e.full_name}\n".encode()
        key, sha = store_bytes(body)
        d = Document(organization_id=org.id, title=f"ID proof — {e.full_name}", category="id_proof", employee_id=e.id,
                     access_level="hr", expires_on=t0 + timedelta(days=r.randint(-15, 75)), created_by_user_id=uploader, is_sample=True)
        d.versions = [DocumentVersion(version=1, storage_key=key, filename=f"id_{e.employee_code}.txt", content_type="text/plain",
                                      size_bytes=len(body), sha256=sha, uploaded_by_user_id=uploader)]
        db.add(d)
    db.flush()


# ------------------------------------------------------------------ announcements
def seed_announcements(db: Session, ctx: dict[str, Any]) -> None:
    org, t0, users, depts = ctx["org"], ctx["t0"], ctx["users"], ctx["depts"]
    hr = users["hr.admin@spectov.example"].id
    items = [
        ("Welcome to the new SpectoV HR system", "Leave, attendance, payslips and documents now live in one place. "
         "Sign in with your work email. Questions? Ask in #people or use the policy assistant in Documents.", "important", None, True, 2),
        ("Year-end holidays", "The office is closed on 25 December (Christmas). Optional holidays for 2027 open for selection on 15 December.",
         "hr", None, False, 1),
        ("Updated hybrid work policy", "From 1 January, hybrid teams come to the office on Tuesdays and Thursdays. "
         "Read the full policy in Documents → Policies.", "policy", None, False, 6),
        ("H2 goal setting is open", "Set your H2 goals with your manager by 15 December. Goals live under Performance.",
         "company", None, False, 4),
        ("Engineering: release freeze", "No production releases from 22 December to 2 January except hotfixes.", "department", "ENG", False, 3),
        ("Annual offsite — save the date", "All-hands offsite in Jaipur on 6–7 February. Travel details to follow.", "event", None, False, 9),
    ]
    for title, body, cat, dc, pin, ago in items:
        db.add(Announcement(organization_id=org.id, title=title, body=body, category=cat,
                            department_id=depts[dc].id if dc else None, is_pinned=pin,
                            publish_at=datetime.combine(t0 - timedelta(days=ago), time(9)), created_by_user_id=hr, is_sample=True))
    for email in ("manager@spectov.example", "employee@spectov.example", "finance@spectov.example", "hr.admin@spectov.example"):
        u = users[email]
        db.add(Notification(organization_id=org.id, user_id=u.id, kind="announcement", title="Welcome to the new SpectoV HR system",
                            body="Leave, attendance, payslips and documents now live in one place.", link="/announcements"))
    db.add(Notification(organization_id=org.id, user_id=users["finance@spectov.example"].id, kind="approval_request",
                        title="Payroll is ready for approval", body="The latest payroll run is calculated and waiting for you.",
                        link="/payroll"))
    db.add(Notification(organization_id=org.id, user_id=users["manager@spectov.example"].id, kind="approval_request",
                        title="Leave requests waiting for you", body="Your team has leave requests to review.", link="/leave?tab=approvals"))
    db.flush()


# ------------------------------------------------------------------ second organisation (isolation)
def seed_northwind(db: Session) -> None:
    r = random.Random(7)
    t0 = hr_today()
    org = Organization(name="Northwind Labs", slug="northwind", legal_name="Northwind Labs (sample organisation)",
                       industry="Software", is_sample=True, settings={"payroll": dict(DEFAULT_CONFIG)})
    db.add(org)
    db.flush()
    roles = seed_roles(db, org)
    seed_workflows(db, org)
    dept = Department(organization_id=org.id, code="ENG", name="Engineering", is_sample=True)
    br = Branch(organization_id=org.id, code="PUN", name="Pune", city="Pune", state="MH", is_headquarters=True, is_sample=True)
    sh = Shift(organization_id=org.id, name="General", start_time=time(10, 0), end_time=time(19, 0), is_default=True, is_sample=True)
    db.add_all([dept, br, sh])
    db.flush()
    des = Designation(organization_id=org.id, title="Software Engineer", level=3, department_id=dept.id, is_sample=True)
    db.add(des)
    seed_leave_types(db, org)
    seed_structure(db, org)
    db.flush()
    h = hash_password(DEMO_PASSWORD)
    first_emp = None
    for i in range(8):
        g = r.choice(["Male", "Female"])
        e = Employee(organization_id=org.id, employee_code=f"NW-{i + 1:03d}", first_name=r.choice(FIRST_M if g == "Male" else FIRST_F),
                     last_name=r.choice(LAST), work_email=f"nw{i + 1}@northwind.example", gender=g, department_id=dept.id,
                     designation_id=des.id, branch_id=br.id, shift_id=sh.id, status="active",
                     join_date=t0 - timedelta(days=200 + i * 20), is_sample=True)
        db.add(e)
        db.flush()
        db.add(EmployeeProfile(employee_id=e.id, national_id=f"NWPAN{i:04d}X", bank_account=f"9900{i:08d}"))
        first_emp = first_emp or e
    u = User(organization_id=org.id, email="admin@northwind.example", full_name="Northwind Admin", password_hash=h,
             employee_id=first_emp.id)
    u.roles = [UserRole(role_id=roles["company_admin"].id), UserRole(role_id=roles["hr_admin"].id)]
    db.add(u)
    db.add(Announcement(organization_id=org.id, title="Northwind internal: Q4 targets", body="Confidential to Northwind staff.",
                        category="company", publish_at=datetime.combine(t0 - timedelta(days=1), time(9)), is_sample=True))
    db.flush()


# ------------------------------------------------------------------ entry points
def seed_all(db: Session) -> None:
    seed_permissions(db)
    seed_spectov(db)
    seed_northwind(db)
    db.commit()


def create_schema(url: str | None = None) -> None:
    """Create tables with Alembic when available (production path), else metadata.create_all (tests)."""
    engine = get_engine(url)
    try:
        from alembic import command
        from alembic.config import Config
        cfg = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
        cfg.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "alembic"))
        cfg.set_main_option("sqlalchemy.url", str(engine.url.render_as_string(hide_password=False)))
        command.upgrade(cfg, "head")
    except Exception as exc:  # pragma: no cover - fallback keeps a fresh checkout runnable
        import logging
        logging.getLogger("hrms").warning("alembic upgrade failed (%s); creating tables from metadata", exc)
        Base.metadata.create_all(engine)


def ensure_seeded(url: str | None = None) -> bool:
    """Create the schema and seed sample data if the database has no organisations. Returns True if it seeded."""
    create_schema(url)
    db = get_sessionmaker(url)()
    try:
        if db.scalar(select(Organization.id).limit(1)) is not None:
            org = db.scalar(select(Organization).where(Organization.slug == "spectov", Organization.is_sample.is_(True)))
            if org is not None and seed_expertise(db, org):  # top up sample data created before these skills existed
                db.commit()
            return False
        seed_all(db)
        return True
    finally:
        db.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reset", action="store_true", help="drop all HR tables and reseed")
    a = ap.parse_args()
    if a.reset:
        Base.metadata.drop_all(get_engine())
        with get_engine().begin() as con:
            con.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    print("seeded" if ensure_seeded() else "already seeded")


if __name__ == "__main__":
    main()
