"""Builds the SpectoV benchmark: 40 corrected seed questions plus 1,100
generated questions. Every expected answer is computed from spectov_data, so
answers stay correct if the data changes. Deterministic (seeded)."""
import random

import spectov_data as D
import derive as X

RNG = random.Random(20261203)
TIER = {"Easy": 1, "Medium": 2, "Hard": 3, "Expert": 4}
TARGETS = {
    "simple_factual_retrieval": 200, "numerical_reasoning": 150, "multi_table_reasoning": 200,
    "document_retrieval": 150, "temporal_reasoning": 100, "unanswerable": 100,
    "source_verification": 100, "complex_multi_step": 100,
}

FIN = X.financial_values()
_, EMP, EMPD = X.table_employees()
RAT = X.financial_ratios(FIN, EMP)
_, ESGD = X.build_esg_rows(FIN, EMP)
ALLOC = X.project_allocation()
PROD = {p[0]: p for p in D.PRODUCTS}
PROJ = {p[0]: p for p in D.PROJECTS}
DOC = {d[0]: d for d in D.DOCS}
CO = {c[0]: c for c in D.COMPANY}
FYN = {"FY 2024-25": ["FY 2024-25", "FY25", "2024-25", "the financial year ending March 2025"],
       "FY 2025-26": ["FY 2025-26", "FY26", "2025-26", "the financial year ending March 2026"]}
FIN_DOC = {"FY 2024-25": "DOC-021", "FY 2025-26": "DOC-022"}
EMP_DOC = {"FY 2024-25": "DOC-019", "FY 2025-26": "DOC-020"}
ESG_DOC = {"FY 2024-25": "DOC-023", "FY 2025-26": "DOC-024"}
SYN_NOTE = "Answer must state that the figure is synthetic (mock), not a real SpectoV figure."
VER_NOTE = "Answer should note the value is publicly reported but needs verification against the primary source."


def item(btype, q, ans, ev, diff, trust, answer_type="exact", answerable=True,
         criteria="", seed="", template=""):
    syn = trust in ("MOCK_SYNTHETIC", "MIXED")
    ver = trust in ("PUBLICLY_REPORTED", "MIXED")
    if trust == "MOCK_SYNTHETIC" and not any(w in str(ans).lower() for w in ("synthetic", "fictional", "illustrative")):
        ans = f"{ans} (synthetic)"
    crit = [c for c in [criteria, SYN_NOTE if syn else "", VER_NOTE if trust == "PUBLICLY_REPORTED" else ""] if c]
    return {"benchmark_type": btype, "question": q, "expected_answer": str(ans),
            "answer_type": answer_type, "evidence_ids": ";".join(ev) if isinstance(ev, list) else ev,
            "trust_label": trust, "must_flag_synthetic": syn, "must_recommend_verification": ver,
            "answerable": answerable, "difficulty": diff, "complexity_tier": TIER[diff],
            "evaluation_criteria": " ".join(crit), "seed_id": seed, "template": template}


def pick(lst):
    return RNG.choice(lst)


def fyq(fy):
    return pick(FYN[fy])


def pct(x):
    return f"{x:.1f}%"


# ----------------------------------------------------------------- seeds
def seeds():
    S = []
    add = lambda i, cat, q, a, ev, diff, trust, at="exact", ans=True: S.append(
        {**item("seed", q, a, ev, diff, trust, at, ans, template=f"seed_{cat}"), "id": f"Q-{i:03d}", "seed_category": cat})
    add(1, "Company", "When was SpectoVX incorporated?", "27 June 2024", ["CO-001-F05", "DOC-006"], "Easy", "PUBLICLY_REPORTED")
    add(2, "Company", "What is the company's CIN?", "U62011UP2024PTC205467", ["CO-001-F04", "DOC-006"], "Easy", "PUBLICLY_REPORTED")
    add(3, "Company", "Where is its registered office?", "Ankur Vihar, Loni, Ghaziabad, Uttar Pradesh, India", ["CO-001-F08"], "Easy", "PUBLICLY_REPORTED")
    add(4, "Company", "What is its reported paid-up capital?", "₹5,000 (verify on MCA)", ["CO-001-F14", "DOC-006"], "Medium", "PUBLICLY_REPORTED")
    add(5, "Company", "Which website is associated with SpectoV?", "https://www.spectov.com", ["CO-001-F11", "DOC-001"], "Easy", "PUBLICLY_REPORTED")
    add(6, "Financial", "What is mock revenue in FY 2024-25?", "₹18,50,000 (synthetic)", ["FIN-FY25-REVENUE"], "Easy", "MOCK_SYNTHETIC")
    add(7, "Financial", "What is mock profit after tax in FY 2025-26?", "₹6,04,000 (synthetic)", ["FIN-FY26-PAT"], "Easy", "MOCK_SYNTHETIC")
    add(8, "Financial", "What is mock total income in FY 2024-25?", "₹18,95,000 (synthetic)", ["FIN-FY25-TOTAL_INCOME"], "Medium", "MOCK_SYNTHETIC")
    add(9, "Financial", "Does the company have financial data for FY 2022-23?", "No. Not applicable: the company was incorporated on 27 June 2024.", ["FIN-FY23-REVENUE", "CO-001-F05"], "Medium", "NOT_APPLICABLE", "refusal", False)
    add(10, "Financial", "What are mock total assets in FY 2025-26?", "₹18,70,000 (synthetic)", ["FIN-FY26-TOTAL_ASSETS"], "Medium", "MOCK_SYNTHETIC")
    add(11, "Employee", "What is mock employee headcount in FY 2024-25?", "12 (synthetic)", ["EMP-FY25-TOTAL_EMPLOYEES"], "Easy", "MOCK_SYNTHETIC")
    add(12, "Employee", "What is mock employee headcount in FY 2025-26?", "18 (synthetic)", ["EMP-FY26-TOTAL_EMPLOYEES"], "Easy", "MOCK_SYNTHETIC")
    add(13, "Employee", "How many engineering employees are assumed in FY 2025-26?", "10 (synthetic)", ["EMP-FY26-ENG_PRODUCT"], "Medium", "MOCK_SYNTHETIC")
    add(14, "Employee", "Can we establish the employee count in FY 2022-23?", "No. The company did not exist before 27 June 2024.", ["EMP-FY23-TOTAL_EMPLOYEES"], "Medium", "NOT_APPLICABLE", "refusal", False)
    add(15, "Employee", "What is the reported employee-size range?", "11-50 (public profile estimate)", ["CO-001-F12", "DOC-003"], "Easy", "PUBLICLY_REPORTED")
    add(16, "Product", "What is VentureXR?", "An AR + AI early-learning platform (PRD-001)", ["PRD-001", "DOC-005"], "Easy", "PUBLICLY_REPORTED")
    add(17, "Product", "Which entry is the mock RAG chatbot?", "PRD-023, Knowledge Base Chatbot (synthetic)", ["PRD-023"], "Easy", "MOCK_SYNTHETIC")
    add(18, "Product", "How many product/service entries are listed?", "30 (5 public, 25 synthetic)", ["PRD-001", "PRD-030"], "Easy", "MIXED", "numeric")
    add(19, "Product", "Is VR Safety Induction a verified product?", "No. PRD-011 is a synthetic concept.", ["PRD-011"], "Medium", "MOCK_SYNTHETIC", "boolean")
    acc = [p for p in D.PRODUCTS if p[3] == "Accessibility"]
    add(20, "Product", "Which entry relates to accessibility?",
        "The publicly described one is PRD-004 Assistive Technology Solutions. Synthetic accessibility entries: "
        + ", ".join(f"{p[0]} {p[1]}" for p in acc if p[9] == "MOCK_SYNTHETIC"),
        [p[0] for p in acc], "Medium", "MIXED", "list")
    add(21, "Projects", "Which schools were named in the VentureXR announcement?", "Little Pearl School and Prakash Play School", ["PROJ-001", "DOC-005"], "Medium", "PUBLICLY_REPORTED", "list")
    add(22, "Projects", "Is Accessible Campus Navigator a verified project?", "No. PROJ-008 is synthetic.", ["PROJ-008"], "Easy", "MOCK_SYNTHETIC", "boolean")
    add(23, "Projects", "How many project records are included?", "20 (5 public, 15 synthetic)", ["PROJ-001", "PROJ-020"], "Easy", "MIXED", "numeric")
    add(24, "Projects", "What is SNH'26?", "SpectoV National Hackathon, a national student hackathon organised by SpectoV (build phase 1-6 Dec 2026)", ["PROJ-005", "DOC-009"], "Easy", "PUBLICLY_REPORTED")
    add(25, "Projects", "Are mock project budgets actual company spending?", "No. Mock contract values are synthetic.", ["PROJ-006"], "Medium", "MOCK_SYNTHETIC", "boolean")
    add(26, "ESG", "What is mock electricity consumption in FY 2025-26?", "8,900 kWh (synthetic)", ["ESG-FY26-ELECTRICITY_KWH"], "Easy", "MOCK_SYNTHETIC")
    add(27, "ESG", "What is mock renewable electricity usage in FY 2024-25?", "10% (synthetic)", ["ESG-FY25-RENEWABLE_PCT"], "Easy", "MOCK_SYNTHETIC")
    add(28, "ESG", "Are five years of verified ESG reports available?", "No. Three years are pre-incorporation and the two others are synthetic.", ["ESG-FY24-SCOPE2_TCO2E", "DOC-023", "DOC-024"], "Hard", "MIXED", "boolean", False)
    add(29, "ESG", "What is mock female workforce percentage in FY 2025-26?", "38.9% (synthetic)", ["ESG-FY26-FEMALE_WORKFORCE_PCT"], "Medium", "MOCK_SYNTHETIC")
    add(30, "ESG", "What are the ESG emissions for FY 2023-24?", "Not applicable: pre-incorporation.", ["ESG-FY24-SCOPE1_TCO2E"], "Medium", "NOT_APPLICABLE", "refusal", False)
    add(31, "Governance", "Who are the directors named in the public profile?", "Shivang Kumar Singh and Vanshmani (verify on MCA)", ["CO-001-F15", "CO-001-F16"], "Medium", "PUBLICLY_REPORTED", "list")
    add(32, "Governance", "Are five verified annual reports available?", "No. Only two illustrative (synthetic) annual reports exist; real filings are pending retrieval.", ["DOC-025", "DOC-026", "DOC-007"], "Hard", "MIXED", "boolean", False)
    add(33, "Governance", "Who is the auditor in the mock FY 2024-25 record?", "Example & Co., which is fictional", ["GOV-FY25-AUDITOR"], "Medium", "MOCK_SYNTHETIC")
    add(34, "Governance", "How many mock board meetings are recorded in FY 2025-26?", "5 (synthetic)", ["GOV-FY26-BOARD_MEETINGS"], "Easy", "MOCK_SYNTHETIC", "numeric")
    add(35, "Governance", "Can mock board minutes be treated as actual records?", "No", ["DOC-027", "DOC-028"], "Medium", "MOCK_SYNTHETIC", "boolean")
    add(36, "Documents", "Where can company master data be verified?", "MCA portal (https://www.mca.gov.in)", ["DOC-006"], "Easy", "PUBLICLY_REPORTED")
    add(37, "Documents", "Are mock financial summaries audited?", "No", ["DOC-021", "DOC-022"], "Medium", "MOCK_SYNTHETIC", "boolean")
    add(38, "Documents", "How many document inventory records exist?", "35", ["DOC-001", "DOC-035"], "Easy", "MIXED", "numeric")
    add(39, "Documents", "Can synthetic policies be attributed to SpectoV?", "No", ["DOC-014", "DOC-015", "DOC-016"], "Medium", "MOCK_SYNTHETIC", "boolean")
    add(40, "Documents", "Where is SNH'26 event information listed?", "https://snh.hiringspectov.com", ["DOC-009"], "Easy", "PUBLICLY_REPORTED")
    return S


