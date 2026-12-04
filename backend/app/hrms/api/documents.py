"""Document management: categories, access levels, versions, expiry, secure upload/download.

Files are stored under HR_STORAGE_DIR with random names; the original filename is metadata only.
Downloads go through this API (never a static path), are permission-checked and audited.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.hrms.common import (PageParams, apply_changes, audit, bad, employee_brief, forbid, get_or_404, paginate, scoped,
                             search_filter, today)
from app.hrms.db import PROJECT_ROOT, get_db
from app.hrms.models import Document, DocumentVersion, Employee, User
from app.hrms.rbac import Principal
from app.hrms.security import current_principal, require

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])
MAX_BYTES = int(os.environ.get("HR_MAX_UPLOAD_MB", "10")) * 1024 * 1024
ALLOWED = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
           ".txt": "text/plain", ".md": "text/markdown", ".csv": "text/csv",
           ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
           ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
MAGIC = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".docx": b"PK", ".xlsx": b"PK"}
CATEGORIES = {"policy": "Company policy", "contract": "Employment contract", "offer_letter": "Offer letter",
              "certificate": "Certificate", "id_proof": "ID proof", "payslip": "Payslip", "resume": "Resume",
              "form": "HR form", "letter": "HR letter", "other": "Other"}


def storage_dir() -> Path:
    d = Path(os.environ.get("HR_STORAGE_DIR", PROJECT_ROOT / "var" / "hr_storage"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def can_read_doc(p: Principal, d: Document) -> bool:
    if p.can("documents.manage"):
        return True
    if d.employee_id is not None:
        return p.is_self(d.employee_id)  # personal documents: the employee and HR only
    return {"everyone": True, "self": False, "managers": p.can_any("employee.read.team", "employee.read.org"),
            "hr": False, "finance": p.can("payroll.read")}.get(d.access_level, False)


def _clean_name(name: str) -> str:
    name = Path(name or "file").name
    return re.sub(r"[^A-Za-z0-9._ -]", "_", name)[:150] or "file"


async def read_upload(file: UploadFile) -> tuple[bytes, str, str]:
    fname = _clean_name(file.filename or "")
    ext = Path(fname).suffix.lower()
    if ext not in ALLOWED:
        raise bad(f"File type {ext or '(none)'} isn't allowed. Use PDF, Word, Excel, CSV, text or an image.")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise bad(f"Files can be at most {MAX_BYTES // (1024 * 1024)} MB")
    if not data:
        raise bad("The file is empty")
    if ext in MAGIC and not data.startswith(MAGIC[ext]):
        raise bad("The file's content doesn't match its extension")
    return data, fname, ALLOWED[ext]


def save_version(data: bytes, fname: str, ctype: str, version: int, user_id: int, note: str | None) -> DocumentVersion:
    key = secrets.token_hex(16)
    (storage_dir() / key).write_bytes(data)
    return DocumentVersion(version=version, storage_key=key, filename=fname, content_type=ctype, size_bytes=len(data),
                           sha256=hashlib.sha256(data).hexdigest(), uploaded_by_user_id=user_id, note=note)


def _row(d: Document, people: dict[int, dict], names: dict[int, str]) -> dict[str, Any]:
    v = d.versions[0] if d.versions else None
    t = today()
    return {"id": d.id, "title": d.title, "category": d.category, "category_label": CATEGORIES.get(d.category, d.category),
            "description": d.description, "employee": people.get(d.employee_id), "employee_id": d.employee_id,
            "access_level": d.access_level, "version": d.current_version, "expires_on": d.expires_on,
            "expiry_state": None if not d.expires_on else ("expired" if d.expires_on < t else
                                                            "expiring" if d.expires_on <= t + timedelta(days=30) else "valid"),
            "is_policy": d.is_policy, "filename": v.filename if v else None, "size_bytes": v.size_bytes if v else None,
            "content_type": v.content_type if v else None, "updated_at": d.updated_at,
            "uploaded_by": names.get(v.uploaded_by_user_id) if v else None, "is_sample": d.is_sample}


@router.get("")
def list_documents(category: str | None = None, employee_id: int | None = None,
                   view: Literal["all", "mine", "company", "expiring"] = "all", params: PageParams = Depends(),
                   p: Principal = Depends(require("documents.self")), db: Session = Depends(get_db)) -> dict:
    stmt = scoped(Document, p)
    if not p.can("documents.manage"):
        levels = ["everyone"] + (["managers"] if p.can_any("employee.read.team", "employee.read.org") else []) + \
                 (["finance"] if p.can("payroll.read") else [])
        stmt = stmt.where(or_(Document.employee_id == (p.employee_id or -1),
                              (Document.employee_id.is_(None)) & (Document.access_level.in_(levels))))
    if view == "mine":
        stmt = stmt.where(Document.employee_id == (p.employee_id or -1))
    elif view == "company":
        stmt = stmt.where(Document.employee_id.is_(None))
    elif view == "expiring":
        stmt = stmt.where(Document.expires_on.is_not(None), Document.expires_on <= today() + timedelta(days=30))
    if category:
        stmt = stmt.where(Document.category == category)
    if employee_id:
        stmt = stmt.where(Document.employee_id == employee_id)
    f = search_filter(params.q, Document.title, Document.description)
    if f is not None:
        stmt = stmt.where(f)
    items, total = paginate(db, stmt, params, {"title": Document.title, "updated": Document.updated_at,
                                                "expires": Document.expires_on}, Document.updated_at.desc())
    people = employee_brief(db, {d.employee_id for d in items})
    names = dict(db.execute(select(User.id, User.full_name).where(User.organization_id == p.org_id)).all())
    return {"items": [_row(d, people, names) for d in items], "total": total, "page": params.page,
            "page_size": params.page_size, "categories": CATEGORIES}


@router.get("/{doc_id}")
def get_document(doc_id: int, p: Principal = Depends(require("documents.self")), db: Session = Depends(get_db)) -> dict:
    d = get_or_404(db, Document, doc_id, p, "Document")
    if not can_read_doc(p, d):
        raise forbid()
    names = dict(db.execute(select(User.id, User.full_name).where(User.organization_id == p.org_id)).all())
    out = _row(d, employee_brief(db, {d.employee_id}), names)
    out["versions"] = [{"version": v.version, "filename": v.filename, "size_bytes": v.size_bytes, "uploaded_at": v.created_at,
                        "uploaded_by": names.get(v.uploaded_by_user_id), "note": v.note, "sha256": v.sha256[:12]}
                       for v in d.versions]
    out["can_manage"] = p.can("documents.manage")
    return out


@router.get("/{doc_id}/download")
def download(doc_id: int, version: int | None = None, inline: bool = False,
             p: Principal = Depends(require("documents.self")), db: Session = Depends(get_db)) -> Response:
    d = get_or_404(db, Document, doc_id, p, "Document")
    if not can_read_doc(p, d):
        raise forbid()
    v = next((x for x in d.versions if x.version == (version or d.current_version)), None)
    if v is None:
        raise bad("That version doesn't exist")
    path = storage_dir() / v.storage_key
    if not path.exists():
        raise bad("The stored file is missing")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != v.sha256:
        raise bad("The stored file failed its integrity check")
    audit(db, p, "download", "document", d.id, f"Downloaded {d.title} v{v.version}")
    db.commit()
    disp = "inline" if inline and v.content_type in ("application/pdf", "text/plain", "text/markdown", "image/png", "image/jpeg") else "attachment"
    return Response(data, media_type=v.content_type, headers={
        "Content-Disposition": f'{disp}; filename="{v.filename}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


@router.post("", status_code=201)
async def upload(file: UploadFile = File(...), title: str = Form(..., min_length=2, max_length=200),
                 category: str = Form("other"), access_level: str = Form("hr"), employee_id: int | None = Form(None),
                 description: str | None = Form(None, max_length=1000), expires_on: date | None = Form(None),
                 is_policy: bool = Form(False), p: Principal = Depends(require("documents.self")),
                 db: Session = Depends(get_db)) -> dict:
    if category not in CATEGORIES:
        raise bad("Unknown category")
    if access_level not in ("everyone", "self", "managers", "hr", "finance"):
        raise bad("Unknown access level")
    manage = p.can("documents.manage")
    if not manage:
        # employees may upload their own documents (certificates, ID proofs) only
        if employee_id not in (None, p.employee_id) or p.employee_id is None:
            raise forbid("You can only upload your own documents")
        employee_id, access_level, is_policy = p.employee_id, "self", False
        if category not in ("certificate", "id_proof", "other", "form"):
            raise forbid("Employees can upload certificates, ID proofs and forms")
    if employee_id:
        get_or_404(db, Employee, employee_id, p, "Employee")
    data, fname, ctype = await read_upload(file)
    d = Document(organization_id=p.org_id, title=title, category=category, description=description, employee_id=employee_id,
                 access_level="self" if employee_id else access_level, expires_on=expires_on,
                 is_policy=is_policy or category == "policy", created_by_user_id=p.user_id)
    d.versions = [save_version(data, fname, ctype, 1, p.user_id, "Initial version")]
    db.add(d)
    db.flush()
    audit(db, p, "upload", "document", d.id, f"Uploaded {title} ({fname}, {len(data)} bytes)")
    db.commit()
    return {"id": d.id}


@router.post("/{doc_id}/versions", status_code=201)
async def new_version(doc_id: int, file: UploadFile = File(...), note: str | None = Form(None, max_length=300),
                      p: Principal = Depends(require("documents.manage")), db: Session = Depends(get_db)) -> dict:
    d = get_or_404(db, Document, doc_id, p, "Document")
    data, fname, ctype = await read_upload(file)
    d.current_version += 1
    d.versions.append(save_version(data, fname, ctype, d.current_version, p.user_id, note))
    audit(db, p, "upload", "document", d.id, f"Uploaded version {d.current_version} of {d.title}")
    db.commit()
    return {"version": d.current_version}


class DocUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    description: str | None = Field(None, max_length=1000)
    category: str | None = None
    access_level: Literal["everyone", "self", "managers", "hr", "finance"] | None = None
    expires_on: date | None = None


@router.patch("/{doc_id}")
def update_doc(doc_id: int, body: DocUpdate, p: Principal = Depends(require("documents.manage")), db: Session = Depends(get_db)) -> dict:
    d = get_or_404(db, Document, doc_id, p, "Document")
    if body.category and body.category not in CATEGORIES:
        raise bad("Unknown category")
    ch = apply_changes(d, body.model_dump(exclude_unset=True))
    audit(db, p, "update", "document", d.id, f"Updated {d.title}", ch)
    db.commit()
    return {"ok": True}


@router.delete("/{doc_id}")
def delete_doc(doc_id: int, p: Principal = Depends(require("documents.manage")), db: Session = Depends(get_db)) -> dict:
    d = get_or_404(db, Document, doc_id, p, "Document")
    keys = [v.storage_key for v in d.versions]
    title = d.title
    db.delete(d)
    audit(db, p, "delete", "document", doc_id, f"Deleted {title} and {len(keys)} version(s)")
    db.commit()
    for k in keys:
        (storage_dir() / k).unlink(missing_ok=True)
    return {"ok": True}
