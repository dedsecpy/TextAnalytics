"""Official DocIntel PDF — clean government-letter style summary."""

from __future__ import annotations

import io
import math
import re
from datetime import datetime, timezone
from typing import Any, List, Optional, Sequence

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Flowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

_LOGO_PATH = Path(__file__).resolve().parent / "assets" / "docintel-logo.png"
# Prefer frontend asset if reporting copy is missing (dev convenience).
_FRONTEND_LOGO = Path(__file__).resolve().parents[4] / "frontend" / "assets" / "docintel-logo.png"

# Formal palette — restrained, gazette-like
INK = colors.HexColor("#0A0D21")
RULE = colors.HexColor("#0A0D21")
ACCENT = colors.HexColor("#3D43F9")
MUTED = colors.HexColor("#4A5568")
HAIR = colors.HexColor("#C5CAD3")
PAPER = colors.HexColor("#FFFFFF")
BAND = colors.HexColor("#F3F4F6")


def _logo_path() -> Optional[Path]:
    if _LOGO_PATH.exists():
        return _LOGO_PATH
    if _FRONTEND_LOGO.exists():
        return _FRONTEND_LOGO
    return None


def build_analysis_pdf(
    *,
    document: Any,
    overview: str,
    clauses: Sequence[Any],
    facts: Sequence[Any] = (),
    pages_processed: int = 0,
    languages: Optional[Sequence[str]] = None,
    extraction_methods: Optional[Sequence[str]] = None,
    app_version: str = "0.1.0",
) -> bytes:
    buffer = io.BytesIO()
    doc_id = str(getattr(document, "id", "") or "")
    filename = str(getattr(document, "filename", None) or "Document")
    generated = datetime.now(timezone.utc)
    report_ref = f"DI/{generated.strftime('%Y')}/{doc_id.replace('-', '')[:8].upper()}" if doc_id else "DI/DRAFT"
    page_count = pages_processed or int(getattr(document, "page_count", 0) or 0)
    clause_list = list(clauses or [])

    styles = _styles()
    story: List[Any] = []

    # —— Official letterhead ——
    story.append(_letterhead_logo())
    story.append(Spacer(1, 1.5 * mm))
    story.append(Paragraph("Office of Document Intelligence", styles["OrgSub"]))
    story.append(Spacer(1, 2.5 * mm))
    story.append(DoubleRule())
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph("OFFICIAL DOCUMENT SUMMARY", styles["Title"]))
    story.append(Paragraph("(Plain-language reading aid)", styles["TitleSub"]))
    story.append(Spacer(1, 6 * mm))

    # —— Particulars (sparse) ——
    particulars = [
        ["Reference No.", report_ref],
        ["Date of Issue", generated.strftime("%d %B %Y")],
        ["Subject Document", filename],
        ["Pages Examined", str(page_count or "—")],
        ["Clauses Recorded", str(len(clause_list))],
    ]
    part_data = [
        [
            Paragraph(f"<b>{label}</b>", styles["PartLabel"]),
            Paragraph(_esc(value), styles["PartValue"]),
        ]
        for label, value in particulars
    ]
    part = Table(part_data, colWidths=[42 * mm, 128 * mm])
    part.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -2), 0.35, HAIR),
                ("LINEBELOW", (0, -1), (-1, -1), 0.8, RULE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(part)
    story.append(Spacer(1, 8 * mm))

    # —— I. Summary only (no duplicate glance list) ——
    story.append(Paragraph("I.&nbsp;&nbsp;SUMMARY", styles["Article"]))
    story.append(SingleRule())
    story.append(Spacer(1, 3 * mm))
    summary = _compose_summary(overview, filename, clause_list, facts)
    story.append(Paragraph(_esc(summary), styles["Body"]))
    story.append(Spacer(1, 8 * mm))

    # —— II. Schedule of clauses ——
    story.append(Paragraph("II.&nbsp;&nbsp;SCHEDULE OF CLAUSES", styles["Article"]))
    story.append(SingleRule())
    story.append(Spacer(1, 2 * mm))
    story.append(
        Paragraph(
            "The following schedule sets out each material clause in plain English, "
            "as derived from the subject document.",
            styles["Lead"],
        )
    )
    story.append(Spacer(1, 4 * mm))

    if clause_list:
        header = [
            Paragraph("<b>S.No.</b>", styles["Th"]),
            Paragraph("<b>Clause</b>", styles["Th"]),
            Paragraph("<b>Pg.</b>", styles["Th"]),
            Paragraph("<b>Plain-language statement</b>", styles["Th"]),
        ]
        rows = [header]
        for i, clause in enumerate(clause_list, start=1):
            label = _human_clause(getattr(clause, "clause_type", None) or "other")
            page = _page_label(getattr(clause, "page_start", None), getattr(clause, "page_end", None))
            plain = (getattr(clause, "plain_summary", None) or "").strip() or "—"
            plain = _trim(plain, 280)
            rows.append(
                [
                    Paragraph(f"{i}.", styles["TdCenter"]),
                    Paragraph(_esc(label), styles["TdStrong"]),
                    Paragraph(_esc(page), styles["TdCenter"]),
                    Paragraph(_esc(plain), styles["Td"]),
                ]
            )
        schedule = Table(rows, colWidths=[14 * mm, 36 * mm, 12 * mm, 108 * mm], repeatRows=1)
        schedule.setStyle(_schedule_style(len(rows)))
        story.append(schedule)
    else:
        story.append(
            Paragraph(
                "No material clauses were recorded for this document.",
                styles["BodyMuted"],
            )
        )

    story.append(Spacer(1, 12 * mm))

    # —— III. Attestation ——
    story.append(KeepTogether(_attestation(styles, report_ref, generated, app_version)))

    def _on_page(canv: canvas.Canvas, doc) -> None:
        _draw_frame(canv, doc, report_ref=report_ref)

    pdf = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=22 * mm,
        bottomMargin=20 * mm,
        title=f"Official Document Summary — {filename}",
        author="DocIntel",
        subject="Official plain-language document summary",
        creator=f"DocIntel {app_version}",
    )
    pdf.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return buffer.getvalue()


