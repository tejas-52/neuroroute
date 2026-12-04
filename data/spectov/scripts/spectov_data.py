"""SpectoV dataset for NeuroRoute: single source of truth.

Every record carries a data_status and verification_status. Values marked
MOCK_SYNTHETIC are fictional and were created for NeuroRoute testing; they are
not SpectoV records. Run build_dataset.py to regenerate every output from here.

Status vocabulary
-----------------
data_status:
  PUBLICLY_REPORTED    public information carried forward from earlier sources
  DERIVED_FROM_PUBLIC  computed from a public value (e.g. decoded from the CIN)
  PUBLIC_ESTIMATE      a public range or estimate, not an exact figure
  MOCK_SYNTHETIC       fictional, for NeuroRoute testing only
  NOT_APPLICABLE       period before incorporation (27 June 2024)
  PENDING_RETRIEVAL    a real document that exists but has not been obtained
  INTERNAL_KEY         an identifier created for this dataset
verification_status:
  WEB_CONFIRMED        seen on a public SpectoV page on the checked_on date
  NEEDS_SOURCE_CHECK   public claim, not re-verified against its primary source
  SYNTHETIC            fictional; nothing to verify
  NOT_APPLICABLE       no value exists
  PENDING              document not yet retrieved
"""
from datetime import date

DATASET_VERSION = "1.0.0"
CREATED_AT = "2026-12-03"
CHECKED_ON = "2026-12-03"

URL_WEBSITE = "https://www.spectov.com"
URL_LINKEDIN = "https://in.linkedin.com/company/spectovx"
URL_MCA = "https://www.mca.gov.in"
URL_SNH = "https://snh.hiringspectov.com"

INCORPORATION = date(2024, 6, 27)
FISCAL_YEARS = ["FY 2021-22", "FY 2022-23", "FY 2023-24", "FY 2024-25", "FY 2025-26"]
FY_RANGES = {
    "FY 2021-22": (date(2021, 4, 1), date(2022, 3, 31)),
    "FY 2022-23": (date(2022, 4, 1), date(2023, 3, 31)),
    "FY 2023-24": (date(2023, 4, 1), date(2024, 3, 31)),
    # First financial year runs from incorporation to 31 March (Companies Act s.2(41)).
    "FY 2024-25": (INCORPORATION, date(2025, 3, 31)),
    "FY 2025-26": (date(2025, 4, 1), date(2026, 3, 31)),
}
PRE_INCORP = FISCAL_YEARS[:3]
ACTIVE_FY = FISCAL_YEARS[3:]

