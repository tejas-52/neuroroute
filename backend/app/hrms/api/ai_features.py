"""AI features across the HR system: recruitment, performance, predictive analytics, documents and the knowledge finder.

The rule in every endpoint below: facts, scores and forecasts are computed by plain code from records the signed-in
person may see, and are returned with the method used. NeuroRoute (through ai_gateway) only writes narrative text
from those facts. Nothing here hires, rejects, rates, approves or changes pay. Drafts are saved only when a person
asks, and are marked as drafts for review.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import mean
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.data_services import RetrievedChunk
from app.hrms import ai_gateway
from app.hrms.common import audit, bad, employee_brief, forbid, get_or_404, scoped, today
from app.hrms.db import get_db
from app.hrms.models import (Application, Branch, Candidate, Certification, Course, Department, Designation, Document,
                             Employee, EmployeeSkill, EmploymentHistory, Enrollment, ExitRequest, Interview,
                             InterviewFeedback, JobPosting, Offer, Organization, PerformanceCycle, PerformanceGoal,
                             PerformanceReview, Skill, Attendance)
from app.hrms.rbac import Principal
from app.hrms.security import require
from app.hrms.pdfletter import letter_pdf
from app.hrms.textextract import extract_text, find_skills, parse_certificate, parse_cv, skill_pattern

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])

HIRING_NOTE = "Advisory only. Hiring decisions are made by the recruiter and hiring manager, never by this analysis."
NOT_USED = ["name", "gender", "age or date of birth", "photo", "location", "current or past employer names"]


# ------------------------------------------------------------------ shared
def _fact(id_: str, title: str, text: str, sample: bool = True) -> RetrievedChunk:
    return RetrievedChunk(chunk_id=id_, document_id=id_, title=title, text=text, score=1.0,
                          data_status="MOCK_SYNTHETIC" if sample else "INTERNAL")


async def _narrate(request: Request, db: Session, p: Principal, feature: str, question: str, facts: list[RetrievedChunk],
                   context: dict[str, Any] | None = None) -> dict[str, Any]:
    """NeuroRoute writes text from the facts given (and nothing else: no policy index, no record lookup)."""
    if getattr(request.app.state, "orchestrator", None) is None:
        return {"status": "unavailable", "answer": None, "citations": [], "notes": [
            "The AI service is not available right now. The facts on this page are complete without it."],
                "advisory": ai_gateway.ADVISORY, "simulated": False}
    data = ai_gateway.HRDataServices(db, p, None, extra=facts, own_records=False)
    res = await ai_gateway.run(request.app.state, db, p, feature, question, data, context)
    return res.public()


def _vocabulary(db: Session, p: Principal) -> set[str]:
    vocab = set(db.scalars(select(Skill.name).where(Skill.organization_id == p.org_id)))
    for row in db.scalars(select(JobPosting.skills).where(JobPosting.organization_id == p.org_id)):
        vocab |= {s.strip() for s in (row or "").split(",") if s.strip()}
    for row in db.scalars(select(Candidate.skills).where(Candidate.organization_id == p.org_id)):
        vocab |= {s.strip() for s in (row or "").split(",") if s.strip()}
    return {v for v in vocab if 1 < len(v) <= 60}


def _split(s: str | None) -> list[str]:
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _money(v: Any) -> str:
    return f"INR {Decimal(v):,.0f}"


# ================================================================== 2. Recruitment and resume analysis
@router.post("/cv/parse")
async def cv_parse(file: UploadFile = File(...), p: Principal = Depends(require("recruitment.manage")),
                   db: Session = Depends(get_db)) -> dict:
    """Reads an uploaded CV and proposes values for the Add candidate form. Nothing is saved."""
    from app.hrms.api.documents import read_upload
    data, fname, ctype = await read_upload(file)
    text = extract_text(data, ctype)
    if not text.strip():
        raise bad("No text could be read from this file. Scanned images need to be typed in.")
    fields = parse_cv(text, _vocabulary(db, p))
    ai_gateway.local_log(db, p, "cv_extract", f"CV upload {fname}", f"{len(fields)} field(s) found")
    return {"fields": fields, "text_chars": len(text), "resume_text": text[:20000],
            "method": "Pattern matching on the CV text and the organisation's skill list. No AI model involved.",
            "note": "Check every value against the CV before saving."}


@router.post("/candidates/{cid}/extract")
def candidate_extract(cid: int, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    """Fields found in a stored CV that differ from the candidate's record, for the recruiter to accept or ignore."""
    c = get_or_404(db, Candidate, cid, p, "Candidate")
    if not (c.resume_text or "").strip():
        raise bad("This candidate has no CV text to read")
    fields = parse_cv(c.resume_text, _vocabulary(db, p))
    current = {"full_name": c.full_name, "phone": c.phone, "location": c.location, "current_company": c.current_company,
               "current_title": c.current_title, "experience_years": float(c.experience_years) if c.experience_years is not None else None,
               "skills": _split(c.skills)}
    suggestions = []
    for k, f in fields.items():
        if k not in current:
            continue
        cur, new = current[k], f["value"]
        if k == "skills":
            extra = [s for s in new if s.lower() not in {x.lower() for x in cur}]
            if extra:
                suggestions.append({"field": k, "current": ", ".join(cur), "suggested": ", ".join(cur + extra),
                                    "added": extra, "source": f["source"]})
        elif new and str(new) != str(cur or ""):
            suggestions.append({"field": k, "current": cur, "suggested": new, "source": f["source"]})
    ai_gateway.local_log(db, p, "cv_extract", f"Stored CV of candidate {c.id}", f"{len(suggestions)} suggestion(s)")
    return {"fields": fields, "suggestions": suggestions,
            "info": {k: fields[k] for k in ("education", "certifications", "email") if k in fields},
            "method": "Pattern matching on the stored CV text. No AI model involved."}


_STOP = {"with", "and", "the", "for", "strong", "skills", "years", "year", "relevant", "experience", "clear", "interest",
         "written", "spoken", "good", "ability", "plus", "interest", "inclusive", "nice", "have", "from", "into", "such", "like", "least", "minimum"}


