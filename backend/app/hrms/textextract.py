"""Plain text from uploaded files (PDF, Word, text), and rule-based field extraction from CVs and certificates.

Everything here is deterministic: regular expressions and a skill vocabulary, with the matching snippet kept
next to each value so a person can check it. Nothing is saved until a person confirms it."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime
from typing import Any


def extract_text(data: bytes, content_type: str) -> str:
    """Best-effort text. Returns '' when the file has no extractable text (for example a scanned image)."""
    try:
        if content_type.startswith("text/"):
            return data.decode("utf-8", "replace")
        if content_type == "application/pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            return "\n".join((page.extract_text() or "") for page in reader.pages[:30])
        if content_type.endswith("wordprocessingml.document"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            xml = re.sub(r"</w:p>", "\n", xml)
            return re.sub(r"<[^>]+>", "", xml)
    except Exception:  # noqa: BLE001 - a malformed file just yields no text
        return ""
    return ""


def _snip(text: str, m: re.Match, pad: int = 40) -> str:
    a, b = max(0, m.start() - pad), min(len(text), m.end() + pad)
    return re.sub(r"\s+", " ", text[a:b]).strip()


def skill_pattern(skill: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(skill.strip()) + r"(?![A-Za-z0-9])", re.I)


def find_skills(text: str, vocabulary: set[str]) -> list[str]:
    found = [s for s in vocabulary if s.strip() and skill_pattern(s).search(text)]
    return sorted(set(found), key=str.lower)


DEGREES = [r"\bPh\.?D", r"\bM\.?Tech", r"\bB\.?Tech", r"\bM\.?E\b", r"\bB\.?E\b", r"\bMBA", r"\bM\.?Sc", r"\bB\.?Sc", r"\bMCA", r"\bBCA", r"\bB\.?Com",
           r"\bM\.?Com", r"\bB\.?Des", r"\bM\.?Des", r"\bB\.?A\b", r"\bM\.?A\b", r"Bachelor(?:'s)? (?:of|in) [A-Z][\w ]+", r"Master(?:'s)? (?:of|in) [A-Z][\w ]+",
           r"Diploma in [A-Z][\w ]+"]


def parse_cv(text: str, vocabulary: set[str]) -> dict[str, Any]:
    """Fields a recruiter would otherwise type in, each with the text it came from."""
    out: dict[str, Any] = {}
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if lines and len(lines[0].split()) <= 5 and not re.search(r"[@\d]", lines[0]):
        out["full_name"] = {"value": lines[0], "source": lines[0]}
    if m := re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text):
        out["email"] = {"value": m.group(0).lower(), "source": _snip(text, m)}
    if m := re.search(r"(?<!\d)(\+?\d[\d\s-]{8,14}\d)(?!\d)", text):
        out["phone"] = {"value": re.sub(r"\s+", " ", m.group(1)), "source": _snip(text, m)}
    if m := re.search(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years|yrs)", text, re.I):
        out["experience_years"] = {"value": float(m.group(1)), "source": _snip(text, m)}
    if m := re.search(r"(?:Experience|Currently|Working)\s*:?\s*([A-Z][\w&.,' -]{1,60}?)\s+(?:—|-|–|at|,)\s+([A-Z][\w&/ -]{2,60}?)(?:\.|\n|$)", text):
        a, b = m.group(1).strip(), m.group(2).strip()
        company, title = (b, a) if re.search(r"engineer|developer|manager|analyst|designer|lead|executive|scientist", a, re.I) else (a, b)
        out["current_company"] = {"value": company, "source": _snip(text, m)}
        out["current_title"] = {"value": title, "source": _snip(text, m)}
    if m := re.search(r"(?:Location|Based in|City)\s*:?\s*([A-Z][A-Za-z ]{2,40})", text):
        out["location"] = {"value": m.group(1).strip(), "source": _snip(text, m)}
    edu = []
    for pat in DEGREES:
        for m in re.finditer(pat, text):
            edu.append(m.group(0).strip())
    if edu:
        out["education"] = {"value": sorted(set(edu)), "source": ", ".join(sorted(set(edu)))}
    skills = find_skills(text, vocabulary)
    if skills:
        out["skills"] = {"value": skills, "source": "Matched against the organisation's skill list"}
    certs = [l for l in lines if re.search(r"certif|certified", l, re.I)][:6]
    if certs:
        out["certifications"] = {"value": certs, "source": "Lines mentioning certification"}
    return out


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
_DATE_RE = re.compile(rf"(\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{4}}|\d{{1,2}}\s+(?:{_MONTHS})\.?,?\s+\d{{4}}|(?:{_MONTHS})\.?\s+\d{{1,2}},?\s+\d{{4}}|(?:{_MONTHS})\.?\s+\d{{4}})", re.I)


def parse_date(s: str) -> date | None:
    s = s.strip().replace(",", "").replace(".", " ").replace("Sept", "Sep")
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %m %Y", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%B %Y", "%b %Y"):
        try:
            return datetime.strptime(re.sub(r"\s+", " ", s), fmt).date()
        except ValueError:
            continue
    return None


def parse_certificate(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    flat = re.sub(r"[ \t]+", " ", text)
    m = (re.search(r"has (?:successfully )?(?:completed|passed|earned|achieved)\s+(?:the\s+)?(.{4,120}?)(?:\n|\.(?:\s|$)|$)", flat, re.I)
         or re.search(r"(?:is awarded|awarded the|certif(?:y|ies) that)\s+(?:the\s+)?(.{4,120}?)(?:\n|\.(?:\s|$)|$)", flat, re.I))
    if m:
        out["name"] = {"value": m.group(1).strip(" :"), "source": _snip(flat, m)}
    elif m := re.search(r"^(.{4,80}(?:Certifi\w+|Certificate)[^\n]{0,60})$", flat, re.I | re.M):
        out["name"] = {"value": m.group(1).strip(), "source": m.group(1).strip()}
    if m := re.search(r"(?:issued by|issuer|from|by)\s*:?\s*([A-Z][\w&.,' -]{2,60}?)(?:\n|\.|,| on |$)", flat):
        out["issuer"] = {"value": m.group(1).strip(), "source": _snip(flat, m)}
    for key, pat in (("issued_on", r"(?:issued(?: by [^\n]{1,60}?)?|issue date|date of issue|awarded on|completed on|date)\s*:?\s*(?:on\s+)?"),
                     ("expires_on", r"(?:expires|expiry|expiration|valid until|valid till|valid through)\s*(?:date|on)?\s*:?\s*")):
        if m := re.search(pat + _DATE_RE.pattern, flat, re.I):
            d = parse_date(m.group(1))
            if d:
                out[key] = {"value": d.isoformat(), "source": _snip(flat, m)}
    if m := re.search(r"(?:credential|certificate|licen[cs]e)\s*(?:id|no\.?|number)\s*:?\s*([A-Z0-9-]{4,40})", flat, re.I):
        out["credential_id"] = {"value": m.group(1), "source": _snip(flat, m)}
    return out
