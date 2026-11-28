"""DOCX text extraction."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

from docx import Document

from app.models.schemas import PageExtraction


def extract_docx(path: Path) -> Tuple[List[PageExtraction], int]:
    """
    DOCX has no reliable page boundaries. We synthesize pseudo-pages by
    grouping paragraphs so downstream page citations still work.
    """
    document = Document(path)
    paragraphs = [p.text.strip() for p in document.paragraphs if p.text and p.text.strip()]

    # Pull tables as readable text blocks.
    for table in document.tables:
        rows = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            rows.append(" | ".join(cells))
        if rows:
            paragraphs.append("\n".join(rows))

    if not paragraphs:
        return [PageExtraction(page_number=1, text="", extraction_method="docx")], 1

    pages: List[PageExtraction] = []
    bucket: List[str] = []
    chars = 0
    page_no = 1
    target = 3000

    for para in paragraphs:
        bucket.append(para)
        chars += len(para)
        if chars >= target:
            pages.append(
                PageExtraction(
                    page_number=page_no,
                    text="\n\n".join(bucket),
                    extraction_method="docx",
                    quality_score=1.0,
                )
            )
            page_no += 1
            bucket = []
            chars = 0

    if bucket:
        pages.append(
            PageExtraction(
                page_number=page_no,
                text="\n\n".join(bucket),
                extraction_method="docx",
                quality_score=1.0,
            )
        )

    return pages, len(pages)
