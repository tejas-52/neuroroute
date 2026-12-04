"""Department knowledge-base ingestion: parse, chunk, register.

Each source document is a Markdown file with YAML-style front matter (document_id, title,
access, version, effective_date, owner, data_status). Uploaded PDF, DOCX and TXT files go
through the same path, with their metadata supplied by the uploader.

Chunking is section-aware: the document is split on `##` headings, so a chunk never mixes
two policy sections. Long sections are split again on paragraph and line boundaries with a
size cap and a small overlap. Every chunk carries the document title and section heading in
its text, so a chunk read on its own still says where it came from.
"""
from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.rag.loaders import Document

MAX_CHARS = 850
OVERLAP = 120
_BANNER_RE = re.compile(r"^>\s*\*\*SYNTHETIC DOCUMENT\.\*\*.*$", re.M)


class DocRecord(BaseModel):
    """One document in a department's registry (what the document library shows)."""
    document_id: str
    title: str
    department: str
    access: str
    version: str = "1.0"
    effective_date: str | None = None
    owner: str | None = None
    document_type: str | None = None
    data_status: str = "MOCK_SYNTHETIC"
    source: str = "seed"  # seed | upload
    filename: str | None = None
    chunks: int = 0
    sections: list[str] = Field(default_factory=list)
    uploaded_by: str | None = None
    uploaded_at: str | None = None


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Split `---\\nkey: value\\n---\\nbody`. Returns ({}, text) when there is no front matter."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, text[m.end():]


def _split_long(text: str, limit: int = MAX_CHARS, overlap: int = OVERLAP) -> list[str]:
    """Split on paragraph, then line boundaries; carry the tail of the previous piece as overlap."""
    if len(text) <= limit:
        return [text]
    units = [u for u in re.split(r"\n\s*\n|\n(?=[-*] |\d+\. )", text) if u.strip()]
    pieces: list[str] = []
    cur = ""
    for u in units:
        u = u.strip()
        while len(u) > limit:  # a single very long paragraph: hard split on sentence ends
            cut = u.rfind(". ", 0, limit)
            cut = cut + 1 if cut > limit // 2 else limit
            units_head, u = u[:cut], u[cut:].strip()
            if cur:
                pieces.append(cur)
                cur = ""
            pieces.append(units_head)
        if cur and len(cur) + len(u) + 1 > limit:
            pieces.append(cur)
            tail = cur[-overlap:]
            tail = tail[tail.find(" ") + 1:] if " " in tail else tail
            cur = f"…{tail}\n{u}"
        else:
            cur = f"{cur}\n{u}" if cur else u
    if cur:
        pieces.append(cur)
    return pieces


