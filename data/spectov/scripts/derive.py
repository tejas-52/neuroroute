"""Turns spectov_data into normalised record tables and checks consistency."""
from datetime import date

import spectov_data as D

COMMON = ["record_id", "data_status", "verification_status", "source_url",
          "document_id", "created_at", "last_updated"]


def common(record_id, data_status, verification, source_url="", document_id=""):
    return {"record_id": record_id, "data_status": data_status,
            "verification_status": verification, "source_url": source_url,
            "document_id": document_id, "created_at": D.CREATED_AT,
            "last_updated": D.CREATED_AT}


def fy_short(fy):  # "FY 2024-25" -> "FY25"
    return "FY" + fy[-2:]


def inr(n):
    """Indian digit grouping: 1850000 -> '18,50,000'."""
    neg = n < 0
    s = str(int(round(abs(n))))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if neg else "") + "₹" + s


# ---------------------------------------------------------------- financials
def financial_values():
    """Returns {metric_key: {fy: value}} including derived lines."""
    v = {}
    for k, (_, a, b) in D.FIN_INPUT.items():
        v[k] = {"FY 2024-25": a, "FY 2025-26": b}
    out = {}
    for fy in D.ACTIVE_FY:
        g = {k: v[k][fy] for k in v}
        g["total_income"] = g["revenue"] + g["other_income"]
        g["other_operating_expenses"] = g["operating_expenses"] - g["employee_costs"]
        g["ebitda"] = g["total_income"] - g["operating_expenses"]
        g["pbt"] = g["ebitda"] - g["depreciation"] - g["interest"]
        g["pat"] = g["pbt"] - g["tax_expense"]
        out[fy] = g
    # Balance sheet: equity = share capital + accumulated profit (no dividends).
    reserves = 0
    for fy in D.ACTIVE_FY:
        g = out[fy]
        reserves += g["pat"]
        g["share_capital"] = D.SHARE_CAPITAL
        g["reserves_and_surplus"] = reserves
        g["total_equity"] = D.SHARE_CAPITAL + reserves
        g["total_liabilities"] = g["total_assets"] - g["total_equity"]
    return out


FIN_LABELS = {k: lab for k, (lab, _, _) in D.FIN_INPUT.items()}
FIN_LABELS.update({
    "total_income": "Total income",
    "other_operating_expenses": "Other operating expenses (excl. employee costs)",
    "ebitda": "EBITDA",
    "pbt": "Profit before tax",
    "pat": "Profit after tax",
    "share_capital": "Share capital (paid-up)",
    "reserves_and_surplus": "Reserves and surplus",
    "total_equity": "Total equity",
    "total_liabilities": "Total liabilities",
})
FIN_FORMULA = {
    "total_income": "revenue + other_income",
    "other_operating_expenses": "operating_expenses - employee_costs",
    "ebitda": "total_income - operating_expenses",
    "pbt": "ebitda - depreciation - interest",
    "pat": "pbt - tax_expense",
    "reserves_and_surplus": "cumulative pat (no dividends)",
    "total_equity": "share_capital + reserves_and_surplus",
    "total_liabilities": "total_assets - total_equity",
}
FIN_ORDER = ["revenue", "other_income", "total_income", "operating_expenses",
             "employee_costs", "other_operating_expenses", "ebitda", "depreciation",
             "interest", "pbt", "tax_expense", "pat", "total_assets", "share_capital",
             "reserves_and_surplus", "total_equity", "total_liabilities", "cash_and_bank"]


def financial_ratios(fin, emp):
    r = {}
    for fy in D.ACTIVE_FY:
        g = fin[fy]
        r[fy] = {
            "ebitda_margin_pct": round(100 * g["ebitda"] / g["revenue"], 1),
            "pat_margin_pct": round(100 * g["pat"] / g["revenue"], 1),
            "effective_tax_rate_pct": round(100 * g["tax_expense"] / g["pbt"], 1),
            "employee_cost_pct_of_revenue": round(100 * g["employee_costs"] / g["revenue"], 1),
            "revenue_per_employee_inr": round(g["revenue"] / emp[fy]["total_employees"]),
            "employee_cost_per_employee_inr": round(g["employee_costs"] / emp[fy]["total_employees"]),
            "cash_pct_of_assets": round(100 * g["cash_and_bank"] / g["total_assets"], 1),
        }
    a, b = fin["FY 2024-25"], fin["FY 2025-26"]
    r["growth"] = {k: round(100 * (b[k] - a[k]) / a[k], 1) for k in
                   ["revenue", "total_income", "ebitda", "pat", "total_assets", "employee_costs"]}
    return r