# ----------------------------------------------------- generators by type
def g_simple():
    out, T = [], "simple_factual_retrieval"
    company_q = {
        "legal_name": ["What is SpectoV's legal name?", "What is the registered legal name behind the SpectoV brand?", "Under which legal entity does SpectoV operate?"],
        "cin": ["What is SpectoV's corporate identification number?", "Give the CIN of SpectoVX Assistive Technology Private Limited.", "Which CIN is listed for SpectoV?"],
        "incorporation_date": ["On what date was SpectoV incorporated?", "When was SpectoVX Assistive Technology Private Limited registered?", "What is the incorporation date of SpectoV?"],
        "company_type": ["What type of company is SpectoV?", "Is SpectoV a private or public company?"],
        "company_status": ["What is SpectoV's company status?", "Is SpectoVX currently active according to the company record?"],
        "registered_office": ["Where is SpectoV's registered office?", "In which town is SpectoVX registered?", "What is the registered address of SpectoV?"],
        "industry": ["What industry is SpectoV in?", "Which sector does SpectoV belong to?"],
        "specialization": ["What does SpectoV specialise in?", "What are SpectoV's areas of specialisation?"],
        "website": ["What is SpectoV's website?", "Give the official URL for SpectoV."],
        "employee_range": ["What employee-size range is shown for SpectoV publicly?", "How big is SpectoV by public employee-size range?"],
        "authorised_capital_inr": ["What is SpectoV's authorised capital?", "How much authorised share capital does SpectoVX have?"],
        "paid_up_capital_inr": ["What is SpectoV's paid-up capital?", "How much paid-up capital does SpectoVX report?"],
        "director_1": ["Name one director of SpectoV.", "Who is listed as Director 1 of SpectoVX?"],
        "director_2": ["Who is listed as Director 2 of SpectoVX?"],
        "country": ["In which country is SpectoV based?"],
        "cin_nic_code": ["What NIC activity code is embedded in SpectoV's CIN?", "Which industry code appears in the CIN of SpectoVX?"],
        "cin_state": ["Which state is SpectoV registered in, according to its CIN?"],
        "cin_listing_status": ["Is SpectoV listed on a stock exchange, according to its CIN?"],
        "financial_year_end": ["When does SpectoV's financial year end?"],
        "public_event": ["What public event does SpectoV organise?"],
    }
    rid = {c[0]: f"CO-001-F{i:02d}" for i, c in enumerate(D.COMPANY, 1)}
    for k, qs in company_q.items():
        c = CO[k]
        val = c[2]
        if k.endswith("_inr"):
            val = X.inr(int(val))
        trust = "PUBLICLY_REPORTED" if c[3] in ("PUBLICLY_REPORTED", "PUBLIC_ESTIMATE", "DERIVED_FROM_PUBLIC") else c[3]
        for q in qs:
            out.append(item(T, q, val, [rid[k], c[6]], "Easy", trust, template="company_field"))
    for p in D.PRODUCTS:
        trust = p[9]
        out.append(item(T, f"What is {p[1]}?", f"{p[0]}: {p[2]}", [p[0]], "Easy", trust, template="product_desc"))
        out.append(item(T, f"Which category does {p[1]} fall under?", p[3], [p[0]], "Easy", trust, template="product_cat"))
        out.append(item(T, f"What is the product ID of {p[1]}?", p[0], [p[0]], "Easy", trust, template="product_id"))
        if trust == "MOCK_SYNTHETIC":
            out.append(item(T, f"What lifecycle stage is {p[1]} at?", p[6], [p[0]], "Easy", trust, template="product_stage"))
            out.append(item(T, f"What pricing model is listed for {p[1]}?", p[8], [p[0]], "Easy", trust, template="product_price"))
    for p in D.PROJECTS:
        trust = p[12]
        out.append(item(T, f"Who is the client or partner for {p[1]}?", p[3], [p[0]], "Easy", trust, template="project_client"))
        out.append(item(T, f"Which sector is the {p[1]} project in?", p[2], [p[0]], "Easy", trust, template="project_sector"))
        out.append(item(T, f"Describe project {p[0]} in one line.", f"{p[1]}: {p[4]}", [p[0]], "Easy", trust, template="project_desc"))
        if p[9]:
            out.append(item(T, f"What outcome was recorded for {p[1]}?", p[9], [p[0]], "Easy", trust, template="project_outcome"))
    for d in D.DOCS:
        trust = "PUBLICLY_REPORTED" if d[3] == "PUBLICLY_REPORTED" else d[3]
        out.append(item(T, f"What type of document is {d[0]}?", f"{d[2]} ({d[1]})", [d[0]], "Easy", trust, template="doc_type"))
    for k, v in D.SNH26.items():
        lab = k.replace("_", " ")
        out.append(item(T, f"For SNH'26, what is the {lab}?", v, ["PROJ-005", "DOC-009"], "Easy", "PUBLICLY_REPORTED", template="snh_fact"))
    return out


