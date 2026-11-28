"""PDF text extraction via pypdf (primary) with optional PyMuPDF page rendering."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional, Tuple

from pypdf import PdfReader

from app.models.schemas import PageExtraction

logger = logging.getLogger(__name__)


def extract_pdf_native(path: Path) -> Tuple[List[PageExtraction], int]:
    """Extract selectable text page-by-page."""
    reader = PdfReader(str(path))
    pages: List[PageExtraction] = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            logger.exception("Failed extracting text from page %s", i)
            text = ""
        width = float(page.mediabox.width) if page.mediabox else 612.0
        height = float(page.mediabox.height) if page.mediabox else 792.0
        pages.append(
            PageExtraction(
                page_number=i,
                text=text.strip(),
                extraction_method="native",
                quality_score=_density_score(text, width * height),
                layout_data={"width": width, "height": height},
            )
        )
    return pages, len(pages)


def render_page_image(path: Path, page_number: int, dpi: int = 200) -> bytes:
    """
    Render a PDF page to PNG bytes for OCR.

    Prefers PyMuPDF when installed; otherwise raises with a clear message
    so callers can fall back to whole-document Sarvam OCR.
    """
    try:
        import fitz
    except ImportError as exc:
        raise RuntimeError(
            "Page rendering requires PyMuPDF (`pip install pymupdf`). "
            "On Python 3.14 without Visual Studio, use Sarvam whole-document OCR "
            "or install a Python 3.11/3.12 environment for local page OCR."
        ) from exc

    doc = fitz.open(path)
    try:
        page = doc.load_page(page_number - 1)
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def pymupdf_available() -> bool:
    try:
        import fitz  # noqa: F401

        return True
    except ImportError:
        return False


def _density_score(text: str, area: float) -> float:
    chars = len(text.replace(" ", "").replace("\n", ""))
    if area <= 0:
        return 0.0 if chars == 0 else 1.0
    density = chars / max(area / 10000.0, 1.0)
    return float(min(1.0, density / 5.0))
