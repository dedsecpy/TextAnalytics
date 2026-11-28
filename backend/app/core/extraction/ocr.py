"""OCR providers: Sarvam Document AI (primary) and optional Tesseract fallback."""

from __future__ import annotations

import html
import io
import json
import logging
import re
import time
import zipfile
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

import httpx

from app.config import Settings, get_settings
from app.core.preprocessing.clean import sanitize_extracted_text
from app.models.schemas import PageExtraction

logger = logging.getLogger(__name__)

SKIP_LAYOUT_TAGS = {"header", "footer", "page-number", "page_number", "page-header", "page-footer"}


def _page_index(name: str) -> Optional[int]:
    match = re.search(r"(?:page|p)[_\-]?(\d+)", name, re.IGNORECASE) or re.search(r"(\d+)\.\w+$", name)
    return int(match.group(1)) if match else None


def _layout_json_pages(raw: str) -> Iterator[Tuple[int, str]]:
    """Yield (page_number, text) from Sarvam layout JSON (one or more objects)."""
    decoder = json.JSONDecoder()
    idx = 0
    raw = raw.strip()
    while idx < len(raw):
        while idx < len(raw) and raw[idx] in " \r\n\t,":
            idx += 1
        if idx >= len(raw):
            break
        try:
            obj, end = decoder.raw_decode(raw, idx)
        except json.JSONDecodeError:
            return
        idx = end
        objects = obj if isinstance(obj, list) else [obj]
        for page in objects:
            if not isinstance(page, dict) or not isinstance(page.get("blocks"), list):
                continue
            page_no = int(page.get("page_num") or page.get("page_number") or 1)
            blocks = sorted(page["blocks"], key=lambda b: b.get("reading_order") or 0)
            lines: List[str] = []
            for block in blocks:
                tag = str(block.get("layout_tag") or "").lower()
                if tag in SKIP_LAYOUT_TAGS:
                    continue
                text = html.unescape(str(block.get("text") or "")).strip()
                if not text:
                    continue
                lines.append(text)
            yield page_no, "\n".join(lines)