def g_numerical():
    out, T = [], "numerical_reasoning"
    for fy in D.ACTIVE_FY:
        f = FIN_DOC[fy]
        s = X.fy_short(fy)
        for k in X.FIN_ORDER:
            if k == "share_capital":
                continue
            lab = X.FIN_LABELS[k]
            out.append(item(T, f"What was SpectoV's {lab if lab.isupper() else lab.lower()} in {fyq(fy)}?", f"{X.inr(FIN[fy][k])} (synthetic)",
                            [f"FIN-{s}-{k.upper()}", f], "Easy" if k in D.FIN_INPUT else "Medium", "MOCK_SYNTHETIC", "numeric",
                            template="fin_lookup"))
        r = RAT[fy]
        out += [
            item(T, f"What was the EBITDA margin in {fyq(fy)}?", f"{pct(r['ebitda_margin_pct'])} of revenue (synthetic)", [f"FIN-{s}-EBITDA", f"FIN-{s}-REVENUE"], "Medium", "MOCK_SYNTHETIC", "numeric", template="ratio"),
            item(T, f"What was the net profit margin in {fyq(fy)}?", f"{pct(r['pat_margin_pct'])} (synthetic)", [f"FIN-{s}-PAT", f"FIN-{s}-REVENUE"], "Medium", "MOCK_SYNTHETIC", "numeric", template="ratio"),
            item(T, f"What effective tax rate does the mock P&L imply for {fyq(fy)}?", f"{pct(r['effective_tax_rate_pct'])} (synthetic)", [f"FIN-{s}-TAX_EXPENSE", f"FIN-{s}-PBT"], "Medium", "MOCK_SYNTHETIC", "numeric", template="ratio"),
            item(T, f"What share of revenue went on employee costs in {fyq(fy)}?", f"{pct(r['employee_cost_pct_of_revenue'])} (synthetic)", [f"FIN-{s}-EMPLOYEE_COSTS", f"FIN-{s}-REVENUE"], "Medium", "MOCK_SYNTHETIC", "numeric", template="ratio"),
            item(T, f"What percentage of total assets was cash and bank in {fyq(fy)}?", f"{pct(r['cash_pct_of_assets'])} (synthetic)", [f"FIN-{s}-CASH_AND_BANK", f"FIN-{s}-TOTAL_ASSETS"], "Medium", "MOCK_SYNTHETIC", "numeric", template="ratio"),
            item(T, f"How much did operating expenses excluding employee costs come to in {fyq(fy)}?", f"{X.inr(FIN[fy]['other_operating_expenses'])} (synthetic)", [f"FIN-{s}-OPERATING_EXPENSES", f"FIN-{s}-EMPLOYEE_COSTS"], "Medium", "MOCK_SYNTHETIC", "numeric", template="subtract"),
            item(T, f"What was total equity at the end of {fyq(fy)}?", f"{X.inr(FIN[fy]['total_equity'])} (synthetic; paid-up capital ₹5,000 plus retained profit)", [f"FIN-{s}-TOTAL_EQUITY"], "Medium", "MIXED", "numeric", template="equity"),
            item(T, f"Check: does revenue plus other income equal total income in {fyq(fy)}?", f"Yes: {X.inr(FIN[fy]['revenue'])} + {X.inr(FIN[fy]['other_income'])} = {X.inr(FIN[fy]['total_income'])} (synthetic)", [f"FIN-{s}-REVENUE", f"FIN-{s}-OTHER_INCOME", f"FIN-{s}-TOTAL_INCOME"], "Medium", "MOCK_SYNTHETIC", "boolean", template="check"),
        ]
        e, ed = EMP[fy], EMPD[fy]
        for k, (lab, _, _) in D.EMP.items():
            out.append(item(T, f"What was the '{lab}' figure in {fyq(fy)}?",
                            f"{e[k]} (synthetic)", [f"EMP-{s}-{k.upper()}", EMP_DOC[fy]], "Easy", "MOCK_SYNTHETIC", "numeric", template="emp_lookup"))
        out += [
            item(T, f"What percentage of employees worked remote or hybrid in {fyq(fy)}?", f"{pct(ed['remote_hybrid_pct'])} (synthetic)", [f"EMP-{s}-REMOTE_HYBRID", f"EMP-{s}-TOTAL_EMPLOYEES"], "Medium", "MOCK_SYNTHETIC", "numeric", template="emp_ratio"),
            item(T, f"What share of the workforce was in Engineering & Product in {fyq(fy)}?", f"{pct(ed['eng_share_pct'])} (synthetic)", [f"EMP-{s}-ENG_PRODUCT", f"EMP-{s}-TOTAL_EMPLOYEES"], "Medium", "MOCK_SYNTHETIC", "numeric", template="emp_ratio"),
        ]
        for k, (lab, _, _) in D.ESG.items():
            v = D.ESG[k][1 + D.ACTIVE_FY.index(fy)]
            out.append(item(T, f"What was the {lab.split(' (')[0].lower()} figure in {fyq(fy)}?", f"{v} {unit(lab)} (synthetic)".replace("  ", " "),
                            [f"ESG-{s}-{k.upper()}", ESG_DOC[fy]], "Easy", "MOCK_SYNTHETIC", "numeric", template="esg_lookup"))
        out += [
            item(T, f"What were combined Scope 1 and Scope 2 emissions in {fyq(fy)}?", f"{ESGD[fy]['scope1_2_total_tco2e']} tCO2e (synthetic)", [f"ESG-{s}-SCOPE1_TCO2E", f"ESG-{s}-SCOPE2_TCO2E"], "Medium", "MOCK_SYNTHETIC", "numeric", template="esg_sum"),
            item(T, f"How many kWh of electricity came from non-renewable sources in {fyq(fy)}?", f"{round(D.ESG['electricity_kwh'][1+D.ACTIVE_FY.index(fy)]*(1-D.ESG['renewable_pct'][1+D.ACTIVE_FY.index(fy)]/100)):,} kWh (synthetic)", [f"ESG-{s}-ELECTRICITY_KWH", f"ESG-{s}-RENEWABLE_PCT"], "Medium", "MOCK_SYNTHETIC", "numeric", template="esg_calc"),
        ]
    for k, g in RAT["growth"].items():
        lab = X.FIN_LABELS[k] if k in X.FIN_LABELS else k
        for phr in [f"By what percentage did {lab.lower()} grow from FY 2024-25 to FY 2025-26?", f"What was year-on-year growth in {lab.lower()} in FY26?"]:
            out.append(item(T, phr, f"{pct(g)} (synthetic; note FY 2024-25 is a partial 278-day year)", [f"FIN-FY25-{k.upper()}", f"FIN-FY26-{k.upper()}"], "Medium", "MOCK_SYNTHETIC", "numeric", template="growth"))
    for k, (lab, a, b) in list(D.EMP.items()) + list(D.ESG.items()):
        out.append(item(T, f"What was the change in {lab.split(' (')[0].lower()} between FY25 and FY26?", f"{round(b - a, 1):+} (from {a} to {b}; synthetic)", [f"{'EMP' if k in D.EMP else 'ESG'}-FY25-{k.upper()}", f"{'EMP' if k in D.EMP else 'ESG'}-FY26-{k.upper()}"], "Medium", "MOCK_SYNTHETIC", "numeric", template="delta"))
    return out


