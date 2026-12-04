"""Announcements and in-app notifications."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.hrms.common import (PageParams, apply_changes, audit, bad, get_or_404, notify, paginate, scoped, search_filter)
from app.hrms.db import get_db, utcnow
from app.hrms.models import Announcement, Department, Employee, Notification, User
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1", tags=["communication"])


def visible_announcements(db: Session, p: Principal, include_scheduled: bool = False):
    stmt = scoped(Announcement, p)
    if not (include_scheduled and p.can("announcements.manage")):
        stmt = stmt.where(Announcement.publish_at <= utcnow())
        stmt = stmt.where((Announcement.expires_at.is_(None)) | (Announcement.expires_at > utcnow()))
    if not p.can("announcements.manage"):
        dept = db.scalar(select(Employee.department_id).where(Employee.id == (p.employee_id or -1)))
        stmt = stmt.where((Announcement.department_id.is_(None)) | (Announcement.department_id == dept))
    return stmt


@router.get("/announcements")
def list_announcements(category: str | None = None, params: PageParams = Depends(),
                       p: Principal = Depends(require("announcements.read")), db: Session = Depends(get_db)) -> dict:
    stmt = visible_announcements(db, p, include_scheduled=True)
    if category:
        stmt = stmt.where(Announcement.category == category)
    f = search_filter(params.q, Announcement.title, Announcement.body)
    if f is not None:
        stmt = stmt.where(f)
    items, total = paginate(db, stmt, params, {"publish_at": Announcement.publish_at}, Announcement.publish_at.desc())
    depts = dict(db.execute(select(Department.id, Department.name).where(Department.organization_id == p.org_id)).all())
    authors = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({a.created_by_user_id for a in items} or {-1}))).all())
    items = sorted(items, key=lambda a: (not a.is_pinned,))
    now = utcnow()
    return {"items": [{"id": a.id, "title": a.title, "body": a.body, "category": a.category, "department": depts.get(a.department_id),
                       "department_id": a.department_id, "is_pinned": a.is_pinned, "publish_at": a.publish_at,
                       "expires_at": a.expires_at, "author": authors.get(a.created_by_user_id),
                       "scheduled": (a.publish_at.replace(tzinfo=now.tzinfo) if a.publish_at.tzinfo is None else a.publish_at) > now,
                       "is_sample": a.is_sample} for a in items],
            "total": total, "page": params.page, "page_size": params.page_size}


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=10000)
    category: Literal["company", "department", "policy", "event", "important", "hr"] = "company"
    department_id: int | None = None
    is_pinned: bool = False
    publish_at: datetime | None = None
    expires_at: datetime | None = None
    notify: bool = True


@router.post("/announcements", status_code=201)
def create_announcement(body: AnnouncementIn, p: Principal = Depends(require("announcements.manage")),
                        db: Session = Depends(get_db)) -> dict:
    if body.category == "department" and not body.department_id:
        raise bad("Choose the department for a department announcement")
    if body.department_id:
        get_or_404(db, Department, body.department_id, p, "Department")
    a = Announcement(organization_id=p.org_id, title=body.title, body=body.body, category=body.category,
                     department_id=body.department_id, is_pinned=body.is_pinned, publish_at=body.publish_at or utcnow(),
                     expires_at=body.expires_at, created_by_user_id=p.user_id)
    db.add(a)
    db.flush()
    if body.notify and a.publish_at <= utcnow().replace(tzinfo=a.publish_at.tzinfo):
        q = select(User.id).join(Employee, Employee.id == User.employee_id).where(User.organization_id == p.org_id,
                                                                                 User.is_active.is_(True))
        if body.department_id:
            q = q.where(Employee.department_id == body.department_id)
        notify(db, p.org_id, list(db.scalars(q)), "announcement", body.title, body.body[:200], "/announcements")
    audit(db, p, "create", "announcement", a.id, f"Published announcement: {body.title}")
    db.commit()
    return {"id": a.id}


@router.patch("/announcements/{aid}")
def update_announcement(aid: int, body: AnnouncementIn, p: Principal = Depends(require("announcements.manage")),
                        db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, Announcement, aid, p, "Announcement")
    data = body.model_dump(exclude={"notify"}, exclude_unset=True)
    ch = apply_changes(a, data)
    audit(db, p, "update", "announcement", a.id, f"Edited announcement: {a.title}", {k: ("…", "…") for k in ch})
    db.commit()
    return {"ok": True}


@router.delete("/announcements/{aid}")
def delete_announcement(aid: int, p: Principal = Depends(require("announcements.manage")), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, Announcement, aid, p, "Announcement")
    db.delete(a)
    audit(db, p, "delete", "announcement", aid, f"Deleted announcement: {a.title}")
    db.commit()
    return {"ok": True}


@router.get("/notifications")
def notifications(unread_only: bool = False, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    stmt = select(Notification).where(Notification.user_id == p.user_id, Notification.organization_id == p.org_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(50)).all()
    unread = sum(1 for n in db.scalars(select(Notification.id).where(Notification.user_id == p.user_id,
                                                                     Notification.read_at.is_(None))))
    return {"unread": unread, "items": [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link,
                                         "read": n.read_at is not None, "created_at": n.created_at} for n in rows]}


@router.post("/notifications/{nid}/read")
def mark_read(nid: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    n = db.get(Notification, nid)
    if n is None or n.user_id != p.user_id:
        raise bad("Notification not found")
    n.read_at = n.read_at or utcnow()
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    db.execute(update(Notification).where(Notification.user_id == p.user_id, Notification.read_at.is_(None))
               .values(read_at=utcnow()))
    db.commit()
    return {"ok": True}
