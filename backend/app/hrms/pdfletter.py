"""Render a generated HR letter (the small Markdown subset the letter templates produce) as an A4 PDF.

Supported: "# " title, "## " section heading, "- " bullets, "> " notice box, blank lines, and **bold** inside a line.
Everything else is printed as written, so signature lines like "______" stay as lines.

A Unicode TrueType font is used when one is found (DejaVu on Linux/Docker, Segoe UI or Arial on Windows, or the
paths in NR_PDF_FONT / NR_PDF_FONT_BOLD). Without one the built-in Helvetica is used and characters it cannot
show (dashes, curly quotes, the rupee sign) are replaced with plain equivalents.
"""
from __future__ import annotations

import os
import re
from app.hrms.common import today
from pathlib import Path

from fpdf import FPDF

_FONT_PAIRS = [
    (os.environ.get("NR_PDF_FONT", ""), os.environ.get("NR_PDF_FONT_BOLD", "")),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
]
_PLAIN = {"—": "-", "–": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "•": "-", "·": "-", "₹": "Rs. ", "…": "...", "\u00a0": " "}

INK = (17, 24, 39)
MUTED = (100, 110, 125)
ACCENT = (44, 107, 232)
DRAFT_RED = (190, 40, 50)


def _font_pair() -> tuple[str, str] | None:
    for reg, bold in _FONT_PAIRS:
        if reg and Path(reg).is_file():
            return reg, bold if bold and Path(bold).is_file() else reg
    return None


class _Letter(FPDF):
    def __init__(self, org: str, draft: bool, family: str, plain: bool):
        super().__init__(format="A4", unit="mm")
        self.org, self.draft, self.family, self.plain = org, draft, family, plain
        self.set_margins(22, 26, 22)
        self.set_auto_page_break(True, margin=24)
        self.set_title(org)
        self.set_creator("SpectoV HR system")

    def t(self, s: str) -> str:
        if not self.plain:
            return s
        for a, b in _PLAIN.items():
            s = s.replace(a, b)
        return s.encode("latin-1", "replace").decode("latin-1")

    def header(self) -> None:
        self.set_y(12)
        self.set_font(self.family, "B", 10.5)
        self.set_text_color(*INK)
        self.cell(0, 6, self.t(self.org), new_x="LMARGIN", new_y="TOP")
        if self.draft:
            self.set_font(self.family, "B", 8.5)
            self.set_text_color(*DRAFT_RED)
            self.cell(0, 6, self.t("DRAFT · NOT ISSUED"), align="R", new_x="LMARGIN", new_y="NEXT")
        else:
            self.ln(6)
        self.set_draw_color(*ACCENT)
        self.set_line_width(0.6)
        self.line(self.l_margin, 19.5, self.w - self.r_margin, 19.5)
        self.set_y(26)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font(self.family, "", 7.5)
        self.set_text_color(*MUTED)
        note = f"Generated from HR records on {today():%d %b %Y}" + (" · draft for review, not valid until signed" if self.draft else "")
        self.cell(0, 5, self.t(note), new_x="LMARGIN", new_y="TOP")
        self.cell(0, 5, f"{self.page_no()} / {{nb}}", align="R")

    def rich(self, text: str, size: float, h: float) -> None:
        """One paragraph with **bold** runs, wrapped to the page width."""
        for i, part in enumerate(re.split(r"\*\*", text)):
            if part:
                self.set_font(self.family, "B" if i % 2 else "", size)
                self.write(h, self.t(part))
        self.ln(h)


def letter_pdf(markdown: str, org_name: str, draft: bool = True) -> bytes:
    fonts = _font_pair()
    pdf = _Letter(org_name, draft, "Body" if fonts else "helvetica", plain=fonts is None)
    if fonts:
        pdf.add_font("Body", "", fonts[0])
        pdf.add_font("Body", "B", fonts[1])
    pdf.add_page()
    pdf.set_text_color(*INK)
    width = pdf.w - pdf.l_margin - pdf.r_margin
    for raw in markdown.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line:
            pdf.ln(3)
        elif line.startswith("# "):
            pdf.ln(2)
            pdf.set_font(pdf.family, "B", 16)
            pdf.multi_cell(width, 8, pdf.t(line[2:].replace("**", "")), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        elif line.startswith("## "):
            pdf.ln(2)
            pdf.set_font(pdf.family, "B", 11.5)
            pdf.set_text_color(*ACCENT)
            pdf.multi_cell(width, 6.5, pdf.t(line[3:].replace("**", "")), new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(*INK)
        elif line.startswith("- "):
            pdf.set_font(pdf.family, "", 10.5)
            pdf.set_x(pdf.l_margin + 2)
            pdf.cell(5, 5.6, pdf.t("•"))
            left = pdf.l_margin
            pdf.set_left_margin(left + 7)
            pdf.rich(line[2:], 10.5, 5.6)
            pdf.set_left_margin(left)
        elif line.startswith("> "):
            pdf.set_font(pdf.family, "", 8.5)
            pdf.set_fill_color(253, 242, 242)
            pdf.set_text_color(*DRAFT_RED)
            pdf.multi_cell(width, 4.8, pdf.t(line[2:].replace("**", "")), fill=True, padding=(2.5, 3), new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(*INK)
        else:
            pdf.rich(line, 10.5, 5.6)
    return bytes(pdf.output())