def _match(db: Session, p: Principal, cand: Candidate, job: JobPosting) -> dict[str, Any]:
    vocab = _vocabulary(db, p)
    cv = cand.resume_text or ""
    profile = {s.lower() for s in _split(cand.skills)}
    skills = []
    for s in _split(job.skills):
        if s.lower() in profile:
            skills.append({"skill": s, "status": "matched", "evidence": "Listed in the candidate's skills"})
        elif (m := skill_pattern(s).search(cv)):
            a, b = max(0, m.start() - 50), min(len(cv), m.end() + 50)
            skills.append({"skill": s, "status": "matched", "evidence": "CV: …" + re.sub(r"\s+", " ", cv[a:b]).strip() + "…"})
        else:
            skills.append({"skill": s, "status": "missing", "evidence": "Not found in the skills list or the CV"})
    matched = [s for s in skills if s["status"] == "matched"]
    yrs = float(cand.experience_years) if cand.experience_years is not None else None
    need = float(job.min_experience_years or 0)
    exp_score = 1.0 if need == 0 else (min(1.0, (yrs or 0) / need) if yrs is not None else 0.0)
    exp = {"candidate_years": yrs, "required_years": need,
           "status": "unknown" if yrs is None else "meets" if yrs >= need else "below",
           "detail": "Experience not recorded" if yrs is None else f"{yrs:g} years against {need:g} required"}
    haystack = f"{cv}\n{cand.skills}\n{cand.current_title or ''}"
    reqs = []
    for line in [l.strip(" -•\t") for l in (job.requirements or "").splitlines() if l.strip(" -•\t")]:
        if (m := re.search(r"(\d+)\+?\s*years", line, re.I)):
            ok = yrs is not None and yrs >= float(m.group(1))
            reqs.append({"requirement": line, "status": "met" if ok else "not evident",
                         "evidence": exp["detail"]})
            continue
        terms = [s for s in vocab if skill_pattern(s).search(line)] or \
                [w for w in re.findall(r"[A-Za-z][A-Za-z+#.]{3,}", line) if w.lower() not in _STOP]
        if not terms:
            continue
        found = [t for t in terms if skill_pattern(t).search(haystack)]
        reqs.append({"requirement": line, "status": "met" if len(found) * 2 >= len(terms) else "not evident",
                     "evidence": f"Found: {', '.join(found)}" if found else "No matching words in the CV",
                     "terms": terms})
    req_ratio = (sum(r["status"] == "met" for r in reqs) / len(reqs)) if reqs else 1.0
    skill_ratio = len(matched) / len(skills) if skills else 1.0
    score = round(100 * (0.6 * skill_ratio + 0.2 * exp_score + 0.2 * req_ratio))
    return {"candidate": {"id": cand.id, "name": cand.full_name}, "job": {"id": job.id, "title": job.title},
            "score": score, "breakdown": {"skills": round(100 * skill_ratio), "experience": round(100 * exp_score),
                                          "requirements": round(100 * req_ratio)},
            "skills": skills, "matched_skills": [s["skill"] for s in matched],
            "missing_skills": [s["skill"] for s in skills if s["status"] == "missing"],
            "experience": exp, "requirements": reqs,
            "missing_qualifications": [r["requirement"] for r in reqs if r["status"] != "met"],
            "other_skills": [s for s in find_skills(cv, vocab) if s.lower() not in {x["skill"].lower() for x in skills}][:12],
            "method": "Score = 60% job skills found + 20% experience against the minimum + 20% requirement lines evidenced. "
                      "Plain text matching, no AI model.",
            "not_used": NOT_USED, "advisory": HIRING_NOTE}


@router.get("/applications/{aid}/match")
def application_match(aid: int, p: Principal = Depends(require("recruitment.read")), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, Application, aid, p, "Application")
    out = _match(db, p, db.get(Candidate, a.candidate_id), db.get(JobPosting, a.job_id))
    ai_gateway.local_log(db, p, "resume_match", f"Application {aid}", f"score {out['score']}")
    return out


@router.get("/jobs/{jid}/ranking")
def job_ranking(jid: int, p: Principal = Depends(require("recruitment.read")), db: Session = Depends(get_db)) -> dict:
    """Every applicant of a job with the same transparent match, so a recruiter can see who to read first."""
    job = get_or_404(db, JobPosting, jid, p, "Job")
    rows = db.execute(select(Application, Candidate).join(Candidate, Candidate.id == Application.candidate_id)
                      .where(Application.job_id == job.id, Application.organization_id == p.org_id)).all()
    items = []
    for a, c in rows:
        m = _match(db, p, c, job)
        items.append({"application_id": a.id, "candidate": m["candidate"], "stage": a.stage, "score": m["score"],
                      "breakdown": m["breakdown"], "missing_skills": m["missing_skills"]})
    items.sort(key=lambda x: -x["score"])
    ai_gateway.local_log(db, p, "resume_match", f"Applicants of job {jid}", f"{len(items)} ranked")
    return {"job": {"id": job.id, "title": job.title}, "items": items,
            "method": "Same transparent match for every applicant.", "advisory": HIRING_NOTE + " Read every profile; "
            "a low match score is never a reason on its own to reject someone."}


@router.post("/applications/{aid}/interview-questions")
async def interview_questions(aid: int, request: Request, p: Principal = Depends(require("recruitment.read")),
                              db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, Application, aid, p, "Application")
    cand, job = db.get(Candidate, a.candidate_id), db.get(JobPosting, a.job_id)
    m = _match(db, p, cand, job)
    qs: list[dict[str, str]] = []
    for s in m["matched_skills"][:4]:
        qs.append({"topic": s, "kind": "depth",
                   "question": f"Walk me through a recent piece of work where you used {s}. What did you decide, and what would you change now?"})
    for s in m["missing_skills"][:4]:
        qs.append({"topic": s, "kind": "gap",
                   "question": f"The role needs {s}, which your CV doesn't mention. Have you worked with it, or with something close to it? "
                               f"How would you get up to speed?"})
    if m["experience"]["status"] == "below":
        qs.append({"topic": "Experience", "kind": "gap",
                   "question": f"The role asks for {m['experience']['required_years']:g}+ years. Which of your projects were closest "
                               f"to the scope of this role, and what was your part in them?"})
    for r in [r for r in m["requirements"] if r["status"] != "met" and "years" not in r["requirement"].lower()][:2]:
        qs.append({"topic": r["requirement"][:60], "kind": "requirement",
                   "question": f"Tell me about a time that shows this: \"{r['requirement']}\"."})
    qs += [{"topic": "Collaboration", "kind": "behavioural",
            "question": "Describe a disagreement with a colleague about how to do something. How was it resolved?"},
           {"topic": "Motivation", "kind": "behavioural",
            "question": f"What draws you to the {job.title} role, and what would you want to learn in your first six months?"}]
    facts = [_fact(f"JOB-{job.id}", f"Job: {job.title}", f"Job {job.title} needs: {job.skills}. Requirements: {job.requirements}", job.is_sample),
             _fact(f"MATCH-{a.id}", "Match analysis", f"Skills found in the CV: {', '.join(m['matched_skills']) or 'none'}. "
                   f"Not found: {', '.join(m['missing_skills']) or 'none'}. {m['experience']['detail']}.", cand.is_sample)]
    ai = await _narrate(request, db, p, "interview_questions",
                        f"Suggest three further interview questions for a {job.title} candidate that probe the skills not found in the "
                        f"CV and confirm the ones that were. Questions must be about the job only, never about personal life.",
                        facts, {"application_id": aid})
    return {"candidate": m["candidate"], "job": m["job"], "questions": qs, "ai": ai,
            "method": "The question list is built from the job's skills and requirements and the match analysis. "
                      "The AI section adds suggestions from the same facts.", "advisory": HIRING_NOTE}