class SarvamOCR:
    """Async-job OCR via Sarvam Document AI Parse API."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    @property
    def available(self) -> bool:
        return self.settings.has_sarvam()

    def parse_file(
        self,
        path: Path,
        *,
        language: Optional[str] = None,
        output_format: str = "md",
    ) -> List[PageExtraction]:
        if not self.available:
            raise RuntimeError("SARVAM_API_KEY is not configured in .env")

        language = language or self.settings.ocr_default_language
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        base = self.settings.sarvam_base_url.rstrip("/")

        with path.open("rb") as handle:
            files = {
                "file": (path.name, handle, _mime_for(path)),
            }
            data = {
                "language": language,
                "output_format": output_format,
            }
            with httpx.Client(timeout=120.0) as client:
                create = client.post(
                    f"{base}/doc-ai/v1/job/parse",
                    headers=headers,
                    files=files,
                    data=data,
                )
                create.raise_for_status()
                payload = create.json()
                job_id = payload.get("job_id") or payload.get("id")
                if not job_id:
                    raise RuntimeError(f"Sarvam parse response missing job_id: {payload}")

                status = self._poll(client, base, headers, job_id)
                if status not in {"completed", "partially_completed"}:
                    raise RuntimeError(f"Sarvam OCR job failed with status={status}")

                download = client.get(
                    f"{base}/doc-ai/v1/job/{job_id}/download-url",
                    headers=headers,
                )
                # Some SDKs use get_download_url; REST may vary — try alternate path.
                if download.status_code == 404:
                    download = client.post(
                        f"{base}/doc-ai/v1/job/download",
                        headers=headers,
                        json={"job_id": job_id},
                    )
                download.raise_for_status()
                dl = download.json()
                url = dl.get("url") or dl.get("download_url")
                method = (dl.get("method") or "GET").upper()
                if not url:
                    # Fallback: some responses embed content directly.
                    text = dl.get("text") or dl.get("content") or ""
                    return [
                        PageExtraction(
                            page_number=1,
                            text=text,
                            extraction_method="sarvam_ocr",
                            language=language,
                            quality_score=0.8,
                        )
                    ]

                if method == "GET":
                    content_resp = client.get(url, timeout=180.0)
                else:
                    content_resp = client.request(method, url, timeout=180.0)
                content_resp.raise_for_status()
                return self._zip_or_text_to_pages(content_resp.content, language)

    def _poll(
        self,
        client: httpx.Client,
        base: str,
        headers: dict,
        job_id: str,
        *,
        max_wait_s: int = 300,
    ) -> str:
        terminal = {"completed", "partially_completed", "failed", "rejected"}
        started = time.time()
        last = "pending"
        while time.time() - started < max_wait_s:
            resp = client.get(f"{base}/doc-ai/v1/job/{job_id}/status", headers=headers)
            if resp.status_code == 404:
                resp = client.get(
                    f"{base}/doc-ai/v1/job/status",
                    headers=headers,
                    params={"job_id": job_id},
                )
            resp.raise_for_status()
            body = resp.json()
            last = body.get("status") or body.get("job_status") or "pending"
            if last in terminal:
                return last
            time.sleep(3)
        return last

    def _zip_or_text_to_pages(self, content: bytes, language: str) -> List[PageExtraction]:
        if content[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                layout_pages: dict = {}
                markdown: List[Tuple[str, str]] = []
                for name in sorted(zf.namelist()):
                    lower = name.lower()
                    try:
                        raw = zf.read(name).decode("utf-8")
                    except (UnicodeDecodeError, KeyError):
                        continue
                    if lower.endswith(".json"):
                        for page_no, text in _layout_json_pages(raw):
                            layout_pages[page_no] = text
                    elif lower.endswith((".md", ".html", ".txt")):
                        markdown.append((name, raw))
                if layout_pages:
                    return [
                        PageExtraction(
                            page_number=no,
                            text=sanitize_extracted_text(text),
                            extraction_method="sarvam_ocr",
                            language=language,
                            quality_score=0.9 if len(text) > 40 else 0.4,
                        )
                        for no, text in sorted(layout_pages.items())
                    ]
                if len(markdown) > 1 and all(_page_index(n) is not None for n, _ in markdown):
                    markdown.sort(key=lambda item: _page_index(item[0]) or 0)
                    return [
                        PageExtraction(
                            page_number=i,
                            text=sanitize_extracted_text(text),
                            extraction_method="sarvam_ocr",
                            language=language,
                            quality_score=0.85,
                        )
                        for i, (_, text) in enumerate(markdown, start=1)
                    ]
                merged = "\n\n".join(text for _, text in markdown).strip()
                return _split_markdown_pages(merged, language, method="sarvam_ocr")

        text = content.decode("utf-8", errors="replace")
        return _split_markdown_pages(text, language, method="sarvam_ocr")


def tesseract_ocr_image(
    image_bytes: bytes,
    *,
    settings: Optional[Settings] = None,
    language: Optional[str] = None,
) -> str:
    settings = settings or get_settings()
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("pytesseract/Pillow not installed") from exc

    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    image = Image.open(io.BytesIO(image_bytes))
    lang = language or settings.tesseract_lang
    # Map BCP-47-ish codes to tesseract packs when possible.
    lang_map = {
        "en": "eng",
        "en-in": "eng",
        "hi": "hin",
        "hi-in": "hin",
        "kn": "kan",
        "kn-in": "kan",
        "ta": "tam",
        "ta-in": "tam",
        "te": "tel",
        "te-in": "tel",
        "bn": "ben",
        "bn-in": "ben",
        "mr": "mar",
        "mr-in": "mar",
    }
    tess_lang = lang_map.get((lang or "").lower(), settings.tesseract_lang)
    return pytesseract.image_to_string(image, lang=tess_lang) or ""


def _split_markdown_pages(
    text: str,
    language: str,
    *,
    method: str,
) -> List[PageExtraction]:
    # Sarvam may insert page markers; otherwise treat as one block split by form feed.
    parts = [p.strip() for p in text.split("\f") if p.strip()]
    if len(parts) <= 1:
        # Heuristic page breaks on markdown horizontal rules sometimes used by parsers.
        alt = [p.strip() for p in text.split("\n---\n") if p.strip()]
        parts = alt if len(alt) > 1 else [text.strip()]

    pages: List[PageExtraction] = []
    for i, part in enumerate(parts, start=1):
        part = sanitize_extracted_text(part)
        pages.append(
            PageExtraction(
                page_number=i,
                text=part,
                extraction_method=method,
                language=language,
                quality_score=0.85 if len(part) > 40 else 0.4,
            )
        )
    return pages or [
        PageExtraction(
            page_number=1,
            text="",
            extraction_method=method,
            language=language,
            quality_score=0.0,
        )
    ]


def _mime_for(path: Path) -> str:
    suffix = path.suffix.lower()
    return {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".zip": "application/zip",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".txt": "text/plain",
    }.get(suffix, "application/octet-stream")
