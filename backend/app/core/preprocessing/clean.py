"""Light cleaning that preserves legal meaning (keeps negation words)."""

from __future__ import annotations

import html
import re
from collections import Counter
from typing import List, Sequence

PAGE_NUMBER_RE = re.compile(
    r"(?im)^(?:page\s+\d+(?:\s+of\s+\d+)?|\d+\s*/\s*\d+|\-\s*\d+\s*\-)\s*$"
)
BOILERPLATE_RE = re.compile(
    r"(?im)^(?:synthetic\b.*|software services agreement\s*[—\-–:]*.*|continued)$"
)
MULTI_SPACE_RE = re.compile(r"[ \t]+")
MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
HYPHEN_BREAK_RE = re.compile(r"(\w)-\n(\w)")

TABLE_RE = re.compile(r"(?is)<table\b.*?</table>")
ROW_RE = re.compile(r"(?is)<tr\b[^>]*>(.*?)</tr>")
CELL_RE = re.compile(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>")
TAG_RE = re.compile(r"(?s)</?[a-zA-Z][a-zA-Z0-9]*\b[^<>]{0,200}>")
MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
MD_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+")
MD_EMPHASIS_RE = re.compile(r"(\*\*|__)(.+?)\1")
MD_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
CONTINUED_RE = re.compile(r"(?i)^[^.;]{0,80}?(?:[—–\-:(]\s*)?\bcontinued\)?\.?$")
TRAILING_PAGE_RE = re.compile(r"\s+Page\s+\d+(?:\s+of\s+\d+)?\s*$", re.IGNORECASE)


def normalize_whitespace(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = HYPHEN_BREAK_RE.sub(r"\1\2", text)
    text = MULTI_SPACE_RE.sub(" ", text)
    text = MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def _html_table_to_rows(match: re.Match) -> str:
    rows = []
    for row in ROW_RE.findall(match.group(0)):
        cells = [
            re.sub(r"\s+", " ", html.unescape(TAG_RE.sub(" ", c))).strip()
            for c in CELL_RE.findall(row)
        ]
        cells = [c for c in cells if c]
        if cells:
            rows.append(" | ".join(cells))
    return "\n" + "\n".join(rows) + "\n"


def _strip_json_blobs(text: str) -> str:
    """Remove JSON objects/arrays that OCR exporters append (layout blocks, job status)."""
    out: List[str] = []
    depth = 0
    for line in text.split("\n"):
        stripped = line.strip()
        if depth == 0 and not (stripped.startswith("{") or stripped.startswith("[{")):
            if '"block_id"' in stripped or '"bbox_norm"' in stripped:
                continue
            out.append(line)
            continue
        in_str = False
        escape = False
        for ch in stripped:
            if escape:
                escape = False
                continue
            if ch == "\\":
                escape = True
            elif ch == '"':
                in_str = not in_str
            elif not in_str and ch in "{[":
                depth += 1
            elif not in_str and ch in "}]":
                depth = max(0, depth - 1)
    return "\n".join(out)


def sanitize_extracted_text(text: str) -> str:
    """Normalize OCR/markdown/HTML output into plain lines without losing facts."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = _strip_json_blobs(text)
    text = TABLE_RE.sub(_html_table_to_rows, text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = MD_IMAGE_RE.sub(" ", text)
    lines: List[str] = []
    for raw in text.split("\n"):
        line = MD_HEADING_RE.sub("", raw)
        line = MD_EMPHASIS_RE.sub(r"\2", line)
        line = re.sub(r"^\s*>\s?", "", line)
        if MD_TABLE_SEP_RE.match(line) and "-" in line:
            continue
        if CONTINUED_RE.match(line.strip()):
            continue
        if line.strip().startswith("|") and line.strip().endswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            line = " | ".join(c for c in cells if c)
        lines.append(line.rstrip())
    return normalize_whitespace("\n".join(lines))


def strip_repeated_lines(texts: Sequence[str], *, min_pages: int = 2) -> List[str]:
    """Drop running headers/footers: short lines repeated on many pages."""
    if len(texts) < min_pages:
        return list(texts)
    counts: Counter = Counter()
    for text in texts:
        seen = {
            _line_key(line)
            for line in text.split("\n")
            if line.strip() and len(line.strip()) <= 120
        }
        counts.update(seen)
    threshold = max(min_pages, int(len(texts) * 0.5 + 0.5))
    repeated = {k for k, v in counts.items() if v >= threshold and k}
    cleaned = []
    for text in texts:
        kept = [line for line in text.split("\n") if _line_key(line) not in repeated]
        cleaned.append("\n".join(kept))
    return cleaned


def _line_key(line: str) -> str:
    key = TRAILING_PAGE_RE.sub("", line.strip().lower())
    return re.sub(r"\d+", "#", key)


def clean_page_text(text: str) -> str:
    text = sanitize_extracted_text(text)
    lines = []
    for line in text.split("\n"):
        stripped = TRAILING_PAGE_RE.sub("", line.strip()) if "not legal advice" in line.lower() else line.strip()
        if not stripped:
            continue
        if PAGE_NUMBER_RE.match(stripped) or BOILERPLATE_RE.match(stripped):
            continue
        if "not legal advice" in stripped.lower():
            continue
        lines.append(stripped)
    return normalize_whitespace("\n".join(lines))


def clean_clause_excerpt(text: str) -> str:
    """Strip headers/footers from clause excerpts shown in the UI."""
    return clean_page_text(text)