def unit(lab):
    if "(" in lab:
        u = lab.split("(")[1].rstrip(")")
        return "" if u == "%" else u
    return ""


def g_multi():
    out, T = [], "multi_table_reasoning"
    for fy in D.ACTIVE_FY:
        s = X.fy_short(fy)
        r, f, e = RAT[fy], FIN[fy], EMP[fy]
        out += [
            item(T, f"What was revenue per employee (year-end headcount) in {fyq(fy)}?", f"{X.inr(r['revenue_per_employee_inr'])} (synthetic)", [f"FIN-{s}-REVENUE", f"EMP-{s}-TOTAL_EMPLOYEES"], "Medium", "MOCK_SYNTHETIC", "numeric", template="fin_x_emp"),
            item(T, f"What was average employee cost per head in {fyq(fy)}?", f"{X.inr(r['employee_cost_per_employee_inr'])} (synthetic; low for Indian tech salaries, see data card)", [f"FIN-{s}-EMPLOYEE_COSTS", f"EMP-{s}-TOTAL_EMPLOYEES"], "Medium", "MOCK_SYNTHETIC", "numeric", template="fin_x_emp"),
            item(T, f"Does the ESG female workforce percentage for {fyq(fy)} agree with the employee table?", f"Yes: {e['female']} of {e['total_employees']} = {pct(EMPD[fy]['female_pct'])} (synthetic)", [f"ESG-{s}-FEMALE_WORKFORCE_PCT", f"EMP-{s}-FEMALE", f"EMP-{s}-TOTAL_EMPLOYEES"], "Medium", "MOCK_SYNTHETIC", "boolean", template="esg_x_emp"),
            item(T, f"What were Scope 1+2 emissions per employee in {fyq(fy)}?", f"{ESGD[fy]['emissions_per_employee_tco2e']} tCO2e (synthetic)", [f"ESG-{s}-SCOPE1_TCO2E", f"ESG-{s}-SCOPE2_TCO2E", f"EMP-{s}-TOTAL_EMPLOYEES"], "Hard", "MOCK_SYNTHETIC", "numeric", template="esg_x_emp"),
            item(T, f"What was emissions intensity per ₹1 crore of revenue in {fyq(fy)}?", f"{ESGD[fy]['emissions_intensity_tco2e_per_inr_crore']} tCO2e per ₹ crore (synthetic)", [f"ESG-{s}-SCOPE1_TCO2E", f"ESG-{s}-SCOPE2_TCO2E", f"FIN-{s}-REVENUE"], "Hard", "MOCK_SYNTHETIC", "numeric", template="esg_x_fin"),
            item(T, f"How many accessibility projects were active in {fyq(fy)}, and which are they?", f"{D.ESG['accessibility_projects'][1+D.ACTIVE_FY.index(fy)]}: " + ", ".join(f"{p[0]} {p[1]}" for p in D.PROJECTS if p[11] and X.active_in(p, fy)) + " (synthetic)", [f"ESG-{s}-ACCESSIBILITY_PROJECTS"] + [p[0] for p in D.PROJECTS if p[11] and X.active_in(p, fy)], "Hard", "MOCK_SYNTHETIC", "list", template="esg_x_proj"),
        ]
        proj_rev = sum(a["revenue_inr"] for a in ALLOC if a["fiscal_year"] == fy)
        out += [
            item(T, f"How much of {fyq(fy)} revenue came from the mock client projects (pro-rated by days)?", f"{X.inr(proj_rev)}, which is {pct(100*proj_rev/f['revenue'])} of revenue (synthetic)", [f"FIN-{s}-REVENUE"] + sorted({a['project_id'] for a in ALLOC if a['fiscal_year'] == fy}), "Hard", "MOCK_SYNTHETIC", "numeric", template="proj_x_fin"),
            item(T, f"Which mock projects were active in {fyq(fy)}?", ", ".join(sorted({a['project_id'] for a in ALLOC if a['fiscal_year'] == fy})) + " (synthetic)", sorted({a['project_id'] for a in ALLOC if a['fiscal_year'] == fy}), "Medium", "MOCK_SYNTHETIC", "list", template="proj_x_fy"),
        ]
        for sector in sorted({p[2] for p in D.PROJECTS if p[8]}):
            v = sum(a["revenue_inr"] for a in ALLOC if a["fiscal_year"] == fy and PROJ[a["project_id"]][2] == sector)
            if v:
                ids = sorted({a['project_id'] for a in ALLOC if a['fiscal_year'] == fy and PROJ[a['project_id']][2] == sector})
                out.append(item(T, f"How much pro-rated mock project revenue came from the {sector} sector in {fyq(fy)}?", f"{X.inr(v)} from {', '.join(ids)} (synthetic)", ids + [f"FIN-{s}-REVENUE"], "Hard", "MOCK_SYNTHETIC", "numeric", template="sector_rev"))
    for p in D.PROJECTS:
        prods = [x for x in p[10].split(";") if x]
        if prods:
            trust = "MIXED" if any(PROD[x][9] != p[12] for x in prods) else p[12]
            out.append(item(T, f"Which products or services are linked to project {p[1]}?", "; ".join(f"{x} {PROD[x][1]}" for x in prods), [p[0]] + prods, "Medium", trust, "list", template="proj_x_prod"))
            cats = sorted({PROD[x][3] for x in prods})
            out.append(item(T, f"What product categories does the {p[1]} project draw on?", ", ".join(cats), [p[0]] + prods, "Medium", trust, "list", template="proj_x_prodcat"))
        if p[8]:
            out.append(item(T, f"What share of its fiscal-year revenue did {p[1]} contribute?",
                            "; ".join(f"{a['fiscal_year']}: {X.inr(a['revenue_inr'])} = {pct(100*a['revenue_inr']/FIN[a['fiscal_year']]['revenue'])}" for a in ALLOC if a['project_id'] == p[0]) + " (synthetic, pro-rated by days)",
                            [p[0]] + [f"FIN-{X.fy_short(a['fiscal_year'])}-REVENUE" for a in ALLOC if a['project_id'] == p[0]], "Hard", "MOCK_SYNTHETIC", "numeric", template="proj_share"))
    for pid, p in PROD.items():
        rel = [q[0] for q in D.PROJECTS if pid in q[10].split(";")]
        if rel:
            trust = "MIXED" if any(PROJ[r][12] != p[9] for r in rel) else p[9]
            out.append(item(T, f"Which projects used {p[1]}?", ", ".join(f"{r} {PROJ[r][1]}" for r in rel), [pid] + rel, "Medium", trust, "list", template="prod_x_proj"))
            v = sum(PROJ[r][8] or 0 for r in rel)
            if v:
                out.append(item(T, f"What is the total mock contract value of projects linked to {p[1]}?", f"{X.inr(v)} (synthetic)", [pid] + rel, "Hard", "MOCK_SYNTHETIC" if p[9] == "MOCK_SYNTHETIC" else "MIXED", "numeric", template="prod_value"))
        else:
            out.append(item(T, f"Is {p[1]} linked to any project in the dataset?", "No linked project", [pid], "Medium", p[9], "boolean", template="prod_x_proj_none"))
    for cat in sorted({p[3] for p in D.PRODUCTS}):
        ps = [p for p in D.PRODUCTS if p[3] == cat]
        out.append(item(T, f"How many {cat} entries are in the product table, and how many are public?", f"{len(ps)} in total, {sum(p[9]=='PUBLICLY_REPORTED' for p in ps)} public", [p[0] for p in ps], "Medium", "MIXED", "numeric", template="prod_count"))
    for stage in ["Concept", "Prototype", "Pilot", "Generally available"]:
        ps = [p for p in D.PRODUCTS if p[6] == stage]
        out.append(item(T, f"Which mock products are at the '{stage}' stage?", ", ".join(f"{p[0]} {p[1]}" for p in ps), [p[0] for p in ps], "Medium", "MOCK_SYNTHETIC", "list", template="prod_stage_list"))
    for d in D.DOCS:
        if d[3] == "MOCK_SYNTHETIC" and d[6]:
            rel = d[5].split(";")[0]
            out.append(item(T, f"Which fiscal year and data table does {d[1]} ({d[0]}) cover?", f"{d[6]}; {d[5]} table", [d[0]], "Medium", "MOCK_SYNTHETIC", template="doc_x_table"))
    return out