# --------------------------------------------------------------------------
# Table 1: Company information (field, value, data_status, verification, source)
# --------------------------------------------------------------------------
COMPANY = [
    ("company_id", "Company ID", "CO-001", "INTERNAL_KEY", "NOT_APPLICABLE", "", "DOC-011"),
    ("brand_name", "Brand name", "SpectoV", "PUBLICLY_REPORTED", "WEB_CONFIRMED", URL_SNH, "DOC-009"),
    ("legal_name", "Legal name", "SpectoVX Assistive Technology Private Limited", "PUBLICLY_REPORTED", "WEB_CONFIRMED", URL_SNH, "DOC-009"),
    ("cin", "CIN", "U62011UP2024PTC205467", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("incorporation_date", "Incorporation date", "2024-06-27", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("company_type", "Company type", "Private Limited Company (limited by shares)", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("company_status", "Company status", "Active", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("registered_office", "Registered office", "Ankur Vihar, Loni, Ghaziabad, Uttar Pradesh, India", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("industry", "Industry", "Technology / Software", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_LINKEDIN, "DOC-003"),
    ("specialization", "Specialization", "AR, VR, Assistive Technology", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_LINKEDIN, "DOC-003"),
    ("website", "Website", URL_WEBSITE, "PUBLICLY_REPORTED", "WEB_CONFIRMED", URL_WEBSITE, "DOC-001"),
    ("employee_range", "Employee range", "11-50", "PUBLIC_ESTIMATE", "NEEDS_SOURCE_CHECK", URL_LINKEDIN, "DOC-003"),
    ("authorised_capital_inr", "Authorised capital (INR)", "20000", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("paid_up_capital_inr", "Paid-up capital (INR)", "5000", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("director_1", "Director 1", "Shivang Kumar Singh", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("director_2", "Director 2", "Vanshmani", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("country", "Country", "India", "PUBLICLY_REPORTED", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    # Decoded from the CIN's standard structure (listing / NIC / state / year / type / serial).
    ("cin_listing_status", "Listing status (from CIN)", "Unlisted", "DERIVED_FROM_PUBLIC", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("cin_nic_code", "NIC 2008 activity code (from CIN)", "62011", "DERIVED_FROM_PUBLIC", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("cin_nic_activity", "NIC activity (from CIN)", "Writing, modifying and testing computer programs to meet the needs of a particular client", "DERIVED_FROM_PUBLIC", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("cin_state", "State of registration (from CIN)", "Uttar Pradesh (UP)", "DERIVED_FROM_PUBLIC", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("financial_year_end", "Financial year end", "31 March", "DERIVED_FROM_PUBLIC", "NEEDS_SOURCE_CHECK", URL_MCA, "DOC-006"),
    ("public_event", "Public event organised", "SNH'26 (SpectoV National Hackathon)", "PUBLICLY_REPORTED", "WEB_CONFIRMED", URL_SNH, "DOC-009"),
    ("source_reference", "Sources", "MCA master data, company website, LinkedIn profile, SNH'26 website", "INTERNAL_KEY", "NOT_APPLICABLE", "", ""),
]

# --------------------------------------------------------------------------
# Table 2: Financials. FY 2024-25 is a partial year (27 Jun 2024 to 31 Mar 2025).
# All post-incorporation values are MOCK_SYNTHETIC.
# --------------------------------------------------------------------------
FIN_INPUT = {
    # metric_key: (label, FY25, FY26)
    "revenue": ("Revenue from operations", 1850000, 4280000),
    "other_income": ("Other income", 45000, 85000),
    "operating_expenses": ("Operating expenses (incl. employee costs)", 1510000, 3410000),
    "employee_costs": ("Employee costs", 620000, 1480000),
    "depreciation": ("Depreciation", 72000, 118000),
    "interest": ("Interest", 18000, 32000),
    "tax_expense": ("Tax expense", 74000, 201000),
    "total_assets": ("Total assets", 940000, 1870000),
    "cash_and_bank": ("Cash and bank", 285000, 615000),
}
SHARE_CAPITAL = 5000  # public paid-up capital, carried into the mock balance sheet

# --------------------------------------------------------------------------
# Table 3: Employees (MOCK_SYNTHETIC). FY25 engineering corrected 7 -> 6 so
# departments add up to the total of 12.
# --------------------------------------------------------------------------
EMP = {
    "total_employees": ("Total employees (year end)", 12, 18),
    "eng_product": ("Engineering & Product", 6, 10),
    "business_sales": ("Business & Sales", 3, 4),
    "ops_cs": ("Operations & Customer Success", 2, 3),
    "admin_hr_fin": ("Administration, HR & Finance", 1, 1),
    "new_hires": ("New hires", 12, 8),
    "attrition": ("Employee exits (attrition)", 0, 2),
    "female": ("Female employees", 4, 7),
    "remote_hybrid": ("Remote / hybrid employees", 5, 8),
}
DEPARTMENTS = ["eng_product", "business_sales", "ops_cs", "admin_hr_fin"]

# --------------------------------------------------------------------------
# Table 4: Products and services
# (id, name, description, category, offering_type, target_segment, stage,
#  launch_fy, pricing_model, data_status)
# Public rows keep only what is public; unknown attributes are left UNKNOWN.
# --------------------------------------------------------------------------
U = "UNKNOWN"
PRODUCTS = [
    ("PRD-001", "VentureXR", "AR + AI early-learning platform for pre-primary learners", "Education", "Platform", "Pre-schools and early-years educators", U, U, U, "PUBLICLY_REPORTED"),
    ("PRD-002", "AR Learning Environments", "Augmented-reality learning experiences", "Education", "Service area", "Schools", U, U, U, "PUBLICLY_REPORTED"),
    ("PRD-003", "VR Experiences", "Immersive virtual-reality experiences", "Training", "Service area", U, U, U, U, "PUBLICLY_REPORTED"),
    ("PRD-004", "Assistive Technology Solutions", "Accessibility-oriented technology", "Accessibility", "Service area", U, U, U, U, "PUBLICLY_REPORTED"),
    ("PRD-005", "Intelligent Automation", "Business process automation services", "Enterprise", "Service area", "Businesses", U, U, U, "PUBLICLY_REPORTED"),
    ("PRD-006", "XR Classroom Builder", "Teacher tool for assembling interactive AR classroom scenes from a template library", "Education", "SaaS module", "K-12 schools", "Pilot", "FY 2025-26", "Per-classroom annual licence", "MOCK_SYNTHETIC"),
    ("PRD-007", "Virtual Lab Explorer", "Simulated physics and chemistry laboratories for schools without full labs", "Education", "SaaS module", "Secondary schools", "Prototype", "FY 2025-26", "Per-student annual licence", "MOCK_SYNTHETIC"),
    ("PRD-008", "AR Flashcards", "Printed image-triggered flashcards that open 3D models in a phone app", "Education", "Product", "Pre-schools and parents", "Generally available", "FY 2024-25", "One-time kit price", "MOCK_SYNTHETIC"),
    ("PRD-009", "Inclusive Reading Companion", "Reading support with dyslexia-friendly fonts, line focus and text-to-speech", "Accessibility", "App", "Learners with reading difficulties", "Pilot", "FY 2024-25", "Institution licence", "MOCK_SYNTHETIC"),
    ("PRD-010", "Spatial Skills Trainer", "3D spatial-reasoning exercises with adaptive difficulty", "Education", "App", "Middle schools", "Concept", "", "Not priced", "MOCK_SYNTHETIC"),
    ("PRD-011", "VR Safety Induction", "Immersive workplace-safety induction for shop-floor staff", "Enterprise", "Solution", "Manufacturing", "Generally available", "FY 2025-26", "Per-site project fee", "MOCK_SYNTHETIC"),
    ("PRD-012", "AI Lesson Personalizer", "Recommends next lessons from learner performance data", "Education", "AI module", "Schools", "Prototype", "FY 2025-26", "Bundled with platform", "MOCK_SYNTHETIC"),
    ("PRD-013", "Conversational Learning Bot", "Question-answer assistant for learners, grounded in course material", "Education", "AI module", "Schools and colleges", "Pilot", "FY 2025-26", "Per-seat monthly subscription", "MOCK_SYNTHETIC"),
    ("PRD-014", "Speech Interaction Module", "Voice input and output for apps, including Hindi and English", "Accessibility", "SDK", "Product teams", "Prototype", "FY 2025-26", "Usage-based", "MOCK_SYNTHETIC"),
    ("PRD-015", "Gesture Navigation Kit", "Camera-based gesture controls for hands-busy or limited-mobility users", "Accessibility", "SDK", "Product teams", "Concept", "", "Not priced", "MOCK_SYNTHETIC"),
    ("PRD-016", "AR Product Demonstrator", "Shows products at true scale in the buyer's space through the phone camera", "Retail", "Solution", "D2C and retail brands", "Pilot", "FY 2025-26", "Per-SKU setup + monthly fee", "MOCK_SYNTHETIC"),
    ("PRD-017", "Virtual Showroom", "Browser-based interactive 3D product showroom", "Retail", "Solution", "Retail brands", "Generally available", "FY 2025-26", "Project fee + hosting", "MOCK_SYNTHETIC"),
    ("PRD-018", "3D Asset Optimization", "Reduces 3D model size for mobile AR/VR while keeping visual quality", "Enterprise", "Service", "XR teams", "Generally available", "FY 2024-25", "Per-asset fee", "MOCK_SYNTHETIC"),
    ("PRD-019", "XR Analytics Dashboard", "Session, dwell-time and completion analytics for XR experiences", "Analytics", "SaaS module", "XR clients", "Pilot", "FY 2025-26", "Monthly subscription", "MOCK_SYNTHETIC"),
    ("PRD-020", "Learning Progress Tracker", "Learner progress reports for teachers and parents", "Education", "SaaS module", "Schools", "Generally available", "FY 2025-26", "Bundled with platform", "MOCK_SYNTHETIC"),
    ("PRD-021", "Workflow Automation Studio", "Low-code builder for approval and document workflows", "Enterprise", "Platform", "SMEs", "Pilot", "FY 2025-26", "Per-workflow monthly fee", "MOCK_SYNTHETIC"),
    ("PRD-022", "Document Intelligence Assistant", "Searches and summarises business documents", "Enterprise", "AI module", "Consultancies and SMEs", "Pilot", "FY 2025-26", "Per-seat monthly subscription", "MOCK_SYNTHETIC"),
    ("PRD-023", "Knowledge Base Chatbot", "RAG-based enterprise question answering over internal documents", "Enterprise", "AI module", "Enterprises", "Generally available", "FY 2025-26", "Setup fee + monthly subscription", "MOCK_SYNTHETIC"),
    ("PRD-024", "Customer Support Copilot", "Drafts replies and surfaces knowledge for support agents", "Enterprise", "AI module", "E-commerce support teams", "Pilot", "FY 2025-26", "Per-agent monthly subscription", "MOCK_SYNTHETIC"),
    ("PRD-025", "Data Insights Workbench", "Natural-language questions over business data", "Analytics", "AI module", "SMEs", "Prototype", "FY 2025-26", "Not priced", "MOCK_SYNTHETIC"),
    ("PRD-026", "AI Evaluation Toolkit", "Scores AI answers for accuracy, grounding and safety", "AI Services", "Toolkit", "AI product teams", "Prototype", "FY 2025-26", "Project fee", "MOCK_SYNTHETIC"),
    ("PRD-027", "Model Routing Gateway", "Routes prompts across AI models by complexity, cost and confidence", "AI Services", "Platform", "AI product teams", "Prototype", "FY 2025-26", "Usage-based", "MOCK_SYNTHETIC"),
    ("PRD-028", "Accessibility Audit Service", "WCAG 2.2 assessment of websites and apps with a remediation plan", "Accessibility", "Service", "Organisations with public digital services", "Generally available", "FY 2024-25", "Fixed audit fee", "MOCK_SYNTHETIC"),
    ("PRD-029", "XR Content Production", "Storyboarding, 3D modelling and build of XR content", "Media", "Service", "Brands and institutions", "Generally available", "FY 2024-25", "Project fee", "MOCK_SYNTHETIC"),
    ("PRD-030", "Interactive Museum Guide", "Interactive and audio-described digital exhibits", "Culture", "Solution", "Museums and heritage sites", "Pilot", "FY 2025-26", "Project fee", "MOCK_SYNTHETIC"),
]

# --------------------------------------------------------------------------
# Table 5: Projects. Public rows keep only public facts. Mock rows have
# dates, contract values and outcomes chosen so that contract revenue fits
# inside the mock revenue of each year, and so that "accessibility projects"
# in the ESG table equals the count of accessibility projects active that year.
# (id, name, sector, client, description, start, end, status,
#  contract_value_inr, outcome, linked_products, accessibility_component, data_status)
# --------------------------------------------------------------------------
PROJECTS = [
    ("PROJ-001", "VentureXR Early Learning", "Education", "Little Pearl School; Prakash Play School", "AR + AI early-learning platform rollout", None, None, U, None, None, "PRD-001", False, "PUBLICLY_REPORTED"),
    ("PROJ-002", "Little Pearl School Initiative", "Education", "Little Pearl School", "Learning technology collaboration", None, None, U, None, None, "PRD-001", False, "PUBLICLY_REPORTED"),
    ("PROJ-003", "Prakash Play School Initiative", "Education", "Prakash Play School", "Learning technology collaboration", None, None, U, None, None, "PRD-001", False, "PUBLICLY_REPORTED"),
    ("PROJ-004", "Sankalp Training Program", "Training", "Sankalp participants", "Career and skills development programme", None, None, U, None, None, "", False, "PUBLICLY_REPORTED"),
    ("PROJ-005", "SNH'26 Hackathon", "Innovation", "Student participants (India)", "SpectoV National Hackathon: individual student hackathon with AI, App Development and Web Development tracks; build phase 1-6 Dec 2026", date(2026, 12, 1), date(2026, 12, 14), "In progress", None, None, "", False, "PUBLICLY_REPORTED"),
    ("PROJ-006", "AR Science Explorer", "Education", "Fictional school network (3 schools)", "AR science demonstrations with captions and audio narration", date(2025, 7, 1), date(2025, 11, 30), "Completed", 200000, "Lab-task completion time down 18% against a worksheet baseline", "PRD-006;PRD-007", True, "MOCK_SYNTHETIC"),
    ("PROJ-007", "VR Workplace Safety", "Enterprise", "Fictional manufacturing client", "VR safety induction for shop-floor staff", date(2025, 5, 5), date(2025, 9, 30), "Completed", 360000, "30% fewer manual induction steps; 120 workers trained", "PRD-011", False, "MOCK_SYNTHETIC"),
    ("PROJ-008", "Accessible Campus Navigator", "Accessibility", "Fictional university", "Indoor accessibility navigation with audio wayfinding", date(2024, 10, 1), date(2025, 2, 28), "Completed", 180000, "Pilot satisfaction 4.2/5 (46 respondents)", "PRD-004;PRD-014", True, "MOCK_SYNTHETIC"),
    ("PROJ-009", "AI Student Helpdesk", "Education", "Fictional college", "Conversational student support with voice and screen-reader access", date(2025, 4, 15), date(2025, 8, 31), "Completed", 260000, "62% of routine queries resolved without staff during the pilot", "PRD-013;PRD-014", True, "MOCK_SYNTHETIC"),
    ("PROJ-010", "Enterprise Policy Assistant", "Enterprise", "Fictional firm", "RAG-based policy retrieval", date(2025, 8, 1), date(2026, 1, 31), "Completed", 420000, "Median policy lookup time cut from 6 to 1.5 minutes", "PRD-023", False, "MOCK_SYNTHETIC"),
    ("PROJ-011", "Invoice Workflow Automation", "Automation", "Fictional services company", "Invoice processing automation", date(2024, 11, 15), date(2025, 3, 15), "Completed", 260000, "Manual touchpoints per invoice cut from 9 to 4", "PRD-005;PRD-021", False, "MOCK_SYNTHETIC"),
    ("PROJ-012", "Virtual Product Showroom", "Retail", "Fictional retail brand", "3D virtual showroom", date(2025, 9, 1), date(2025, 12, 20), "Completed", 300000, "Average session 4.6 minutes; 11% click-through to enquiry", "PRD-017;PRD-016", False, "MOCK_SYNTHETIC"),
    ("PROJ-013", "XR Employee Onboarding", "Enterprise", "Fictional technology company", "Immersive employee onboarding", date(2025, 6, 1), date(2025, 8, 15), "Completed", 220000, "Onboarding time cut from 10 to 7 working days", "PRD-003;PRD-029", False, "MOCK_SYNTHETIC"),
    ("PROJ-014", "AI Support Copilot", "Enterprise", "Fictional e-commerce company", "Customer service assistance", date(2025, 10, 1), date(2026, 2, 28), "Completed", 300000, "Average handle time down 22%; CSAT 4.3/5", "PRD-024", False, "MOCK_SYNTHETIC"),
    ("PROJ-015", "Document Search Assistant", "Enterprise", "Fictional consultancy", "Semantic document search", date(2025, 7, 15), date(2025, 12, 31), "Completed", 380000, "Top-5 retrieval accuracy 87% on a 300-query test set", "PRD-022", False, "MOCK_SYNTHETIC"),
    ("PROJ-016", "Inclusive Reading App", "Accessibility", "Fictional learning centre", "Accessible reading prototype", date(2025, 1, 15), date(2025, 6, 30), "Completed", 150000, "Reading sessions 25% longer for learners with dyslexia (28 learners)", "PRD-009", True, "MOCK_SYNTHETIC"),
    ("PROJ-017", "Learning Analytics Dashboard", "Analytics", "Fictional school group", "Student progress analytics", date(2025, 11, 15), date(2026, 3, 20), "Completed", 200000, "Teacher reporting time down 40%", "PRD-020;PRD-019", False, "MOCK_SYNTHETIC"),
    ("PROJ-018", "XR Museum Experience", "Culture", "Fictional museum", "Interactive and audio-described digital exhibits", date(2025, 11, 1), date(2026, 3, 15), "Completed", 240000, "Visitor dwell time up 20%", "PRD-030;PRD-029", True, "MOCK_SYNTHETIC"),
    ("PROJ-019", "Model Routing Proof of Concept", "AI Services", "Fictional SaaS company", "Cost-aware model selection", date(2025, 12, 1), date(2026, 3, 31), "Completed", 280000, "LLM spend down 35% at equal answer accuracy (offline evaluation)", "PRD-027;PRD-026", False, "MOCK_SYNTHETIC"),
    ("PROJ-020", "Knowledge Base Migration", "Enterprise", "Fictional SME", "Document ingestion and RAG migration", date(2026, 1, 5), date(2026, 3, 31), "Completed", 360000, "12,400 documents ingested with a 0.4% ingestion error rate", "PRD-023", False, "MOCK_SYNTHETIC"),
]

# --------------------------------------------------------------------------
# Table 6: ESG (MOCK_SYNTHETIC)
# --------------------------------------------------------------------------
ESG = {
    "electricity_kwh": ("Electricity consumption (kWh)", 6200, 8900),
    "renewable_pct": ("Renewable electricity (%)", 10.0, 18.0),
    "scope1_tco2e": ("Scope 1 emissions (tCO2e)", 0.8, 1.1),
    "scope2_tco2e": ("Scope 2 emissions (tCO2e)", 4.1, 5.2),
    "business_travel_km": ("Business travel (km)", 2800, 3600),
    "water_kl": ("Water consumption (kL)", 42, 55),
    "waste_kg": ("Waste generated (kg)", 310, 390),
    "female_workforce_pct": ("Female workforce (%)", 33.3, 38.9),
    "accessibility_projects": ("Accessibility projects active in year", 2, 4),
    "community_training_hours": ("Community training hours", 36, 64),
}

# --------------------------------------------------------------------------
# Table 7: Governance (MOCK_SYNTHETIC unless stated). Example & Co. is fictional.
# --------------------------------------------------------------------------
GOV = [
    # key, label, FY25, FY26
    ("annual_report", "Annual report", "Illustrative report DOC-025", "Illustrative report DOC-026"),
    ("board_composition", "Board composition", "2 directors", "2 directors"),
    ("board_meetings", "Board meetings held", 4, 5),
    ("board_meeting_dates", "Board meeting dates", "2024-07-20; 2024-10-18; 2025-01-17; 2025-03-21", "2025-05-16; 2025-08-22; 2025-09-25; 2025-12-12; 2026-03-20"),
    ("agm_date", "AGM date", "2025-09-25", "2026-09-28"),
    ("auditor", "Statutory auditor", "Example & Co. (fictional)", "Example & Co. (fictional)"),
    ("rpt_inr", "Related-party transactions (INR)", 0, 50000),
    ("code_of_conduct", "Code of Conduct", "Illustrative policy", "Illustrative policy"),
    ("data_protection_policy", "Data Protection Policy", "Illustrative policy DOC-014", "Illustrative policy DOC-014"),
    ("conflict_of_interest_policy", "Conflict of Interest Policy", "Illustrative policy", "Illustrative policy"),
]

# --------------------------------------------------------------------------
# Table 8: Documents
# (id, name, type, data_status, url, related_tables, fiscal_year)
# --------------------------------------------------------------------------
DOCS = [
    ("DOC-001", "Official Website Homepage", "Web page", "PUBLICLY_REPORTED", URL_WEBSITE, "company", ""),
    ("DOC-002", "Official Product / Service Pages", "Web pages", "PUBLICLY_REPORTED", URL_WEBSITE, "products", ""),
    ("DOC-003", "LinkedIn Company Profile", "Company profile", "PUBLICLY_REPORTED", URL_LINKEDIN, "company", ""),
    ("DOC-004", "LinkedIn Company Announcements", "Social posts", "PUBLICLY_REPORTED", URL_LINKEDIN, "projects", ""),
    ("DOC-005", "VentureXR Announcement", "Announcement", "PUBLICLY_REPORTED", URL_LINKEDIN, "products;projects", ""),
    ("DOC-006", "MCA Company Master Data", "Government record", "PUBLICLY_REPORTED", URL_MCA, "company", ""),
    ("DOC-007", "Annual Filing FY 2024-25", "Corporate filing", "PENDING_RETRIEVAL", URL_MCA, "governance", "FY 2024-25"),
    ("DOC-008", "Financial Filing FY 2024-25", "Corporate filing", "PENDING_RETRIEVAL", URL_MCA, "financials", "FY 2024-25"),
    ("DOC-009", "SNH'26 Event Information", "Event document", "PUBLICLY_REPORTED", URL_SNH, "projects;company", "FY 2026-27"),
    ("DOC-010", "Third-party Company Profile", "Company profile", "PUBLICLY_REPORTED", "", "company", ""),
    ("DOC-011", "Illustrative Company Overview", "Company profile", "MOCK_SYNTHETIC", "", "company", ""),
    ("DOC-012", "Illustrative Product Catalogue", "Product catalogue", "MOCK_SYNTHETIC", "", "products", ""),
    ("DOC-013", "Illustrative Service Level Agreement", "Contract", "MOCK_SYNTHETIC", "", "products", ""),
    ("DOC-014", "Illustrative Data Processing Policy", "Policy", "MOCK_SYNTHETIC", "", "governance", ""),
    ("DOC-015", "Illustrative Privacy Policy", "Policy", "MOCK_SYNTHETIC", "", "governance", ""),
    ("DOC-016", "Illustrative Information Security Policy", "Policy", "MOCK_SYNTHETIC", "", "governance", ""),
    ("DOC-017", "Illustrative Employee Handbook", "HR document", "MOCK_SYNTHETIC", "", "employees", ""),
    ("DOC-018", "Illustrative Recruitment Plan FY25", "HR plan", "MOCK_SYNTHETIC", "", "employees", "FY 2024-25"),
    ("DOC-019", "Illustrative Workforce Summary FY25", "HR report", "MOCK_SYNTHETIC", "", "employees", "FY 2024-25"),
    ("DOC-020", "Illustrative Workforce Summary FY26", "HR report", "MOCK_SYNTHETIC", "", "employees", "FY 2025-26"),
    ("DOC-021", "Illustrative Financial Summary FY25", "Financial report", "MOCK_SYNTHETIC", "", "financials", "FY 2024-25"),
    ("DOC-022", "Illustrative Financial Summary FY26", "Financial report", "MOCK_SYNTHETIC", "", "financials", "FY 2025-26"),
    ("DOC-023", "Illustrative ESG Summary FY25", "ESG report", "MOCK_SYNTHETIC", "", "esg", "FY 2024-25"),
    ("DOC-024", "Illustrative ESG Summary FY26", "ESG report", "MOCK_SYNTHETIC", "", "esg", "FY 2025-26"),
    ("DOC-025", "Illustrative Annual Report FY25", "Annual report", "MOCK_SYNTHETIC", "", "governance;financials", "FY 2024-25"),
    ("DOC-026", "Illustrative Annual Report FY26", "Annual report", "MOCK_SYNTHETIC", "", "governance;financials", "FY 2025-26"),
    ("DOC-027", "Illustrative Board Meeting Minutes 01", "Board minutes", "MOCK_SYNTHETIC", "", "governance", "FY 2024-25"),
    ("DOC-028", "Illustrative Board Meeting Minutes 02", "Board minutes", "MOCK_SYNTHETIC", "", "governance", "FY 2025-26"),
    ("DOC-029", "Illustrative VentureXR Case Study", "Case study", "MOCK_SYNTHETIC", "", "projects", ""),
    ("DOC-030", "Illustrative AR Learning Case Study", "Case study", "MOCK_SYNTHETIC", "", "projects", "FY 2025-26"),
    ("DOC-031", "Illustrative VR Training Case Study", "Case study", "MOCK_SYNTHETIC", "", "projects", "FY 2025-26"),
    ("DOC-032", "Illustrative RAG Assistant Architecture", "Technical design", "MOCK_SYNTHETIC", "", "products", ""),
    ("DOC-033", "Illustrative AI Model Evaluation Report", "Evaluation report", "MOCK_SYNTHETIC", "", "products", "FY 2025-26"),
    ("DOC-034", "Illustrative Customer Support Workflow", "Process document", "MOCK_SYNTHETIC", "", "products", ""),
    ("DOC-035", "Illustrative Risk Register", "Risk register", "MOCK_SYNTHETIC", "", "governance", "FY 2025-26"),
]

# --------------------------------------------------------------------------
# SNH'26 public facts (seen on the event site on CHECKED_ON)
# --------------------------------------------------------------------------
SNH26 = {
    "name": "SNH'26 (SpectoV National Hackathon)",
    "organiser": "SpectoV (SpectoVX Assistive Technology Private Limited)",
    "tracks": "AI; App Development; Web Development",
    "format": "Individual entry only, capped at 250 registrations",
    "registration": "5 Oct 2026 to 30 Nov 2026",
    "build_phase": "1 Dec 2026 to 6 Dec 2026",
    "evaluation": "7 Dec 2026 to 13 Dec 2026",
    "winners_announced": "14 Dec 2026",
    "prize_pool": "INR 5.5 lakh+ (winner INR 2,00,000; 1st runner-up INR 1,00,000; 2nd runner-up INR 50,000; top 10 per track INR 10,000 each)",
    "sponsors_listed": "Microsoft; AMD; HomeTroop",
}