def table_financials():
    fin = financial_values()
    rows = []
    for k in FIN_ORDER:
        for fy in D.FISCAL_YEARS:
            start, end = D.FY_RANGES[fy]
            rid = f"FIN-{fy_short(fy)}-{k.upper()}"
            if fy in D.PRE_INCORP:
                c = common(rid, "NOT_APPLICABLE", "NOT_APPLICABLE")
                val = ""
            elif k == "share_capital":
                c = common(rid, "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", D.URL_MCA, "DOC-006")
                val = fin[fy][k]
            else:
                doc = "DOC-021" if fy == "FY 2024-25" else "DOC-022"
                c = common(rid, "MOCK_SYNTHETIC", "SYNTHETIC", "", doc)
                val = fin[fy][k]
            rows.append({**c, "fiscal_year": fy, "period_start": start.isoformat(),
                         "period_end": end.isoformat(), "metric_key": k,
                         "metric": FIN_LABELS[k], "value_inr": val,
                         "formula": FIN_FORMULA.get(k, "input"),
                         "notes": ("Partial first financial year: 27 Jun 2024 to 31 Mar 2025 (278 days)"
                                   if fy == "FY 2024-25" else
                                   "Pre-incorporation year" if fy in D.PRE_INCORP else "")})
    return rows


# ----------------------------------------------------------------- employees
def employee_values():
    return {fy: {k: v[i] for k, v in ((k, (a, b)) for k, (_, a, b) in D.EMP.items())}
            for i, fy in enumerate(D.ACTIVE_FY)}


def table_employees():
    emp = employee_values()
    rows = []
    derived = {}
    prev = 0
    for fy in D.ACTIVE_FY:
        e = emp[fy]
        avg = (prev + e["total_employees"]) / 2
        derived[fy] = {
            "female_pct": round(100 * e["female"] / e["total_employees"], 1),
            "remote_hybrid_pct": round(100 * e["remote_hybrid"] / e["total_employees"], 1),
            "attrition_rate_pct": round(100 * e["attrition"] / avg, 1) if prev else 0.0,
            "eng_share_pct": round(100 * e["eng_product"] / e["total_employees"], 1),
        }
        prev = e["total_employees"]
    labels = {k: lab for k, (lab, _, _) in D.EMP.items()}
    labels.update({"female_pct": "Female employees (%)", "remote_hybrid_pct": "Remote / hybrid (%)",
                   "attrition_rate_pct": "Attrition rate on average headcount (%)",
                   "eng_share_pct": "Engineering & Product share (%)"})
    for k in list(D.EMP) + ["female_pct", "remote_hybrid_pct", "attrition_rate_pct", "eng_share_pct"]:
        for fy in D.FISCAL_YEARS:
            rid = f"EMP-{fy_short(fy)}-{k.upper()}"
            if fy in D.PRE_INCORP:
                c, val = common(rid, "NOT_APPLICABLE", "NOT_APPLICABLE"), ""
            else:
                doc = "DOC-019" if fy == "FY 2024-25" else "DOC-020"
                c = common(rid, "MOCK_SYNTHETIC", "SYNTHETIC", "", doc)
                val = emp[fy][k] if k in emp[fy] else derived[fy][k]
            rows.append({**c, "fiscal_year": fy, "metric_key": k, "metric": labels[k], "value": val})
    return rows, emp, derived


