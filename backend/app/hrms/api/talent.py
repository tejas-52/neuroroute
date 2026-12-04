"""Performance (cycles, goals, self and manager reviews) and learning (courses, enrollments, skills, certifications).

Promotion / development decisions are recorded by people. Any AI suggestion is advisory and is
never written into a review record.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.hrms.common import (apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404, notify, scoped, today,
                             user_for_employee)
from app.hrms.db import get_db, utcnow
from app.hrms.models import (Certification, Course, DevelopmentPlan, Employee, EmployeeSkill, Enrollment, PerformanceCycle,
                             PerformanceGoal, PerformanceReview, Skill)
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1", tags=["performance", "learning"])


def _who(p: Principal, employee_id: int, team_perm: str, org_perm: str) -> None:
    if p.is_self(employee_id):
        return
    if p.can(org_perm):
        return
    if p.can(team_perm) and employee_id in p.team_ids:
        return
    raise forbid()


# ------------------------------------------------------------------ cycles
@router.get("/performance/cycles")
def cycles(p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> list[dict]:
    out = []
    for c in db.scalars(scoped(PerformanceCycle, p).order_by(PerformanceCycle.start_date.desc())):
        n = db.scalar(select(func.count()).where(PerformanceReview.cycle_id == c.id)) or 0
        done = db.scalar(select(func.count()).where(PerformanceReview.cycle_id == c.id, PerformanceReview.status == "completed")) or 0
        out.append({"id": c.id, "name": c.name, "start_date": c.start_date, "end_date": c.end_date, "status": c.status,
                    "self_review_due": c.self_review_due, "manager_review_due": c.manager_review_due,
                    "reviews": n, "completed": done})
    return out


class CycleIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    start_date: date
    end_date: date
    self_review_due: date | None = None
    manager_review_due: date | None = None


@router.post("/performance/cycles", status_code=201)
def create_cycle(body: CycleIn, p: Principal = Depends(require("performance.manage")), db: Session = Depends(get_db)) -> dict:
    if body.end_date <= body.start_date:
        raise bad("The cycle must end after it starts")
    c = PerformanceCycle(organization_id=p.org_id, **body.model_dump(), status="draft")
    db.add(c)
    db.flush()
    audit(db, p, "create", "performance_cycle", c.id, f"Created cycle {c.name}")
    db.commit()
    return {"id": c.id}


STATUS_FLOW = ["draft", "goal_setting", "self_review", "manager_review", "closed"]


@router.post("/performance/cycles/{cid}/advance")
def advance(cid: int, p: Principal = Depends(require("performance.manage")), db: Session = Depends(get_db)) -> dict:
    c = get_or_404(db, PerformanceCycle, cid, p, "Cycle")
    i = STATUS_FLOW.index(c.status)
    if i == len(STATUS_FLOW) - 1:
        raise conflict("The cycle is closed")
    c.status = STATUS_FLOW[i + 1]
    if c.status == "self_review":  # open a review record for every current employee
        have = set(db.scalars(select(PerformanceReview.employee_id).where(PerformanceReview.cycle_id == c.id)))
        for e in db.scalars(scoped(Employee, p).where(Employee.status.in_(("active", "probation", "notice")))):
            if e.id not in have:
                db.add(PerformanceReview(organization_id=p.org_id, employee_id=e.id, cycle_id=c.id, reviewer_id=e.manager_id,
                                         status="pending_self"))
    audit(db, p, "update", "performance_cycle", c.id, f"Cycle {c.name} moved to {c.status}")
    db.commit()
    return {"ok": True, "status": c.status}


# ------------------------------------------------------------------ goals
def _goal(g: PerformanceGoal, people: dict) -> dict[str, Any]:
    prog = None
    if g.target_value and g.current_value is not None and g.target_value != 0:
        prog = max(0, min(100, round(float(g.current_value / g.target_value) * 100)))
    return {"id": g.id, "employee": people.get(g.employee_id), "employee_id": g.employee_id, "cycle_id": g.cycle_id,
            "title": g.title, "description": g.description, "category": g.category, "metric": g.metric,
            "target_value": g.target_value, "current_value": g.current_value, "unit": g.unit, "weight": g.weight,
            "status": g.status, "due_date": g.due_date, "progress_pct": prog}


@router.get("/performance/goals")
def goals(employee_id: int | None = None, scope: Literal["mine", "team", "all"] = "mine", cycle_id: int | None = None,
          p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> list[dict]:
    stmt = scoped(PerformanceGoal, p)
    if employee_id:
        _who(p, employee_id, "performance.team", "performance.manage")
        stmt = stmt.where(PerformanceGoal.employee_id == employee_id)
    elif scope == "mine":
        stmt = stmt.where(PerformanceGoal.employee_id == (p.employee_id or -1))
    elif scope == "team":
        stmt = stmt.where(PerformanceGoal.employee_id.in_(p.team_ids or {-1}))
    elif not p.can("performance.manage"):
        raise forbid()
    if cycle_id:
        stmt = stmt.where(PerformanceGoal.cycle_id == cycle_id)
    gs = db.scalars(stmt.order_by(PerformanceGoal.employee_id, PerformanceGoal.id)).all()
    people = employee_brief(db, {g.employee_id for g in gs})
    return [_goal(g, people) for g in gs]


class GoalIn(BaseModel):
    employee_id: int | None = None
    cycle_id: int | None = None
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(None, max_length=3000)
    category: Literal["kpi", "project", "development"] = "kpi"
    metric: str | None = Field(None, max_length=80)
    target_value: Decimal | None = None
    current_value: Decimal | None = None
    unit: str | None = Field(None, max_length=20)
    weight: int = Field(20, ge=0, le=100)
    status: Literal["not_started", "on_track", "at_risk", "behind", "completed"] = "not_started"
    due_date: date | None = None


@router.post("/performance/goals", status_code=201)
def create_goal(body: GoalIn, p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> dict:
    eid = body.employee_id or p.employee_id
    if eid is None:
        raise bad("Choose an employee")
    _who(p, eid, "performance.team", "performance.manage")
    if body.cycle_id:
        get_or_404(db, PerformanceCycle, body.cycle_id, p, "Cycle")
    total = db.scalar(select(func.coalesce(func.sum(PerformanceGoal.weight), 0)).where(
        PerformanceGoal.employee_id == eid, PerformanceGoal.cycle_id == body.cycle_id)) or 0
    if body.cycle_id and total + body.weight > 100:
        raise bad(f"Goal weights for this cycle would add up to {total + body.weight}%; the limit is 100%")
    g = PerformanceGoal(organization_id=p.org_id, **{**body.model_dump(), "employee_id": eid})
    db.add(g)
    db.flush()
    audit(db, p, "create", "goal", g.id, f"Added goal '{g.title}' for employee {eid}")
    db.commit()
    return {"id": g.id}


class GoalUpdate(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=200)
    description: str | None = Field(None, max_length=3000)
    current_value: Decimal | None = None
    target_value: Decimal | None = None
    status: Literal["not_started", "on_track", "at_risk", "behind", "completed"] | None = None
    weight: int | None = Field(None, ge=0, le=100)
    due_date: date | None = None


@router.patch("/performance/goals/{gid}")
def update_goal(gid: int, body: GoalUpdate, p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> dict:
    g = get_or_404(db, PerformanceGoal, gid, p, "Goal")
    _who(p, g.employee_id, "performance.team", "performance.manage")
    ch = apply_changes(g, body.model_dump(exclude_unset=True))
    audit(db, p, "update", "goal", g.id, f"Updated goal '{g.title}'", ch)
    db.commit()
    return {"ok": True}


@router.delete("/performance/goals/{gid}")
def delete_goal(gid: int, p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> dict:
    g = get_or_404(db, PerformanceGoal, gid, p, "Goal")
    _who(p, g.employee_id, "performance.team", "performance.manage")
    db.delete(g)
    audit(db, p, "delete", "goal", gid, f"Deleted goal '{g.title}'")
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ reviews
def _review(r: PerformanceReview, people: dict, cycles: dict, p: Principal) -> dict[str, Any]:
    self_view = p.is_self(r.employee_id)
    mgr_view = p.can("performance.manage") or r.reviewer_id == p.employee_id or r.employee_id in p.team_ids
    show_mgr = mgr_view or (self_view and r.status == "completed")
    return {"id": r.id, "employee": people.get(r.employee_id), "employee_id": r.employee_id,
            "cycle": cycles.get(r.cycle_id), "cycle_id": r.cycle_id, "reviewer": people.get(r.reviewer_id),
            "status": r.status, "self_rating": r.self_rating, "self_comments": r.self_comments,
            "manager_rating": r.manager_rating if show_mgr else None,
            "manager_comments": r.manager_comments if show_mgr else None,
            "recommendation": r.recommendation if mgr_view else None, "completed_at": r.completed_at,
            "can_self": self_view and r.status == "pending_self",
            "can_manage": (r.reviewer_id == p.employee_id or p.can("performance.manage")) and not self_view
            and r.status in ("pending_manager", "pending_self")}


@router.get("/performance/reviews")
def reviews(scope: Literal["mine", "team", "all"] = "mine", cycle_id: int | None = None,
            p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> list[dict]:
    stmt = scoped(PerformanceReview, p)
    if scope == "mine":
        stmt = stmt.where(PerformanceReview.employee_id == (p.employee_id or -1))
    elif scope == "team":
        if not p.can("performance.team"):
            raise forbid()
        stmt = stmt.where(PerformanceReview.employee_id.in_(p.team_ids or {-1}))
    elif not p.can("performance.manage"):
        raise forbid()
    if cycle_id:
        stmt = stmt.where(PerformanceReview.cycle_id == cycle_id)
    rs = db.scalars(stmt).all()
    people = employee_brief(db, {r.employee_id for r in rs} | {r.reviewer_id for r in rs})
    cyc = dict(db.execute(select(PerformanceCycle.id, PerformanceCycle.name).where(PerformanceCycle.organization_id == p.org_id)).all())
    return [_review(r, people, cyc, p) for r in rs]


class SelfReviewIn(BaseModel):
    self_rating: int = Field(ge=1, le=5)
    self_comments: str = Field(min_length=10, max_length=5000)


@router.post("/performance/reviews/{rid}/self")
def submit_self(rid: int, body: SelfReviewIn, p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, PerformanceReview, rid, p, "Review")
    if not p.is_self(r.employee_id):
        raise forbid()
    if r.status != "pending_self":
        raise conflict("Your self-assessment is already submitted")
    r.self_rating, r.self_comments, r.status = body.self_rating, body.self_comments, "pending_manager"
    notify(db, p.org_id, [user_for_employee(db, r.reviewer_id)], "approval_request", "Self-assessment ready for review",
           None, "/performance?tab=team")
    audit(db, p, "submit", "review", r.id, "Submitted self-assessment")
    db.commit()
    return {"ok": True}


class ManagerReviewIn(BaseModel):
    manager_rating: int = Field(ge=1, le=5)
    manager_comments: str = Field(min_length=10, max_length=5000)
    recommendation: Literal["promotion", "development", "retain", "pip"]


@router.post("/performance/reviews/{rid}/manager")
def submit_manager(rid: int, body: ManagerReviewIn, p: Principal = Depends(require("performance.team")),
                   db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, PerformanceReview, rid, p, "Review")
    if p.is_self(r.employee_id):
        raise forbid("You can't review yourself")
    if not (r.reviewer_id == p.employee_id or p.can("performance.manage")):
        raise forbid("Only the assigned reviewer can submit this review")
    if r.status == "completed":
        raise conflict("This review is completed")
    r.manager_rating, r.manager_comments, r.recommendation = body.manager_rating, body.manager_comments, body.recommendation
    r.status, r.completed_at = "completed", utcnow()
    notify(db, p.org_id, [user_for_employee(db, r.employee_id)], "approval_result", "Your performance review is complete",
           None, "/performance")
    audit(db, p, "submit", "review", r.id, f"Completed manager review (recommendation: {body.recommendation})")
    db.commit()
    return {"ok": True}


@router.get("/performance/history/{emp_id}")
def history(emp_id: int, p: Principal = Depends(require("performance.self")), db: Session = Depends(get_db)) -> list[dict]:
    _who(p, emp_id, "performance.team", "performance.manage")
    rs = db.scalars(scoped(PerformanceReview, p).where(PerformanceReview.employee_id == emp_id)).all()
    people = employee_brief(db, {r.reviewer_id for r in rs} | {emp_id})
    cyc = dict(db.execute(select(PerformanceCycle.id, PerformanceCycle.name).where(PerformanceCycle.organization_id == p.org_id)).all())
    return [_review(r, people, cyc, p) for r in rs]


# ------------------------------------------------------------------ learning
@router.get("/learning/courses")
def courses(p: Principal = Depends(require("learning.self")), db: Session = Depends(get_db)) -> list[dict]:
    mine = {e.course_id: e for e in db.scalars(select(Enrollment).where(Enrollment.employee_id == (p.employee_id or -1)))}
    counts = dict(db.execute(select(Enrollment.course_id, func.count()).where(Enrollment.organization_id == p.org_id)
                             .group_by(Enrollment.course_id)).all())
    done = dict(db.execute(select(Enrollment.course_id, func.count()).where(Enrollment.organization_id == p.org_id,
                                                                            Enrollment.status == "completed").group_by(Enrollment.course_id)).all())
    return [{"id": c.id, "title": c.title, "category": c.category, "provider": c.provider, "mode": c.mode,
             "duration_hours": c.duration_hours, "description": c.description, "skills": c.skills,
             "is_mandatory": c.is_mandatory, "is_active": c.is_active, "enrolled": counts.get(c.id, 0),
             "completed": done.get(c.id, 0),
             "my_enrollment": {"id": mine[c.id].id, "status": mine[c.id].status, "progress_pct": mine[c.id].progress_pct,
                               "due_date": mine[c.id].due_date} if c.id in mine else None}
            for c in db.scalars(scoped(Course, p).order_by(Course.is_mandatory.desc(), Course.title))]


class CourseIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    category: str = Field(min_length=2, max_length=60)
    provider: str | None = Field(None, max_length=120)
    mode: Literal["online", "classroom", "blended"] = "online"
    duration_hours: Decimal = Field(Decimal(1), gt=0, le=1000)
    description: str | None = Field(None, max_length=5000)
    skills: str = Field("", max_length=300)
    is_mandatory: bool = False
    pass_score: int | None = Field(None, ge=0, le=100)


@router.post("/learning/courses", status_code=201)
def create_course(body: CourseIn, p: Principal = Depends(require("learning.manage")), db: Session = Depends(get_db)) -> dict:
    c = Course(organization_id=p.org_id, **body.model_dump())
    db.add(c)
    db.flush()
    audit(db, p, "create", "course", c.id, f"Created course {c.title}")
    db.commit()
    return {"id": c.id}


class EnrollIn(BaseModel):
    course_id: int
    employee_ids: list[int] | None = None  # assign to others (HR / managers)
    due_date: date | None = None


@router.post("/learning/enrollments", status_code=201)
def enroll(body: EnrollIn, p: Principal = Depends(require("learning.self")), db: Session = Depends(get_db)) -> dict:
    c = get_or_404(db, Course, body.course_id, p, "Course")
    ids = body.employee_ids or ([p.employee_id] if p.employee_id else [])
    if not ids:
        raise bad("Choose who to enroll")
    created = 0
    for eid in ids:
        if not p.is_self(eid):
            if not (p.can("learning.manage") or (p.can("learning.team") and eid in p.team_ids)):
                raise forbid("You can assign courses to your team only")
        get_or_404(db, Employee, eid, p, "Employee")
        if db.scalar(select(Enrollment.id).where(Enrollment.course_id == c.id, Enrollment.employee_id == eid)):
            continue
        db.add(Enrollment(organization_id=p.org_id, course_id=c.id, employee_id=eid, due_date=body.due_date))
        if not p.is_self(eid):
            notify(db, p.org_id, [user_for_employee(db, eid)], "task", f"Training assigned: {c.title}",
                   f"Due {body.due_date:%d %b}" if body.due_date else None, "/learning")
        created += 1
    audit(db, p, "create", "enrollment", c.id, f"Enrolled {created} employee(s) in {c.title}")
    db.commit()
    return {"enrolled": created}


class ProgressIn(BaseModel):
    progress_pct: int = Field(ge=0, le=100)
    score: int | None = Field(None, ge=0, le=100)


@router.patch("/learning/enrollments/{eid}")
def progress(eid: int, body: ProgressIn, p: Principal = Depends(require("learning.self")), db: Session = Depends(get_db)) -> dict:
    en = get_or_404(db, Enrollment, eid, p, "Enrollment")
    if not (p.is_self(en.employee_id) or p.can("learning.manage")):
        raise forbid()
    c = db.get(Course, en.course_id)
    if body.progress_pct == 100 and c.pass_score is not None and (body.score is None or body.score < c.pass_score):
        raise bad(f"This course needs an assessment score of at least {c.pass_score} to complete")
    en.progress_pct, en.score = body.progress_pct, body.score if body.score is not None else en.score
    en.status = "completed" if body.progress_pct == 100 else ("in_progress" if body.progress_pct else "enrolled")
    en.completed_at = utcnow() if en.status == "completed" else None
    audit(db, p, "update", "enrollment", en.id, f"Progress {body.progress_pct}% on {c.title}")
    db.commit()
    return {"ok": True, "status": en.status}


@router.get("/learning/my")
def my_learning(p: Principal = Depends(require("learning.self")), db: Session = Depends(get_db)) -> dict:
    eid = p.employee_id or -1
    rows = db.execute(select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id).where(Enrollment.employee_id == eid)).all()
    skills = db.execute(select(EmployeeSkill, Skill).join(Skill, Skill.id == EmployeeSkill.skill_id).where(EmployeeSkill.employee_id == eid)).all()
    return {"enrollments": [{"id": e.id, "course": c.title, "course_id": c.id, "category": c.category, "status": e.status,
                             "progress_pct": e.progress_pct, "due_date": e.due_date, "is_mandatory": c.is_mandatory,
                             "score": e.score, "pass_score": c.pass_score, "completed_at": e.completed_at} for e, c in rows],
            "skills": [{"name": s.name, "level": es.level, "target_level": es.target_level, "verified": es.verified} for es, s in skills],
            "certifications": [{"id": c.id, "name": c.name, "issuer": c.issuer, "issued_on": c.issued_on, "expires_on": c.expires_on}
                               for c in db.scalars(scoped(Certification, p).where(Certification.employee_id == eid))],
            "plans": [{"id": d.id, "title": d.title, "actions": d.actions, "status": d.status, "target_date": d.target_date}
                      for d in db.scalars(scoped(DevelopmentPlan, p).where(DevelopmentPlan.employee_id == eid))]}


@router.get("/learning/skills-matrix")
def skills_matrix(scope: Literal["team", "org"] = "team", p: Principal = Depends(require("learning.team")),
                  db: Session = Depends(get_db)) -> dict:
    """Skill levels vs targets for a team: the deterministic basis for skill-gap analysis."""
    if scope == "org" and not p.can("learning.manage"):
        raise forbid()
    ids = None if scope == "org" else (p.team_ids or {-1})
    q = select(EmployeeSkill, Skill).join(Skill, Skill.id == EmployeeSkill.skill_id).where(Skill.organization_id == p.org_id)
    if ids is not None:
        q = q.where(EmployeeSkill.employee_id.in_(ids))
    rows = db.execute(q).all()
    people = employee_brief(db, {es.employee_id for es, _ in rows})
    gaps: dict[str, dict[str, Any]] = {}
    for es, s in rows:
        g = gaps.setdefault(s.name, {"skill": s.name, "people": 0, "avg_level": 0.0, "below_target": 0})
        g["people"] += 1
        g["avg_level"] += es.level
        if es.target_level and es.level < es.target_level:
            g["below_target"] += 1
    for g in gaps.values():
        g["avg_level"] = round(g["avg_level"] / g["people"], 2)
    comp = db.execute(select(Course.is_mandatory, Enrollment.status, func.count()).join(Course, Course.id == Enrollment.course_id)
                      .where(Enrollment.organization_id == p.org_id, *( [Enrollment.employee_id.in_(ids)] if ids is not None else []))
                      .group_by(Course.is_mandatory, Enrollment.status)).all()
    mand = {st: n for m, st, n in comp if m}
    return {"cells": [{"employee": people.get(es.employee_id), "skill": s.name, "level": es.level, "target": es.target_level,
                       "verified": es.verified} for es, s in rows],
            "gaps": sorted(gaps.values(), key=lambda g: -g["below_target"]),
            "mandatory_completion_pct": round(100 * mand.get("completed", 0) / max(1, sum(mand.values())), 1)}


class SkillIn(BaseModel):
    skill: str = Field(min_length=1, max_length=80)
    level: int = Field(ge=1, le=5)
    target_level: int | None = Field(None, ge=1, le=5)


@router.post("/learning/skills", status_code=201)
def set_skill(body: SkillIn, employee_id: int | None = None, p: Principal = Depends(require("learning.self")),
              db: Session = Depends(get_db)) -> dict:
    eid = employee_id or p.employee_id
    if eid is None:
        raise bad("Choose an employee")
    _who(p, eid, "learning.team", "learning.manage")
    s = db.scalar(scoped(Skill, p).where(func.lower(Skill.name) == body.skill.lower()))
    if s is None:
        s = Skill(organization_id=p.org_id, name=body.skill.strip())
        db.add(s)
        db.flush()
    es = db.scalar(select(EmployeeSkill).where(EmployeeSkill.employee_id == eid, EmployeeSkill.skill_id == s.id))
    if es is None:
        es = EmployeeSkill(employee_id=eid, skill_id=s.id)
        db.add(es)
    es.level, es.target_level = body.level, body.target_level
    es.verified = not p.is_self(eid)  # a manager / HR rating counts as verified
    audit(db, p, "update", "employee_skill", eid, f"Skill {s.name} set to {body.level}")
    db.commit()
    return {"ok": True}


class CertIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    issuer: str | None = Field(None, max_length=120)
    issued_on: date | None = None
    expires_on: date | None = None


@router.post("/learning/certifications", status_code=201)
def add_cert(body: CertIn, p: Principal = Depends(require("learning.self")), db: Session = Depends(get_db)) -> dict:
    if p.employee_id is None:
        raise bad("This account has no employee record")
    if body.issued_on and body.expires_on and body.expires_on < body.issued_on:
        raise bad("Expiry is before the issue date")
    c = Certification(organization_id=p.org_id, employee_id=p.employee_id, **body.model_dump())
    db.add(c)
    db.flush()
    audit(db, p, "create", "certification", c.id, f"Added certification {body.name}")
    db.commit()
    return {"id": c.id}


class PlanIn(BaseModel):
    employee_id: int
    title: str = Field(min_length=3, max_length=200)
    actions: str = Field(min_length=3, max_length=5000)
    target_date: date | None = None


@router.post("/learning/plans", status_code=201)
def add_plan(body: PlanIn, p: Principal = Depends(require("learning.team")), db: Session = Depends(get_db)) -> dict:
    _who(p, body.employee_id, "learning.team", "learning.manage")
    d = DevelopmentPlan(organization_id=p.org_id, owner_user_id=p.user_id, **body.model_dump())
    db.add(d)
    db.flush()
    audit(db, p, "create", "development_plan", d.id, f"Development plan for employee {body.employee_id}")
    db.commit()
    return {"id": d.id}
