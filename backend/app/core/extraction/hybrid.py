"""Hybrid document extraction: native text first, OCR only when needed."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional, Tuple

from langdetect import DetectorFactory, detect_langs

from app.config import Settings, get_settings
from app.core.extraction.docx_extract import extract_docx
from app.core.extraction.ocr import SarvamOCR, tesseract_ocr_image
from app.core.extraction.pdf import extract_pdf_native, render_page_image
from app.core.preprocessing.clean import sanitize_extracted_text, strip_repeated_lines
from app.models.schemas import PageExtraction

logger = logging.getLogger(__name__)
DetectorFactory.seed = 0


SUPPORTED_SUFFIXES = {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg"}


def extract_document(
    path: Path,
    *,
    settings: Optional[Settings] = None,
    force_ocr: bool = False,
    ocr_language: Optional[str] = None,
) -> Tuple[List[PageExtraction], List[str]]:
    """
    Extract text from a document.

    Returns (pages, detected_languages).
    """
    settings = settings or get_settings()
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"Unsupported file type: {suffix}. Supported: {sorted(SUPPORTED_SUFFIXES)}")

    if suffix == ".txt":
        text = path.read_text(encoding="utf-8", errors="replace")
        pages = [
            PageExtraction(
                page_number=1,
                text=text.strip(),
                extraction_method="txt",
                quality_score=1.0,
            )
        ]
    elif suffix == ".docx":
        pages, _ = extract_docx(path)
    elif suffix in {".png", ".jpg", ".jpeg"}:
        pages = _ocr_image_file(path, settings=settings, language=ocr_language)
    else:
        pages = _extract_pdf(path, settings=settings, force_ocr=force_ocr, ocr_language=ocr_language)

    pages = sanitize_pages(pages)
    languages = _detect_languages(pages)
    for page in pages:
        if not page.language and languages:
            page.language = languages[0]
    return pages, languages


def _extract_pdf(
    path: Path,
    *,
    settings: Settings,
    force_ocr: bool,
    ocr_language: Optional[str],
) -> List[PageExtraction]:
    native_pages, page_count = extract_pdf_native(path)
    min_chars = settings.ocr_min_chars_per_page

    weak_pages = [
        p
        for p in native_pages
        if force_ocr or len(_significant_chars(p.text)) < min_chars
    ]

    if not weak_pages:
        return native_pages

    # Prefer whole-document Sarvam parse when many pages are weak or force_ocr.
    if settings.has_sarvam() and (force_ocr or len(weak_pages) >= max(1, page_count // 3)):
        try:
            logger.info("Using Sarvam OCR for %s (%d weak pages)", path.name, len(weak_pages))
            ocr_pages = SarvamOCR(settings).parse_file(path, language=ocr_language)
            return _merge_native_and_ocr(native_pages, ocr_pages, min_chars=min_chars)
        except Exception:
            logger.exception("Sarvam OCR failed; falling back to page-level OCR")

    # Page-level OCR for weak pages only (needs PyMuPDF render + Tesseract).
    result: List[PageExtraction] = []
    weak_set = {p.page_number for p in weak_pages}
    for page in native_pages:
        if page.page_number not in weak_set:
            result.append(page)
            continue
        try:
            ocr_text = _ocr_single_pdf_page(
                path,
                page.page_number,
                settings=settings,
                language=ocr_language,
            )
        except Exception as exc:
            # Expected when PyMuPDF/Tesseract aren't installed — keep native text quietly.
            logger.warning(
                "Page OCR unavailable for page %s (%s); keeping native text",
                page.page_number,
                type(exc).__name__,
            )
            result.append(page)
            continue
        if len(_significant_chars(ocr_text)) > len(_significant_chars(page.text)):
            result.append(
                PageExtraction(
                    page_number=page.page_number,
                    text=ocr_text.strip(),
                    extraction_method="tesseract_ocr" if not settings.has_sarvam() else "page_ocr",
                    language=ocr_language or settings.ocr_default_language,
                    quality_score=0.7 if ocr_text.strip() else 0.2,
                    layout_data=page.layout_data,
                )
            )
        else:
            result.append(page)
    return result


def _ocr_single_pdf_page(
    path: Path,
    page_number: int,
    *,
    settings: Settings,
    language: Optional[str],
) -> str:
    image_bytes = render_page_image(path, page_number)
    # Page-level Sarvam would require packaging one image; use Tesseract as local fallback.
    try:
        return tesseract_ocr_image(image_bytes, settings=settings, language=language)
    except Exception:
        logger.exception("Tesseract OCR failed for page %s", page_number)
        return ""


def _ocr_image_file(
    path: Path,
    *,
    settings: Settings,
    language: Optional[str],
) -> List[PageExtraction]:
    if settings.has_sarvam():
        try:
            return SarvamOCR(settings).parse_file(path, language=language)
        except Exception:
            logger.exception("Sarvam image OCR failed; trying Tesseract")

    text = tesseract_ocr_image(path.read_bytes(), settings=settings, language=language)
    return [
        PageExtraction(
            page_number=1,
            text=text.strip(),
            extraction_method="tesseract_ocr",
            language=language or settings.ocr_default_language,
            quality_score=0.7 if text.strip() else 0.2,
        )
    ]


def _merge_native_and_ocr(
    native: List[PageExtraction],
    ocr: List[PageExtraction],
    *,
    min_chars: int,
) -> List[PageExtraction]:
    ocr_by_page = {p.page_number: p for p in ocr}
    merged: List[PageExtraction] = []
    for page in native:
        ocr_page = ocr_by_page.get(page.page_number)
        if ocr_page and (
            len(_significant_chars(page.text)) < min_chars
            or len(_significant_chars(ocr_page.text)) > len(_significant_chars(page.text)) * 1.2
        ):
            merged.append(ocr_page)
        else:
            merged.append(page)

    # If OCR returned more pages than native (rare), append extras.
    for page_no, ocr_page in ocr_by_page.items():
        if page_no > len(native):
            merged.append(ocr_page)
    merged.sort(key=lambda p: p.page_number)
    return merged


def sanitize_pages(pages: List[PageExtraction]) -> List[PageExtraction]:
    texts = strip_repeated_lines([sanitize_extracted_text(p.text) for p in pages])
    for page, text in zip(pages, texts):
        page.text = text
    return pages


def _significant_chars(text: str) -> str:
    return "".join(ch for ch in text if ch.isalnum())


def _detect_languages(pages: List[PageExtraction]) -> List[str]:
    sample = " ".join(p.text for p in pages)[:5000].strip()
    if len(sample) < 20:
        return []
    try:
        langs = detect_langs(sample)
        return [str(item.lang) for item in langs[:3]]
    except Exception:
        return []