def linearise_tables(text: str) -> str:
    """Markdown tables -> one self-describing line per row ("P2 — First response: 2 business hours; ...").
    A table row on its own ("| P2 | 2 business hours |") means nothing to a retriever or a reader
    once the header row is in another chunk or out of view."""
    out, header = [], None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            cells = [c.strip().strip("*") for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            if header is None:
                header = cells
                continue
            first, rest = cells[0], cells[1:]
            pairs = "; ".join(f"{h}: {v}" for h, v in zip(header[1:], rest) if v)
            out.append(f"- {header[0]} {first} — {pairs}" if pairs else f"- {first}")
        else:
            header = None
            out.append(line)
    return "\n".join(out)


def chunk_markdown(doc_id: str, title: str, body: str) -> list[tuple[str, str]]:
    """Return [(section heading, chunk text)], split on `##` headings."""
    body = linearise_tables(_BANNER_RE.sub("", body))
    body = re.sub(r"^#\s+.*$", "", body, count=1, flags=re.M)  # the title line is in every chunk already
    parts = re.split(r"^##\s+(.*)$", body, flags=re.M)
    sections: list[tuple[str, str]] = []
    intro = parts[0].strip()
    if intro:
        sections.append(("Overview", intro))
    for i in range(1, len(parts), 2):
        heading, text = parts[i].strip(), parts[i + 1].strip()
        if text:
            sections.append((heading, text))
    out = []
    for heading, text in sections:
        for piece in _split_long(text):
            out.append((heading, f"{title} ({doc_id}) — {heading}\n{piece}"))
    return out


def to_chunks(meta: dict[str, Any], body: str, collection: str) -> tuple[DocRecord, list[Document]]:
    doc_id = meta["document_id"]
    title = meta.get("title") or doc_id
    rec = DocRecord(
        document_id=doc_id, title=title, department=meta.get("department", collection), access=meta.get("access", "all"),
        version=str(meta.get("version", "1.0")), effective_date=meta.get("effective_date"), owner=meta.get("owner"),
        document_type=meta.get("document_type"), data_status=meta.get("data_status", "UNKNOWN"),
        source=meta.get("source", "seed"), filename=meta.get("filename"), uploaded_by=meta.get("uploaded_by"),
        uploaded_at=meta.get("uploaded_at"),
    )
    docs = []
    for n, (heading, text) in enumerate(chunk_markdown(doc_id, title, body), start=1):
        docs.append(Document(doc_id=f"{doc_id}-C{n:02d}", title=title, text=text, data_status=rec.data_status,
                             source=doc_id, collection=collection, department=rec.department, access=rec.access,
                             section=heading))
        if heading not in rec.sections:
            rec.sections.append(heading)
    rec.chunks = len(docs)
    return rec, docs


def load_markdown_dir(folder: Path, collection: str) -> tuple[list[DocRecord], list[Document]]:
    records, chunks = [], []
    for path in sorted(folder.glob("*.md")):
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        if "document_id" not in meta:
            meta["document_id"] = path.stem
        meta.setdefault("filename", path.name)
        rec, docs = to_chunks(meta, body, collection)
        records.append(rec)
        chunks += docs
    return records, chunks


# ---------------------------------------------------------------- uploads
ALLOWED_UPLOADS = {".md", ".txt", ".pdf", ".docx"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_UPLOADS:
        raise ValueError(f"unsupported file type {ext or '(none)'}; use one of {sorted(ALLOWED_UPLOADS)}")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("file is larger than 5 MB")
    if ext in (".md", ".txt"):
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as e:
            raise ValueError("text files must be UTF-8") from e
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise ValueError("PDF upload needs the optional package pypdf (pip install pypdf)") from e
        return "\n\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    try:
        import docx
    except ImportError as e:
        raise ValueError("DOCX upload needs the optional package python-docx (pip install python-docx)") from e
    d = docx.Document(io.BytesIO(data))
    lines = []
    for p in d.paragraphs:
        style = (p.style.name or "").lower() if p.style is not None else ""
        lines.append(f"## {p.text}" if style.startswith("heading") and p.text.strip() else p.text)
    return "\n".join(lines)


def text_to_markdown(text: str) -> str:
    """Plain text from PDF/TXT has no `##` headings: treat short title-like lines as headings."""
    if re.search(r"^##\s", text, re.M):
        return text
    out = []
    for line in text.splitlines():
        s = line.strip()
        if 3 <= len(s) <= 70 and not s.endswith((".", ",", ";", ":")) and (s.istitle() or s.isupper()) \
                and len(s.split()) <= 9:
            out.append(f"## {s.title() if s.isupper() else s}")
        else:
            out.append(line)
    return "\n".join(out)


def build_upload(*, document_id: str, title: str, department: str, access: str, filename: str, text: str,
                 uploaded_by: str, collection: str, data_status: str = "USER_UPLOADED") -> tuple[str, DocRecord, list[Document]]:
    """Return (markdown file content with front matter, registry record, chunks)."""
    meta: dict[str, Any] = {
        "document_id": document_id, "title": title, "document_type": "Uploaded document", "data_status": data_status,
        "department": department, "access": access, "version": "1.0", "effective_date": date.today().isoformat(),
        "owner": uploaded_by, "source": "upload", "filename": filename, "uploaded_by": uploaded_by,
        "uploaded_at": date.today().isoformat(),
    }
    body = f"# {title}\n\n" + text_to_markdown(text).strip() + "\n"
    rec, docs = to_chunks(meta, body, collection)
    if not docs:
        raise ValueError("no text could be extracted from the file")
    front = "---\n" + "\n".join(f"{k}: {v}" for k, v in meta.items()) + "\n---\n\n"
    return front + body, rec, docs
