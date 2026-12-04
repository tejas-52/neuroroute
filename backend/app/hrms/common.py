"""Shared helpers: tenant scoping, pagination, audit, notifications, lookups."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

from fastapi import HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import Select, asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.hrms.models import (AuditLog, Department, Designation, Employee, Notification, Role, User, UserRole)
from app.hrms.rbac import Principal

T = TypeVar("T")


def scoped(model: Any, p: Principal) -> Select:
    """SELECT model WHERE organization_id = the principal's organisation. Every tenant read starts here."""
    return select(model).where(model.organization_id == p.org_id)


def get_or_404(db: Session, model: Any, id_: int, p: Principal, what: str = "Record") -> Any:
    obj = db.get(model, id_)
    if obj is None or getattr(obj, "organization_id", p.org_id) != p.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")
    return obj


def forbid(msg: str = "You don't have permission to do this") -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, msg)


def bad(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, msg)


def conflict(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, msg)


# ------------------------------------------------------------------ pagination
class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class PageParams:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
                 sort: str | None = Query(None, max_length=40), q: str | None = Query(None, max_length=100)) -> None:
        self.page, self.page_size, self.sort, self.q = page, page_size, sort, (q or "").strip() or None


def paginate(db: Session, stmt: Select, params: PageParams, sortable: dict[str, Any], default_sort: Any) -> tuple[list[Any], int]:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    order = default_sort
    if params.sort:
        key = params.sort.lstrip("-")
        if key in sortable:
            order = desc(sortable[key]) if params.sort.startswith("-") else asc(sortable[key])
    rows = db.execute(stmt.order_by(order).offset((params.page - 1) * params.page_size).limit(params.page_size)).all()
    items = [r[0] if len(r) == 1 else r for r in rows]
    return items, total


def search_filter(q: str | None, *cols: Any):
    if not q:
        return None
    like = f"%{q.lower()}%"
    return or_(*[func.lower(c).like(like) for c in cols])


# ------------------------------------------------------------------ audit & notifications
def _plain(v: Any) -> Any:
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def audit(db: Session, p: Principal | None, action: str, entity_type: str, entity_id: Any, summary: str,
          changes: dict[str, Any] | None = None, org_id: int | None = None) -> None:
    db.add(AuditLog(organization_id=org_id or (p.org_id if p else None), user_id=p.user_id if p else None, action=action,
                    entity_type=entity_type, entity_id=str(entity_id) if entity_id is not None else None,
                    summary=summary[:300], changes={k: [_plain(a), _plain(b)] for k, (a, b) in (changes or {}).items()} or None,
                    ip=p.ip if p else None))


def apply_changes(obj: Any, data: dict[str, Any]) -> dict[str, tuple[Any, Any]]:
    """Set attributes and return {field: (old, new)} for the ones that changed (for the audit log)."""
    changed = {}
    for k, v in data.items():
        old = getattr(obj, k)
        if old != v:
            changed[k] = (old, v)
            setattr(obj, k, v)
    return changed


def notify(db: Session, org_id: int, user_ids: set[int] | list[int], kind: str, title: str, body: str | None = None,
           link: str | None = None) -> None:
    for uid in {u for u in user_ids if u}:
        db.add(Notification(organization_id=org_id, user_id=uid, kind=kind, title=title[:200],
                            body=(body or "")[:500] or None, link=link))


def user_for_employee(db: Session, employee_id: int | None) -> int | None:
    if employee_id is None:
        return None
    return db.scalar(select(User.id).where(User.employee_id == employee_id))


def users_with_role(db: Session, org_id: int, *role_keys: str) -> list[int]:
    return list(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                           .where(Role.organization_id == org_id, Role.key.in_(role_keys))).all())


# ------------------------------------------------------------------ lookups
def employee_brief(db: Session, ids: set[int]) -> dict[int, dict[str, Any]]:
    """id -> {id, code, name, department, designation} for display (directory-level data only)."""
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = db.execute(
        select(Employee.id, Employee.employee_code, Employee.first_name, Employee.last_name, Department.name,
               Designation.title)
        .outerjoin(Department, Department.id == Employee.department_id)
        .outerjoin(Designation, Designation.id == Employee.designation_id)
        .where(Employee.id.in_(ids))).all()
    return {r[0]: {"id": r[0], "code": r[1], "name": f"{r[2]} {r[3]}", "department": r[4], "designation": r[5]}
            for r in rows}


def today() -> date:
    """The HR system's 'today'. HR_TODAY pins it for demos and tests (seed data is generated around it)."""
    import os
    v = os.environ.get("HR_TODAY")
    return date.fromisoformat(v) if v else date.today()
