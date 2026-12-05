"""Sign-in, sign-out, the current user and organisation switching (platform admins)."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.hrms.common import audit, employee_brief
from app.hrms.db import get_db, utcnow
from app.hrms.models import AuthSession, Organization, User
from app.hrms.rbac import ROLE_INFO, Principal
from app.hrms.security import (authenticate, build_principal, clear_session_cookies, create_session, current_principal,
                               hash_password, password_problems, set_session_cookies, verify_password)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

# simple in-process rate limit: 10 attempts per IP per minute
_attempts: dict[str, deque[float]] = defaultdict(deque)


def _rate_limit(ip: str) -> None:
    q, now = _attempts[ip], time.monotonic()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= 10:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-in attempts. Wait a minute and try again.")
    q.append(now)


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


NAV = [  # key, label, permission(s) that show it
    ("dashboard", "Dashboard", None),
    ("assistant", "HR Assistant", ("ai.use",)),
    ("employees", "Employees", ("directory.read",)),
    ("expertise", "Find expertise", ("directory.read",)),
    ("recruitment", "Recruitment", ("recruitment.read", "recruitment.interview")),
    ("onboarding", "Onboarding", ("onboarding.read", "exit.self")),
    ("attendance", "Attendance", ("attendance.self",)),
    ("leave", "Leave Management", ("leave.self",)),
    ("payroll", "Payroll", ("payroll.read", "payslip.self")),
    ("performance", "Performance", ("performance.self",)),
    ("learning", "Learning", ("learning.self",)),
    ("documents", "Documents", ("documents.self",)),
    ("announcements", "Announcements", ("announcements.read",)),
    ("reports", "Reports & Analytics", ("reports.read",)),
    ("forecast", "Predictive analytics", ("reports.read",)),
    ("neuroroute", "NeuroRoute live", ("ai.console",)),
    ("showcase", "NeuroRoute showcase", ("ai.console",)),
    ("ai", "AI Intelligence", ("ai.console",)),
    ("settings", "Settings", ("org.manage", "users.manage", "roles.read", "audit.read")),
]


def me_payload(db: Session, p: Principal) -> dict:
    org = db.get(Organization, p.org_id)
    emp = employee_brief(db, {p.employee_id}).get(p.employee_id) if p.employee_id else None
    nav = [{"key": k, "label": l} for k, l, perms in NAV if perms is None or p.can_any(*perms)]
    primary = next((r for r in ("super_admin", "company_admin", "hr_admin", "finance_manager", "hr_executive", "manager",
                                "employee") if r in p.roles), "employee")
    return {
        "user": {"id": p.user_id, "email": p.email, "name": p.name},
        "employee": emp,
        "organization": {"id": org.id, "name": org.name, "slug": org.slug, "currency": org.currency, "is_sample": org.is_sample},
        "roles": [{"key": r, "name": ROLE_INFO[r][0]} for r in p.roles if r in ROLE_INFO],
        "primary_role": primary,
        "permissions": sorted(p.permissions),
        "team_size": len(p.team_ids),
        "nav": nav,
        "is_platform_admin": p.is_platform_admin,
    }


DEMO_ACCOUNTS = [
    ("superadmin@spectov.example", "Super Admin", "Platform owner, every organisation"),
    ("admin@spectov.example", "Company Admin", "Arjun Mehta, CEO"),
    ("hr.admin@spectov.example", "HR Admin", "Tara Sharma, sees salary and personal data"),
    ("hr.exec@spectov.example", "HR Executive", "Day-to-day HR, no salary access"),
    ("manager@spectov.example", "Department Manager", "Vihaan Iyer, Engineering"),
    ("finance@spectov.example", "Finance Manager", "Approves payroll"),
    ("payroll@spectov.example", "Payroll Manager", "Prepares payroll"),
    ("employee@spectov.example", "Employee", "Meera Rao, developer"),
    ("admin@northwind.example", "Company Admin (2nd org)", "Northwind Labs, for isolation checks"),
]


@router.get("/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)) -> dict:
    """Sign-in helpers for the demo. Off when HR_SHOW_DEMO_ACCOUNTS=false or when no sample organisation exists.
    The password is only shown while it is still the published default."""
    import os
    if os.environ.get("HR_SHOW_DEMO_ACCOUNTS", "true").lower() == "false" or not db.scalar(
            select(Organization.id).where(Organization.is_sample.is_(True)).limit(1)):
        return {"enabled": False, "accounts": []}
    custom = bool(os.environ.get("HR_DEMO_PASSWORD"))
    return {"enabled": True, "password": None if custom else "SpectoV-demo-2026",
            "password_note": "Set by HR_DEMO_PASSWORD on this server" if custom else "Default demo password",
            "accounts": [{"email": e, "role": r, "who": w} for e, r, w in DEMO_ACCOUNTS]}


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    ip = request.client.host if request.client else "?"
    _rate_limit(ip)
    user = authenticate(db, body.email, body.password)
    token, s = create_session(db, user, request)
    p = build_principal(db, user, user.organization_id, session_id=s.id, ip=ip)
    audit(db, p, "login", "user", user.id, f"{user.email} signed in")
    db.commit()
    set_session_cookies(response, token, s.csrf_token)
    return {**me_payload(db, p), "csrf_token": s.csrf_token}


@router.post("/logout")
def logout(request: Request, response: Response, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    s = db.get(AuthSession, p.session_id)
    if s:
        s.revoked_at = utcnow()
    audit(db, p, "logout", "user", p.user_id, f"{p.email} signed out")
    db.commit()
    clear_session_cookies(response)
    return {"ok": True}


@router.get("/me")
def me(request: Request, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    s = db.get(AuthSession, p.session_id)
    return {**me_payload(db, p), "csrf_token": s.csrf_token if s else None}


class PasswordBody(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


@router.post("/change-password")
def change_password(body: PasswordBody, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user = db.get(User, p.user_id)
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The current password is incorrect")
    if problems := password_problems(body.new_password):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"The new password needs {' and '.join(problems)}")
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = utcnow()
    # sign out every other session
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != p.session_id,
                                                  AuthSession.revoked_at.is_(None))).all():
        s.revoked_at = utcnow()
    audit(db, p, "update", "user", user.id, "Changed own password")
    db.commit()
    return {"ok": True}


@router.get("/organizations")
def organizations(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> list[dict]:
    if not p.is_platform_admin:
        org = db.get(Organization, p.org_id)
        return [{"id": org.id, "name": org.name, "slug": org.slug}]
    return [{"id": o.id, "name": o.name, "slug": o.slug} for o in db.scalars(select(Organization).order_by(Organization.id))]


class SwitchBody(BaseModel):
    organization_id: int


@router.post("/switch-organization")
def switch_org(body: SwitchBody, p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    if not p.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only platform administrators can switch organisations")
    if db.get(Organization, body.organization_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found")
    s = db.get(AuthSession, p.session_id)
    s.organization_id = body.organization_id
    audit(db, p, "switch_org", "organization", body.organization_id, "Switched active organisation",
          org_id=body.organization_id)
    db.commit()
    user = db.get(User, p.user_id)
    return me_payload(db, build_principal(db, user, body.organization_id, session_id=s.id))