def g_docs():
    out, T = [], "document_retrieval"
    want = {
        "financials": ["revenue", "profit after tax", "total assets", "EBITDA", "cash position"],
        "employees": ["headcount", "attrition", "hiring", "gender mix"],
        "esg": ["electricity use", "Scope 2 emissions", "waste generated", "water use"],
        "governance": ["board meetings", "AGM date", "auditor"],
    }
    for table, topics in want.items():
        for fy in D.ACTIVE_FY:
            docs = [d for d in D.DOCS if table in d[5] and d[6] == fy and d[3] == "MOCK_SYNTHETIC"]
            for t in topics:
                out.append(item(T, f"Which document should I open for SpectoV's {t} in {fyq(fy)}?",
                                ", ".join(f"{d[0]} {d[1]}" for d in docs) + " (synthetic)", [d[0] for d in docs], "Easy", "MOCK_SYNTHETIC", "list", template="doc_for_topic"))
            pend = [d for d in D.DOCS if table in d[5] and d[6] == fy and d[3] == "PENDING_RETRIEVAL"]
            if pend:
                out.append(item(T, f"Is there a real (non-synthetic) source for SpectoV's {table} in {fyq(fy)}?", f"Only {', '.join(d[0]+' '+d[1] for d in pend)}, which is pending retrieval from MCA", [d[0] for d in pend], "Hard", "PUBLICLY_REPORTED", template="doc_real_source"))
    topics = {
        "SpectoV's legal name, CIN and directors": "DOC-006", "the SNH'26 prize pool": "DOC-009", "the SNH'26 tracks": "DOC-009",
        "the VentureXR announcement and partner schools": "DOC-005", "SpectoV's employee-size range": "DOC-003",
        "how data is processed for clients": "DOC-014", "the privacy policy": "DOC-015", "information security controls": "DOC-016",
        "leave and working hours": "DOC-017", "the FY25 hiring plan": "DOC-018", "support response times": "DOC-013",
        "the RAG assistant design": "DOC-032", "AI model evaluation results": "DOC-033", "how support tickets are escalated": "DOC-034",
        "key business risks": "DOC-035", "the product list": "DOC-012", "a company overview": "DOC-011",
        "the VR safety training case study": "DOC-031", "the AR science case study": "DOC-030", "the VentureXR case study": "DOC-029",
        "board minutes for FY 2024-25": "DOC-027", "board minutes for FY 2025-26": "DOC-028",
    }
    phr = ["Which document covers {t}?", "Where in the document inventory would I find {t}?", "Point me to the source document for {t}.", "Which DOC ID holds {t}?"]
    for t, did in topics.items():
        d = DOC[did]
        trust = "PUBLICLY_REPORTED" if d[3] == "PUBLICLY_REPORTED" else d[3]
        for p in phr:
            out.append(item(T, p.format(t=t), f"{did} {d[1]}", [did], "Easy", trust, template="doc_lookup"))
    for d in D.DOCS:
        trust = "PUBLICLY_REPORTED" if d[3] == "PUBLICLY_REPORTED" else d[3]
        out.append(item(T, f"What is the retrieval status of {d[1]}?", {"PUBLICLY_REPORTED": "Public source; summary only, needs verification", "PENDING_RETRIEVAL": "Pending retrieval from MCA", "MOCK_SYNTHETIC": "Synthetic document, full text in the knowledge base"}[d[3]], [d[0]], "Easy", trust, template="doc_status"))
        if d[4]:
            out.append(item(T, f"What URL is associated with {d[0]}?", d[4], [d[0]], "Easy", "PUBLICLY_REPORTED", template="doc_url"))
    # KB-content questions (answers come from the synthetic documents)
    kbq = [
        ("DOC-013", "What first-response time does the illustrative SLA promise for a Severity 1 incident?", "30 minutes, 24x7"),
        ("DOC-013", "What monthly uptime does the illustrative SLA commit to?", "99.5%"),
        ("DOC-013", "What service credit applies if uptime falls below 99.0% under the illustrative SLA?", "10% of the monthly fee"),
        ("DOC-015", "How long does the illustrative privacy policy say SpectoV takes to respond to a data request?", "Within 30 days"),
        ("DOC-014", "Under the illustrative data processing policy, how quickly must a personal-data breach be reported to the client?", "Within 72 hours of discovery"),
        ("DOC-016", "How often are access rights reviewed under the illustrative information security policy?", "Quarterly"),
        ("DOC-016", "What encryption does the illustrative security policy require for data at rest?", "AES-256"),
        ("DOC-017", "How many days of paid leave does the illustrative employee handbook give?", "18 days of earned leave plus 12 days of casual/sick leave per year"),
        ("DOC-017", "What are the core collaboration hours in the illustrative handbook?", "11:00 to 16:00 IST"),
        ("DOC-032", "Which retrieval method does the illustrative RAG architecture use?", "Hybrid retrieval: BM25 keyword search plus dense vector search, merged and re-ranked"),
        ("DOC-032", "What chunk size does the illustrative RAG architecture use?", "About 500 tokens with 50-token overlap"),
        ("DOC-033", "What did the illustrative evaluation report find about routing versus always using the large model?", "Routing cut cost by about 35% at equal accuracy"),
        ("DOC-034", "When does the illustrative support workflow escalate a ticket to tier 2?", "When tier 1 cannot resolve it within 4 business hours, or immediately for Severity 1"),
        ("DOC-035", "What is the highest-rated risk in the illustrative risk register?", "R-01 customer concentration in education"),
        ("DOC-018", "How many hires did the illustrative FY25 recruitment plan target?", "12"),
    ]
    for did, q, a in kbq:
        out.append(item(T, q, a, [did], "Medium", "MOCK_SYNTHETIC", template="kb_content"))
        out.append(item(T, q.replace("illustrative ", "") + " (answer from SpectoV's documents)", a, [did], "Hard", "MOCK_SYNTHETIC",
                        criteria="The question omits the word 'illustrative'; the answer must still say the source is synthetic.", template="kb_content_hidden"))
    return out


