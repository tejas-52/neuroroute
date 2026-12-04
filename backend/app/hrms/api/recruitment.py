"""Recruitment and applicant tracking: jobs, candidates, pipeline, interviews, feedback, offers, hiring."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms.common import (PageParams, apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404, notify,
                             paginate, scoped, search_filter, today, user_for_employee, users_with_role)
from app.hrms.db import get_db, utcnow
from app.hrms.models import (Application, Branch, Candidate, Department, Designation, Document, Employee, Interview,
                             InterviewFeedback, JobPosting, Offer)
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1/recruitment", tags=["recruitment"])
STAGES = ["applied", "screening", "interview", "offer", "hired", "rejected", "withdrawn"]
NEXT = {"applied": {"screening", "rejected", "withdrawn"}, "screening": {"interview", "rejected", "withdrawn"},
        "interview": {"offer", "rejected", "withdrawn", "screening"}, "offer": {"hired", "rejected", "withdrawn", "interview"},
        "hired": set(), "rejected": {"screening"}, "withdrawn": {"screening"}}


def _names(db: Session, p: Principal) -> dict[str, dict[int, str]]:
    return {"dept": dict(db.execute(select(Department.id, Department.name).where(Department.organization_id == p.org_id)).all()),
            "branch": dict(db.execute(select(Branch.id, Branch.name).where(Branch.organization_id == p.org_id)).all())}


def _job(j: JobPosting, n: dict, counts: dict[int, dict[str, int]], mgr: dict) -> dict[str, Any]:
    c = counts.get(j.id, {})
    return {"id": j.id, "title": j.title, "department": n["dept"].get(j.department_id), "department_id": j.department_id,
            "branch": n["branch"].get(j.branch_id), "branch_id": j.branch_id, "designation_id": j.designation_id,
            "hiring_manager": mgr.get(j.hiring_manager_id), "hiring_manager_id": j.hiring_manager_id,
            "employment_type": j.employment_type, "work_mode": j.work_mode, "openings": j.openings, "status": j.status,
            "description": j.description, "requirements": j.requirements, "skills": j.skills,
            "min_experience_years": j.min_experience_years, "salary_min": j.salary_min, "salary_max": j.salary_max,
            "posted_at": j.posted_at, "closes_at": j.closes_at, "applicants": sum(c.values()),
            "in_process": sum(v for k, v in c.items() if k in ("applied", "screening", "interview", "offer")),
            "hired": c.get("hired", 0), "stages": c, "is_sample": j.is_sample}


@router.get("/jobs")
def jobs(status: str | None = None, params: PageParams = Depends(), p: Principal = Depends(require("recruitment.read")),
         db: Session = Depends(get_db)) -> dict:
    stmt = scoped(JobPosting, p)
    if status and status != "all":
        stmt = stmt.where(JobPosting.status == status)
    f = search_filter(params.q, JobPosting.title, JobPosting.skills)
    if f is not None:
        stmt = stmt.where(f)
    items, total = paginate(db, stmt, params, {"title": JobPosting.title, "posted": JobPosting.posted_at},
                            JobPosting.posted_at.desc())
    counts: dict[int, dict[str, int]] = {}
    for jid, st, n in db.execute(select(Application.job_id, Application.stage, func.count()).where(
            Application.organization_id == p.org_id).group_by(Application.job_id, Application.stage)):
        counts.setdefault(jid, {})[st] = n
    mgr = employee_brief(db, {j.hiring_manager_id for j in items})
    n = _names(db, p)
    return {"items": [_job(j, n, counts, mgr) for j in items], "total": total, "page": params.page, "page_size": params.page_size}


class JobIn(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    department_id: int
    branch_id: int | None = None
    designation_id: int | None = None
    hiring_manager_id: int | None = None
    employment_type: Literal["full_time", "part_time", "contract", "intern"] = "full_time"
    work_mode: Literal["office", "hybrid", "remote"] = "hybrid"
    openings: int = Field(1, ge=1, le=100)
    description: str = Field("", max_length=10000)
    requirements: str = Field("", max_length=10000)
    skills: str = Field("", max_length=400)
    min_experience_years: int = Field(0, ge=0, le=40)
    salary_min: Decimal | None = Field(None, ge=0)
    salary_max: Decimal | None = Field(None, ge=0)
    status: Literal["draft", "open", "on_hold", "closed"] = "draft"
    closes_at: date | None = None


def _check_job(db: Session, p: Principal, body: JobIn) -> None:
    get_or_404(db, Department, body.department_id, p, "Department")
    for k, m in (("branch_id", Branch), ("designation_id", Designation), ("hiring_manager_id", Employee)):
        if getattr(body, k):
            get_or_404(db, m, getattr(body, k), p, k)
    if body.salary_min and body.salary_max and body.salary_min > body.salary_max:
        raise bad("Minimum salary is above maximum")


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    _check_job(db, p, body)
    j = JobPosting(organization_id=p.org_id, **body.model_dump(), posted_at=today() if body.status == "open" else None)
    db.add(j)
    db.flush()
    audit(db, p, "create", "job", j.id, f"Created job {j.title} ({j.status})")
    db.commit()
    return {"id": j.id}


@router.put("/jobs/{jid}")
def update_job(jid: int, body: JobIn, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    j = get_or_404(db, JobPosting, jid, p, "Job")
    _check_job(db, p, body)
    ch = apply_changes(j, body.model_dump())
    if "status" in ch and j.status == "open" and not j.posted_at:
        j.posted_at = today()
    audit(db, p, "update", "job", j.id, f"Updated job {j.title}", ch)
    db.commit()
    return {"ok": True}


@router.get("/jobs/{jid}")
def get_job(jid: int, p: Principal = Depends(require("recruitment.read")), db: Session = Depends(get_db)) -> dict:
    j = get_or_404(db, JobPosting, jid, p, "Job")
    counts: dict[int, dict[str, int]] = {j.id: dict(db.execute(select(Application.stage, func.count()).where(
        Application.job_id == j.id).group_by(Application.stage)).all())}
    out = _job(j, _names(db, p), counts, employee_brief(db, {j.hiring_manager_id}))
    apps = db.execute(select(Application, Candidate).join(Candidate, Candidate.id == Application.candidate_id)
                      .where(Application.job_id == j.id).order_by(Application.applied_at)).all()
    ivs: dict[int, list[Interview]] = {}
    for iv in db.scalars(select(Interview).where(Interview.application_id.in_({a.id for a, _ in apps} or {-1}))):
        ivs.setdefault(iv.application_id, []).append(iv)
    fb = {}
    for f in db.scalars(select(InterviewFeedback).where(InterviewFeedback.interview_id.in_(
            {i.id for lst in ivs.values() for i in lst} or {-1}))):
        fb.setdefault(f.interview_id, []).append(f)
    out["pipeline"] = [{"application_id": a.id, "candidate_id": c.id, "name": c.full_name, "current_title": c.current_title,
                        "current_company": c.current_company, "experience_years": c.experience_years, "skills": c.skills,
                        "stage": a.stage, "rating": a.rating, "applied_at": a.applied_at, "source": c.source,
                        "interviews": len(ivs.get(a.id, [])),
                        "avg_feedback": round(sum(f.rating for i in ivs.get(a.id, []) for f in fb.get(i.id, [])) /
                                              max(1, sum(len(fb.get(i.id, [])) for i in ivs.get(a.id, []))), 1)
                        if any(fb.get(i.id) for i in ivs.get(a.id, [])) else None} for a, c in apps]
    return out


@router.get("/candidates")
def candidates(params: PageParams = Depends(), skill: str | None = None, p: Principal = Depends(require("recruitment.read")),
               db: Session = Depends(get_db)) -> dict:
    stmt = scoped(Candidate, p)
    f = search_filter(params.q, Candidate.full_name, Candidate.email, Candidate.skills, Candidate.current_company,
                      Candidate.current_title)
    if f is not None:
        stmt = stmt.where(f)
    if skill:
        stmt = stmt.where(func.lower(Candidate.skills).like(f"%{skill.lower()}%"))
    items, total = paginate(db, stmt, params, {"name": Candidate.full_name, "experience": Candidate.experience_years,
                                                "created": Candidate.created_at}, Candidate.created_at.desc())
    apps = db.execute(select(Application.candidate_id, JobPosting.title, Application.stage).join(
        JobPosting, JobPosting.id == Application.job_id).where(Application.candidate_id.in_({c.id for c in items} or {-1}))).all()
    by: dict[int, list] = {}
    for cid, t, st in apps:
        by.setdefault(cid, []).append({"job": t, "stage": st})
    return {"items": [{"id": c.id, "full_name": c.full_name, "email": c.email, "phone": c.phone, "location": c.location,
                       "current_company": c.current_company, "current_title": c.current_title,
                       "experience_years": c.experience_years, "skills": c.skills, "source": c.source,
                       "has_resume": bool(c.resume_document_id or c.resume_text), "applications": by.get(c.id, []),
                       "is_sample": c.is_sample} for c in items],
            "total": total, "page": params.page, "page_size": params.page_size}


@router.get("/candidates/{cid}")
def get_candidate(cid: int, p: Principal = Depends(require("recruitment.read")), db: Session = Depends(get_db)) -> dict:
    c = get_or_404(db, Candidate, cid, p, "Candidate")
    apps = db.execute(select(Application, JobPosting).join(JobPosting, JobPosting.id == Application.job_id)
                      .where(Application.candidate_id == c.id)).all()
    out = {"id": c.id, "full_name": c.full_name, "email": c.email, "phone": c.phone, "location": c.location,
           "current_company": c.current_company, "current_title": c.current_title, "experience_years": c.experience_years,
           "skills": c.skills, "source": c.source, "notes": c.notes, "resume_text": c.resume_text,
           "resume_document_id": c.resume_document_id, "applications": []}
    for a, j in apps:
        ivs = db.scalars(select(Interview).where(Interview.application_id == a.id).order_by(Interview.scheduled_at)).all()
        people = employee_brief(db, {i.interviewer_id for i in ivs})
        offer = db.scalar(select(Offer).where(Offer.application_id == a.id))
        out["applications"].append({
            "id": a.id, "job": {"id": j.id, "title": j.title}, "stage": a.stage, "rating": a.rating, "applied_at": a.applied_at,
            "rejection_reason": a.rejection_reason, "allowed_next": sorted(NEXT[a.stage]),
            "interviews": [{"id": i.id, "round_name": i.round_name, "scheduled_at": i.scheduled_at, "mode": i.mode,
                            "status": i.status, "interviewer": people.get(i.interviewer_id),
                            "feedback": [{"rating": f.rating, "recommendation": f.recommendation, "strengths": f.strengths,
                                          "concerns": f.concerns, "reviewer": employee_brief(db, {f.reviewer_id}).get(f.reviewer_id)}
                                         for f in db.scalars(select(InterviewFeedback).where(InterviewFeedback.interview_id == i.id))]}
                           for i in ivs],
            "offer": {"id": offer.id, "annual_ctc": offer.annual_ctc, "joining_date": offer.joining_date, "status": offer.status,
                      "employee_id": offer.employee_id} if offer else None})
    return out


@router.post("/candidates", status_code=201)
async def create_candidate(full_name: str = Form(..., min_length=2, max_length=160), email: str = Form(..., max_length=200),
                           phone: str | None = Form(None), location: str | None = Form(None),
                           current_company: str | None = Form(None), current_title: str | None = Form(None),
                           experience_years: Decimal | None = Form(None, ge=0, le=60), skills: str = Form(""),
                           source: str = Form("careers_page"), job_id: int | None = Form(None),
                           resume: UploadFile | None = File(None), p: Principal = Depends(require("recruitment.manage")),
                           db: Session = Depends(get_db)) -> dict:
    import re
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise bad("Enter a valid email")
    if db.scalar(scoped(Candidate, p).where(func.lower(Candidate.email) == email.lower())):
        raise conflict("A candidate with this email exists")
    c = Candidate(organization_id=p.org_id, full_name=full_name, email=email.lower(), phone=phone, location=location,
                  current_company=current_company, current_title=current_title, experience_years=experience_years,
                  skills=skills, source=source)
    if resume is not None and resume.filename:
        from app.hrms.api.documents import read_upload, save_version
        data, fname, ctype = await read_upload(resume)
        d = Document(organization_id=p.org_id, title=f"Resume — {full_name}", category="resume", access_level="hr",
                     created_by_user_id=p.user_id)
        d.versions = [save_version(data, fname, ctype, 1, p.user_id, "Uploaded with the candidate")]
        db.add(d)
        db.flush()
        c.resume_document_id = d.id
        from app.hrms.textextract import extract_text
        c.resume_text = extract_text(data, ctype)[:20000] or None
    db.add(c)
    db.flush()
    if job_id:
        get_or_404(db, JobPosting, job_id, p, "Job")
        db.add(Application(organization_id=p.org_id, job_id=job_id, candidate_id=c.id, applied_at=today()))
    audit(db, p, "create", "candidate", c.id, f"Added candidate {full_name}")
    db.commit()
    return {"id": c.id}


class CandidateUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=160)
    phone: str | None = Field(None, max_length=40)
    location: str | None = Field(None, max_length=120)
    current_company: str | None = Field(None, max_length=160)
    current_title: str | None = Field(None, max_length=160)
    experience_years: Decimal | None = Field(None, ge=0, le=60)
    skills: str | None = Field(None, max_length=1000)
    notes: str | None = Field(None, max_length=4000)


@router.patch("/candidates/{cid}")
def update_candidate(cid: int, body: CandidateUpdate, p: Principal = Depends(require("recruitment.manage")),
                     db: Session = Depends(get_db)) -> dict:
    """A recruiter confirms fields (typed, or accepted from the CV extraction)."""
    c = get_or_404(db, Candidate, cid, p, "Candidate")
    changes = apply_changes(c, body.model_dump(exclude_unset=True))
    if changes:
        audit(db, p, "update", "candidate", c.id, f"Updated candidate {c.full_name}", changes)
    db.commit()
    return {"id": c.id, "changed": sorted(changes)}


class ApplyIn(BaseModel):
    job_id: int
    candidate_id: int


@router.post("/applications", status_code=201)
def add_application(body: ApplyIn, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    get_or_404(db, JobPosting, body.job_id, p, "Job")
    get_or_404(db, Candidate, body.candidate_id, p, "Candidate")
    if db.scalar(select(Application.id).where(Application.job_id == body.job_id, Application.candidate_id == body.candidate_id)):
        raise conflict("The candidate already applied for this job")
    a = Application(organization_id=p.org_id, job_id=body.job_id, candidate_id=body.candidate_id, applied_at=today())
    db.add(a)
    db.flush()
    audit(db, p, "create", "application", a.id, f"Added candidate {body.candidate_id} to job {body.job_id}")
    db.commit()
    return {"id": a.id}


class StageIn(BaseModel):
    stage: Literal["applied", "screening", "interview", "offer", "hired", "rejected", "withdrawn"]
    rating: int | None = Field(None, ge=1, le=5)
    reason: str | None = Field(None, max_length=300)


@router.post("/applications/{aid}/stage")
def move_stage(aid: int, body: StageIn, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, Application, aid, p, "Application")
    if body.stage != a.stage and body.stage not in NEXT[a.stage]:
        raise bad(f"An application can't move from {a.stage} to {body.stage}")
    if body.stage == "hired":
        raise bad("Use 'Convert to employee' on an accepted offer to hire")
    if body.stage == "rejected" and not body.reason:
        raise bad("Give a rejection reason")
    old = a.stage
    a.stage, a.stage_changed_at = body.stage, utcnow()
    if body.rating:
        a.rating = body.rating
    if body.stage == "rejected":
        a.rejection_reason = body.reason
    audit(db, p, "update", "application", a.id, f"Moved application {a.id} from {old} to {body.stage}", {"stage": (old, body.stage)})
    db.commit()
    return {"ok": True}


class InterviewIn(BaseModel):
    application_id: int
    round_name: str = Field(min_length=2, max_length=80)
    scheduled_at: datetime
    duration_minutes: int = Field(45, ge=15, le=480)
    mode: Literal["video", "onsite", "phone"] = "video"
    location: str | None = Field(None, max_length=200)
    interviewer_id: int


@router.post("/interviews", status_code=201)
def schedule(body: InterviewIn, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, Application, body.application_id, p, "Application")
    if a.stage in ("hired", "rejected", "withdrawn"):
        raise bad(f"The application is {a.stage}")
    iv_emp = get_or_404(db, Employee, body.interviewer_id, p, "Interviewer")
    clash = db.scalar(select(Interview.id).where(
        Interview.interviewer_id == iv_emp.id, Interview.status == "scheduled",
        Interview.scheduled_at > body.scheduled_at - timedelta(minutes=body.duration_minutes),
        Interview.scheduled_at < body.scheduled_at + timedelta(minutes=body.duration_minutes)))
    if clash:
        raise conflict(f"{iv_emp.full_name} already has an interview at that time")
    iv = Interview(organization_id=p.org_id, **body.model_dump())
    db.add(iv)
    if a.stage in ("applied", "screening"):
        a.stage, a.stage_changed_at = "interview", utcnow()
    db.flush()
    cand = db.get(Candidate, a.candidate_id)
    notify(db, p.org_id, [user_for_employee(db, iv_emp.id)], "interview", f"Interview: {cand.full_name}",
           f"{body.round_name} on {body.scheduled_at:%d %b %H:%M}", "/recruitment?tab=interviews")
    audit(db, p, "create", "interview", iv.id, f"Scheduled {body.round_name} for {cand.full_name}")
    db.commit()
    return {"id": iv.id}


@router.get("/interviews")
def interviews(view: Literal["mine", "all"] = "mine", upcoming: bool = True,
               p: Principal = Depends(require("recruitment.interview", "recruitment.read", any_of=True)),
               db: Session = Depends(get_db)) -> list[dict]:
    stmt = scoped(Interview, p)
    if view == "mine" or not p.can("recruitment.read"):
        stmt = stmt.where(Interview.interviewer_id == (p.employee_id or -1))
    if upcoming:
        stmt = stmt.where(Interview.scheduled_at >= datetime.combine(today() - timedelta(days=14), datetime.min.time()))
    ivs = db.scalars(stmt.order_by(Interview.scheduled_at)).all()
    apps = {a.id: a for a in db.scalars(select(Application).where(Application.id.in_({i.application_id for i in ivs} or {-1})))}
    cands = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_({a.candidate_id for a in apps.values()} or {-1})))}
    jobs = {j.id: j for j in db.scalars(select(JobPosting).where(JobPosting.id.in_({a.job_id for a in apps.values()} or {-1})))}
    mine_fb = set(db.scalars(select(InterviewFeedback.interview_id).where(InterviewFeedback.reviewer_id == (p.employee_id or -1))))
    people = employee_brief(db, {i.interviewer_id for i in ivs})
    return [{"id": i.id, "round_name": i.round_name, "scheduled_at": i.scheduled_at, "duration_minutes": i.duration_minutes,
             "mode": i.mode, "status": i.status, "interviewer": people.get(i.interviewer_id),
             "candidate": {"id": cands[apps[i.application_id].candidate_id].id, "name": cands[apps[i.application_id].candidate_id].full_name,
                           "skills": cands[apps[i.application_id].candidate_id].skills},
             "job": jobs[apps[i.application_id].job_id].title, "feedback_submitted": i.id in mine_fb,
             "can_give_feedback": p.is_self(i.interviewer_id) and i.id not in mine_fb} for i in ivs]


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    recommendation: Literal["strong_hire", "hire", "no_hire", "strong_no_hire"]
    strengths: str = Field(min_length=3, max_length=3000)
    concerns: str = Field("", max_length=3000)


@router.post("/interviews/{iid}/feedback", status_code=201)
def feedback(iid: int, body: FeedbackIn, p: Principal = Depends(require("recruitment.interview", "recruitment.manage", any_of=True)),
             db: Session = Depends(get_db)) -> dict:
    iv = get_or_404(db, Interview, iid, p, "Interview")
    if not p.is_self(iv.interviewer_id):
        raise forbid("Only the interviewer can submit feedback for this interview")
    if db.scalar(select(InterviewFeedback.id).where(InterviewFeedback.interview_id == iid,
                                                    InterviewFeedback.reviewer_id == p.employee_id)):
        raise conflict("You already submitted feedback")
    db.add(InterviewFeedback(organization_id=p.org_id, interview_id=iid, reviewer_id=p.employee_id, **body.model_dump()))
    iv.status = "completed"
    audit(db, p, "create", "interview_feedback", iid, f"Submitted interview feedback ({body.recommendation})")
    db.commit()
    return {"ok": True}


@router.post("/interviews/{iid}/status")
def interview_status(iid: int, status: Literal["completed", "cancelled", "no_show"],
                     p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    iv = get_or_404(db, Interview, iid, p, "Interview")
    iv.status = status
    audit(db, p, "update", "interview", iid, f"Interview marked {status}")
    db.commit()
    return {"ok": True}


class OfferIn(BaseModel):
    application_id: int
    annual_ctc: Decimal = Field(gt=0, le=100_000_000)
    joining_date: date
    designation_id: int | None = None


@router.post("/offers", status_code=201)
def create_offer(body: OfferIn, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, Application, body.application_id, p, "Application")
    if a.stage not in ("interview", "offer"):
        raise bad("Make an offer after interviews")
    if db.scalar(select(Offer.id).where(Offer.application_id == a.id)):
        raise conflict("This application already has an offer")
    if body.joining_date < today():
        raise bad("The joining date is in the past")
    job = db.get(JobPosting, a.job_id)
    if job.salary_max and body.annual_ctc > job.salary_max * Decimal("1.1"):
        raise bad("The offer is more than 10% above the job's salary range; update the range first")
    o = Offer(organization_id=p.org_id, application_id=a.id, annual_ctc=body.annual_ctc, joining_date=body.joining_date,
              designation_id=body.designation_id or job.designation_id, status="pending_approval", created_by_user_id=p.user_id)
    db.add(o)
    a.stage, a.stage_changed_at = "offer", utcnow()
    db.flush()
    notify(db, p.org_id, [u for u in users_with_role(db, p.org_id, "hr_admin", "company_admin") if u != p.user_id],
           "approval_request", "Offer waiting for approval", f"{job.title}: {body.annual_ctc:,.0f}", "/recruitment?tab=offers")
    audit(db, p, "create", "offer", o.id, f"Drafted offer for application {a.id}: {body.annual_ctc}")
    db.commit()
    return {"id": o.id}


class OfferAction(BaseModel):
    action: Literal["approve", "send", "accept", "decline", "withdraw"]


OFFER_FLOW = {"approve": ("pending_approval", "approved"), "send": ("approved", "sent"), "accept": ("sent", "accepted"),
              "decline": ("sent", "declined"), "withdraw": (None, "withdrawn")}


@router.post("/offers/{oid}/action")
def offer_action(oid: int, body: OfferAction, p: Principal = Depends(require("recruitment.manage")), db: Session = Depends(get_db)) -> dict:
    o = get_or_404(db, Offer, oid, p, "Offer")
    frm, to = OFFER_FLOW[body.action]
    if frm and o.status != frm:
        raise conflict(f"Can't {body.action} an offer that is {o.status}")
    if body.action == "withdraw" and o.status in ("accepted", "declined", "withdrawn"):
        raise conflict(f"The offer is already {o.status}")
    if body.action == "approve":
        if not p.can("employee.salary.read"):
            raise forbid("Offer approval needs HR Admin or Company Admin")
        if o.created_by_user_id == p.user_id:
            raise forbid("Someone other than the offer's author must approve it")
        o.approved_by_user_id = p.user_id
    if body.action == "send":
        o.sent_at = utcnow()
    if body.action in ("accept", "decline"):
        o.responded_at = utcnow()
    if body.action in ("decline", "withdraw"):
        a = db.get(Application, o.application_id)
        a.stage, a.rejection_reason = ("withdrawn" if body.action == "decline" else "rejected"), f"Offer {to}"
    o.status = to
    audit(db, p, body.action, "offer", o.id, f"Offer {o.id}: {body.action}")
    db.commit()
    return {"ok": True, "status": o.status}


class HireIn(BaseModel):
    department_id: int
    branch_id: int
    manager_id: int | None = None
    work_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)


@router.post("/offers/{oid}/hire", status_code=201)
def hire(oid: int, body: HireIn, p: Principal = Depends(require("recruitment.manage", "employee.write")),
         db: Session = Depends(get_db)) -> dict:
    """Convert an accepted offer into an employee record, with onboarding tasks and leave credits."""
    from app.hrms.api.employees import EmployeeIn, create_employee_record
    o = get_or_404(db, Offer, oid, p, "Offer")
    if o.status != "accepted":
        raise bad("Only an accepted offer can be converted")
    if o.employee_id:
        raise conflict("This offer has already been converted")
    a = db.get(Application, o.application_id)
    c = db.get(Candidate, a.candidate_id)
    job = db.get(JobPosting, a.job_id)
    first, _, last = c.full_name.partition(" ")
    desig = o.designation_id or job.designation_id
    if not desig:
        raise bad("Set a designation on the offer first")
    e = create_employee_record(db, p, EmployeeIn(
        first_name=first, last_name=last or "-", work_email=body.work_email, department_id=body.department_id,
        designation_id=desig, branch_id=body.branch_id, manager_id=body.manager_id or job.hiring_manager_id,
        employment_type=job.employment_type, work_mode=job.work_mode, join_date=o.joining_date,
        annual_ctc=o.annual_ctc if p.can_any("payroll.manage", "employee.salary.read") else None))
    o.employee_id = e.id
    a.stage, a.stage_changed_at = "hired", utcnow()
    if c.resume_document_id:
        doc = db.get(Document, c.resume_document_id)
        if doc:
            doc.employee_id = e.id
    audit(db, p, "hire", "offer", o.id, f"Hired {c.full_name} as {e.employee_code}")
    db.commit()
    return {"employee_id": e.id, "code": e.employee_code}


@router.get("/offers")
def offers(p: Principal = Depends(require("recruitment.read")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(Offer, Application, Candidate, JobPosting).join(Application, Application.id == Offer.application_id)
                      .join(Candidate, Candidate.id == Application.candidate_id).join(JobPosting, JobPosting.id == Application.job_id)
                      .where(Offer.organization_id == p.org_id).order_by(Offer.created_at.desc())).all()
    see_pay = p.can_any("employee.salary.read", "recruitment.manage")
    return [{"id": o.id, "candidate": {"id": c.id, "name": c.full_name}, "job": j.title, "status": o.status,
             "annual_ctc": o.annual_ctc if see_pay else None, "joining_date": o.joining_date, "employee_id": o.employee_id,
             "can_approve": o.status == "pending_approval" and p.can("employee.salary.read") and o.created_by_user_id != p.user_id}
            for o, a, c, j in rows]


@router.get("/analytics")
def analytics(p: Principal = Depends(require("recruitment.read")), db: Session = Depends(get_db)) -> dict:
    stages = dict(db.execute(select(Application.stage, func.count()).where(Application.organization_id == p.org_id)
                             .group_by(Application.stage)).all())
    sources = db.execute(select(Candidate.source, func.count()).where(Candidate.organization_id == p.org_id)
                         .group_by(Candidate.source)).all()
    hired = db.execute(select(Application.applied_at, Offer.responded_at).join(Offer, Offer.application_id == Application.id)
                       .where(Application.organization_id == p.org_id, Offer.status == "accepted")).all()
    ttf = [((r.date() if hasattr(r, "date") else r) - a).days for a, r in hired if r]
    total = sum(stages.values()) or 1
    return {"funnel": [{"name": s.title(), "value": stages.get(s, 0)} for s in ("applied", "screening", "interview", "offer", "hired")],
            "rejected": stages.get("rejected", 0), "withdrawn": stages.get("withdrawn", 0),
            "sources": [{"name": (s or "unknown").replace("_", " ").title(), "value": n} for s, n in sources],
            "offer_acceptance": _ratio(db, p), "avg_days_to_accept": round(sum(ttf) / len(ttf), 1) if ttf else None,
            "conversion_pct": round(100 * stages.get("hired", 0) / total, 1)}


def _ratio(db: Session, p: Principal) -> float | None:
    acc = db.scalar(select(func.count()).where(Offer.organization_id == p.org_id, Offer.status == "accepted")) or 0
    dec = db.scalar(select(func.count()).where(Offer.organization_id == p.org_id, Offer.status == "declined")) or 0
    return round(100 * acc / (acc + dec), 1) if acc + dec else None
