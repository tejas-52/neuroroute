"""Document loaders for TXT, MD, CSV, PDF and DOCX. PDF/DOCX need optional packages."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from pydantic import BaseModel


class Document(BaseModel):
    doc_id: str
    title: str
    text: str
    data_status: str = "UNKNOWN"
    source: str = ""
    collection: str = "kb"
    # department knowledge bases: who may read it, and which section of the document this chunk is
    department: str = ""
    access: str = "all"
    section: str = ""


def load_file(path: Path, data_status: str = "UNKNOWN") -> list[Document]:
    ext = path.suffix.lower()
    if ext in (".txt", ".md"):
        return [Document(doc_id=path.stem, title=path.stem, text=path.read_text(encoding="utf-8"), data_status=data_status, source=str(path))]
    if ext == ".csv":
        with path.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        return [Document(doc_id=r.get("record_id") or f"{path.stem}-{i}", title=path.stem,
                         text="; ".join(f"{k}: {v}" for k, v in r.items() if v), data_status=r.get("data_status", data_status),
                         source=str(path)) for i, r in enumerate(rows)]
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("PDF loading needs `pip install pypdf`") from e
        text = "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)
        return [Document(doc_id=path.stem, title=path.stem, text=text, data_status=data_status, source=str(path))]
    if ext == ".docx":
        try:
            import docx
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("DOCX loading needs `pip install python-docx`") from e
        text = "\n".join(p.text for p in docx.Document(str(path)).paragraphs)
        return [Document(doc_id=path.stem, title=path.stem, text=text, data_status=data_status, source=str(path))]
    raise ValueError(f"unsupported file type: {ext}")


def load_kb_chunks(path: Path) -> list[Document]:
    """The SpectoV pre-split chunks (each keeps document_id and data_status)."""
    docs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            c = json.loads(line)
            docs.append(Document(doc_id=c["chunk_id"], title=c.get("title") or c["document_id"], text=c["text"],
                                 data_status=c["data_status"], source=c["document_id"]))
    return docs


def load_tickets(path: Path) -> list[Document]:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [Document(doc_id=r["ticket_id"], title=f"Support ticket {r['ticket_id']}: {r['subject']}",
                     text=(f"Support ticket {r['ticket_id']} ({r['created_at'][:10]}, {r['category']}, {r['priority']}, "
                           f"{r['status']}, sentiment {r['sentiment']}): {r['subject']}. {r['description']}"),
                     data_status=r["data_status"], source=r["ticket_id"], collection="tickets") for r in rows]