# ------------------------------------------------------------------ products
def table_products():
    proj_by_prod = {}
    for p in D.PROJECTS:
        for prd in filter(None, p[10].split(";")):
            proj_by_prod.setdefault(prd, []).append(p[0])
    rows = []
    for (pid, name, desc, cat, otype, seg, stage, launch, price, status) in D.PRODUCTS:
        pub = status == "PUBLICLY_REPORTED"
        src = D.URL_WEBSITE if pub else ""
        doc = ("DOC-005" if pid == "PRD-001" else "DOC-002") if pub else "DOC-012"
        rows.append({**common(pid, status, "NEEDS_SOURCE_CHECK" if pub else "SYNTHETIC", src, doc),
                     "name": name, "description": desc, "category": category_fix(cat),
                     "offering_type": otype, "target_segment": seg, "lifecycle_stage": stage,
                     "launch_fiscal_year": launch or ("UNKNOWN" if pub else "Not launched"),
                     "pricing_model": price,
                     "related_projects": ";".join(proj_by_prod.get(pid, []))})
    return rows


def category_fix(c):
    return c


# ------------------------------------------------------------------ projects
def fy_of(d):
    for fy, (s, e) in D.FY_RANGES.items():
        if s <= d <= e:
            return fy
    return "FY 2026-27" if d >= date(2026, 4, 1) else None


def project_allocation():
    """Pro-rates each mock contract value across fiscal years by days."""
    alloc = []
    for p in D.PROJECTS:
        pid, start, end, value = p[0], p[5], p[6], p[8]
        if value is None:
            continue
        total_days = (end - start).days + 1
        for fy in D.ACTIVE_FY:
            s, e = D.FY_RANGES[fy]
            ov = (min(end, e) - max(start, s)).days + 1
            if ov > 0:
                alloc.append({"project_id": pid, "fiscal_year": fy, "days": ov,
                              "revenue_inr": round(value * ov / total_days)})
    return alloc


def active_in(p, fy):
    s, e = D.FY_RANGES[fy]
    return p[5] is not None and p[5] <= e and p[6] >= s


def table_projects():
    rows = []
    for p in D.PROJECTS:
        (pid, name, sector, client, desc, start, end, status, value, outcome,
         prods, acc, dstatus) = p
        pub = dstatus == "PUBLICLY_REPORTED"
        if pid == "PROJ-005":
            src, doc, ver = D.URL_SNH, "DOC-009", "WEB_CONFIRMED"
        elif pub:
            src, doc, ver = D.URL_LINKEDIN, "DOC-005" if pid in ("PROJ-001", "PROJ-002", "PROJ-003") else "DOC-004", "NEEDS_SOURCE_CHECK"
        else:
            src, doc, ver = "", case_study_doc(pid), "SYNTHETIC"
        fys = [fy for fy in D.ACTIVE_FY if active_in(p, fy)]
        if pid == "PROJ-005":
            fys = ["FY 2026-27"]
        rows.append({**common(pid, dstatus, ver, src, doc), "name": name, "sector": sector,
                     "client_or_partner": client, "description": desc,
                     "start_date": start.isoformat() if start else "UNKNOWN",
                     "end_date": end.isoformat() if end else "UNKNOWN",
                     "duration_days": (end - start).days + 1 if start else "",
                     "fiscal_years_active": ";".join(fys) if fys else "UNKNOWN",
                     "status": status,
                     "mock_contract_value_inr": value if value is not None else "",
                     "mock_outcome": outcome or "",
                     "linked_products": prods,
                     "accessibility_component": "Yes" if acc else "No"})
    return rows


def case_study_doc(pid):
    return {"PROJ-006": "DOC-030", "PROJ-007": "DOC-031", "PROJ-013": "DOC-031",
            "PROJ-010": "DOC-032", "PROJ-019": "DOC-033", "PROJ-014": "DOC-034"}.get(pid, "DOC-012")


# ----------------------------------------------------------------------- ESG
def table_esg(fin):
    rows = []
    derived = {}
    for i, fy in enumerate(D.ACTIVE_FY):
        e = {k: v[1 + i] for k, v in D.ESG.items()}
        grid_kwh = e["electricity_kwh"] * (1 - e["renewable_pct"] / 100)
        derived[fy] = {
            "scope1_2_total_tco2e": round(e["scope1_tco2e"] + e["scope2_tco2e"], 1),
            "implied_grid_factor_tco2_per_mwh": round(e["scope2_tco2e"] / (grid_kwh / 1000), 3),
            "emissions_per_employee_tco2e": None,  # filled below
            "emissions_intensity_tco2e_per_inr_crore": round(
                (e["scope1_tco2e"] + e["scope2_tco2e"]) / (fin[fy]["revenue"] / 1e7), 1),
        }
    labels = {k: lab for k, (lab, _, _) in D.ESG.items()}
    labels.update({"scope1_2_total_tco2e": "Scope 1 + 2 emissions (tCO2e)",
                   "implied_grid_factor_tco2_per_mwh": "Implied grid emission factor (tCO2/MWh)",
                   "emissions_per_employee_tco2e": "Scope 1 + 2 per employee (tCO2e)",
                   "emissions_intensity_tco2e_per_inr_crore": "Scope 1 + 2 per INR crore revenue (tCO2e)"})
    return rows, derived, labels


