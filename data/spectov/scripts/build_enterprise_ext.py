"""Enterprise extension tables for SpectoV (all MOCK_SYNTHETIC).

Adds the operational tables NeuroRoute's enterprise RAG/SQL demo needs and that the
base dataset does not have: departments, an employee roster, customers, sales
transactions, support tickets, a monthly expense ledger and monthly operations metrics.

Every value is fictional and labelled MOCK_SYNTHETIC / SYNTHETIC, but the tables are
built to reconcile with the existing dataset:
- roster head-counts, hires, exits, female and remote counts match 03_employees
- sales per fiscal year add up exactly to mock revenue in 02_financials, and project
  invoices add up exactly to 05b_project_revenue_allocation
- the expense ledger adds up exactly to employee costs and other operating expenses
- cloud spend in operations equals the cloud category of the expense ledger
Names of people and organisations are generated from invented syllables so they do
not point at real people or companies, and never reuse the real directors' names.

Usage: python3 build_enterprise_ext.py   (writes tables/1x_*.csv and enterprise_ext.json)
"""
from __future__ import annotations

import csv
import json
import os
import random
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
TABLES = os.path.join(OUT, "tables")
SEED = 20261203
CREATED = "2026-12-03"
INCORP = date(2024, 6, 27)
FY = {"FY 2024-25": (date(2024, 6, 27), date(2025, 3, 31)), "FY 2025-26": (date(2025, 4, 1), date(2026, 3, 31))}
TICKETS_END = date(2026, 11, 30)  # support continues after the last financial year in the dataset

rng = random.Random(SEED)