@router.post("/candidates/{cid}/summary")
async def candidate_summary(cid: int, request: Request, p: Principal = Depends(require("recruitment.read")),
                            db: Session = Depends(get_db)) -> dict:
    c = get_or_404(db, Candidate, cid, p, "Candidate")
    parsed = parse_cv(c.resume_text or "", _vocabulary(db, p))
    apps = db.execute(select(Application, JobPosting).join(JobPosting, JobPosting.id == Application.job_id)
                      .where(Application.candidate_id == c.id)).all()
    profile = {"title": c.current_title, "company": c.current_company,
               "experience_years": float(c.experience_years) if c.experience_years is not None else None,
               "skills": _split(c.skills), "education": parsed.get("education", {}).get("value", []),
               "certifications": parsed.get("certifications", {}).get("value", []),
               "applications": [{"job": j.title, "stage": a.stage, "match": _match(db, p, c, j)["score"]} for a, j in apps]}
    yrs = profile["experience_years"]
    lines = [f"{profile['title'] or 'Role not recorded'}{' at ' + profile['company'] if profile['company'] else ''}"
             f"{f', {yrs:g} years of experience' if yrs is not None else ''}."]
    if profile["skills"]:
        lines.append("Skills: " + ", ".join(profile["skills"]) + ".")
    if profile["education"]:
        lines.append("Education: " + ", ".join(profile["education"]) + ".")
    for x in profile["applications"]:
        lines.append(f"Applied for {x['job']} (stage {x['stage']}, skills match {x['match']}%).")
    facts = [_fact(f"CAND-{c.id}", "Candidate profile", " ".join(lines), c.is_sample)]
    cv = re.sub(r"\s+", " ", c.resume_text or "").strip()
    for i in range(0, min(len(cv), 3600), 1200):
        facts.append(_fact(f"CV-{c.id}-{i // 1200 + 1}", "CV text", cv[i:i + 1200], c.is_sample))
    ai = await _narrate(request, db, p, "candidate_summary",
                        "Summarise this candidate's profile for a recruiter in four sentences: current role, strongest skills, "
                        "relevant experience, and what the CV does not show. Do not recommend hiring or rejecting, and do not "
                        "mention age, gender, family or location.", facts, {"candidate_id": cid})
    return {"candidate": {"id": c.id, "name": c.full_name}, "profile": profile, "facts": lines, "ai": ai,
            "not_used": NOT_USED, "advisory": HIRING_NOTE}


# ================================================================== 3. Performance
class PerfIn(BaseModel):
    employee_id: int
    cycle_id: int | None = None


def _goal_progress(g: PerformanceGoal) -> float | None:
    if g.status == "completed":
        return 1.0
    if g.status in ("cancelled", "dropped"):
        return None
    if g.target_value and not re.match(r"(reduce|cut|lower|decrease|bring down)\b", g.title, re.I):  # lower-is-better needs a baseline
        return max(0.0, min(1.0, float(g.current_value or 0) / float(g.target_value)))
    return 0.0 if g.status in ("not_started", "draft") else None


@router.post("/performance/summary")
async def performance_summary(body: PerfIn, request: Request, p: Principal = Depends(require("performance.self")),
                              db: Session = Depends(get_db)) -> dict:
    from app.hrms.api.talent import _review, _who
    _who(p, body.employee_id, "performance.team", "performance.manage")
    emp = get_or_404(db, Employee, body.employee_id, p, "Employee")
    cycles = db.scalars(select(PerformanceCycle).where(PerformanceCycle.organization_id == p.org_id)
                        .order_by(PerformanceCycle.start_date.desc())).all()
    cycle = next((c for c in cycles if c.id == body.cycle_id), None) if body.cycle_id else next(
        (c for c in cycles if c.status != "closed"), cycles[0] if cycles else None)
    goals = db.scalars(select(PerformanceGoal).where(PerformanceGoal.employee_id == emp.id,
                                                     PerformanceGoal.cycle_id == (cycle.id if cycle else None))).all() if cycle else []
    if not goals:  # no goals in the chosen cycle: use the latest goals on record
        goals = db.scalars(select(PerformanceGoal).where(PerformanceGoal.employee_id == emp.id)
                           .order_by(PerformanceGoal.id.desc()).limit(8)).all()
    g_rows, wsum, wdone = [], 0.0, 0.0
    for g in goals:
        prog = _goal_progress(g)
        if prog is not None:
            wsum += float(g.weight or 0)
            wdone += float(g.weight or 0) * prog
        g_rows.append({"title": g.title, "status": g.status, "weight": g.weight, "progress_pct": None if prog is None else round(100 * prog),
                       "measure": f"{g.current_value}/{g.target_value} {g.unit or ''}".strip() if g.target_value else None})
    weighted = round(100 * wdone / wsum) if wsum else None
    total_w = sum(float(g.weight or 0) for g in goals)
    measured_share = round(100 * wsum / total_w) if total_w else 0
    people = employee_brief(db, {emp.id, emp.manager_id})
    cyc_names = {c.id: c.name for c in cycles}
    reviews = db.scalars(select(PerformanceReview).where(PerformanceReview.employee_id == emp.id)
                         .order_by(PerformanceReview.id.desc())).all()
    review_rows = [_review(r, people, cyc_names, p) for r in reviews[:3]]
    skills = db.execute(select(EmployeeSkill, Skill.name).join(Skill, Skill.id == EmployeeSkill.skill_id)
                        .where(EmployeeSkill.employee_id == emp.id)).all()
    gaps = [{"skill": n, "level": s.level, "target": s.target_level} for s, n in skills if s.target_level and s.level < s.target_level]
    strengths = [{"skill": n, "level": s.level} for s, n in skills if s.level >= 4]
    enr = db.execute(select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id)
                     .where(Enrollment.employee_id == emp.id)).all()
    taken = {c.id for _, c in enr}
    done = [c.title for e, c in enr if e.status == "completed"]
    pending = [{"course": c.title, "progress_pct": e.progress_pct, "mandatory": c.is_mandatory} for e, c in enr if e.status != "completed"]
    courses = db.scalars(select(Course).where(Course.organization_id == p.org_id, Course.is_active.is_(True))).all()
    suggest = []
    for gap in gaps:
        for c in courses:
            if c.id not in taken and gap["skill"].lower() in [s.lower() for s in _split(c.skills)]:
                suggest.append({"skill": gap["skill"], "course_id": c.id, "course": c.title, "hours": float(c.duration_hours)})
    certs = [c.name for c in db.scalars(select(Certification).where(Certification.employee_id == emp.id))]

    # appraisal draft: assembled from the records; the rating and recommendation are left for the manager
    achieved = [g for g in g_rows if (g["progress_pct"] or 0) >= 100]
    partial = [g for g in g_rows if g["progress_pct"] is not None and 0 < g["progress_pct"] < 100]
    open_ = [g for g in g_rows if g["progress_pct"] in (0, None)]
    md = [f"# Appraisal preparation — {emp.full_name}", f"Cycle: {cycle.name if cycle else 'no cycle'} · prepared {today():%d %b %Y} · DRAFT for the reviewer", "",
          "## Goals", f"Weighted completion: {weighted}% (goals that can be measured, {measured_share}% of total weight)" if weighted is not None else "Weighted completion: not measurable from the goals recorded"]
    md += [f"- Achieved: {g['title']} (weight {g['weight']}%)" for g in achieved]
    md += [f"- In progress: {g['title']}: {g['progress_pct']}%{' (' + g['measure'] + ')' if g['measure'] else ''}" for g in partial]
    md += [f"- Not started or not measured: {g['title']}" for g in open_]
    md += ["", "## Strengths shown in the records"] + ([f"- {s['skill']} (level {s['level']}/5)" for s in strengths] or ["- None recorded at level 4 or above"])
    md += [f"- Completed training: {', '.join(done)}"] if done else []
    md += ["", "## Development areas"] + ([f"- {g['skill']}: level {g['level']}, target {g['target']}" for g in gaps] or ["- No skill gaps recorded"])
    md += ["", "## Suggested learning"] + ([f"- {s['course']} ({s['hours']:g} h) for {s['skill']}" for s in suggest] or ["- No matching course in the catalogue"])
    md += ["", "## For the reviewer to complete", "- Overall rating: (your judgement)", "- Examples of impact this cycle: (your notes)",
           "- Recommendation: (your decision)"]
    facts = [_fact(f"GOALS-{emp.id}", "Goals", "; ".join(f"{g['title']}: {g['status'].replace('_', ' ')}, "
                   f"{str(g['progress_pct']) + '% done' if g['progress_pct'] is not None else 'progress not measurable'}, weight {g['weight']}%" for g in g_rows) or "No goals recorded", emp.is_sample),
             _fact(f"SKILLS-{emp.id}", "Skills", "Strengths: " + (", ".join(f"{s['skill']} level {s['level']}" for s in strengths) or "none at level 4+")
                   + ". Gaps: " + (", ".join(f"{g['skill']} {g['level']} of {g['target']}" for g in gaps) or "none"), emp.is_sample),
             _fact(f"LEARN-{emp.id}", "Learning", f"Completed courses: {', '.join(done) or 'none'}. Certifications: {', '.join(certs) or 'none'}.", emp.is_sample)]
    for r in review_rows[:1]:
        txt = f"Self-assessment: {r['self_comments'] or 'not written'}."
        if r["manager_comments"]:
            txt += f" Manager comments: {r['manager_comments']}."
        facts.append(_fact(f"REVIEW-{r['id']}", f"Review {r['cycle'] or ''}", txt, emp.is_sample))
    ai = await _narrate(request, db, p, "performance_summary",
                        f"Write a balanced performance summary of {emp.first_name} for an appraisal conversation: progress on goals, "
                        f"strengths, and development areas, using only the facts given. Do not propose a rating, pay change or promotion.",
                        facts, {"employee_id": emp.id})
    return {"employee": people.get(emp.id), "cycle": {"id": cycle.id, "name": cycle.name} if cycle else None,
            "goals": g_rows, "weighted_completion_pct": weighted, "measured_weight_pct": measured_share, "reviews": review_rows, "strengths": strengths,
            "skill_gaps": gaps, "completed_courses": done, "in_progress_courses": pending, "certifications": certs,
            "course_suggestions": suggest, "appraisal_draft": "\n".join(md), "ai": ai,
            "method": "Goal completion is weighted by goal weight (completed = 100%, measurable goals = current / target). "
                      "Skill gaps are levels below their target. The draft leaves the rating and recommendation to the reviewer.",
            "advisory": "Advisory. Ratings, recommendations and pay decisions are made by the reviewer and HR."}


