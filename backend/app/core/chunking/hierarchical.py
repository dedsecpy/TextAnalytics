"""Structure-first hierarchical (parent/child) chunking."""

from __future__ import annotations

import logging
from typing import List, Optional, Tuple

from app.config import Settings, get_settings
from app.core.chunking.llm_assisted import propose_segment_boundaries
from app.core.chunking.structural import pages_to_sections
from app.core.preprocessing.clean import clean_page_text
from app.models.schemas import ChunkRecord, PageExtraction, SectionNode

logger = logging.getLogger(__name__)


def build_hierarchical_chunks(
    pages: List[PageExtraction],
    *,
    settings: Optional[Settings] = None,
    use_llm_assist: bool = True,
) -> Tuple[List[SectionNode], List[ChunkRecord]]:
    """
    Build parent section chunks + child passage chunks.

    Parent chunks carry broad context; child chunks are indexed for retrieval.
    parent_index on a child points into the returned chunk list (parent position).
    """
    settings = settings or get_settings()
    cleaned_pages = [
        page.model_copy(update={"text": clean_page_text(page.text)}) for page in pages
    ]
    sections = pages_to_sections(cleaned_pages)

    chunks: List[ChunkRecord] = []
    for section in sections:
        if not section.text.strip():
            continue

        parent_idx = len(chunks)
        parent_text = _trim(section.text, settings.chunk_parent_max_chars)
        chunks.append(
            ChunkRecord(
                chunk_text=parent_text,
                chunk_title=section.title,
                section_title=section.title,
                chunk_type="parent",
                page_start=section.page_start,
                page_end=section.page_end,
                language=cleaned_pages[0].language if cleaned_pages else None,
                token_estimate=_estimate_tokens(parent_text),
                metadata={"level": section.level},
            )
        )

        children = _split_section_to_children(
            section,
            settings=settings,
            use_llm_assist=use_llm_assist,
        )
        for child in children:
            child.parent_index = parent_idx
            child.section_title = section.title
            child.page_start = child.page_start or section.page_start
            child.page_end = child.page_end or section.page_end
            child.language = cleaned_pages[0].language if cleaned_pages else None
            chunks.append(child)

    if not any(c.chunk_type == "child" for c in chunks):
        # Absolute fallback: whole document as one parent + sliding children.
        full = "\n\n".join(p.text for p in cleaned_pages if p.text.strip())
        if full:
            chunks = _fallback_window_chunks(full, cleaned_pages, settings)

    return sections, chunks


def _split_section_to_children(
    section: SectionNode,
    *,
    settings: Settings,
    use_llm_assist: bool,
) -> List[ChunkRecord]:
    text = section.text.strip()
    max_chars = settings.chunk_child_max_chars
    overlap = settings.chunk_child_overlap

    # Short section → single child.
    if len(text) <= max_chars:
        return [
            ChunkRecord(
                chunk_text=text,
                chunk_title=section.title,
                chunk_type="child",
                page_start=section.page_start,
                page_end=section.page_end,
                token_estimate=_estimate_tokens(text),
                metadata={"strategy": "whole_section"},
            )
        ]

    # LLM assist for long unstructured sections.
    if use_llm_assist and len(text) > max_chars * 1.5:
        proposed = propose_segment_boundaries(
            section.title,
            text,
            max_chars=max_chars,
            settings=settings,
        )
        if proposed:
            children: List[ChunkRecord] = []
            covered = 0
            for seg in proposed:
                seg_text = _trim(seg["text"], max_chars)
                if not seg_text:
                    continue
                covered += len(seg_text)
                children.append(
                    ChunkRecord(
                        chunk_text=seg_text,
                        chunk_title=seg.get("title") or section.title,
                        chunk_type="child",
                        page_start=section.page_start,
                        page_end=section.page_end,
                        token_estimate=_estimate_tokens(seg_text),
                        metadata={
                            "strategy": "llm_assisted",
                            "reason": seg.get("reason"),
                        },
                    )
                )
            # Thinking models often return partial segmentations — require
            # reasonable coverage or fall back to deterministic windows.
            if children and covered >= max(len(text) * 0.5, max_chars):
                return children
            logger.warning(
                "LLM segments covered %s/%s chars for '%s'; using window split",
                covered,
                len(text),
                section.title[:80],
            )

    # Deterministic paragraph / window split.
    return _window_split(
        text,
        title=section.title,
        max_chars=max_chars,
        overlap=overlap,
        page_start=section.page_start,
        page_end=section.page_end,
        strategy="paragraph_window",
    )


def _window_split(
    text: str,
    *,
    title: str,
    max_chars: int,
    overlap: int,
    page_start: Optional[int],
    page_end: Optional[int],
    strategy: str,
) -> List[ChunkRecord]:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [text]

    children: List[ChunkRecord] = []
    buf: List[str] = []
    size = 0

    def emit() -> None:
        nonlocal buf, size
        if not buf:
            return
        body = "\n\n".join(buf).strip()
        children.append(
            ChunkRecord(
                chunk_text=body,
                chunk_title=title,
                chunk_type="child",
                page_start=page_start,
                page_end=page_end,
                token_estimate=_estimate_tokens(body),
                metadata={"strategy": strategy},
            )
        )
        if overlap > 0 and body:
            tail = body[-overlap:]
            buf = [tail]
            size = len(tail)
        else:
            buf = []
            size = 0

    for para in paragraphs:
        if size + len(para) + 2 > max_chars and buf:
            emit()
        if len(para) > max_chars:
            # Hard-split oversized paragraph.
            start = 0
            while start < len(para):
                piece = para[start : start + max_chars]
                children.append(
                    ChunkRecord(
                        chunk_text=piece,
                        chunk_title=title,
                        chunk_type="child",
                        page_start=page_start,
                        page_end=page_end,
                        token_estimate=_estimate_tokens(piece),
                        metadata={"strategy": strategy, "hard_split": True},
                    )
                )
                start += max_chars - overlap
            buf, size = [], 0
            continue
        buf.append(para)
        size += len(para) + 2

    emit()
    return children


def _fallback_window_chunks(
    full: str,
    pages: List[PageExtraction],
    settings: Settings,
) -> List[ChunkRecord]:
    page_start = pages[0].page_number if pages else 1
    page_end = pages[-1].page_number if pages else 1
    parent = ChunkRecord(
        chunk_text=_trim(full, settings.chunk_parent_max_chars),
        chunk_title="Document",
        section_title="Document",
        chunk_type="parent",
        page_start=page_start,
        page_end=page_end,
        language=pages[0].language if pages else None,
        token_estimate=_estimate_tokens(full),
        metadata={"strategy": "fallback_parent"},
    )
    children = _window_split(
        full,
        title="Document",
        max_chars=settings.chunk_child_max_chars,
        overlap=settings.chunk_child_overlap,
        page_start=page_start,
        page_end=page_end,
        strategy="fallback_window",
    )
    for child in children:
        child.parent_index = 0
        child.section_title = "Document"
        child.language = pages[0].language if pages else None
    return [parent, *children]


def _trim(text: str, max_chars: int) -> str:
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)
