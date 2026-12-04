"""Settings: company profile, structure (branches, departments, designations), users and roles,
approval workflows and the audit log."""
from __future__ import annotations

import re
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.hrms import domain
from app.hrms.common import (PageParams, apply_changes, audit, bad, conflict, employee_brief, forbid, get_or_404,
                             paginate, scoped, search_filter)
from app.hrms.db import get_db
from app.hrms.models import (ApprovalWorkflow, AuditLog, AuthSession, Branch, Department, Designation, Employee,
                             Organization, Permission, Role, RolePermission, User, UserRole)
from app.hrms.rbac import PERMISSIONS, ROLE_INFO, ROLE_ORDER, Principal
from app.hrms.security import hash_password, password_problems, require

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


# ------------------------------------------------------------------ company profile
class OrgBody(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=160)
    legal_name: str | None = Field(None, max_length=200)
    industry: str | None = Field(None, max_length=120)
    website: str | None = Field(None, max_length=200)
    timezone: str | None = Field(None, max_length=64)
    data_retention_years: int | None = Field(None, ge=1, le=30)


def _org(o: Organization) -> dict[str, Any]:
    return {"id": o.id, "name": o.name, "slug": o.slug, "legal_name": o.legal_name, "country": o.country,
            "currency": o.currency, "timezone": o.timezone, "fiscal_year_start_month": o.fiscal_year_start_month,
            "industry": o.industry, "website": o.website, "data_retention_years": o.data_retention_years,
            "is_sample": o.is_sample}


@router.get("/organization")
def get_org(p: Principal = Depends(require("org.manage", "roles.read", any_of=True)), db: Session = Depends(get_db)) -> dict:
    return _org(db.get(Organization, p.org_id))