# ================================================================== 4. Predictive HR analytics
def _month_end(y: int, m: int) -> date:
    return (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


def _slope(ys: list[float]) -> float:
    n = len(ys)
    if n < 2:
        return 0.0
    xm, ym = (n - 1) / 2, mean(ys)
    den = sum((x - xm) ** 2 for x in range(n))
    return sum((x - xm) * (y - ym) for x, y in enumerate(ys)) / den if den else 0.0


def _risk(db: Session, p: Principal, emps: list[Employee], org_abs: float) -> dict[int, dict[str, Any]]:
    """Transparent points for retention conversations (not a prediction about any person)."""
    t = today()
    ids = [e.id for e in emps]
    if not ids:
        return {}
    last_review: dict[int, list[PerformanceReview]] = defaultdict(list)
    for r in db.scalars(select(PerformanceReview).where(PerformanceReview.employee_id.in_(ids), PerformanceReview.status == "completed")
                        .order_by(PerformanceReview.completed_at.desc())):
        last_review[r.employee_id].append(r)
    att: dict[int, dict[str, float]] = defaultdict(lambda: {"absent": 0, "ot": 0, "n": 0})
    for eid, st, ot in db.execute(select(Attendance.employee_id, Attendance.status, Attendance.overtime_minutes).where(
            Attendance.employee_id.in_(ids), Attendance.date >= t - timedelta(days=30))):
        att[eid]["n"] += 1
        att[eid]["absent"] += st == "absent"
        att[eid]["ot"] += ot or 0
    learned = set(db.scalars(select(Enrollment.employee_id).where(Enrollment.employee_id.in_(ids), Enrollment.status == "completed")))
    revised = {eid: d for eid, d in db.execute(select(EmploymentHistory.employee_id, EmploymentHistory.effective_date).where(
        EmploymentHistory.employee_id.in_(ids), EmploymentHistory.event_type.in_(("salary_revision", "promotion"))))}
    out = {}
    for e in emps:
        if e.status in ("notice", "exited"):
            continue
        drivers = []
        months = (t - e.join_date).days / 30.4
        if 12 <= months <= 30:
            drivers.append(("Tenure between 1 and 2.5 years", 1))
        rv = last_review.get(e.id, [])
        if rv and rv[0].manager_rating is not None and rv[0].manager_rating <= 2:
            drivers.append((f"Last manager rating {rv[0].manager_rating}/5", 2))
        if len(rv) > 1 and rv[0].manager_rating and rv[1].manager_rating and rv[0].manager_rating < rv[1].manager_rating:
            drivers.append(("Rating went down since the previous review", 1))
        a = att.get(e.id)
        if a and a["n"] >= 10:
            if a["ot"] / 60 / (a["n"] / 5) >= 5:
                drivers.append((f"About {a['ot'] / 60 / (a['n'] / 5):.0f} h overtime a week in the last 30 days", 1))
            if a["absent"] >= 3 and a["absent"] / a["n"] >= 2 * max(org_abs, 0.01):
                drivers.append((f"{int(a['absent'])} unplanned absences in the last 30 days", 1))
        if months >= 12 and e.id not in learned:
            drivers.append(("No training completed", 1))
        last_rev = revised.get(e.id)
        if months >= 18 and (last_rev is None or (t - last_rev).days > 540):
            drivers.append(("No salary revision or promotion recorded in 18 months", 1))
        pts = sum(w for _, w in drivers)
        out[e.id] = {"points": pts, "level": "elevated" if pts >= 3 else "watch" if pts == 2 else "low",
                     "drivers": [d for d, _ in drivers]}
    return out


def _analytics(db: Session, p: Principal) -> dict[str, Any]:
    t = today()
    scope = p.employee_scope("employee")
    emps = [e for e in db.scalars(scoped(Employee, p)) if scope is None or e.id in scope]
    ids = {e.id for e in emps}
    depts = dict(db.execute(select(Department.id, Department.name).where(Department.organization_id == p.org_id)).all())

    # headcount history and forecast
    months = []
    y, m = t.year, t.month
    for _ in range(12):
        months.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    months.reverse()
    hist = []
    for y, m in months:
        end = min(_month_end(y, m), t)
        hist.append({"month": f"{y}-{m:02d}", "headcount": sum(1 for e in emps if e.join_date <= end and (e.exit_date is None or e.exit_date > end))})
    hc = [h["headcount"] for h in hist]
    slope = _slope([float(x) for x in hc[-6:]])
    jobs = db.scalars(select(JobPosting).where(JobPosting.organization_id == p.org_id, JobPosting.status == "open")).all()
    hired = Counter(db.scalars(select(Application.job_id).where(Application.organization_id == p.org_id, Application.stage == "hired")))
    open_by_dept: dict[int | None, int] = defaultdict(int)
    for j in jobs:
        open_by_dept[j.department_id] += max(0, j.openings - hired.get(j.id, 0))
    exits_open = [x for x in db.scalars(select(ExitRequest).where(ExitRequest.organization_id == p.org_id))
                  if x.employee_id in ids and x.status not in ("withdrawn", "rejected", "completed")]
    forecast = []
    for k in range(1, 7):
        y, m = t.year + (t.month + k - 1) // 12, (t.month + k - 1) % 12 + 1
        forecast.append({"month": f"{y}-{m:02d}", "trend": round(hc[-1] + slope * k, 1)})
    workforce = {"history": hist, "forecast": forecast, "monthly_trend": round(slope, 2),
                 "open_positions": sum(open_by_dept.values()), "known_exits": len(exits_open),
                 "method": "Linear trend over the last 6 months of headcount, projected 6 months ahead. "
                           "Open positions and resignations in notice are shown next to it, not added to it."}

    # attrition
    year_ago = t - timedelta(days=365)
    leavers = [e for e in emps if e.exit_date and year_ago < e.exit_date <= t]
    avg_hc = mean(hc) if hc else 0
    by_dept_hc = Counter(e.department_id for e in emps if e.status != "exited")
    by_dept_exit = Counter(e.department_id for e in leavers)
    org_rate = len(leavers) / avg_hc if avg_hc else 0.0
    attrition = {"leavers_12m": len(leavers), "rate_12m": round(org_rate, 4),
                 "reasons": Counter(x.reason_category or "not given" for x in db.scalars(select(ExitRequest).where(
                     ExitRequest.organization_id == p.org_id, ExitRequest.submitted_on >= year_ago)) if x.employee_id in ids).most_common(5),
                 "by_department": [{"department": depts.get(d, "No department"), "headcount": n, "leavers_12m": by_dept_exit.get(d, 0),
                                    "rate_12m": round(by_dept_exit.get(d, 0) / n, 4) if n else None}
                                   for d, n in sorted(by_dept_hc.items(), key=lambda x: depts.get(x[0]) or "")],
                 "method": "Leavers in the last 12 months divided by average headcount over the same months."}

    # absenteeism
    start = t - timedelta(days=7 * 12 + t.weekday())
    weeks: dict[date, dict[str, int]] = defaultdict(lambda: {"n": 0, "absent": 0, "leave": 0})
    dept_abs: dict[int | None, dict[str, int]] = defaultdict(lambda: {"n": 0, "absent": 0})
    emp_dept = {e.id: e.department_id for e in emps}
    for eid, d, st in db.execute(select(Attendance.employee_id, Attendance.date, Attendance.status).where(
            Attendance.organization_id == p.org_id, Attendance.date >= start, Attendance.date <= t)):
        if eid not in ids:
            continue
        w = weeks[d - timedelta(days=d.weekday())]
        w["n"] += 1
        w["absent"] += st == "absent"
        w["leave"] += st == "on_leave"
        if d >= t - timedelta(days=30):
            dd = dept_abs[emp_dept.get(eid)]
            dd["n"] += 1
            dd["absent"] += st == "absent"
    wk = [{"week": k.isoformat(), "unplanned_pct": round(100 * v["absent"] / v["n"], 2) if v["n"] else 0,
           "planned_leave_pct": round(100 * v["leave"] / v["n"], 2) if v["n"] else 0, "records": v["n"]} for k, v in sorted(weeks.items())]
    full = [w for w in wk if w["records"] >= 20]
    a_slope = _slope([w["unplanned_pct"] for w in full])
    org_abs = (sum(v["absent"] for v in dept_abs.values()) / max(1, sum(v["n"] for v in dept_abs.values())))
    absenteeism = {"weekly": wk, "trend_pct_points_per_week": round(a_slope, 3),
                   "direction": "rising" if a_slope > 0.1 else "falling" if a_slope < -0.1 else "flat",
                   "by_department_30d": [{"department": depts.get(d, "No department"), "unplanned_pct": round(100 * v["absent"] / v["n"], 2)}
                                         for d, v in sorted(dept_abs.items(), key=lambda x: depts.get(x[0]) or "") if v["n"] >= 20],
                   "method": "Unplanned absence = days marked absent; planned leave = approved leave days. Trend is a straight-line fit "
                             "over complete weeks (±0.1 points a week counts as flat)."}

    # recruitment forecast, next quarter
    soon = t + timedelta(days=90)
    notice_by_dept = Counter(emp_dept.get(x.employee_id) for x in exits_open
                             if (x.approved_last_day or x.requested_last_day or soon) <= soon)
    rec = []
    for d in sorted(set(by_dept_hc) | set(open_by_dept), key=lambda x: depts.get(x) or ""):
        n = by_dept_hc.get(d, 0)
        dep_rate = (by_dept_exit.get(d, 0) / n) if n and by_dept_exit.get(d, 0) >= 2 else org_rate
        expected = dep_rate * n / 4
        need = open_by_dept.get(d, 0) + notice_by_dept.get(d, 0) + math.floor(expected + 0.5)
        rec.append({"department": depts.get(d, "No department"), "open_positions": open_by_dept.get(d, 0),
                    "notice_exits": notice_by_dept.get(d, 0), "expected_unplanned_exits": round(expected, 1),
                    "hires_needed": need})
    recruitment = {"quarter_start": t.isoformat(), "quarter_end": soon.isoformat(), "by_department": rec,
                   "total_hires_needed": sum(r["hires_needed"] for r in rec),
                   "method": "Open positions + people in notice leaving within 90 days + expected unplanned exits "
                             "(department attrition rate, or the organisation's rate when a department has fewer than 2 leavers, "
                             "× headcount ÷ 4, rounded). Growth plans are not included: add them by hand."}

    # training needs
    gaps = db.execute(select(Skill.name, EmployeeSkill.level, EmployeeSkill.target_level, EmployeeSkill.employee_id)
                      .join(Skill, Skill.id == EmployeeSkill.skill_id).where(Skill.organization_id == p.org_id)).all()
    gap_by: dict[str, list[int]] = defaultdict(list)
    for name, lvl, tgt, eid in gaps:
        if eid in ids and tgt and lvl < tgt:
            gap_by[name].append(tgt - lvl)
    courses = db.scalars(select(Course).where(Course.organization_id == p.org_id, Course.is_active.is_(True))).all()
    skill_needs = sorted([{"skill": s, "people": len(v), "avg_gap": round(mean(v), 1),
                           "courses": [c.title for c in courses if s.lower() in [x.lower() for x in _split(c.skills)]]}
                          for s, v in gap_by.items()], key=lambda x: (-x["people"], x["skill"]))
    mand = []
    enr = db.execute(select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id)
                     .where(Course.organization_id == p.org_id, Course.is_mandatory.is_(True))).all()
    by_course: dict[str, dict[str, int]] = defaultdict(lambda: {"incomplete": 0, "overdue": 0})
    for e, c in enr:
        if e.employee_id in ids and e.status != "completed":
            by_course[c.title]["incomplete"] += 1
            by_course[c.title]["overdue"] += 1 if e.due_date and e.due_date < t else 0
    mand = [{"course": k, **v} for k, v in sorted(by_course.items())]
    certs = Counter(c.name for c in db.scalars(select(Certification).where(
        Certification.organization_id == p.org_id, Certification.expires_on.is_not(None),
        Certification.expires_on <= t + timedelta(days=90))) if c.employee_id in ids)
    training = {"skill_gaps": skill_needs[:12], "mandatory_incomplete": mand,
                "certifications_expiring_90d": [{"name": k, "people": v} for k, v in certs.most_common()],
                "method": "Skill gaps are recorded levels below target. Mandatory courses count enrolments not completed."}

    # retention risk (transparent points)
    risk = _risk(db, p, [e for e in emps if e.status in ("active", "probation")], org_abs)
    by_dept_risk: dict[str, Counter] = defaultdict(Counter)
    for e in emps:
        if e.id in risk:
            by_dept_risk[depts.get(e.department_id, "No department")][risk[e.id]["level"]] += 1
    retention = {"by_department": [{"department": d, "elevated": c["elevated"], "watch": c["watch"], "low": c["low"]}
                                   for d, c in sorted(by_dept_risk.items())],
                 "factors": ["Tenure between 1 and 2.5 years (1 point)", "Last manager rating 2 or lower (2)",
                             "Rating went down since the previous review (1)", "5+ hours overtime a week over 30 days (1)",
                             "3+ unplanned absences in 30 days, at least twice the organisation's rate (1)",
                             "No training completed after 12 months (1)", "No salary revision or promotion in 18 months (1)"],
                 "levels": "3+ points elevated, 2 watch, otherwise low",
                 "caveat": "These are signals for supportive conversations (workload, growth, recognition). They are not a prediction "
                           "about any person and must never be used for adverse action. Pay amounts, health, family and "
                           "protected characteristics are not used.",
                 "people": None}
    if p.can("employee.personal.read"):
        people = employee_brief(db, {eid for eid, r in risk.items() if r["level"] != "low"})
        retention["people"] = sorted([{**people[eid], **r} for eid, r in risk.items() if r["level"] != "low"],
                                     key=lambda x: (-x["points"], x["name"]))[:25]
    return {"scope": "organisation" if scope is None else "your team", "as_of": t.isoformat(), "workforce": workforce,
            "attrition": attrition, "absenteeism": absenteeism, "recruitment": recruitment, "training": training,
            "retention": retention, "per_person_visible": retention["people"] is not None,
            "advisory": "Forecasts are simple, explainable estimates from the records, not certainties. Use them to plan "
                        "conversations and budgets; decisions stay with HR and managers."}


