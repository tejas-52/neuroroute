"""Knowledge-base documents for retrieval. Synthetic documents carry a banner
and front matter so a RAG pipeline keeps the trust label with every chunk."""
import spectov_data as D
import derive as X

BANNER = ("> **SYNTHETIC DOCUMENT.** Fictional content created for NeuroRoute testing. "
          "It is not a SpectoV record and must not be attributed to SpectoVX Assistive "
          "Technology Private Limited.\n")
PUB_BANNER = ("> **PUBLIC-SOURCE SUMMARY.** Contains only facts carried forward from public "
              "sources. Verify against the source URL before relying on it.\n")
PEND_BANNER = ("> **PENDING RETRIEVAL.** This real filing has not been obtained. No contents are "
               "available; do not infer any figures from this placeholder.\n")


def front(did):
    d = next(x for x in D.DOCS if x[0] == did)
    return (f"---\ndocument_id: {did}\ntitle: {d[1]}\ndocument_type: {d[2]}\n"
            f"data_status: {d[3]}\nsource_url: {d[4] or 'none'}\nfiscal_year: {d[6] or 'n/a'}\n"
            f"created_at: {D.CREATED_AT}\n---\n\n# {d[1]}\n\n"), d


def fin_table(fy):
    f = X.financial_values()[fy]
    lines = ["| Line item | Amount |", "|---|---|"]
    for k in X.FIN_ORDER:
        lines.append(f"| {X.FIN_LABELS[k]} | {X.inr(f[k])} |")
    return "\n".join(lines)


def emp_table(fy):
    _, emp, der = X.table_employees()
    e = emp[fy]
    lines = ["| Metric | Value |", "|---|---|"]
    for k, (lab, _, _) in D.EMP.items():
        lines.append(f"| {lab} | {e[k]} |")
    lines += [f"| Female employees (%) | {der[fy]['female_pct']}% |", f"| Remote / hybrid (%) | {der[fy]['remote_hybrid_pct']}% |",
              f"| Attrition rate (%) | {der[fy]['attrition_rate_pct']}% |"]
    return "\n".join(lines)


def esg_table(fy):
    i = D.ACTIVE_FY.index(fy)
    lines = ["| Metric | Value |", "|---|---|"]
    for k, (lab, a, b) in D.ESG.items():
        lines.append(f"| {lab} | {(a, b)[i]} |")
    return "\n".join(lines)


def proj_line(p):
    return f"- **{p[0]} {p[1]}** ({p[2]}, {p[3]}): {p[4]}. {p[5]} to {p[6]}. Contract value {X.inr(p[8])}. Outcome: {p[9]}."