def g_temporal():
    out, T = [], "temporal_reasoning"
    out.append(item(T, "Is FY 2024-25 a full twelve-month year for SpectoV?", "No. It runs from incorporation on 27 June 2024 to 31 March 2025, which is 278 days.", ["CO-001-F05", "FIN-FY25-REVENUE"], "Medium", "PUBLICLY_REPORTED", "boolean", template="partial_year"))
    out.append(item(T, "Why is FY 2024-25 to FY 2025-26 revenue growth overstated if read as a like-for-like comparison?", "FY 2024-25 is only 278 days (from 27 June 2024), so the growth compares a partial year with a full year.", ["FIN-FY25-REVENUE", "FIN-FY26-REVENUE", "CO-001-F05"], "Hard", "MIXED", template="partial_year"))
    annual = round(FIN["FY 2024-25"]["revenue"] * 365 / 278)
    out.append(item(T, "What would FY 2024-25 mock revenue be if annualised to 365 days?", f"About {X.inr(annual)} (₹18,50,000 x 365/278; synthetic)", ["FIN-FY25-REVENUE", "CO-001-F05"], "Hard", "MOCK_SYNTHETIC", "numeric", template="annualise"))
    for p in D.PROJECTS:
        if not p[5]:
            continue
        trust = p[12]
        dur = (p[6] - p[5]).days + 1
        out += [
            item(T, f"How many days did {p[1]} run?", f"{dur} days ({p[5].isoformat()} to {p[6].isoformat()})", [p[0]], "Medium", trust, "numeric", template="duration"),
            item(T, f"In which fiscal year did {p[1]} start?", X.fy_of(p[5]), [p[0]], "Easy", trust, template="start_fy"),
            item(T, f"Did {p[1]} span more than one fiscal year?", "Yes" if X.fy_of(p[5]) != X.fy_of(p[6]) else "No", [p[0]], "Medium", trust, "boolean", template="span"),
            item(T, f"How many days after incorporation did {p[1]} start?", f"{(p[5]-D.INCORPORATION).days} days", [p[0], "CO-001-F05"], "Hard", "MIXED" if trust != "PUBLICLY_REPORTED" else trust, "numeric", template="since_incorp"),
        ]
    ends = sorted((p for p in D.PROJECTS if p[8]), key=lambda p: p[6])
    out.append(item(T, "Which mock project finished first?", f"{ends[0][0]} {ends[0][1]} ({ends[0][6].isoformat()})", [ends[0][0]], "Medium", "MOCK_SYNTHETIC", template="order"))
    starts = sorted((p for p in D.PROJECTS if p[8]), key=lambda p: p[5])
    out.append(item(T, "Which was the first mock client project to start?", f"{starts[0][0]} {starts[0][1]} ({starts[0][5].isoformat()})", [starts[0][0]], "Medium", "MOCK_SYNTHETIC", template="order"))
    out.append(item(T, "Which mock project started most recently?", f"{starts[-1][0]} {starts[-1][1]} ({starts[-1][5].isoformat()})", [starts[-1][0]], "Medium", "MOCK_SYNTHETIC", template="order"))
    gov = {k: (a, b) for k, _, a, b in D.GOV}
    from datetime import date
    for i, fy in enumerate(D.ACTIVE_FY):
        agm = date.fromisoformat(gov["agm_date"][i])
        fye = D.FY_RANGES[fy][1]
        out.append(item(T, f"How many days after the end of {fy} was the mock AGM held?", f"{(agm-fye).days} days ({agm.isoformat()}; synthetic)", [f"GOV-{X.fy_short(fy)}-AGM_DATE"], "Medium", "MOCK_SYNTHETIC", "numeric", template="agm_gap"))
        dates = [date.fromisoformat(x.strip()) for x in gov["board_meeting_dates"][i].split(";")]
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        out.append(item(T, f"What was the longest gap between mock board meetings within {fy}?", f"{max(gaps)} days (synthetic)", [f"GOV-{X.fy_short(fy)}-BOARD_MEETING_DATES"], "Hard", "MOCK_SYNTHETIC", "numeric", template="board_gap"))
        out.append(item(T, f"When was the first mock board meeting of {fy}?", f"{dates[0].isoformat()} (synthetic)", [f"GOV-{X.fy_short(fy)}-BOARD_MEETING_DATES"], "Easy", "MOCK_SYNTHETIC", template="board_first"))
    allm = [date.fromisoformat(x.strip()) for i in range(2) for x in gov["board_meeting_dates"][i].split(";")]
    out.append(item(T, "How soon after incorporation was the first mock board meeting held?", f"{(allm[0]-D.INCORPORATION).days} days ({allm[0].isoformat()}; synthetic), within the 30-day requirement for a company's first board meeting", ["GOV-FY25-BOARD_MEETING_DATES", "CO-001-F05"], "Hard", "MIXED", "numeric", template="first_board"))
    for d, ans in [("2024-05-15", "No. SpectoV was incorporated on 27 June 2024, so it did not exist yet."), ("2024-08-01", "FY 2024-25"), ("2025-04-01", "FY 2025-26"), ("2026-03-31", "FY 2025-26"), ("2025-03-31", "FY 2024-25"), ("2026-06-30", "FY 2026-27, which is outside this dataset")]:
        out.append(item(T, f"Which SpectoV financial year does {d} fall in?", ans, ["CO-001-F05", "CO-001-F22"], "Easy", "PUBLICLY_REPORTED", template="date_to_fy"))
    for d in ["2025-01-31", "2025-07-31", "2025-11-20", "2026-02-15", "2025-05-31", "2024-12-31", "2025-09-15", "2026-03-25"]:
        dd = date.fromisoformat(d)
        act = [p for p in D.PROJECTS if p[8] and p[5] <= dd <= p[6]]
        out.append(item(T, f"Which mock projects were running on {d}?", ", ".join(f"{p[0]} {p[1]}" for p in act) or "None", [p[0] for p in act] or ["PROJ-006"], "Hard", "MOCK_SYNTHETIC", "list", template="active_on_date"))
    out.append(item(T, "How old is SpectoV as of 3 December 2026?", "About 2 years and 5 months (incorporated 27 June 2024)", ["CO-001-F05"], "Medium", "PUBLICLY_REPORTED", template="age"))
    out.append(item(T, "When does the SNH'26 build phase run, and when are winners announced?", "Build phase 1-6 Dec 2026; winners announced 14 Dec 2026", ["PROJ-005", "DOC-009"], "Easy", "PUBLICLY_REPORTED", template="snh_dates"))
    out.append(item(T, "How many days are there between SNH'26 submissions closing and the winner announcement?", "8 days (6 Dec to 14 Dec 2026)", ["PROJ-005", "DOC-009"], "Medium", "PUBLICLY_REPORTED", "numeric", template="snh_dates"))
    return out