@router.get("/analytics")
def analytics(p: Principal = Depends(require("reports.read")), db: Session = Depends(get_db)) -> dict:
    out = _analytics(db, p)
    ai_gateway.local_log(db, p, "predictive_analytics", "Predictive HR analytics",
                         f"{out['recruitment']['total_hires_needed']} hires needed next quarter")
    return out


@router.post("/analytics/narrative")
async def analytics_narrative(request: Request, p: Principal = Depends(require("reports.read")), db: Session = Depends(get_db)) -> dict:
    a = _analytics(db, p)
    w, at, ab, rc, tr = a["workforce"], a["attrition"], a["absenteeism"], a["recruitment"], a["training"]
    facts = [
        _fact("AN-workforce", "Headcount", f"Headcount is {w['history'][-1]['headcount']}, changing by about {w['monthly_trend']} a month; "
              f"{w['open_positions']} open position(s) and {w['known_exits']} resignation(s) in progress."),
        _fact("AN-attrition", "Attrition", f"{at['leavers_12m']} people left in 12 months, an attrition rate of {at['rate_12m']:.1%}."),
        _fact("AN-absence", "Absenteeism", f"Unplanned absence is {ab['direction']} ({ab['trend_pct_points_per_week']} points a week). "
              + "; ".join(f"{d['department']} {d['unplanned_pct']}%" for d in ab["by_department_30d"])),
        _fact("AN-hiring", "Hiring next quarter", f"About {rc['total_hires_needed']} hires needed: "
              + "; ".join(f"{r['department']} {r['hires_needed']}" for r in rc["by_department"] if r["hires_needed"])),
        _fact("AN-training", "Training needs", "Largest skill gaps: " + ", ".join(f"{s['skill']} ({s['people']} people)" for s in tr["skill_gaps"][:5])
              + ". Mandatory courses incomplete: " + ", ".join(f"{m['course']} {m['incomplete']}" for m in tr["mandatory_incomplete"])),
    ]
    ai = await _narrate(request, db, p, "predictive_analytics",
                        "Write a short planning briefing for HR leadership from these workforce figures: headcount outlook, attrition, "
                        "absence, hiring needs next quarter and training priorities, with one practical next step each. "
                        "Talk about teams, never individuals.", facts)
    return {"ai": ai, "facts": [f.text for f in facts]}