def _compose_summary(
    overview: str,
    filename: str,
    clauses: Sequence[Any],
    facts: Sequence[Any],
) -> str:
    """One clean paragraph — not a dump of every clause."""
    base = (overview or "").strip()
    if not base:
        base = (
            f"This Office has examined the subject document “{filename}” "
            f"and recorded {len(clauses)} material clause type(s)."
        )
    # Optionally weave in up to 3 standout facts without a second table.
    picks: List[str] = []
    for fact in list(facts or [])[:3]:
        label = getattr(fact, "label", None) or getattr(fact, "field", None)
        value = getattr(fact, "value", None)
        if label and value:
            picks.append(f"{label}: {value}")
    if picks:
        base = base.rstrip(".") + ". Notable particulars — " + "; ".join(picks) + "."
    base += (
        " This summary assists reading only and does not constitute legal advice "
        "or an official determination of rights."
    )
    return base


def _attestation(styles, report_ref: str, generated: datetime, app_version: str) -> List[Any]:
    seal = OfficialSeal(size=30 * mm)
    left = [
        Paragraph("III.&nbsp;&nbsp;ATTESTATION", styles["Article"]),
        Spacer(1, 1 * mm),
        SingleRule(),
        Spacer(1, 4 * mm),
        Paragraph(
            "Certified that the foregoing summary and schedule were generated by "
            "<b>DocIntel</b> from the subject document and that the plain-language "
            "statements are grounded in the extracted text.",
            styles["Body"],
        ),
        Spacer(1, 8 * mm),
        Paragraph("_______________________________", styles["SignRule"]),
        Paragraph("<b>Verified by DocIntel.</b>", styles["SignName"]),
        Paragraph("Authorised Signatory · Office of Document Intelligence", styles["SignRole"]),
        Spacer(1, 3 * mm),
        Paragraph(
            f"Ref. {report_ref} &nbsp;|&nbsp; {generated.strftime('%d.%m.%Y')} &nbsp;|&nbsp; v{app_version}",
            styles["RefLine"],
        ),
    ]
    grid = Table([[left, seal]], colWidths=[120 * mm, 50 * mm])
    grid.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (0, 0), "TOP"),
                ("VALIGN", (1, 0), (1, 0), "MIDDLE"),
                ("ALIGN", (1, 0), (1, 0), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [
        grid,
        Spacer(1, 8 * mm),
        Paragraph(
            "CONFIDENTIAL — For the addressee only. Assists reading only. Not legal advice.",
            styles["FooterNote"],
        ),
    ]


class _CrestMark(Flowable):
    def __init__(self, size: float = 16 * mm):
        super().__init__()
        self.size = size
        self.width = size
        self.height = size

    def draw(self) -> None:
        c = self.canv
        cx = cy = self.size / 2
        r = self.size / 2 - 0.8
        c.setStrokeColor(RULE)
        c.setFillColor(PAPER)
        c.setLineWidth(1.35)
        c.circle(cx, cy, r, stroke=1, fill=1)
        c.setLineWidth(0.45)
        c.circle(cx, cy, r - 2.0, stroke=1, fill=0)
        c.setFillColor(RULE)
        path = c.beginPath()
        path.moveTo(cx, cy + 5)
        path.lineTo(cx + 4.6, cy + 2.2)
        path.lineTo(cx + 4.6, cy - 1.2)
        path.curveTo(cx + 4.6, cy - 4.8, cx, cy - 7.2, cx, cy - 7.2)
        path.curveTo(cx, cy - 7.2, cx - 4.6, cy - 4.8, cx - 4.6, cy - 1.2)
        path.lineTo(cx - 4.6, cy + 2.2)
        path.close()
        c.drawPath(path, stroke=0, fill=1)
        c.setFillColor(PAPER)
        c.setFont("Helvetica-Bold", 5)
        c.drawCentredString(cx, cy - 1.0, "DI")


def _letterhead_logo() -> Flowable:
    path = _logo_path()
    if path is not None:
        reader = ImageReader(str(path))
        iw, ih = reader.getSize()
        width = 78 * mm
        height = width * (ih / float(iw))
        img = Image(str(path), width=width, height=height)
        img.hAlign = "CENTER"
        return img
    # Fallback if asset missing
    mark = _CrestMark()
    t = Table([[mark]], colWidths=[170 * mm])
    t.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return t


class OfficialSeal(Flowable):
    """Embossed-style round seal for attestation."""

    def __init__(self, size: float = 30 * mm):
        super().__init__()
        self.size = size
        self.width = size
        self.height = size

    def draw(self) -> None:
        c = self.canv
        cx = cy = self.size / 2
        r = self.size / 2 - 1
        c.setStrokeColor(RULE)
        c.setFillColor(PAPER)
        c.setLineWidth(1.8)
        c.circle(cx, cy, r, stroke=1, fill=1)
        c.setLineWidth(0.6)
        c.circle(cx, cy, r - 3.2, stroke=1, fill=0)
        c.setLineWidth(0.35)
        for i in range(36):
            ang = math.radians(i * 10)
            x1 = cx + (r - 1.2) * math.cos(ang)
            y1 = cy + (r - 1.2) * math.sin(ang)
            x2 = cx + (r - 2.4) * math.cos(ang)
            y2 = cy + (r - 2.4) * math.sin(ang)
            c.line(x1, y1, x2, y2)
        c.setFillColor(ACCENT)
        c.setFont("Helvetica-Bold", 6.5)
        c.drawCentredString(cx, cy + 3.5, "VERIFIED")
        c.setFillColor(RULE)
        c.setFont("Helvetica", 6)
        c.drawCentredString(cx, cy - 2.5, "DocIntel.")
        c.setFont("Helvetica", 4.5)
        c.setFillColor(MUTED)
        c.drawCentredString(cx, cy - 8.5, "OFFICIAL SEAL")


class DoubleRule(Flowable):
    def __init__(self, width: float = 170 * mm):
        super().__init__()
        self._w = width
        self.width = width
        self.height = 3

    def wrap(self, availWidth, availHeight):
        self._w = min(self._w, availWidth)
        self.width = self._w
        return self._w, self.height

    def draw(self) -> None:
        c = self.canv
        c.setStrokeColor(RULE)
        c.setLineWidth(1.35)
        c.line(0, 2.2, self._w, 2.2)
        c.setLineWidth(0.4)
        c.line(0, 0.3, self._w, 0.3)


class SingleRule(Flowable):
    def __init__(self, width: float = 170 * mm):
        super().__init__()
        self._w = width
        self.width = width
        self.height = 1.2

    def wrap(self, availWidth, availHeight):
        self._w = min(self._w, availWidth)
        self.width = self._w
        return self._w, self.height

    def draw(self) -> None:
        c = self.canv
        c.setStrokeColor(RULE)
        c.setLineWidth(0.7)
        c.line(0, 0.4, self._w, 0.4)


def _draw_frame(canv: canvas.Canvas, doc, *, report_ref: str) -> None:
    canv.saveState()
    w, h = A4
    # Outer formal border
    margin = 10 * mm
    canv.setStrokeColor(RULE)
    canv.setLineWidth(1.1)
    canv.rect(margin, margin, w - 2 * margin, h - 2 * margin, stroke=1, fill=0)
    canv.setLineWidth(0.35)
    inset = 11.5 * mm
    canv.rect(inset, inset, w - 2 * inset, h - 2 * inset, stroke=1, fill=0)

    logo = _logo_path()
    if logo is not None:
        try:
            canv.drawImage(
                ImageReader(str(logo)),
                18 * mm,
                h - 16.5 * mm,
                width=28 * mm,
                height=6.5 * mm,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception:
            canv.setFont("Helvetica-Bold", 7)
            canv.setFillColor(RULE)
            canv.drawString(18 * mm, h - 14.5 * mm, "DocIntel.")
    else:
        canv.setFont("Helvetica-Bold", 7)
        canv.setFillColor(RULE)
        canv.drawString(18 * mm, h - 14.5 * mm, "DocIntel.")

    canv.setFont("Helvetica", 7)
    canv.setFillColor(MUTED)
    canv.drawString(20 * mm, 12.5 * mm, report_ref)
    canv.drawCentredString(w / 2, 12.5 * mm, "Official Document Summary")
    canv.drawRightString(w - 20 * mm, 12.5 * mm, f"Page {doc.page}")
    canv.restoreState()


def _schedule_style(n_rows: int) -> TableStyle:
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), BAND),
        ("TEXTCOLOR", (0, 0), (-1, 0), INK),
        ("BOX", (0, 0), (-1, -1), 0.8, RULE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, RULE),
        ("INNERGRID", (0, 1), (-1, -1), 0.3, HAIR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    return TableStyle(cmds)


def _styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "Org": ParagraphStyle(
            "DIOrg",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=17,
            alignment=TA_CENTER,
            textColor=RULE,
            spaceAfter=1,
        ),
        "OrgSub": ParagraphStyle(
            "DIOrgSub",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            alignment=TA_CENTER,
            textColor=MUTED,
        ),
        "Title": ParagraphStyle(
            "DITitle",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            alignment=TA_CENTER,
            textColor=INK,
            spaceAfter=1,
        ),
        "TitleSub": ParagraphStyle(
            "DITitleSub",
            parent=base["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=8,
            leading=10,
            alignment=TA_CENTER,
            textColor=MUTED,
        ),
        "Article": ParagraphStyle(
            "DIArticle",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=RULE,
            spaceBefore=0,
            spaceAfter=1,
        ),
        "Body": ParagraphStyle(
            "DIBody",
            parent=base["Normal"],
            fontName="Times-Roman",
            fontSize=10,
            leading=14.5,
            textColor=INK,
            alignment=TA_JUSTIFY,
        ),
        "BodyMuted": ParagraphStyle(
            "DIBodyMuted",
            parent=base["Normal"],
            fontName="Times-Italic",
            fontSize=10,
            leading=13,
            textColor=MUTED,
        ),
        "Lead": ParagraphStyle(
            "DILead",
            parent=base["Normal"],
            fontName="Times-Italic",
            fontSize=9,
            leading=12,
            textColor=MUTED,
        ),
        "PartLabel": ParagraphStyle(
            "DIPartLabel",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            textColor=MUTED,
        ),
        "PartValue": ParagraphStyle(
            "DIPartValue",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=INK,
        ),
        "Th": ParagraphStyle(
            "DITh",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=INK,
        ),
        "Td": ParagraphStyle(
            "DITd",
            parent=base["Normal"],
            fontName="Times-Roman",
            fontSize=8.5,
            leading=11.5,
            textColor=INK,
            alignment=TA_LEFT,
        ),
        "TdStrong": ParagraphStyle(
            "DITdStrong",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=11,
            textColor=INK,
        ),
        "TdCenter": ParagraphStyle(
            "DITdCenter",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=INK,
            alignment=TA_CENTER,
        ),
        "SignRule": ParagraphStyle(
            "DISignRule",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=12,
            textColor=INK,
        ),
        "SignName": ParagraphStyle(
            "DISignName",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=INK,
            spaceBefore=2,
        ),
        "SignRole": ParagraphStyle(
            "DISignRole",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=MUTED,
        ),
        "RefLine": ParagraphStyle(
            "DIRefLine",
            parent=base["Normal"],
            fontName="Courier",
            fontSize=7.5,
            leading=9,
            textColor=MUTED,
        ),
        "FooterNote": ParagraphStyle(
            "DIFooterNote",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7,
            leading=9,
            textColor=MUTED,
            alignment=TA_CENTER,
        ),
    }


def _human_clause(raw: str) -> str:
    text = re.sub(r"[_\-]+", " ", str(raw or "other")).strip()
    return text.title() if text else "Other"


def _page_label(start: Optional[int], end: Optional[int]) -> str:
    if start is None and end is None:
        return "—"
    if start is not None and end is not None and end != start:
        return f"{start}–{end}"
    return str(start if start is not None else end)


def _trim(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


def _esc(value: object) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("\n", "<br/>")
    )