def build_esg_rows(fin, emp):
    _, derived, labels = table_esg(fin)
    rows = []
    for fy in D.ACTIVE_FY:
        derived[fy]["emissions_per_employee_tco2e"] = round(
            derived[fy]["scope1_2_total_tco2e"] / emp[fy]["total_employees"], 2)
    keys = list(D.ESG) + list(derived["FY 2024-25"])
    for k in keys:
        for fy in D.FISCAL_YEARS:
            rid = f"ESG-{fy_short(fy)}-{k.upper()}"
            if fy in D.PRE_INCORP:
                c, val = common(rid, "NOT_APPLICABLE", "NOT_APPLICABLE"), ""
            else:
                doc = "DOC-023" if fy == "FY 2024-25" else "DOC-024"
                c = common(rid, "MOCK_SYNTHETIC", "SYNTHETIC", "", doc)
                val = D.ESG[k][1 + D.ACTIVE_FY.index(fy)] if k in D.ESG else derived[fy][k]
            rows.append({**c, "fiscal_year": fy, "metric_key": k, "metric": labels[k], "value": val})
    return rows, derived


# ---------------------------------------------------------------- governance
def table_governance():
    rows = []
    for key, label, a, b in D.GOV:
        for fy in D.FISCAL_YEARS:
            rid = f"GOV-{fy_short(fy)}-{key.upper()}"
            if fy in D.PRE_INCORP:
                c, val = common(rid, "NOT_APPLICABLE", "NOT_APPLICABLE"), ""
            else:
                doc = {"FY 2024-25": "DOC-025", "FY 2025-26": "DOC-026"}[fy]
                if key.startswith("board_meeting"):
                    doc = "DOC-027" if fy == "FY 2024-25" else "DOC-028"
                c = common(rid, "MOCK_SYNTHETIC", "SYNTHETIC", "", doc)
                val = a if fy == "FY 2024-25" else b
            rows.append({**c, "fiscal_year": fy, "field_key": key, "field": label, "value": val})
    return rows


# ----------------------------------------------------------------- documents
def table_documents():
    rows = []
    for (did, name, dtype, status, url, rel, fy) in D.DOCS:
        ver = {"PUBLICLY_REPORTED": "NEEDS_SOURCE_CHECK", "PENDING_RETRIEVAL": "PENDING",
               "MOCK_SYNTHETIC": "SYNTHETIC"}[status]
        if did in ("DOC-001", "DOC-009"):
            ver = "WEB_CONFIRMED"
        kb = f"kb/{did}.md"
        content = ("Full synthetic text in knowledge base" if status == "MOCK_SYNTHETIC" else
                   "Not retrieved; filing must be downloaded from MCA" if status == "PENDING_RETRIEVAL" else
                   "Summary of confirmed facts only; full page content not captured")
        rows.append({**common(did, status, ver, url, did), "name": name, "document_type": dtype,
                     "related_tables": rel, "fiscal_year": fy or "",
                     "content_status": content, "kb_file": kb})
    return rows


# ------------------------------------------------------------------- company
def table_company():
    rows = []
    for i, (key, field, value, status, ver, src, doc) in enumerate(D.COMPANY, 1):
        rows.append({**common(f"CO-001-F{i:02d}", status, ver, src, doc),
                     "company_id": "CO-001", "field_key": key, "field": field, "value": value,
                     "checked_on": D.CHECKED_ON if ver == "WEB_CONFIRMED" else ""})
    return rows