# ================================================================== 5. Document automation
class DraftIn(BaseModel):
    kind: Literal["offer_letter", "contract", "experience_letter"]
    offer_id: int | None = None
    employee_id: int | None = None


class SaveDraftIn(DraftIn):
    title: str = Field(min_length=3, max_length=200)
    markdown: str = Field(min_length=20, max_length=50000)


def _draft_perm(p: Principal, kind: str) -> None:
    if kind == "offer_letter" and not p.can("recruitment.manage"):
        raise forbid("Drafting offer letters needs recruitment access")
    if kind != "offer_letter" and not p.can("documents.manage"):
        raise forbid("Drafting contracts and letters needs HR document access")


def _names(db: Session, designation_id: int | None, department_id: int | None, branch_id: int | None) -> dict[str, str | None]:
    des = db.get(Designation, designation_id) if designation_id else None
    dep = db.get(Department, department_id) if department_id else None
    br = db.get(Branch, branch_id) if branch_id else None
    return {"designation": des.title if des else None, "department": dep.name if dep else None,
            "branch": f"{br.name}, {br.city}" if br and br.city else br.name if br else None}


def _draft(db: Session, p: Principal, body: DraftIn) -> dict[str, Any]:
    _draft_perm(p, body.kind)
    org = db.get(Organization, p.org_id)
    t = today()
    see_pay = p.can("employee.salary.read") or (body.kind == "offer_letter" and p.can("recruitment.manage"))
    pay_hidden = "[Annual CTC: to be filled in by someone with salary access]"
    head = [f"**{org.legal_name or org.name}**", f"Date: {t:%d %B %Y}", "",
            "> DRAFT generated from HR records for review. Not issued. Legal and HR must review the wording before it is sent.", ""]
    used: list[str] = []
    if body.kind == "offer_letter":
        if not body.offer_id:
            raise bad("Choose an offer")
        o = get_or_404(db, Offer, body.offer_id, p, "Offer")
        a = db.get(Application, o.application_id)
        c, j = db.get(Candidate, a.candidate_id), db.get(JobPosting, a.job_id)
        n = _names(db, o.designation_id or j.designation_id, j.department_id, j.branch_id)
        ctc = _money(o.annual_ctc) if see_pay else pay_hidden
        title = f"Offer letter — {c.full_name} — {j.title}"
        md = head + [f"Dear {c.full_name},", "", f"# Offer of employment: {n['designation'] or j.title}", "",
                     f"We are pleased to offer you the position of **{n['designation'] or j.title}** in the **{n['department'] or '—'}** team"
                     f" at {org.name}, based at {n['branch'] or 'our office'} ({j.work_mode.replace('_', ' ')}).", "",
                     "## Key terms", f"- Employment type: {j.employment_type.replace('_', ' ')}",
                     f"- Joining date: {o.joining_date:%d %B %Y}", f"- Annual cost to company: {ctc}",
                     "- Probation: as per the company's probation policy", "- Notice period: as per the company's notice period policy",
                     "", "## Next steps",
                     "Please confirm your acceptance by replying to this letter within 7 days. This offer is subject to "
                     "verification of your documents and references.", "", "Sincerely,", "", "[Name], [Title]", org.name]
        used = [f"Offer #{o.id} (status {o.status})", f"Job: {j.title}", f"Candidate: {c.full_name}"]
        emp_id = None
    else:
        if not body.employee_id:
            raise bad("Choose an employee")
        e = get_or_404(db, Employee, body.employee_id, p, "Employee")
        n = _names(db, e.designation_id, e.department_id, e.branch_id)
        emp_id = e.id
        if body.kind == "contract":
            from app.hrms.payroll_service import compensation_on
            comp = compensation_on(db, e.id, max(t, e.join_date))
            ctc = (_money(comp.annual_ctc) if comp else "[Annual CTC: not on record]") if see_pay else pay_hidden
            title = f"Employment contract — {e.full_name}"
            md = head + [f"# Employment agreement", "", f"This agreement is between **{org.legal_name or org.name}** (\"the Company\") and "
                         f"**{e.full_name}** (employee code {e.employee_code}).", "",
                         "## 1. Position", f"{n['designation'] or '[Designation]'}, {n['department'] or '[Department]'} team, "
                         f"based at {n['branch'] or '[Location]'}. Work mode: {e.work_mode}.", "",
                         "## 2. Start date and type", f"Starting {e.join_date:%d %B %Y}, {e.employment_type.replace('_', ' ')}.", "",
                         "## 3. Probation", f"Probation until {e.probation_end_date:%d %B %Y}." if e.probation_end_date else "As per company policy.", "",
                         "## 4. Compensation", f"Annual cost to company: {ctc}. The salary break-up is set out in the salary structure "
                         "and is paid monthly through payroll.", "",
                         "## 5. Notice period", f"{e.notice_period_days} days from either side after confirmation.", "",
                         "## 6. Policies", "The employee agrees to follow the Company's policies, including the code of conduct, "
                         "information security and POSH policies, as amended from time to time.", "",
                         "## 7. Confidentiality and intellectual property", "[Standard clause: Legal to insert the approved text]", "",
                         "Signed for the Company: ______________________   Employee: ______________________"]
            used = [f"Employee record {e.employee_code}", "Current compensation record" if see_pay else "Compensation withheld (no salary access)"]
        else:
            ended = e.exit_date and e.exit_date <= t
            title = f"Experience letter — {e.full_name}"
            who = f"**{e.full_name}** (employee code {e.employee_code})"
            company = org.legal_name or org.name
            role = f"**{n['designation'] or '[Designation]'}** in the {n['department'] or '[Department]'} team"
            sentence = (f"This is to certify that {who} worked with {company} from **{e.join_date:%d %B %Y}** to "
                        f"**{e.exit_date:%d %B %Y}** and last held the position of {role}." if ended else
                        f"This is to certify that {who} has been working with {company} since **{e.join_date:%d %B %Y}**, "
                        f"currently as {role}.")
            md = head + ["# To whom it may concern", "", sentence, "",
                         "[Optional: one or two sentences on responsibilities, written by the manager.]", "",
                         "We wish them well in their future endeavours." if ended else "This letter is issued on request.", "",
                         "For " + (org.legal_name or org.name), "", "[Name], [Title], Human Resources"]
            used = [f"Employee record {e.employee_code}", "Exit date" if ended else "Still employed: worded as a service certificate"]
    return {"kind": body.kind, "title": title, "markdown": "\n".join(md), "employee_id": emp_id, "sources": used,
            "salary_included": see_pay, "method": "Template filled from HR records. No AI model writes legal or pay terms.",
            "advisory": "Draft for review. It is saved only when you choose to, and is never sent automatically."}