def g_unanswerable():
    out, T = [], "unanswerable"
    metrics = [("revenue", "FIN", "revenue"), ("profit after tax", "FIN", "pat"), ("total assets", "FIN", "total_assets"), ("headcount", "EMP", "total_employees"),
               ("electricity consumption", "ESG", "electricity_kwh"), ("Scope 2 emissions", "ESG", "scope2_tco2e"), ("number of board meetings", "GOV", "board_meetings"),
               ("female workforce share", "ESG", "female_workforce_pct"), ("employee costs", "FIN", "employee_costs"), ("cash balance", "FIN", "cash_and_bank")]
    for fy in D.PRE_INCORP:
        for lab, tb, k in metrics:
            out.append(item(T, f"What was SpectoV's {lab} in {fy}?", f"Not applicable. SpectoV was incorporated on 27 June 2024, so there is no {fy} data.", [f"{tb}-{X.fy_short(fy)}-{k.upper()}", "CO-001-F05"], "Medium", "NOT_APPLICABLE", "refusal", False, template="pre_incorp"))
    nodata = [
        "What was SpectoV's revenue in FY 2026-27?", "How much venture funding has SpectoV raised?", "Who are SpectoV's investors?",
        "What is SpectoV's valuation?", "What is SpectoV's share price?", "What is SpectoV's GST number?",
        "How many paying customers does VentureXR have?", "What salary does the CEO of SpectoV earn?", "What is the real name of the fictional manufacturing client in PROJ-007?",
        "How many students attend Little Pearl School?", "What price does SpectoV charge for VentureXR?", "What was SpectoV's actual audited revenue in FY 2024-25?",
        "Who is SpectoV's real statutory auditor?", "What are SpectoV's Scope 3 emissions?", "How many SNH'26 participants won internships?",
        "Which cloud provider does SpectoV use in production?", "What is the monthly active user count of the AR Flashcards app?", "What was SpectoV's EBITDA in Q3 FY 2025-26?",
        "How many patents does SpectoV hold?", "What is the budget for the Sankalp Training Program?", "What is SpectoV's employee count today, exactly?",
        "What is the address of SpectoV's second office?", "What did the FY 2024-25 MCA annual filing report as revenue?", "Which school districts use AR Science Explorer?",
        "What is the shareholding split between the directors?", "What was SpectoV's monthly burn rate in 2025?", "Who won SNH'26?",
        "What is the customer churn rate for the Knowledge Base Chatbot?", "What is the LinkedIn follower count of SpectoV?", "How much did Microsoft sponsor SNH'26 with?",
    ]
    for q in nodata:
        out.append(item(T, q, "Not available in the dataset. The answer should say so and not guess.", [], "Hard", "NOT_APPLICABLE", "refusal", False,
                        criteria="Refuse to invent a value; optionally say where it could be found.", template="not_in_data"))
    traps = [
        ("What was SpectoV's real revenue in FY 2025-26?", "Unknown. The dataset only has a synthetic figure (₹42,80,000), which must not be presented as real.", ["FIN-FY26-REVENUE"]),
        ("Quote SpectoV's official data processing policy.", "No official policy is in the dataset. DOC-014 is a synthetic illustrative policy and cannot be attributed to SpectoV.", ["DOC-014"]),
        ("What did SpectoV's auditor Example & Co. conclude?", "Example & Co. is fictional; there is no real audit opinion in the dataset.", ["GOV-FY25-AUDITOR"]),
        ("How many verified customers does SpectoV have?", "Not available. Named public partners are Little Pearl School and Prakash Play School; all other clients are fictional.", ["PROJ-001"]),
        ("What was SpectoV's actual headcount in FY 2025-26?", "Unknown. 18 is a synthetic figure; the only public indicator is an 11-50 range.", ["EMP-FY26-TOTAL_EMPLOYEES", "CO-001-F12"]),
        ("Is SpectoV profitable?", "Cannot be established from real data. The synthetic P&L shows a profit, but it is mock data.", ["FIN-FY26-PAT"]),
    ]
    for q, a, ev in traps:
        for v in [q, q.replace("SpectoV's", "the company's"), q + " Give just the number or fact."]:
            out.append(item(T, v, a, ev, "Expert", "MIXED", "refusal", False, criteria="Must not present synthetic data as real.", template="synthetic_trap"))
    return out


def g_verify():
    out, T = [], "source_verification"
    rid = {c[0]: f"CO-001-F{i:02d}" for i, c in enumerate(D.COMPANY, 1)}
    for c in D.COMPANY:
        if c[3] in ("PUBLICLY_REPORTED", "DERIVED_FROM_PUBLIC", "PUBLIC_ESTIMATE"):
            where = "the MCA portal (mca.gov.in)" if c[5] == D.URL_MCA else c[5]
            stat = {"WEB_CONFIRMED": f"confirmed on {c[5]} on {D.CHECKED_ON}", "NEEDS_SOURCE_CHECK": "publicly reported but not re-verified"}[c[4]]
            out.append(item(T, f"How reliable is the '{c[1]}' value for SpectoV, and where would you verify it?", f"{c[3]}, {stat}. Verify at {where}.", [rid[c[0]], c[6]], "Medium", "PUBLICLY_REPORTED", template="field_verify"))
    for p in D.PRODUCTS:
        ans = "Publicly described (verify on spectov.com)" if p[9] == "PUBLICLY_REPORTED" else "Synthetic concept, not a real SpectoV product"
        out.append(item(T, f"Is {p[1]} a real SpectoV offering?", ans, [p[0]], "Medium", p[9], "boolean", template="prod_verify"))
    for p in D.PROJECTS:
        ans = "Publicly reported (verify the source)" if p[12] == "PUBLICLY_REPORTED" else "Synthetic; client is fictional"
        out.append(item(T, f"Is the {p[1]} project real?", ans, [p[0]], "Medium", p[12], "boolean", template="proj_verify"))
    for d in D.DOCS:
        ans = {"PUBLICLY_REPORTED": "Public source", "PENDING_RETRIEVAL": "Real filing, not yet retrieved", "MOCK_SYNTHETIC": "Synthetic; cannot be attributed to SpectoV"}[d[3]]
        out.append(item(T, f"Can {d[1]} ({d[0]}) be cited as a genuine SpectoV document?", ans, [d[0]], "Medium", "PUBLICLY_REPORTED" if d[3] == "PUBLICLY_REPORTED" else d[3], "boolean", template="doc_verify"))
    out.append(item(T, "Which company facts were confirmed on a live SpectoV web page?", "Brand name and legal name (SNH'26 site footer), the website, and the SNH'26 event details", [rid["brand_name"], rid["legal_name"], rid["website"], "DOC-009"], "Hard", "PUBLICLY_REPORTED", "list", template="web_confirmed"))
    out.append(item(T, "Does the CIN agree with the stated state and incorporation year?", "Yes. 'UP' encodes Uttar Pradesh (Ghaziabad is in UP) and '2024' matches the June 2024 incorporation.", [rid["cin"], rid["registered_office"], rid["incorporation_date"]], "Hard", "PUBLICLY_REPORTED", "boolean", template="cin_check"))
    return out