def docs():
    fin = X.financial_values()
    rat = X.financial_ratios(fin, X.employee_values())
    out = {}
    co = {c[0]: c[2] for c in D.COMPANY}

    # ---------- public summaries (facts already in the tables only)
    pub = {
        "DOC-001": f"Official website: {D.URL_WEBSITE}. Brand: SpectoV. The home page loaded on {D.CHECKED_ON} but its text is rendered in the browser and was not captured.",
        "DOC-002": "Service areas described publicly: VentureXR (AR + AI early-learning platform), AR learning environments, VR experiences, assistive technology solutions, intelligent automation. Page text not captured.",
        "DOC-003": f"LinkedIn company page: {D.URL_LINKEDIN}. Industry: Technology / Software. Specialisation: AR, VR, assistive technology. Employee range: 11-50 (platform estimate). Not re-fetched (the site blocks automated access).",
        "DOC-004": "Company announcements on LinkedIn mention VentureXR, partner schools, the Sankalp training programme and SNH'26. Post text not captured.",
        "DOC-005": "VentureXR is described as an AR + AI early-learning platform. Little Pearl School and Prakash Play School are named in connection with it.",
        "DOC-006": (f"Company master data (to verify on {D.URL_MCA}): legal name {co['legal_name']}; CIN {co['cin']}; incorporated 27 June 2024; "
                    f"private limited company; status Active; registered office {co['registered_office']}; authorised capital ₹20,000; paid-up capital ₹5,000; "
                    f"directors Shivang Kumar Singh and Vanshmani. CIN structure: U (unlisted), 62011 (NIC code), UP (Uttar Pradesh), 2024 (year), PTC (private company), 205467 (serial)."),
        "DOC-009": ("SNH'26, the SpectoV National Hackathon ('Build. Break. Innovate.'), is organised by SpectoV for students in India. "
                    + " ".join(f"{k.replace('_', ' ').capitalize()}: {v}." for k, v in D.SNH26.items())
                    + f" Site footer names SpectoVX Assistive Technology Private Limited. Seen on {D.URL_SNH} on {D.CHECKED_ON}."),
        "DOC-010": "A third-party company profile was used as one of the earlier sources. Its URL was not recorded; treat facts sourced only from it as unverified.",
    }
    for did, body in pub.items():
        h, _ = front(did)
        out[did] = h + PUB_BANNER + "\n" + body + "\n"
    for did in ("DOC-007", "DOC-008"):
        h, d = front(did)
        out[did] = h + PEND_BANNER + f"\nExpected source: {D.URL_MCA} (paid document view). Covers {d[6]}.\n"

    def syn(did, body):
        h, _ = front(did)
        out[did] = h + BANNER + "\n" + body.strip() + "\n"

    pubp = [p for p in D.PRODUCTS if p[9] == "PUBLICLY_REPORTED"]
    syn("DOC-011", f"""
## Who we are
SpectoV (legal name {co['legal_name']}) is an India-based technology company working in augmented reality, virtual reality and assistive technology. It was incorporated on 27 June 2024 with its registered office in Loni, Ghaziabad, Uttar Pradesh.

## What we do
Publicly described offerings: {', '.join(p[1] for p in pubp)}. This illustrative overview also lists {len(D.PRODUCTS) - len(pubp)} synthetic concepts across education, accessibility, enterprise AI, retail and culture (see DOC-012).

## At a glance (synthetic)
- FY 2025-26 revenue {X.inr(fin['FY 2025-26']['revenue'])}, profit after tax {X.inr(fin['FY 2025-26']['pat'])}
- 18 employees at 31 March 2026, 10 of them in Engineering & Product
- 20 projects on record, 15 of them synthetic client engagements
""")
    by_cat = {}
    for p in D.PRODUCTS:
        by_cat.setdefault(p[3], []).append(p)
    cat_txt = "\n\n".join(f"## {c}\n" + "\n".join(
        f"- **{p[0]} {p[1]}** ({'public description' if p[9] == 'PUBLICLY_REPORTED' else 'synthetic'}): {p[2]}. "
        f"Type: {p[4]}. Segment: {p[5]}. Stage: {p[6]}. Pricing: {p[8]}." for p in ps) for c, ps in by_cat.items())
    syn("DOC-012", "Thirty catalogue entries. The first five are public service descriptions; the rest are synthetic concepts.\n\n" + cat_txt)
    syn("DOC-013", """
## Scope
Applies to hosted SaaS modules (for example PRD-023 Knowledge Base Chatbot and PRD-019 XR Analytics Dashboard).

## Availability
Monthly uptime target: 99.5%, excluding scheduled maintenance announced 48 hours ahead.

## Severity levels and response times
| Severity | Definition | First response | Target resolution |
|---|---|---|---|
| Severity 1 | Service down for all users | 30 minutes, 24x7 | 4 hours |
| Severity 2 | Major feature degraded | 2 business hours | 1 business day |
| Severity 3 | Minor issue or workaround available | 1 business day | 5 business days |
| Severity 4 | Question or feature request | 2 business days | Next release |

## Service credits
- Uptime below 99.5% but at or above 99.0%: 5% of the monthly fee.
- Uptime below 99.0%: 10% of the monthly fee.
- Credits are capped at 25% of the monthly fee.
""")
    syn("DOC-014", """
## Roles
SpectoV acts as data processor for client data and as controller for its own employee and website data, in line with India's Digital Personal Data Protection Act, 2023.

## Rules
1. Process client personal data only on documented client instructions.
2. Collect the minimum data needed; learner data from minors requires verifiable parental consent through the school.
3. Store client data in India-region cloud infrastructure unless the contract allows otherwise.
4. Sub-processors must be listed in the contract and bound by equivalent terms.
5. Report any personal-data breach to the client within 72 hours of discovery.
6. Delete or return client data within 30 days of contract end.
""")
    syn("DOC-015", """
## What we collect
Contact details from enquiries, account data for platform users, and usage analytics. For learners we collect only what the school provides.

## Your rights
You can ask to access, correct or erase your personal data, or withdraw consent. We respond to data requests within 30 days.

## Contact
Requests go to the Grievance Officer named in the live policy. (This illustrative document names no real person.)
""")
    syn("DOC-016", """
## Controls
- Multi-factor authentication on all company accounts.
- Least-privilege access; access rights reviewed quarterly.
- Encryption: AES-256 at rest, TLS 1.2 or higher in transit.
- Production secrets kept in a managed secrets store, never in code.
- Laptops use full-disk encryption and automatic screen lock after 5 minutes.
- Security incidents are logged and reviewed within 5 business days.
""")
    syn("DOC-017", """
## Working hours
Core collaboration hours are 11:00 to 16:00 IST. Hybrid staff attend the office at least two days a week.

## Leave
18 days of earned leave plus 12 days of casual/sick leave per year, and national holidays per the published calendar.

## Conduct
All staff follow the Code of Conduct and the Conflict of Interest Policy, and complete security training at joining.
""")
    syn("DOC-018", """
## FY 2024-25 hiring target
12 hires in the first financial year: 6 Engineering & Product, 3 Business & Sales, 2 Operations & Customer Success, 1 Administration, HR & Finance.

## Approach
Campus hiring, referrals and the Sankalp training programme as a talent pipeline.
""")
    syn("DOC-019", "Workforce at 31 March 2025.\n\n" + emp_table("FY 2024-25"))
    syn("DOC-020", "Workforce at 31 March 2026.\n\n" + emp_table("FY 2025-26"))
    for did, fy in (("DOC-021", "FY 2024-25"), ("DOC-022", "FY 2025-26")):
        r = rat[fy]
        note = "First financial year, 27 June 2024 to 31 March 2025 (278 days). " if fy == "FY 2024-25" else ""
        syn(did, f"{note}Unaudited synthetic figures in INR.\n\n{fin_table(fy)}\n\n"
                 f"EBITDA margin {r['ebitda_margin_pct']}%, net margin {r['pat_margin_pct']}%, effective tax rate {r['effective_tax_rate_pct']}%.")
    for did, fy in (("DOC-023", "FY 2024-25"), ("DOC-024", "FY 2025-26")):
        acc = [p for p in D.PROJECTS if p[11] and X.active_in(p, fy)]
        syn(did, f"{esg_table(fy)}\n\nAccessibility projects active: " + ", ".join(f"{p[0]} {p[1]}" for p in acc) + ".")
    gov = {k: (a, b) for k, _, a, b in D.GOV}
    for did, fy in (("DOC-025", "FY 2024-25"), ("DOC-026", "FY 2025-26")):
        i = D.ACTIVE_FY.index(fy)
        f = fin[fy]
        syn(did, f"""
## Directors' report (illustrative)
During {fy} the company earned revenue of {X.inr(f['revenue'])} and profit after tax of {X.inr(f['pat'])}. The board met {gov['board_meetings'][i]} times ({gov['board_meeting_dates'][i]}). The annual general meeting was held on {gov['agm_date'][i]}.

## Auditor
Example & Co. (a fictional firm). No real audit opinion exists for this document.

## Related-party transactions
{X.inr(gov['rpt_inr'][i])}.
""")
    syn("DOC-027", f"Minutes of the first board meeting, 20 July 2024 (illustrative).\n\n1. Noted the certificate of incorporation dated 27 June 2024.\n2. Appointed Example & Co. (fictional) as first auditor.\n3. Approved opening of the company bank account.\n4. Adopted the FY25 recruitment plan (DOC-018).")
    syn("DOC-028", "Minutes of the board meeting of 20 March 2026 (illustrative).\n\n1. Reviewed FY 2025-26 performance against plan.\n2. Approved the related-party transaction of ₹50,000 disclosed in DOC-026.\n3. Reviewed the risk register (DOC-035).\n4. Approved the FY 2026-27 budget.")
    syn("DOC-029", "Illustrative VentureXR case study. VentureXR is publicly described as an AR + AI early-learning platform, and Little Pearl School and Prakash Play School are publicly named. Everything below is synthetic.\n\nPre-primary teachers used AR picture cards in phonics and number lessons. Teachers reported higher participation in circle time. No real usage figures are claimed.")
    p = {x[0]: x for x in D.PROJECTS}
    syn("DOC-030", "Case study.\n\n" + proj_line(p["PROJ-006"]))
    syn("DOC-031", "Case studies.\n\n" + proj_line(p["PROJ-007"]) + "\n" + proj_line(p["PROJ-013"]))
    syn("DOC-032", """
## Pipeline
1. Ingest PDFs, DOCX and web pages; strip boilerplate; keep the data_status label on every chunk.
2. Chunk at about 500 tokens with 50-token overlap.
3. Hybrid retrieval: BM25 keyword search plus dense vector search, merged and re-ranked.
4. The answer model must cite chunk IDs and repeat any SYNTHETIC label it relied on.
5. Low retrieval scores trigger escalation to a larger model or a "not found" answer.
""")
    syn("DOC-033", f"""
## Set-up
300 enterprise questions, three model tiers, a fixed pipeline that always used the large model versus complexity-based routing (PROJ-019).

## Findings
- Routing cut cost by about 35% at equal accuracy.
- 58% of questions were answered by the small tier, 30% by the medium tier and 12% escalated to the large tier.
- Median latency fell from 2.4 s to 1.1 s.
""")
    syn("DOC-034", """
## Tiers
- Tier 1: Customer Support Copilot (PRD-024) drafts a reply; an agent reviews it.
- Tier 2: product specialist.
- Tier 3: engineering.

## Escalation
A ticket goes to tier 2 when tier 1 cannot resolve it within 4 business hours, or immediately for Severity 1. Severity definitions follow DOC-013.
""")
    syn("DOC-035", """
| ID | Risk | Likelihood | Impact | Rating | Mitigation |
|---|---|---|---|---|---|
| R-01 | Customer concentration in education | High | High | Critical | Grow enterprise and AI services revenue |
| R-02 | Key-person dependency on founders | Medium | High | High | Document processes; second-line owners |
| R-03 | Learner data protection (minors) | Medium | High | High | DPDP-aligned consent and minimisation (DOC-014) |
| R-04 | XR hardware cost for schools | Medium | Medium | Medium | Phone-based AR first |
| R-05 | LLM cost volatility | Medium | Medium | Medium | Model routing (PRD-027) |
| R-06 | Hiring and retention of XR engineers | Medium | Medium | Medium | Sankalp pipeline, internships |
""")
    return out