@router.post("/documents/draft")
def draft_document(body: DraftIn, p: Principal = Depends(require("ai.use")), db: Session = Depends(get_db)) -> dict:
    out = _draft(db, p, body)
    ai_gateway.local_log(db, p, "document_draft", f"Draft {body.kind}", out["title"])
    return out


@router.post("/documents/save-draft", status_code=201)
def save_draft(body: SaveDraftIn, p: Principal = Depends(require("ai.use")), db: Session = Depends(get_db)) -> dict:
    from app.hrms.api.documents import save_version
    base = _draft(db, p, body)  # re-checks permission and the record behind the draft
    if not body.title.upper().startswith("DRAFT"):
        body.title = f"DRAFT — {body.title}"
    cat = {"offer_letter": "offer_letter", "contract": "contract", "experience_letter": "letter"}[body.kind]
    d = Document(organization_id=p.org_id, title=body.title[:200], category=cat, employee_id=base["employee_id"],
                 access_level="hr", created_by_user_id=p.user_id,
                 description=f"Draft generated from HR records on {today():%d %b %Y}. Review before issuing.")
    fname = re.sub(r"[^A-Za-z0-9]+", "-", body.title).strip("-")[:80] + ".pdf"
    pdf = letter_pdf(body.markdown, _org_name(db, p), draft=True)
    d.versions = [save_version(pdf, fname, "application/pdf", 1, p.user_id, "Draft from HR records (PDF)")]
    db.add(d)
    db.flush()
    audit(db, p, "create", "document", d.id, f"Saved draft {body.kind}: {body.title[:120]}")
    db.commit()
    return {"id": d.id, "title": d.title}


