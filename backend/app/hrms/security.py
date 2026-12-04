"""Passwords, sessions and request authentication for the HR system.

- Passwords: Argon2id (argon2-cffi defaults), rehashed when parameters change.
- Sessions: random 256-bit token in an httpOnly, SameSite=Strict cookie; only its SHA-256 is
  stored. Idle timeout and absolute lifetime; revoked on logout.
- CSRF: double-submit token. A readable cookie holds the session's CSRF token and every
  unsafe request must echo it in the X-CSRF-Token header.
- Lockout: 5 failed logins lock the account for 15 minutes.
"""
from __future__ import annotations

import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.hrms.db import get_db, utcnow
from app.hrms.models import AuthSession, Employee, User
from app.hrms.rbac import ROLE_PERMISSIONS, Principal

SESSION_COOKIE = "shr_session"
CSRF_COOKIE = "shr_csrf"
CSRF_HEADER = "x-csrf-token"
IDLE_MINUTES = int(os.environ.get("HR_SESSION_IDLE_MINUTES", "120"))
ABSOLUTE_HOURS = int(os.environ.get("HR_SESSION_HOURS", "12"))
MAX_FAILED = 5
LOCK_MINUTES = 15
SECURE_COOKIES = os.environ.get("HR_SECURE_COOKIES", "false").lower() == "true"

_hasher = PasswordHasher()
# a valid hash to compare against when the email is unknown, so timing doesn't reveal accounts
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def verify_password(hash_: str, pw: str) -> bool:
    try:
        return _hasher.verify(hash_, pw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_problems(pw: str) -> list[str]:
    out = []
    if len(pw) < 10:
        out.append("at least 10 characters")
    if not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        out.append("letters and numbers")
    return out


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:  # SQLite returns naive datetimes
        return dt.replace(tzinfo=timezone.utc)
    return dt


def authenticate(db: Session, email: str, password: str) -> User:
    """Returns the user or raises 401/423. Generic message so accounts can't be enumerated."""
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        verify_password(_DUMMY_HASH, password)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect")
    now = utcnow()
    if user.locked_until and _aware(user.locked_until) > now:
        raise HTTPException(status.HTTP_423_LOCKED, "Too many failed attempts. Try again in a few minutes.")
    if not verify_password(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is deactivated")
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    return user


def create_session(db: Session, user: User, request: Request) -> tuple[str, AuthSession]:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    s = AuthSession(token_hash=_sha(token), user_id=user.id, organization_id=user.organization_id,
                    csrf_token=secrets.token_urlsafe(24), expires_at=now + timedelta(hours=ABSOLUTE_HOURS),
                    last_seen_at=now, ip=_client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:300])
    db.add(s)
    db.flush()
    return token, s


def set_session_cookies(response, token: str, csrf: str) -> None:
    max_age = ABSOLUTE_HOURS * 3600
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, samesite="strict",
                        secure=SECURE_COOKIES, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=max_age, httponly=False, samesite="strict",
                        secure=SECURE_COOKIES, path="/")


def clear_session_cookies(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def team_ids(db: Session, org_id: int, manager_employee_id: int) -> set[int]:
    """Direct and indirect reports (breadth-first over manager_id)."""
    rows = db.execute(select(Employee.id, Employee.manager_id).where(Employee.organization_id == org_id,
                                                                    Employee.status != "exited")).all()
    by_mgr: dict[int, list[int]] = {}
    for eid, mid in rows:
        if mid is not None:
            by_mgr.setdefault(mid, []).append(eid)
    out: set[int] = set()
    frontier = [manager_employee_id]
    while frontier:
        nxt = []
        for m in frontier:
            for e in by_mgr.get(m, []):
                if e not in out and e != manager_employee_id:
                    out.add(e)
                    nxt.append(e)
        frontier = nxt
    return out


def build_principal(db: Session, user: User, org_id: int, session_id: int | None = None, ip: str | None = None) -> Principal:
    roles = [ur.role.key for ur in user.roles if ur.role.organization_id == org_id or user.is_platform_admin]
    if user.is_platform_admin and "super_admin" not in roles:
        roles.append("super_admin")
    perms: set[str] = set()
    for ur in user.roles:
        if ur.role.organization_id == org_id:
            perms |= {rp.permission_code for rp in ur.role.permissions}
    if user.is_platform_admin:
        perms |= ROLE_PERMISSIONS["super_admin"]
    emp_id = user.employee_id if user.organization_id == org_id else None
    team = team_ids(db, org_id, emp_id) if emp_id and any(p.endswith(".team") for p in perms) else set()
    return Principal(user_id=user.id, org_id=org_id, email=user.email, name=user.full_name, roles=roles,
                     permissions=perms, employee_id=emp_id, team_ids=team, is_platform_admin=user.is_platform_admin,
                     session_id=session_id, ip=ip)


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
    s = db.scalar(select(AuthSession).where(AuthSession.token_hash == _sha(token)))
    now = utcnow()
    if (s is None or s.revoked_at is not None or _aware(s.expires_at) <= now
            or _aware(s.last_seen_at) + timedelta(minutes=IDLE_MINUTES) <= now):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Sign in again.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get(CSRF_HEADER, "")
        if not secrets.compare_digest(sent, s.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token")
    user = db.get(User, s.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
    if (now - _aware(s.last_seen_at)).total_seconds() > 60:
        s.last_seen_at = now
        db.commit()
    p = build_principal(db, user, s.organization_id, session_id=s.id, ip=_client_ip(request))
    request.state.principal = p
    return p


def require(*perms: str, any_of: bool = False):
    """Dependency factory: the principal must hold every listed permission (or any, with any_of)."""
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        ok = p.can_any(*perms) if any_of else all(p.can(x) for x in perms)
        if not ok:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You don't have permission to do this")
        return p
    return dep


def engine_guard(request: Request, db: Session = Depends(get_db)) -> None:
    """Protects the NeuroRoute engine endpoints (traces, metrics, benchmarks, ad-hoc queries).
    They are platform-level, so only people who may open AI Intelligence can use them.
    HR_PROTECT_ENGINE=false turns this off (engine-only development and the engine's own test suite)."""
    if os.environ.get("HR_PROTECT_ENGINE", "true").lower() == "false":
        return
    p = current_principal(request, db)
    if not p.can("ai.console"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only administrators can open the AI engine console")


def engine_platform_guard(request: Request, db: Session = Depends(get_db)) -> None:
    """Engine traces, metrics and ad-hoc queries span every organisation on the platform, so only platform
    administrators (Super Admin) may use them. Company admins see their own organisation's AI activity
    through /api/v1/ai/console."""
    if os.environ.get("HR_PROTECT_ENGINE", "true").lower() == "false":
        return
    p = current_principal(request, db)
    if not p.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Engine traces span all organisations; only the platform administrator can open them")