# --------------------------------------------------------------- validation
def validate():
    """Raises AssertionError on any inconsistency. Returns a list of check names."""
    checks = []
    fin = financial_values()
    # Totals stated in the source tables must still hold.
    expect = {"FY 2024-25": dict(total_income=1895000, ebitda=385000, pbt=295000, pat=221000),
              "FY 2025-26": dict(total_income=4365000, ebitda=955000, pbt=805000, pat=604000)}
    for fy, ex in expect.items():
        for k, v in ex.items():
            assert fin[fy][k] == v, (fy, k, fin[fy][k], v)
    checks.append("P&L subtotals match the source tables")
    for fy in D.ACTIVE_FY:
        g = fin[fy]
        assert g["total_assets"] == g["total_liabilities"] + g["total_equity"]
        assert g["cash_and_bank"] <= g["total_assets"]
        assert g["employee_costs"] < g["operating_expenses"]
        assert 20 <= 100 * g["tax_expense"] / g["pbt"] <= 30
    checks.append("Balance sheet balances; equity = paid-up capital + retained profit")

    emp = employee_values()
    prev = 0
    for fy in D.ACTIVE_FY:
        e = emp[fy]
        assert sum(e[d] for d in D.DEPARTMENTS) == e["total_employees"], fy
        assert prev + e["new_hires"] - e["attrition"] == e["total_employees"], fy
        assert e["female"] <= e["total_employees"] and e["remote_hybrid"] <= e["total_employees"]
        esg_f = D.ESG["female_workforce_pct"][1 + D.ACTIVE_FY.index(fy)]
        assert abs(100 * e["female"] / e["total_employees"] - esg_f) < 0.06, fy
        prev = e["total_employees"]
    checks.append("Departments sum to headcount; hires minus exits roll forward; ESG female % matches")

    for fy in D.ACTIVE_FY:
        n = sum(1 for p in D.PROJECTS if p[11] and active_in(p, fy))
        assert n == D.ESG["accessibility_projects"][1 + D.ACTIVE_FY.index(fy)], (fy, n)
    checks.append("ESG accessibility-project count equals accessibility projects active that year")

    alloc = project_allocation()
    for fy in D.ACTIVE_FY:
        s = sum(a["revenue_inr"] for a in alloc if a["fiscal_year"] == fy)
        assert s <= fin[fy]["revenue"], (fy, s)
    checks.append("Mock project revenue fits inside mock revenue each year")

    for p in D.PROJECTS:
        if p[5]:
            assert p[5] >= D.INCORPORATION and p[6] >= p[5], p[0]
    checks.append("No project starts before incorporation; end dates follow start dates")

    for fy in D.ACTIVE_FY:
        e = {k: v[1 + D.ACTIVE_FY.index(fy)] for k, v in D.ESG.items()}
        f = e["scope2_tco2e"] / (e["electricity_kwh"] * (1 - e["renewable_pct"] / 100) / 1000)
        assert 0.6 <= f <= 0.85, (fy, f)
    checks.append("Scope 2 emissions imply a grid factor in India's typical range (about 0.7 tCO2/MWh)")

    gov = {k: (a, b) for k, _, a, b in D.GOV}
    for i, fy in enumerate(D.ACTIVE_FY):
        dates = [date.fromisoformat(x.strip()) for x in gov["board_meeting_dates"][i].split(";")]
        assert len(dates) == gov["board_meetings"][i]
        s, e = D.FY_RANGES[fy]
        assert all(s <= d <= e for d in dates)
    allm = [date.fromisoformat(x.strip()) for i in range(2) for x in gov["board_meeting_dates"][i].split(";")]
    assert (allm[0] - D.INCORPORATION).days <= 30
    assert all((b - a).days <= 120 for a, b in zip(allm, allm[1:]))
    checks.append("Board meetings: first within 30 days of incorporation, gaps of 120 days or less")

    ids = [p[0] for p in D.PRODUCTS] + [p[0] for p in D.PROJECTS] + [d[0] for d in D.DOCS]
    assert len(ids) == len(set(ids))
    assert len(D.PRODUCTS) == 30 and len(D.PROJECTS) == 20 and len(D.DOCS) == 35
    prd = {p[0] for p in D.PRODUCTS}
    for p in D.PROJECTS:
        for x in filter(None, p[10].split(";")):
            assert x in prd, (p[0], x)
    checks.append("Unique IDs; 30 products, 20 projects, 35 documents; project-product links resolve")
    return checks
