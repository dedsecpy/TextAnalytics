"""Detect section structure from extracted document text."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from app.models.schemas import PageExtraction, SectionNode

HEADING_PATTERNS = [
    # TEST CASE 01 — Termination (synthetic eval corpora)
    re.compile(
        r"^(?:test\s+case|scenario)\s+(\d+)\s*[—\-–:]\s*(.+)$",
        re.IGNORECASE,
    ),
    # 7. Renewal and Suspension / 10. Notices (contract section titles)
    re.compile(
        r"^(\d+(?:\.\d+){0,3})\.\s+"
        r"((?:Renewal|Suspension|Notices?|Acceptance|Support|Warranty|Warranties|"
        r"Termination|Confidentiality|Liability|Indemnification|Payment|Fees|"
        r"Intellectual Property|Data Protection|Security|Force Majeure|"
        r"Dispute Resolution|Governing Law|Scope of Services)\b[^.;]{0,80})$",
        re.IGNORECASE,
    ),
    # SECTION 5 — TERMINATION / Article III: Confidentiality
    re.compile(
        r"^(?:section|article|clause|schedule)\s+([0-9ivxlcd]+(?:\.[0-9]+)*)"
        r"[\s\.\-:–—]+(.+)$",
        re.IGNORECASE,
    ),
    # 5. Termination / 5.2 Notice / 13. Quick Reference — Commercial Terms
    re.compile(
        r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Z][A-Za-z0-9 ,/&\-—–:'’()]{2,80})$"
    ),
    # ALL CAPS short heading
    re.compile(r"^([A-Z][A-Z0-9 ,/&\-]{3,80})$"),
]


def pages_to_sections(pages: List[PageExtraction]) -> List[SectionNode]:
    """Split document into section nodes using heading heuristics."""
    blocks: List[Tuple[str, Optional[int], bool]] = []
    for page in pages:
        for raw_line in page.text.split("\n"):
            line, marked = strip_heading_markup(raw_line)
            if not line:
                continue
            is_heading, title, level = _classify_heading(line)
            if not is_heading and marked and len(line) <= 90 and not line.endswith("."):
                is_heading, title, level = True, line, 1
            if is_heading and title:
                blocks.append((title, page.page_number, True))
                # Store level in a side channel via prefix marker consumed below.
                blocks[-1] = (f"{level}||{title}", page.page_number, True)
            else:
                blocks.append((line, page.page_number, False))

    if not blocks:
        return [
            SectionNode(
                title="Document",
                level=1,
                page_start=pages[0].page_number if pages else 1,
                page_end=pages[-1].page_number if pages else 1,
                text="",
            )
        ]

    sections: List[SectionNode] = []
    current = SectionNode(
        title="Preamble",
        level=1,
        page_start=blocks[0][1],
        page_end=blocks[0][1],
        text="",
    )
    body: List[str] = []

    def flush() -> None:
        nonlocal current, body
        current.text = "\n".join(body).strip()
        current.page_end = current.page_end or current.page_start
        if current.text or current.title != "Preamble":
            sections.append(current)
        body = []

    for text, page_no, is_heading in blocks:
        if is_heading:
            flush()
            level_s, title = text.split("||", 1)
            current = SectionNode(
                title=title.strip(),
                level=int(level_s),
                page_start=page_no,
                page_end=page_no,
                text="",
            )
        else:
            body.append(text)
            current.page_end = page_no

    flush()

    if not sections:
        full = "\n\n".join(p.text for p in pages)
        return [
            SectionNode(
                title="Document",
                level=1,
                page_start=pages[0].page_number if pages else 1,
                page_end=pages[-1].page_number if pages else 1,
                text=full,
            )
        ]
    return sections


_MD_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
_BOLD_LINE = re.compile(r"^\s*(\*\*|__)(.+?)\1\s*:?\s*$")


def strip_heading_markup(raw_line: str) -> Tuple[str, bool]:
    """Return (plain line, was_marked_as_heading) for markdown/bold headings."""
    line = raw_line.strip()
    marked = False
    if _MD_HEADING.match(line):
        line = _MD_HEADING.sub("", line).strip()
        marked = True
    bold = _BOLD_LINE.match(line)
    if bold:
        line = bold.group(2).strip()
        marked = True
    return line.replace("**", "").strip(), marked


def is_heading_line(raw_line: str) -> Tuple[bool, Optional[str]]:
    line, marked = strip_heading_markup(raw_line)
    if not line:
        return False, None
    ok, title, _ = _classify_heading(line)
    if not ok and marked and len(line) <= 90 and not line.endswith("."):
        return True, line
    return ok, title


_SENTENCE_VERBS = re.compile(
    r"\b(?:says|shall|must|will|may|is|are|was|were|applies|apply|does|do|has|have)\b",
    re.IGNORECASE,
)


def _looks_like_sentence(title: str) -> bool:
    if not title or title[0].islower() or ";" in title:
        return True
    if len(title.split()) > 12:
        return True
    return bool(_SENTENCE_VERBS.search(title))


def _classify_heading(line: str) -> Tuple[bool, Optional[str], int]:
    if len(line) > 120:
        return False, None, 1
    upper = line.upper()
    if "NOT LEGAL ADVICE" in upper or upper.endswith("— CONTINUED") or upper == "CONTINUED":
        return False, None, 1

    for idx, pattern in enumerate(HEADING_PATTERNS):
        match = pattern.match(line)
        if not match:
            continue
        if idx == 0:
            number, title = match.group(1), match.group(2).strip()
            return True, f"TEST CASE {number} — {title}".strip(), 1
        if idx == 1:
            number, title = match.group(1), match.group(2).strip()
            return True, f"{number}. {title}".strip(), 1
        if idx == 2:
            number, title = match.group(1), match.group(2).strip()
            if _looks_like_sentence(title):
                continue
            level = 1 + number.count(".")
            return True, f"{number} {title}".strip(), min(level, 3)
        if idx == 3:
            number, title = match.group(1), match.group(2).strip()
            # Avoid treating sentence starts as headings.
            if title.endswith(".") or _looks_like_sentence(title):
                return False, None, 1
            level = 1 + number.count(".")
            return True, f"{number} {title}".strip(), min(level, 3)
        if idx == 4:
            # Reject lines that look like full sentences.
            if "  " in line or line.count(" ") > 10:
                return False, None, 1
            # Skip running headers / page banners in eval corpora.
            upper = line.upper()
            if "PAGE " in upper or "SYNTHETIC" in upper or "NO REAL LEGAL" in upper:
                return False, None, 1
            return True, line.title() if line.isupper() else line, 1

    return False, None, 1