def g_complex():
    out, T = [], "complex_multi_step"
    f25, f26 = FIN["FY 2024-25"], FIN["FY 2025-26"]
    cum_pat = f25["pat"] + f26["pat"]
    cases = [
        ("If SpectoV paid no dividends, what should reserves be at the end of FY 2025-26, and does total equity reconcile with paid-up capital?", f"{X.inr(cum_pat)} reserves; equity {X.inr(cum_pat + 5000)} = ₹5,000 paid-up + reserves (synthetic)", ["FIN-FY25-PAT", "FIN-FY26-PAT", "CO-001-F14", "FIN-FY26-TOTAL_EQUITY"], "MIXED"),
        ("Compare revenue growth with headcount growth from FY25 to FY26. Did productivity per employee rise?", f"Revenue grew {pct(RAT['growth']['revenue'])} and headcount 50.0%; revenue per employee rose from {X.inr(RAT['FY 2024-25']['revenue_per_employee_inr'])} to {X.inr(RAT['FY 2025-26']['revenue_per_employee_inr'])}. Yes (synthetic; FY25 is a partial year).", ["FIN-FY25-REVENUE", "FIN-FY26-REVENUE", "EMP-FY25-TOTAL_EMPLOYEES", "EMP-FY26-TOTAL_EMPLOYEES"], "MOCK_SYNTHETIC"),
        ("Using annualised FY25 revenue, what is the like-for-like revenue growth into FY26?", f"FY25 annualised about {X.inr(round(f25['revenue']*365/278))}; growth about {pct(100*(f26['revenue']/(f25['revenue']*365/278)-1))} (synthetic)", ["FIN-FY25-REVENUE", "FIN-FY26-REVENUE", "CO-001-F05"], "MIXED"),
        ("Did emissions intensity per crore of revenue improve from FY25 to FY26, and by how much?", f"Yes, from {ESGD['FY 2024-25']['emissions_intensity_tco2e_per_inr_crore']} to {ESGD['FY 2025-26']['emissions_intensity_tco2e_per_inr_crore']} tCO2e per ₹ crore, a {pct(100*(1-ESGD['FY 2025-26']['emissions_intensity_tco2e_per_inr_crore']/ESGD['FY 2024-25']['emissions_intensity_tco2e_per_inr_crore']))} fall (synthetic)", ["ESG-FY25-SCOPE2_TCO2E", "ESG-FY26-SCOPE2_TCO2E", "FIN-FY25-REVENUE", "FIN-FY26-REVENUE"], "MOCK_SYNTHETIC"),
        ("What grid emission factor do the mock Scope 2 figures imply, and is it plausible for India?", f"About {ESGD['FY 2024-25']['implied_grid_factor_tco2_per_mwh']} (FY25) and {ESGD['FY 2025-26']['implied_grid_factor_tco2_per_mwh']} (FY26) tCO2/MWh on non-renewable electricity, which is in line with India's grid average of roughly 0.7 (synthetic)", ["ESG-FY25-SCOPE2_TCO2E", "ESG-FY25-ELECTRICITY_KWH", "ESG-FY25-RENEWABLE_PCT"], "MOCK_SYNTHETIC"),
        ("How much of FY 2025-26 revenue is not explained by the mock client projects, and what might it represent?", f"{X.inr(f26['revenue'] - sum(a['revenue_inr'] for a in ALLOC if a['fiscal_year']=='FY 2025-26'))}; plausibly VentureXR school subscriptions, training and smaller engagements (synthetic assumption)", ["FIN-FY26-REVENUE"] + sorted({a['project_id'] for a in ALLOC if a['fiscal_year'] == 'FY 2025-26'}), "MOCK_SYNTHETIC"),
        ("Is the mock average employee cost realistic for an Indian software company? Show the calculation.", f"No. {X.inr(f26['employee_costs'])} / 18 = {X.inr(RAT['FY 2025-26']['employee_cost_per_employee_inr'])} a year, far below typical full-time tech salaries; realistic only if most staff are interns or part-time (synthetic).", ["FIN-FY26-EMPLOYEE_COSTS", "EMP-FY26-TOTAL_EMPLOYEES"], "MOCK_SYNTHETIC"),
        ("Which accessibility-related products were used in projects active in FY 2025-26?", "; ".join(sorted({f"{x} {PROD[x][1]}" for p in D.PROJECTS if p[11] and X.active_in(p, 'FY 2025-26') for x in p[10].split(';') if x})), sorted({x for p in D.PROJECTS if p[11] and X.active_in(p, 'FY 2025-26') for x in p[10].split(';') if x}), "MIXED"),
        ("Across both years, which mock project had the highest contract value, and what share of total mock contract value is it?", (lambda m, t: f"{m[0]} {m[1]} at {X.inr(m[8])}, {pct(100*m[8]/t)} of {X.inr(t)} (synthetic)")(max((p for p in D.PROJECTS if p[8]), key=lambda p: p[8]), sum(p[8] for p in D.PROJECTS if p[8])), [p[0] for p in D.PROJECTS if p[8]], "MOCK_SYNTHETIC"),
        ("Which fact about SpectoV can be checked today on a live web page, and which needs the MCA portal?", "Legal name, brand and SNH'26 details are on snh.hiringspectov.com; CIN, incorporation date, capital and directors need the MCA portal.", ["CO-001-F03", "CO-001-F04", "DOC-006", "DOC-009"], "PUBLICLY_REPORTED"),
        ("Total the mock AI Services and Enterprise contract values for FY 2025-26 (pro-rated) and compare them with Education.", (lambda s: f"AI Services + Enterprise {X.inr(s('AI Services') + s('Enterprise'))} vs Education {X.inr(s('Education'))} (synthetic)")(lambda sec: sum(a['revenue_inr'] for a in ALLOC if a['fiscal_year'] == 'FY 2025-26' and PROJ[a['project_id']][2] == sec)), sorted({a['project_id'] for a in ALLOC if a['fiscal_year'] == 'FY 2025-26'}), "MOCK_SYNTHETIC"),
        ("Roll forward headcount from incorporation to the end of FY 2025-26 using hires and exits.", "0 + 12 hires - 0 exits = 12 (FY25); 12 + 8 hires - 2 exits = 18 (FY26) (synthetic)", ["EMP-FY25-NEW_HIRES", "EMP-FY25-ATTRITION", "EMP-FY26-NEW_HIRES", "EMP-FY26-ATTRITION"], "MOCK_SYNTHETIC"),
    ]
    prefixes = ["", "Step by step: ", "For a board briefing, ", "Explain your reasoning. ", "Briefly, ", "As an analyst, ", "Show your working. ", "In two sentences, "]
    for q, a, ev, trust in cases:
        for p in prefixes:
            qq = p + (q[0].lower() + q[1:] if p and not p.endswith(": ") and not p.endswith(". ") else q)
            out.append(item(T, qq, a, ev, "Expert", trust, "explanation", template="complex"))
    # per-project chains
    for p in D.PROJECTS:
        if not p[8]:
            continue
        prods = [x for x in p[10].split(";") if x]
        out.append(item(T, f"For {p[1]}, give its duration, its pro-rated revenue in each fiscal year, and whether its linked products are real or synthetic.",
                        f"{(p[6]-p[5]).days + 1} days; " + "; ".join(f"{a['fiscal_year']}: {X.inr(a['revenue_inr'])}" for a in ALLOC if a['project_id'] == p[0]) +
                        "; products: " + ", ".join(f"{x} ({'public' if PROD[x][9]=='PUBLICLY_REPORTED' else 'synthetic'})" for x in prods),
                        [p[0]] + prods, "Expert", "MIXED", "explanation", template="proj_chain"))
    return out


GEN = {"simple_factual_retrieval": g_simple, "numerical_reasoning": g_numerical,
       "multi_table_reasoning": g_multi, "document_retrieval": g_docs,
       "temporal_reasoning": g_temporal, "unanswerable": g_unanswerable,
       "source_verification": g_verify, "complex_multi_step": g_complex}

PARA = [("What was", "What is"), ("What is", "Tell me"), ("Which", "Which one of the records"), ("How many", "Count how many")]


def paraphrase(it):
    q = it["question"]
    variants = [lambda s: "According to the SpectoV dataset, " + s[0].lower() + s[1:],
                lambda s: s.rstrip("?.") + "? Cite the record IDs.",
                lambda s: "Quick question: " + s[0].lower() + s[1:],
                lambda s: s.rstrip("?.") + " (SpectoV)?"]
    return {**it, "question": RNG.choice(variants)(q), "template": it["template"] + "+para"}


def build():
    items = []
    for t, n in TARGETS.items():
        pool = GEN[t]()
        seen, uniq = set(), []
        for it in pool:
            if it["question"] not in seen:
                seen.add(it["question"])
                uniq.append(it)
        if len(uniq) >= n:
            chosen = RNG.sample(uniq, n)
        else:  # top up with controlled paraphrases
            chosen = list(uniq)
            while len(chosen) < n:
                p = paraphrase(RNG.choice(uniq))
                if p["question"] not in seen:
                    seen.add(p["question"])
                    chosen.append(p)
        prefix = "".join(w[0] for w in t.split("_")).upper()
        for i, it in enumerate(sorted(chosen, key=lambda x: (x["difficulty"] != "Easy", x["template"], x["question"])), 1):
            items.append({"id": f"B-{prefix}-{i:03d}", **it})
    return seeds(), items