def read(name: str) -> list[dict[str, str]]:
    with open(os.path.join(TABLES, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def common(record_id: str) -> dict[str, str]:
    return {"record_id": record_id, "data_status": "MOCK_SYNTHETIC", "verification_status": "SYNTHETIC",
            "source_url": "", "document_id": "", "created_at": CREATED, "last_updated": CREATED}


def fy_of(d: date) -> str:
    for fy, (a, b) in FY.items():
        if a <= d <= b:
            return fy
    return "FY 2026-27" if d > FY["FY 2025-26"][1] else "PRE-INCORPORATION"


def months(a: date, b: date) -> list[date]:
    out, d = [], date(a.year, a.month, 1)
    while d <= b:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def month_end(m: date) -> date:
    nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def rand_date(a: date, b: date) -> date:
    return a + timedelta(days=rng.randint(0, (b - a).days))


def split_exact(total: int, weights: list[float]) -> list[int]:
    """Split an integer total by weights so the parts sum exactly to the total."""
    s = sum(weights)
    parts = [int(total * w / s) for w in weights]
    parts[max(range(len(parts)), key=lambda i: weights[i])] += total - sum(parts)
    return parts


# ---------------------------------------------------------------- invented names
SYL = ["ve", "lo", "ran", "ti", "ra", "sha", "ka", "mi", "do", "na", "vi", "ar", "lu", "sen", "pra", "jo",
       "zen", "ta", "qui", "mor", "el", "da", "rin", "so", "va", "nor", "ix", "ul", "ka", "be"]


def pseudo_word(n: int = 3) -> str:
    return "".join(rng.choice(SYL) for _ in range(n)).capitalize()


FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Ishita", "Arjun", "Naina", "Vihaan", "Tara", "Kiran", "Anaya",
         "Dev", "Riya", "Neel", "Sana", "Yash", "Pooja", "Aditya", "Leela", "Omkar", "Zoya", "Farhan", "Ira"]
REAL_NAMES_TO_AVOID = {"shivang", "vanshmani"}  # real directors (01_company) are never used


def person_name(used: set[str]) -> str:
    while True:
        name = f"{rng.choice(FIRST)} {rng.choice('ABCDEGHKMNPRSTV')}."
        if name not in used and name.split()[0].lower() not in REAL_NAMES_TO_AVOID:
            used.add(name)
            return name


# ---------------------------------------------------------------- departments + roster
DEPTS = [
    ("DEPT-ENG", "eng_product", "Engineering & Product"),
    ("DEPT-BIZ", "business_sales", "Business & Sales"),
    ("DEPT-OPS", "ops_cs", "Operations & Customer Success"),
    ("DEPT-ADM", "admin_hr_fin", "Administration, HR & Finance"),
]
ROLES = {
    "DEPT-ENG": ["XR Developer", "ML Engineer", "Full-stack Developer", "3D Artist", "Product Designer", "QA Engineer"],
    "DEPT-BIZ": ["Account Manager", "Sales Executive", "Partnerships Lead"],
    "DEPT-OPS": ["Customer Success Associate", "Support Engineer", "Implementation Specialist"],
    "DEPT-ADM": ["Operations & Finance Associate"],
}


def build_roster(emp_rows: list[dict[str, str]]) -> list[dict]:
    emp = {(r["fiscal_year"], r["metric_key"]): float(r["value"]) for r in emp_rows if r["value"]}
    g = lambda fy, k: int(emp[(fy, k)])  # noqa: E731
    f25, f26 = "FY 2024-25", "FY 2025-26"
    # FY25: everyone hired in FY25, nobody leaves
    plan = []
    for dept, key, _ in DEPTS:
        plan += [(dept, f25)] * g(f25, key)
    assert len(plan) == g(f25, "new_hires") == g(f25, "total_employees")
    # FY26: net change per department = hires - exits; exits come from the two largest teams
    delta = {d: g(f26, k) - g(f25, k) for d, k, _ in DEPTS}
    exits_needed = g(f26, "attrition")
    exit_depts = ["DEPT-ENG", "DEPT-BIZ"][:exits_needed]
    hires26 = Counter({d: delta[d] + exit_depts.count(d) for d in delta})
    assert sum(hires26.values()) == g(f26, "new_hires")
    for d, n in hires26.items():
        plan += [(d, f26)] * n

    used: set[str] = set()
    people = []
    for i, (dept, fy) in enumerate(plan, start=1):
        a, b = FY[fy]
        start = a + timedelta(days=10) if fy == f25 else a
        people.append({"employee_id": f"EMP-{i:03d}", "dept_id": dept, "hire_date": rand_date(start, b - timedelta(days=20)),
                       "exit_date": None, "name": person_name(used), "role": rng.choice(ROLES[dept])})
    # exits in FY26: earliest-hired FY25 people of the chosen departments
    for d in exit_depts:
        leaver = next(p for p in people if p["dept_id"] == d and p["hire_date"] <= FY[f25][1] and not p["exit_date"]
                      and p["role"] not in ("Partnerships Lead",))
        leaver["exit_date"] = rand_date(date(2025, 7, 1), date(2026, 2, 28))
    # gender and work mode to match the year-end counts (exits are assigned male / office)
    def at_end(p, fy):
        return p["hire_date"] <= FY[fy][1] and (p["exit_date"] is None or p["exit_date"] > FY[fy][1])

    for field, key, yes, no in (("gender", "female", "Female", "Male"), ("work_mode", "remote_hybrid", "Remote/Hybrid", "Office")):
        for p in people:
            p[field] = no
        fy25_pool = [p for p in people if at_end(p, f25) and p["exit_date"] is None]
        for p in rng.sample(fy25_pool, g(f25, key)):
            p[field] = yes
        need26 = g(f26, key) - sum(1 for p in people if at_end(p, f26) and p[field] == yes)
        fy26_pool = [p for p in people if p["hire_date"] >= FY[f26][0]]
        for p in rng.sample(fy26_pool, need26):
            p[field] = yes
    heads = {}
    rows = []
    for p in people:
        heads.setdefault(p["dept_id"], p["employee_id"])
        rows.append({**common(p["employee_id"]), "employee_id": p["employee_id"], "full_name": p["name"],
                     "dept_id": p["dept_id"], "role": p["role"], "gender": p["gender"], "work_mode": p["work_mode"],
                     "hire_date": p["hire_date"].isoformat(), "exit_date": p["exit_date"].isoformat() if p["exit_date"] else "",
                     "status": "Exited" if p["exit_date"] else "Active", "location": rng.choice(["Ghaziabad", "Noida", "Delhi", "Remote"])})
    # verify against 03_employees
    for fy in (f25, f26):
        end = FY[fy][1]
        alive = [r for r in rows if r["hire_date"] <= end.isoformat() and (not r["exit_date"] or r["exit_date"] > end.isoformat())]
        assert len(alive) == g(fy, "total_employees"), fy
        for d, k, _ in DEPTS:
            assert sum(r["dept_id"] == d for r in alive) == g(fy, k), (fy, d)
        assert sum(r["gender"] == "Female" for r in alive) == g(fy, "female"), fy
        assert sum(r["work_mode"] == "Remote/Hybrid" for r in alive) == g(fy, "remote_hybrid"), fy
        a, b = FY[fy]
        assert sum(a.isoformat() <= r["hire_date"] <= b.isoformat() for r in rows) == g(fy, "new_hires")
        assert sum(bool(r["exit_date"]) and a.isoformat() <= r["exit_date"] <= b.isoformat() for r in rows) == g(fy, "attrition")
    dept_rows = []
    for d, k, name in DEPTS:
        dept_rows.append({**common(d), "dept_id": d, "dept_key": k, "name": name, "head_employee_id": heads[d],
                          "headcount_fy25_end": g(f25, k), "headcount_fy26_end": g(f26, k)})
    return dept_rows, rows


# ---------------------------------------------------------------- customers + sales
SEGMENTS = {"Education": ["K-12 School", "College", "Learning Centre"], "Accessibility": ["University", "NGO"],
            "Enterprise": ["Enterprise", "SME"], "Retail": ["Retail Brand"], "Culture": ["Museum"],
            "Analytics": ["School Group"], "AI Services": ["SaaS Company"], "Automation": ["Services Company"],
            "Media": ["Agency"]}
SUFFIX = {"K-12 School": "Public School", "College": "College", "Learning Centre": "Learning Centre",
          "University": "University", "NGO": "Foundation", "Enterprise": "Industries", "SME": "Solutions",
          "Retail Brand": "Retail", "Museum": "Heritage Museum", "School Group": "Schools Group",
          "SaaS Company": "Labs", "Services Company": "Services", "Agency": "Studios", "Manufacturer": "Fabrication Works"}
CITIES = [("Ghaziabad", "Uttar Pradesh"), ("Noida", "Uttar Pradesh"), ("Lucknow", "Uttar Pradesh"), ("Delhi", "Delhi"),
          ("Gurugram", "Haryana"), ("Jaipur", "Rajasthan"), ("Pune", "Maharashtra"), ("Bengaluru", "Karnataka"),
          ("Hyderabad", "Telangana"), ("Dehradun", "Uttarakhand"), ("Indore", "Madhya Pradesh"), ("Chandigarh", "Chandigarh")]


def build_customers_and_sales(projects, allocations, products, roster):
    am = [r["employee_id"] for r in roster if r["dept_id"] == "DEPT-BIZ"]
    customers = []
    used_names: set[str] = set()

    def new_customer(segment: str, since: date) -> dict:
        while True:
            name = f"{pseudo_word(rng.choice([2, 3]))} {SUFFIX[segment]}"
            if name not in used_names:
                used_names.add(name)
                break
        city, state = rng.choice(CITIES)
        cid = f"CUST-{len(customers) + 1:03d}"
        c = {**common(cid), "customer_id": cid, "name": name, "segment": segment, "city": city, "state": state,
             "customer_since": since.isoformat(), "account_manager_id": rng.choice(am), "status": "Active"}
        customers.append(c)
        return c

    mock_projects = [p for p in projects if p["data_status"] == "MOCK_SYNTHETIC"]
    proj_customer = {}
    for p in mock_projects:
        seg = "Manufacturer" if "manufacturing" in p["client_or_partner"].lower() else rng.choice(SEGMENTS.get(p["sector"], ["Enterprise"]))
        proj_customer[p["record_id"]] = new_customer(seg, date.fromisoformat(p["start_date"]) - timedelta(days=rng.randint(10, 40)))

    sellable = [p for p in products if p["data_status"] == "MOCK_SYNTHETIC" and p["launch_fiscal_year"] in FY
                and p["lifecycle_stage"] in ("Generally available", "Pilot")]
    for _ in range(60 - len(customers)):
        prod = rng.choice(sellable)
        a = max(FY[prod["launch_fiscal_year"]][0], INCORP + timedelta(days=30))
        seg = rng.choice(SEGMENTS.get(prod["category"], ["Enterprise"]))
        new_customer(seg, rand_date(a, date(2026, 2, 15)))

    sales = []

    def add_sale(d: date, cust: dict, prod_id: str, proj_id: str, qty: int, amount: int, kind: str):
        sid = f"SALE-{len(sales) + 1:04d}"
        sales.append({**common(sid), "sale_id": sid, "invoice_date": d.isoformat(), "fiscal_year": fy_of(d),
                      "month": d.strftime("%Y-%m"), "customer_id": cust["customer_id"], "product_id": prod_id,
                      "project_id": proj_id, "sale_type": kind, "quantity": qty, "unit_price_inr": round(amount / qty),
                      "amount_inr": amount, "payment_status": "Paid" if d < date(2026, 2, 1) else rng.choice(["Paid", "Paid", "Pending"]),
                      "channel": rng.choice(["Direct", "Direct", "Partner", "Inbound web"])})

    # project invoices: milestone billing inside each project's active window, summing to 05b exactly
    pmap = {p["record_id"]: p for p in mock_projects}
    for a in allocations:
        p = pmap[a["project_id"]]
        a0, b0 = FY[a["fiscal_year"]]
        s, e = max(date.fromisoformat(p["start_date"]), a0), min(date.fromisoformat(p["end_date"]), b0)
        n = 1 if (e - s).days < 60 else rng.choice([2, 3])
        parts = split_exact(int(a["revenue_inr"]), [rng.uniform(0.8, 1.2) for _ in range(n)])
        for i, amt in enumerate(parts):
            d = s + timedelta(days=int((e - s).days * (i + 1) / n))
            add_sale(d, proj_customer[p["record_id"]], p["linked_products"].split(";")[0], p["record_id"], 1, amt, "Project milestone")

    # product licences: the rest of each year's revenue
    revenue = {fy: int(next(r["value_inr"] for r in read("02_financials.csv")
                            if r["fiscal_year"] == fy and r["metric_key"] == "revenue")) for fy in FY}
    for fy, (a0, b0) in FY.items():
        remainder = revenue[fy] - sum(s["amount_inr"] for s in sales if s["fiscal_year"] == fy)
        avail = [p for p in sellable if p["launch_fiscal_year"] == "FY 2024-25" or fy == "FY 2025-26"]
        n = 140 if fy == "FY 2024-25" else 210
        amounts = split_exact(remainder, [rng.lognormvariate(0, 0.6) for _ in range(n)])
        project_only = {pc["customer_id"] for pc in proj_customer.values()}
        for amt in amounts:
            prod = rng.choice(avail)
            launch = FY[prod["launch_fiscal_year"]][0]
            cand = [c for c in customers if date.fromisoformat(c["customer_since"]) <= b0
                    and (c["customer_id"] not in project_only or rng.random() < 0.1)]
            cust = rng.choice(cand)
            lo = max(a0 + timedelta(days=15), launch, date.fromisoformat(cust["customer_since"]))
            d = rand_date(lo, b0) if lo <= b0 else b0
            qty = rng.choice([1, 1, 2, 3, 5, 10])
            add_sale(d, cust, prod["record_id"], "", qty, amt, "Product licence")
    sales.sort(key=lambda s: (s["invoice_date"], s["sale_id"]))
    for i, s in enumerate(sales, start=1):
        s["sale_id"] = s["record_id"] = f"SALE-{i:04d}"
    # churned customers: no purchase in the last 6 months of FY26
    last = defaultdict(str)
    for s in sales:
        last[s["customer_id"]] = max(last[s["customer_id"]], s["invoice_date"])
    for c in customers:
        if not last[c["customer_id"]]:
            c["status"] = "Prospect"
        elif last[c["customer_id"]] < "2025-09-30":
            c["status"] = "Inactive"
    for fy in FY:
        assert sum(s["amount_inr"] for s in sales if s["fiscal_year"] == fy) == revenue[fy], fy
    for a in allocations:
        got = sum(s["amount_inr"] for s in sales if s["project_id"] == a["project_id"] and s["fiscal_year"] == a["fiscal_year"])
        assert got == int(a["revenue_inr"]), a
    return customers, sales


# ---------------------------------------------------------------- support tickets
TICKET_TEMPLATES = {
    "Bug": [
        ("App crashes when opening a lesson", "The {product} app closes as soon as students open the {thing} module on Android tablets. This has happened {n} times this week."),
        ("Login fails after update", "Since the last update our staff cannot log in to {product}; the page shows an authentication error. {impact}."),
        ("Report export broken", "Exporting the monthly report from {product} produces an empty file. {impact}."),
    ],
    "Performance": [
        ("Very slow loading", "{product} takes more than {n} seconds to load 3D scenes on our school network. {impact}."),
        ("Timeouts during peak hours", "Between 10 and 11 am the {product} dashboard times out for most users. {impact}."),
    ],
    "Accessibility": [
        ("Screen reader cannot read buttons", "Visually impaired students say the screen reader skips the main buttons in {product}. This blocks them from finishing tasks."),
        ("Low contrast text", "Some pages in {product} use light grey text that our learners with low vision cannot read."),
    ],
    "Billing": [
        ("Invoice amount looks wrong", "Our latest invoice for {product} seems higher than the agreed quote. Please share the breakdown."),
        ("Payment not reflected", "We paid the {product} invoice {n} days ago but the account still shows the payment as pending."),
    ],
    "How-to": [
        ("How do I add new users?", "Could you explain how to add {n} new teachers to {product} without creating separate accounts?"),
        ("Training request", "Our new staff need a walkthrough of {product}. Can you schedule a session?"),
    ],
    "Feature request": [
        ("Hindi language support", "Please add Hindi voice and text support to {product}; many of our users prefer it."),
        ("Offline mode", "Our rural centres have poor connectivity. Can {product} work offline and sync later?"),
    ],
    "Data/Privacy": [
        ("Request to delete student data", "A parent asked us to delete their child's data from {product}. What is the process and timeline?"),
        ("Where is data stored?", "Our management wants to know where {product} stores student data and who can access it."),
    ],
}
IMPACTS = ["Classes are disrupted", "Our team is losing time every day", "This is urgent for us",
           "It affects about {n} users", "We have a review with management next week"]
THINGS = ["chemistry", "solar system", "alphabet", "safety drill", "reading", "geometry"]


def build_tickets(customers, sales, products, roster):
    agents = [r for r in roster if r["dept_id"] == "DEPT-OPS"]
    pname = {p["record_id"]: p["name"] for p in products}
    bought = defaultdict(list)
    for s in sales:
        bought[s["customer_id"]].append((s["invoice_date"], s["product_id"]))
    tickets = []
    weights = {"Bug": 22, "Performance": 14, "Accessibility": 8, "Billing": 10, "How-to": 24, "Feature request": 12, "Data/Privacy": 6}
    target = 360
    buyers = [c for c in customers if bought[c["customer_id"]]]
    while len(tickets) < target:
        c = rng.choice(buyers)
        first_date, prod = rng.choice(bought[c["customer_id"]])
        start = date.fromisoformat(first_date) + timedelta(days=3)
        # more tickets as the customer base grows, and some in 2026-27
        created = rand_date(start, min(TICKETS_END, start + timedelta(days=420)))
        cat = rng.choices(list(weights), weights=list(weights.values()))[0]
        subj, body = rng.choice(TICKET_TEMPLATES[cat])
        n = rng.choice([3, 4, 5, 8, 12, 20, 40])
        text = body.format(product=pname[prod], thing=rng.choice(THINGS), n=n,
                           impact=rng.choice(IMPACTS).format(n=n * 5))
        priority = {"Bug": ["P2", "P2", "P1"], "Performance": ["P2", "P3"], "Accessibility": ["P1", "P2"],
                    "Billing": ["P3"], "How-to": ["P4"], "Feature request": ["P4"], "Data/Privacy": ["P2"]}[cat]
        pr = rng.choice(priority)
        hours = {"P1": 6, "P2": 20, "P3": 40, "P4": 60}[pr] * rng.lognormvariate(0, 0.5)
        agent_pool = [a for a in agents if a["hire_date"] <= created.isoformat() and (not a["exit_date"] or a["exit_date"] > created.isoformat())] or agents
        created_dt = datetime.combine(created, datetime.min.time()) + timedelta(hours=rng.randint(9, 18), minutes=rng.randint(0, 59))
        resolved = created_dt + timedelta(hours=hours)
        open_ = resolved.date() > TICKETS_END
        sentiment = "Negative" if cat in ("Bug", "Performance", "Accessibility", "Billing") else rng.choice(["Neutral", "Neutral", "Positive"])
        tid = f"TCK-{len(tickets) + 1:04d}"
        tickets.append({**common(tid), "ticket_id": tid, "created_at": created_dt.isoformat(timespec="minutes"),
                        "customer_id": c["customer_id"], "product_id": prod, "category": cat, "priority": pr,
                        "subject": subj, "description": text, "sentiment": sentiment,
                        "status": "Open" if open_ else "Resolved", "assigned_to": rng.choice(agent_pool)["employee_id"],
                        "resolved_at": "" if open_ else resolved.isoformat(timespec="minutes"),
                        "resolution_hours": "" if open_ else round(hours, 1),
                        "csat": "" if open_ else (rng.choice([1, 2, 3]) if hours > 48 else rng.choice([3, 4, 5, 5]))})
    tickets.sort(key=lambda t: t["created_at"])
    for i, t in enumerate(tickets, start=1):
        t["ticket_id"] = t["record_id"] = f"TCK-{i:04d}"
    return tickets


# ---------------------------------------------------------------- expenses + operations
OTHER_CATEGORIES = {  # share of other operating expenses, by department
    "Cloud & infrastructure": {"DEPT-ENG": 1.0},
    "Software & tools": {"DEPT-ENG": 0.6, "DEPT-BIZ": 0.15, "DEPT-OPS": 0.15, "DEPT-ADM": 0.1},
    "Hardware & XR devices": {"DEPT-ENG": 1.0},
    "Marketing & events": {"DEPT-BIZ": 1.0},
    "Travel & client visits": {"DEPT-BIZ": 0.6, "DEPT-OPS": 0.4},
    "Office & admin": {"DEPT-ADM": 1.0},
    "Professional fees": {"DEPT-ADM": 1.0},
}
CATEGORY_SHARE = {"FY 2024-25": [0.20, 0.12, 0.18, 0.16, 0.10, 0.14, 0.10],
                  "FY 2025-26": [0.24, 0.13, 0.12, 0.17, 0.11, 0.13, 0.10]}


def build_expenses(fin, roster):
    rows = []
    for fy, (a, b) in FY.items():
        emp_total = int(fin[(fy, "employee_costs")])
        other_total = int(fin[(fy, "other_operating_expenses")])
        ms = months(a, b)
        # employee costs by department in proportion to person-days employed
        person_days = Counter()
        for r in roster:
            h = date.fromisoformat(r["hire_date"])
            x = date.fromisoformat(r["exit_date"]) if r["exit_date"] else b
            for m in ms:
                s, e = max(h, m, a), min(x, month_end(m), b)
                if e >= s:
                    person_days[(r["dept_id"], m)] += (e - s).days + 1
        keys = sorted(person_days)
        parts = split_exact(emp_total, [person_days[k] for k in keys])
        for (dept, m), amt in zip(keys, parts):
            rows.append((fy, m, dept, "Employee costs", amt))
        # other opex: category share x department split x month (growing through the year)
        cat_amounts = split_exact(other_total, CATEGORY_SHARE[fy])
        for (cat, split), cat_total in zip(OTHER_CATEGORIES.items(), cat_amounts):
            depts = list(split)
            dept_amounts = split_exact(cat_total, [split[d] for d in depts])
            for d, d_total in zip(depts, dept_amounts):
                mw = [(1 + 0.04 * i) * (1.6 if cat == "Marketing & events" and m.month in (12, 2) else 1) for i, m in enumerate(ms)]
                if fy == "FY 2024-25":
                    mw[0] *= (month_end(ms[0]) - a).days / 30
                for m, amt in zip(ms, split_exact(d_total, mw)):
                    rows.append((fy, m, d, cat, amt))
    out = []
    for i, (fy, m, d, cat, amt) in enumerate(sorted(rows, key=lambda r: (r[1], r[2], r[3])), start=1):
        rid = f"EXP-{i:04d}"
        out.append({**common(rid), "expense_id": rid, "fiscal_year": fy, "month": m.strftime("%Y-%m"),
                    "dept_id": d, "category": cat, "amount_inr": amt})
    for fy in FY:
        assert sum(r["amount_inr"] for r in out if r["fiscal_year"] == fy and r["category"] == "Employee costs") == int(fin[(fy, "employee_costs")])
        assert sum(r["amount_inr"] for r in out if r["fiscal_year"] == fy) == int(fin[(fy, "operating_expenses")])
    return out


def build_operations(expenses, tickets, sales, customers):
    rows = []
    ms = months(FY["FY 2024-25"][0], TICKETS_END)
    cloud = defaultdict(int)
    for e in expenses:
        if e["category"] == "Cloud & infrastructure":
            cloud[e["month"]] += e["amount_inr"]
    for m in ms:
        key = m.strftime("%Y-%m")
        mt = [t for t in tickets if t["created_at"][:7] == key]
        res = [float(t["resolution_hours"]) for t in tickets if t["resolved_at"][:7] == key and t["resolution_hours"] != ""]
        active = {s["customer_id"] for s in sales if s["invoice_date"][:7] <= key and s["invoice_date"] >= (m - timedelta(days=365)).isoformat()}
        incidents = rng.choice([0, 0, 1, 1, 2, 3])
        p1 = sum(1 for _ in range(incidents) if rng.random() < 0.25)
        downtime_min = incidents * rng.randint(5, 40) + p1 * rng.randint(30, 120)
        days = (month_end(m) - m).days + 1
        uptime = round(100 * (1 - downtime_min / (days * 24 * 60)), 3)
        metrics = {
            "cloud_spend_inr": cloud.get(key, ""),
            "uptime_pct": uptime,
            "incidents": incidents,
            "p1_incidents": p1,
            "deployments": rng.randint(4, 12) if m >= date(2024, 8, 1) else rng.randint(0, 3),
            "tickets_opened": len(mt),
            "tickets_resolved": len(res),
            "avg_resolution_hours": round(sum(res) / len(res), 1) if res else "",
            "active_customers_trailing_12m": len(active),
        }
        for k, v in metrics.items():
            rid = f"OPS-{key}-{k.upper()}"
            rows.append({**common(rid), "month": key, "fiscal_year": fy_of(month_end(m)), "metric_key": k, "value": v,
                         "notes": "cloud spend equals the Cloud & infrastructure expense ledger" if k == "cloud_spend_inr" else ""})
    return rows


def write(name: str, rows: list[dict]) -> None:
    with open(os.path.join(TABLES, name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    fin_rows = read("02_financials.csv")
    fin = {(r["fiscal_year"], r["metric_key"]): float(r["value_inr"]) for r in fin_rows if r["value_inr"]}
    depts, roster = build_roster(read("03_employees.csv"))
    customers, sales = build_customers_and_sales(read("05_projects.csv"), read("05b_project_revenue_allocation.csv"),
                                                 read("04_products.csv"), roster)
    tickets = build_tickets(customers, sales, read("04_products.csv"), roster)
    expenses = build_expenses(fin, roster)
    ops = build_operations(expenses, tickets, sales, customers)
    out = {"10_departments": depts, "11_employee_roster": roster, "12_customers": customers,
           "13_sales_transactions": sales, "14_support_tickets": tickets, "15_expenses": expenses,
           "16_operations_monthly": ops}
    for name, rows in out.items():
        write(f"{name}.csv", rows)
    summary = {k: len(v) for k, v in out.items()}
    with open(os.path.join(OUT, "enterprise_ext.json"), "w", encoding="utf-8") as f:
        json.dump({"version": "1.0.0", "seed": SEED, "created_at": CREATED, "data_status": "MOCK_SYNTHETIC",
                   "tables": summary, "checks": [
                       "Roster head-counts, hires, exits, female and remote counts match 03_employees (FY25, FY26)",
                       "Sales per fiscal year sum exactly to mock revenue in 02_financials",
                       "Project milestone invoices sum exactly to 05b_project_revenue_allocation",
                       "Expense ledger sums exactly to employee costs and operating expenses per fiscal year",
                       "Operations cloud spend equals the Cloud & infrastructure expense category",
                       "No sale before a product's launch year or the customer's start date; no real person names",
                   ]}, f, indent=1)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