@router.post("/documents/draft-pdf")
def draft_pdf(body: SaveDraftIn, p: Principal = Depends(require("ai.use")), db: Session = Depends(get_db)) -> Response:
    """The letter as it stands in the dialog (including edits), as a PDF to download. Nothing is stored."""
    _draft(db, p, body)  # same permission and record checks as saving
    fname = re.sub(r"[^A-Za-z0-9]+", "-", f"DRAFT {body.title}").strip("-")[:80] + ".pdf"
    return Response(letter_pdf(body.markdown, _org_name(db, p), draft=True), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"})


def _org_name(db: Session, p: Principal) -> str:
    org = db.get(Organization, p.org_id)
    return (org.legal_name or org.name) if org else "SpectoV"


def _doc_text(db: Session, p: Principal, doc_id: int) -> tuple[Document, str]:
    from app.hrms.api.documents import can_read_doc, storage_dir
    d = get_or_404(db, Document, doc_id, p, "Document")
    if not can_read_doc(p, d):
        raise forbid()
    v = next((v for v in d.versions if v.version == d.current_version), None)
    if v is None:
        raise bad("This document has no file")
    try:
        raw = (storage_dir() / v.storage_key).read_bytes()
    except OSError:
        raise bad("The file could not be read")
    text = re.sub(r"\A---\n.*?\n---\n", "", extract_text(raw, v.content_type), flags=re.S)
    if not text.strip():
        raise bad("No text could be read from this file (scanned images aren't supported yet)")
    return d, text


@router.post("/documents/{doc_id}/extract")
def extract_certificate(doc_id: int, p: Principal = Depends(require("documents.self")), db: Session = Depends(get_db)) -> dict:
    d, text = _doc_text(db, p, doc_id)
    fields = parse_certificate(text)
    ai_gateway.local_log(db, p, "certificate_extract", f"Document {d.id}", f"{len(fields)} field(s)")
    return {"document_id": d.id, "fields": fields, "employee_id": d.employee_id,
            "can_apply": d.employee_id is not None and (p.can("documents.manage") or p.is_self(d.employee_id)),
            "method": "Pattern matching on the certificate text. No AI model involved.", "note": "Check each value before saving."}


class CertApply(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    issuer: str | None = Field(None, max_length=120)
    issued_on: date | None = None
    expires_on: date | None = None


@router.post("/documents/{doc_id}/extract/apply", status_code=201)
def apply_certificate(doc_id: int, body: CertApply, p: Principal = Depends(require("documents.self")), db: Session = Depends(get_db)) -> dict:
    d, _ = _doc_text(db, p, doc_id)
    if d.employee_id is None or not (p.can("documents.manage") or p.is_self(d.employee_id)):
        raise forbid("Only HR or the document's owner can add this certification")
    if body.issued_on and body.expires_on and body.expires_on < body.issued_on:
        raise bad("Expiry is before the issue date")
    c = Certification(organization_id=p.org_id, employee_id=d.employee_id, document_id=d.id, **body.model_dump())
    db.add(c)
    if body.expires_on and not d.expires_on:
        d.expires_on = body.expires_on
    db.flush()
    audit(db, p, "create", "certification", c.id, f"Added certification {body.name} from document {d.id}")
    db.commit()
    return {"id": c.id}


@router.post("/documents/{doc_id}/summary")
async def summarise_document(doc_id: int, request: Request, p: Principal = Depends(require("documents.self")),
                             db: Session = Depends(get_db)) -> dict:
    d, text = _doc_text(db, p, doc_id)
    flat = re.sub(r"[ \t]+", " ", text)
    from app.hrms.textextract import _DATE_RE
    dates = sorted({m.group(0) for m in _DATE_RE.finditer(flat)})[:10]
    sections = [l.lstrip("# ").strip() for l in text.splitlines() if l.startswith("#")][:15]
    facts = []
    parts = re.split(r"(?m)^(?=#{1,3} )", text) if sections else [text]
    for i, part in enumerate([x.strip() for x in parts if x.strip()][:8]):
        facts.append(_fact(f"DOC-{d.id}-{i + 1}", f"{d.title} — {part.splitlines()[0].lstrip('# ')[:80]}", part[:1500], d.is_sample))
    ai = await _narrate(request, db, p, "document_summary",
                        f"Summarise the document '{d.title}' in five short bullet points: purpose, who it applies to, key terms, "
                        f"important dates or deadlines, and what the reader must do.", facts, {"document_id": d.id})
    return {"document": {"id": d.id, "title": d.title, "category": d.category}, "words": len(text.split()),
            "sections": sections, "dates_found": dates, "ai": ai}


# ================================================================== 6. Organisational knowledge finder
@router.get("/people/search")
def people_search(q: str = Query(min_length=2, max_length=200), limit: int = Query(15, ge=1, le=50),
                  p: Principal = Depends(require("directory.read")), db: Session = Depends(get_db)) -> dict:
    """Who knows about X? Ranks colleagues by recorded skills, certifications, completed courses and role.
    Uses work-profile data only: no reviews, ratings, pay or personal details."""
    emps = {e.id: e for e in db.scalars(scoped(Employee, p).where(Employee.status != "exited"))}
    skills = db.execute(select(EmployeeSkill, Skill.name).join(Skill, Skill.id == EmployeeSkill.skill_id)
                        .where(Skill.organization_id == p.org_id)).all()
    certs = db.scalars(select(Certification).where(Certification.organization_id == p.org_id)).all()
    done = db.execute(select(Enrollment.employee_id, Course.title, Course.skills).join(Course, Course.id == Enrollment.course_id)
                      .where(Course.organization_id == p.org_id, Enrollment.status == "completed")).all()
    vocab = {n for _, n in skills} | {c.name for c in certs} | {s for *_, cs in done for s in _split(cs)}
    vocab |= {w for c in certs for w in re.findall(r"[A-Z][A-Za-z0-9+#]{1,}", c.name or "") if len(w) >= 3}
    vocab |= {c.issuer for c in certs if c.issuer}
    terms = sorted(find_skills(q, vocab), key=len, reverse=True)
    terms = [t for i, t in enumerate(terms) if not any(t.lower() in u.lower() for u in terms[:i])]  # keep the longest phrases
    if not terms:
        terms = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{1,}", q) if w.lower() not in _STOP | {"who", "our", "has", "organization",
                                                                                                      "organisation", "experience", "knows", "about", "find", "someone", "people", "anyone", "help"}][:6]
    if not terms:
        raise bad("Name a skill or topic, for example \"AWS and Django\"")
    pats = {t: skill_pattern(t) for t in terms}
    ev: dict[int, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for s, name in skills:
        for t, pat in pats.items():
            if s.employee_id in emps and pat.search(name):
                ev[s.employee_id][t].append({"kind": "skill", "label": f"{name} · level {s.level}/5{' · verified' if s.verified else ''}",
                                             "weight": s.level / 5 + (0.15 if s.verified else 0)})
    for c in certs:
        for t, pat in pats.items():
            if c.employee_id in emps and (pat.search(c.name or "") or pat.search(c.issuer or "")):
                ev[c.employee_id][t].append({"kind": "certification", "label": f"{c.name}{' (' + c.issuer + ')' if c.issuer else ''}"
                                             f"{'' if not c.expires_on or c.expires_on >= today() else ' · expired'}", "weight": 0.6})
    for eid, title, cs in done:
        for t, pat in pats.items():
            if eid in emps and (pat.search(title) or any(pat.search(x) for x in _split(cs))):
                ev[eid][t].append({"kind": "course", "label": f"Completed course: {title}", "weight": 0.3})
    des = dict(db.execute(select(Designation.id, Designation.title).where(Designation.organization_id == p.org_id)).all())
    for eid, e in emps.items():
        for t, pat in pats.items():
            if pat.search(des.get(e.designation_id) or ""):
                ev[eid][t].append({"kind": "role", "label": f"Role: {des.get(e.designation_id)}", "weight": 0.4})
    brief = employee_brief(db, set(ev))
    items = []
    for eid, by_term in ev.items():
        covered = [t for t in terms if by_term.get(t)]
        score = sum(min(1.2, sum(x["weight"] for x in by_term[t])) for t in covered)
        e = emps[eid]
        items.append({**brief[eid], "covers": covered, "missing": [t for t in terms if t not in covered],
                      "score": round(score, 2), "years_here": round((today() - e.join_date).days / 365.25, 1),
                      "work_email": e.work_email,
                      "evidence": [{**x, "term": t} for t in covered for x in by_term[t]]})
    items.sort(key=lambda x: (-len(x["covers"]), -x["score"], x["name"]))
    full = sum(1 for x in items if not x["missing"])
    ai_gateway.local_log(db, p, "expertise_search", q, f"{len(items)} people; {full} cover every term")
    return {"query": q, "terms": terms, "items": items[:limit], "total": len(items), "full_matches": full,
            "method": "Matches the topics in your question against recorded skills (with level), certifications, completed "
                      "courses and job titles. People who cover every topic come first. No AI model involved.",
            "note": "Skills are self-reported unless marked verified. Ask the person before assigning work."}