@router.patch("/organization")
def update_org(body: OrgBody, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    o = db.get(Organization, p.org_id)
    data = body.model_dump(exclude_unset=True)
    if "timezone" in data and data["timezone"]:
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(data["timezone"])
        except Exception:
            raise bad("Unknown time zone")
    changed = apply_changes(o, data)
    if changed:
        audit(db, p, "update", "organization", o.id, "Updated company profile", changed)
    db.commit()
    return _org(o)


# ------------------------------------------------------------------ structure
class BranchBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    city: str | None = Field(None, max_length=80)
    state: str | None = Field(None, max_length=80)
    address: str | None = Field(None, max_length=500)
    is_headquarters: bool = False


class DepartmentBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    description: str | None = Field(None, max_length=1000)
    parent_id: int | None = None
    head_employee_id: int | None = None
    cost_center: str | None = Field(None, max_length=40)


class DesignationBody(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    level: int = Field(1, ge=1, le=8)
    grade: str | None = Field(None, max_length=10)
    department_id: int | None = None


def _counts(db: Session, p: Principal, col: Any) -> dict[int, int]:
    return dict(db.execute(select(col, func.count()).where(Employee.organization_id == p.org_id,
                                                           Employee.status != "exited").group_by(col)).all())


@router.get("/structure")
def structure(p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    bc, dc, gc = _counts(db, p, Employee.branch_id), _counts(db, p, Employee.department_id), _counts(db, p, Employee.designation_id)
    depts = db.scalars(scoped(Department, p).order_by(Department.name)).all()
    heads = employee_brief(db, {d.head_employee_id for d in depts})
    return {
        "branches": [{"id": b.id, "name": b.name, "code": b.code, "city": b.city, "state": b.state, "address": b.address,
                      "is_headquarters": b.is_headquarters, "employees": bc.get(b.id, 0)}
                     for b in db.scalars(scoped(Branch, p).order_by(Branch.name))],
        "departments": [{"id": d.id, "name": d.name, "code": d.code, "description": d.description, "parent_id": d.parent_id,
                         "head": heads.get(d.head_employee_id), "head_employee_id": d.head_employee_id,
                         "cost_center": d.cost_center, "employees": dc.get(d.id, 0)} for d in depts],
        "designations": [{"id": g.id, "title": g.title, "level": g.level, "grade": g.grade, "department_id": g.department_id,
                          "employees": gc.get(g.id, 0)}
                         for g in db.scalars(scoped(Designation, p).order_by(Designation.level, Designation.title))],
    }


def _unique(db: Session, p: Principal, model: Any, col: Any, value: str, exclude: int | None, what: str) -> None:
    q = scoped(model, p).where(func.lower(col) == value.lower())
    if exclude:
        q = q.where(model.id != exclude)
    if db.scalar(q):
        raise conflict(f"A {what} with that {col.key} already exists")


def _check_dept_refs(db: Session, p: Principal, body: DepartmentBody, self_id: int | None) -> None:
    if body.parent_id is not None:
        if body.parent_id == self_id:
            raise bad("A department can't be its own parent")
        get_or_404(db, Department, body.parent_id, p, "Parent department")
        # no cycles
        seen, cur = set(), body.parent_id
        while cur is not None and cur not in seen:
            if cur == self_id:
                raise bad("That parent would create a loop")
            seen.add(cur)
            cur = db.scalar(select(Department.parent_id).where(Department.id == cur))
    if body.head_employee_id is not None:
        get_or_404(db, Employee, body.head_employee_id, p, "Department head")


@router.post("/branches", status_code=201)
def create_branch(body: BranchBody, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    _unique(db, p, Branch, Branch.code, body.code, None, "branch")
    b = Branch(organization_id=p.org_id, **body.model_dump())
    db.add(b)
    db.flush()
    audit(db, p, "create", "branch", b.id, f"Created branch {b.name}")
    db.commit()
    return {"id": b.id}


@router.put("/branches/{bid}")
def update_branch(bid: int, body: BranchBody, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    b = get_or_404(db, Branch, bid, p, "Branch")
    _unique(db, p, Branch, Branch.code, body.code, bid, "branch")
    changed = apply_changes(b, body.model_dump())
    if changed:
        audit(db, p, "update", "branch", b.id, f"Updated branch {b.name}", changed)
    db.commit()
    return {"id": b.id}


@router.delete("/branches/{bid}")
def delete_branch(bid: int, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    b = get_or_404(db, Branch, bid, p, "Branch")
    if db.scalar(select(func.count()).select_from(Employee).where(Employee.branch_id == bid)):
        raise conflict("Move this branch's employees first")
    audit(db, p, "delete", "branch", b.id, f"Deleted branch {b.name}")
    db.delete(b)
    db.commit()
    return {"ok": True}


@router.post("/departments", status_code=201)
def create_department(body: DepartmentBody, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    _unique(db, p, Department, Department.code, body.code, None, "department")
    _check_dept_refs(db, p, body, None)
    d = Department(organization_id=p.org_id, **body.model_dump())
    db.add(d)
    db.flush()
    audit(db, p, "create", "department", d.id, f"Created department {d.name}")
    db.commit()
    return {"id": d.id}


@router.put("/departments/{did}")
def update_department(did: int, body: DepartmentBody, p: Principal = Depends(require("org.manage")),
                      db: Session = Depends(get_db)) -> dict:
    d = get_or_404(db, Department, did, p, "Department")
    _unique(db, p, Department, Department.code, body.code, did, "department")
    _check_dept_refs(db, p, body, did)
    changed = apply_changes(d, body.model_dump())
    if changed:
        audit(db, p, "update", "department", d.id, f"Updated department {d.name}", changed)
    db.commit()
    return {"id": d.id}


@router.delete("/departments/{did}")
def delete_department(did: int, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    d = get_or_404(db, Department, did, p, "Department")
    if db.scalar(select(func.count()).select_from(Employee).where(Employee.department_id == did)):
        raise conflict("Move this department's employees first")
    audit(db, p, "delete", "department", d.id, f"Deleted department {d.name}")
    db.delete(d)
    db.commit()
    return {"ok": True}


@router.post("/designations", status_code=201)
def create_designation(body: DesignationBody, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    _unique(db, p, Designation, Designation.title, body.title, None, "designation")
    if body.department_id is not None:
        get_or_404(db, Department, body.department_id, p, "Department")
    g = Designation(organization_id=p.org_id, **body.model_dump())
    db.add(g)
    db.flush()
    audit(db, p, "create", "designation", g.id, f"Created designation {g.title}")
    db.commit()
    return {"id": g.id}


@router.put("/designations/{gid}")
def update_designation(gid: int, body: DesignationBody, p: Principal = Depends(require("org.manage")),
                       db: Session = Depends(get_db)) -> dict:
    g = get_or_404(db, Designation, gid, p, "Designation")
    _unique(db, p, Designation, Designation.title, body.title, gid, "designation")
    if body.department_id is not None:
        get_or_404(db, Department, body.department_id, p, "Department")
    changed = apply_changes(g, body.model_dump())
    if changed:
        audit(db, p, "update", "designation", g.id, f"Updated designation {g.title}", changed)
    db.commit()
    return {"id": g.id}


@router.delete("/designations/{gid}")
def delete_designation(gid: int, p: Principal = Depends(require("org.manage")), db: Session = Depends(get_db)) -> dict:
    g = get_or_404(db, Designation, gid, p, "Designation")
    if db.scalar(select(func.count()).select_from(Employee).where(Employee.designation_id == gid)):
        raise conflict("Employees still hold this designation")
    audit(db, p, "delete", "designation", g.id, f"Deleted designation {g.title}")
    db.delete(g)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ roles
def _org_roles(db: Session, p: Principal) -> list[Role]:
    roles = db.scalars(scoped(Role, p)).all()
    order = {k: i for i, k in enumerate(ROLE_ORDER)}
    return sorted(roles, key=lambda r: (order.get(r.key, 99), r.name))


def _assignable(p: Principal, role: Role) -> bool:
    """Nobody can hand out more power than they hold. Company Admins may also assign the payroll approver role,
    which they deliberately can't use themselves. Super Admin is a platform flag, never assignable here."""
    if role.key == "super_admin":
        return False
    perms = {rp.permission_code for rp in role.permissions}
    if perms <= p.permissions:
        return True
    return ("company_admin" in p.roles or p.is_platform_admin) and perms <= (p.permissions | {"payroll.approve"})


@router.get("/roles")
def roles(p: Principal = Depends(require("roles.read")), db: Session = Depends(get_db)) -> dict:
    counts = dict(db.execute(select(UserRole.role_id, func.count()).join(User, User.id == UserRole.user_id)
                             .where(User.organization_id == p.org_id, User.is_active.is_(True))
                             .group_by(UserRole.role_id)).all())
    modules: dict[str, list[dict[str, str]]] = {}
    for code, (module, desc) in PERMISSIONS.items():
        modules.setdefault(module, []).append({"code": code, "description": desc})
    return {
        "roles": [{"id": r.id, "key": r.key, "name": r.name, "description": r.description, "is_system": r.is_system,
                   "users": counts.get(r.id, 0), "assignable": _assignable(p, r),
                   "permissions": sorted(rp.permission_code for rp in r.permissions)} for r in _org_roles(db, p)],
        "modules": [{"module": m, "permissions": ps} for m, ps in modules.items()],
        "can_edit": p.can("users.manage"),
    }


class RoleBody(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(None, max_length=300)
    permissions: list[str] = Field(default_factory=list, max_length=len(PERMISSIONS))


def _set_role_perms(db: Session, p: Principal, role: Role, perms: list[str]) -> None:
    unknown = set(perms) - set(PERMISSIONS)
    if unknown:
        raise bad(f"Unknown permissions: {', '.join(sorted(unknown))}")
    if "platform.manage" in perms:
        raise forbid("Platform permissions can't be given to a company role")
    if not set(perms) <= p.permissions:
        raise forbid("You can't grant permissions you don't hold yourself")
    role.permissions = [RolePermission(permission_code=c) for c in sorted(set(perms))]


@router.post("/roles", status_code=201)
def create_role(body: RoleBody, p: Principal = Depends(require("users.manage")), db: Session = Depends(get_db)) -> dict:
    key = "custom_" + re.sub(r"[^a-z0-9]+", "_", body.name.lower()).strip("_")[:30]
    if db.scalar(scoped(Role, p).where(Role.key == key)):
        raise conflict("A role with that name already exists")
    r = Role(organization_id=p.org_id, key=key, name=body.name, description=body.description, is_system=False)
    _set_role_perms(db, p, r, body.permissions)
    db.add(r)
    db.flush()
    audit(db, p, "create", "role", r.id, f"Created custom role {r.name} ({len(body.permissions)} permissions)")
    db.commit()
    return {"id": r.id, "key": r.key}


@router.put("/roles/{rid}")
def update_role(rid: int, body: RoleBody, p: Principal = Depends(require("users.manage")), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, Role, rid, p, "Role")
    if r.is_system:
        raise forbid("Built-in roles are fixed. Create a custom role instead.")
    before = sorted(rp.permission_code for rp in r.permissions)
    r.name, r.description = body.name, body.description
    _set_role_perms(db, p, r, body.permissions)
    audit(db, p, "update", "role", r.id, f"Updated custom role {r.name}", {"permissions": (before, sorted(set(body.permissions)))})
    db.commit()
    return {"id": r.id}


@router.delete("/roles/{rid}")
def delete_role(rid: int, p: Principal = Depends(require("users.manage")), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, Role, rid, p, "Role")
    if r.is_system:
        raise forbid("Built-in roles can't be deleted")
    if db.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == rid)):
        raise conflict("Remove this role from its users first")
    audit(db, p, "delete", "role", r.id, f"Deleted custom role {r.name}")
    db.delete(r)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ users
def _user(u: User, emp: dict | None) -> dict[str, Any]:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "is_active": u.is_active,
            "is_platform_admin": u.is_platform_admin, "employee": emp,
            "roles": [{"id": ur.role.id, "key": ur.role.key, "name": ur.role.name} for ur in u.roles],
            "last_login_at": u.last_login_at, "locked": bool(u.locked_until), "failed_logins": u.failed_logins}


@router.get("/users")
def users(params: PageParams = Depends(), role: str | None = Query(None, max_length=40),
          active: bool | None = None, p: Principal = Depends(require("users.manage")), db: Session = Depends(get_db)) -> dict:
    stmt = scoped(User, p)
    f = search_filter(params.q, User.email, User.full_name)
    if f is not None:
        stmt = stmt.where(f)
    if role:
        stmt = stmt.where(User.id.in_(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                                      .where(Role.organization_id == p.org_id, Role.key == role)))
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))
    items, total = paginate(db, stmt, params, {"email": User.email, "name": User.full_name,
                                               "last_login": User.last_login_at}, User.full_name)
    emps = employee_brief(db, {u.employee_id for u in items})
    return {"items": [_user(u, emps.get(u.employee_id)) for u in items], "total": total, "page": params.page,
            "page_size": params.page_size}


class UserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=160)
    employee_id: int | None = None
    role_ids: list[int] = Field(min_length=1, max_length=7)
    password: str | None = Field(None, max_length=200)


def _roles_for(db: Session, p: Principal, ids: list[int]) -> list[Role]:
    out = []
    for rid in set(ids):
        r = get_or_404(db, Role, rid, p, "Role")
        if not _assignable(p, r):
            raise forbid(f"You can't assign the {r.name} role")
        out.append(r)
    return out


@router.post("/users", status_code=201)
def create_user(body: UserCreate, p: Principal = Depends(require("users.manage")), db: Session = Depends(get_db)) -> dict:
    email = body.email.strip().lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise conflict("That email already has an account")
    if body.employee_id is not None:
        get_or_404(db, Employee, body.employee_id, p, "Employee")
        if db.scalar(select(User.id).where(User.employee_id == body.employee_id)):
            raise conflict("That employee already has an account")
    temp = None
    if body.password:
        if probs := password_problems(body.password):
            raise bad("Password needs " + " and ".join(probs))
        pw = body.password
    else:
        temp = pw = secrets.token_urlsafe(12) + "1a"
    roles_ = _roles_for(db, p, body.role_ids)
    u = User(organization_id=p.org_id, email=email, full_name=body.full_name, password_hash=hash_password(pw),
             employee_id=body.employee_id)
    u.roles = [UserRole(role_id=r.id) for r in roles_]
    db.add(u)
    db.flush()
    audit(db, p, "create", "user", u.id, f"Created user {email} with roles {', '.join(r.name for r in roles_)}")
    db.commit()
    # a generated password is shown once, to the admin who created the account; it is never stored in clear
    return {"id": u.id, "temporary_password": temp}


class UserUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=160)
    role_ids: list[int] | None = Field(None, min_length=1, max_length=7)
    is_active: bool | None = None
    unlock: bool = False


@router.patch("/users/{uid}")
def update_user(uid: int, body: UserUpdate, p: Principal = Depends(require("users.manage")), db: Session = Depends(get_db)) -> dict:
    u = get_or_404(db, User, uid, p, "User")
    if u.is_platform_admin and not p.is_platform_admin:
        raise forbid("Platform administrators are managed by the platform owner")
    current = [ur.role for ur in u.roles]
    if any(not _assignable(p, r) for r in current) and not p.is_platform_admin:
        raise forbid("This user holds a role above yours")
    changes: dict[str, tuple[Any, Any]] = {}
    if body.full_name is not None and body.full_name != u.full_name:
        changes["full_name"] = (u.full_name, body.full_name)
        u.full_name = body.full_name
    if body.role_ids is not None:
        if uid == p.user_id:
            raise forbid("You can't change your own roles")
        roles_ = _roles_for(db, p, body.role_ids)
        before = sorted(r.key for r in current)
        u.roles = [UserRole(role_id=r.id) for r in roles_]
        changes["roles"] = (before, sorted(r.key for r in roles_))
    if body.is_active is not None and body.is_active != u.is_active:
        if uid == p.user_id:
            raise forbid("You can't deactivate your own account")
        changes["is_active"] = (u.is_active, body.is_active)
        u.is_active = body.is_active
        if not body.is_active:
            db.execute(delete(AuthSession).where(AuthSession.user_id == uid))  # sign out everywhere
    if body.unlock and (u.locked_until or u.failed_logins):
        changes["locked_until"] = (u.locked_until, None)
        u.locked_until, u.failed_logins = None, 0
    if changes:
        audit(db, p, "update", "user", u.id, f"Updated user {u.email}", changes)
    db.commit()
    return {"id": u.id}


@router.post("/users/{uid}/reset-password")
def reset_password(uid: int, p: Principal = Depends(require("users.manage")), db: Session = Depends(get_db)) -> dict:
    u = get_or_404(db, User, uid, p, "User")
    if u.is_platform_admin and not p.is_platform_admin:
        raise forbid("Platform administrators are managed by the platform owner")
    if any(not _assignable(p, ur.role) for ur in u.roles) and not p.is_platform_admin:
        raise forbid("This user holds a role above yours")
    temp = secrets.token_urlsafe(12) + "1a"
    u.password_hash, u.password_changed_at = hash_password(temp), None
    u.locked_until, u.failed_logins = None, 0
    db.execute(delete(AuthSession).where(AuthSession.user_id == uid))
    audit(db, p, "reset_password", "user", u.id, f"Reset password for {u.email}")
    db.commit()
    return {"temporary_password": temp}


# ------------------------------------------------------------------ approval workflows
class Step(BaseModel):
    approver: Literal["manager", "hr"]
    label: str = Field(min_length=2, max_length=60)
    min_days: float | None = Field(None, ge=0.5, le=60)


class WorkflowBody(BaseModel):
    steps: list[Step] = Field(min_length=1, max_length=4)
    is_active: bool = True


@router.get("/workflows")
def workflows(p: Principal = Depends(require("workflows.manage", "roles.read", any_of=True)), db: Session = Depends(get_db)) -> list[dict]:
    stored = {w.entity_type: w for w in db.scalars(scoped(ApprovalWorkflow, p))}
    out = []
    for et, default in domain.DEFAULT_WORKFLOWS.items():
        w = stored.get(et)
        out.append({"entity_type": et, "name": w.name if w else default["name"], "steps": w.steps if w else default["steps"],
                    "is_active": w.is_active if w else True, "customised": bool(w and w.steps != default["steps"]),
                    "default_steps": default["steps"]})
    return out


@router.put("/workflows/{entity_type}")
def update_workflow(entity_type: str, body: WorkflowBody, p: Principal = Depends(require("workflows.manage")),
                    db: Session = Depends(get_db)) -> dict:
    if entity_type not in domain.DEFAULT_WORKFLOWS:
        raise bad("Unknown workflow")
    steps = [s.model_dump(exclude_none=True) for s in body.steps]
    if steps[0].get("min_days"):
        raise bad("The first step must always apply")
    w = db.scalar(scoped(ApprovalWorkflow, p).where(ApprovalWorkflow.entity_type == entity_type))
    if w is None:
        w = ApprovalWorkflow(organization_id=p.org_id, entity_type=entity_type,
                             name=domain.DEFAULT_WORKFLOWS[entity_type]["name"], steps=[])
        db.add(w)
    before = w.steps
    w.steps, w.is_active = steps, body.is_active
    audit(db, p, "update", "workflow", entity_type, f"Changed the {w.name} workflow", {"steps": (before, steps)})
    db.commit()
    return {"ok": True, "note": "Applies to new requests. Requests already in progress keep the steps they started with."}


# ------------------------------------------------------------------ audit log
@router.get("/audit")
def audit_log(params: PageParams = Depends(), action: str | None = Query(None, max_length=40),
              entity_type: str | None = Query(None, max_length=40), user_id: int | None = None,
              p: Principal = Depends(require("audit.read")), db: Session = Depends(get_db)) -> dict:
    stmt = scoped(AuditLog, p)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    f = search_filter(params.q, AuditLog.summary, AuditLog.entity_id)
    if f is not None:
        stmt = stmt.where(f)
    items, total = paginate(db, stmt, params, {"created_at": AuditLog.created_at, "action": AuditLog.action},
                            AuditLog.created_at.desc())
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({a.user_id for a in items if a.user_id}))).all())
    facets = {"actions": sorted(db.scalars(select(AuditLog.action).where(AuditLog.organization_id == p.org_id).distinct())),
              "entity_types": sorted(db.scalars(select(AuditLog.entity_type).where(AuditLog.organization_id == p.org_id).distinct()))}
    return {"items": [{"id": a.id, "at": a.created_at, "user": names.get(a.user_id, "System"), "user_id": a.user_id,
                       "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id, "summary": a.summary,
                       "changes": a.changes, "ip": a.ip} for a in items],
            "total": total, "page": params.page, "page_size": params.page_size, "facets": facets}
