"""LLM-assisted segmentation for sections that lack structure."""

from __future__ import annotations

import logging
from typing import List, Optional

from app.config import Settings, get_settings
from app.core.llm import LLMClient

logger = logging.getLogger(__name__)


def propose_segment_boundaries(
    section_title: str,
    section_text: str,
    *,
    max_chars: int,
    settings: Optional[Settings] = None,
) -> Optional[List[dict]]:
    """
    Ask the LLM for sentence-range segments. Returns None on failure so
    callers can fall back to deterministic splitting.
    """
    settings = settings or get_settings()
    llm = LLMClient(settings)
    if not llm.available:
        return None

    # Keep prompt bounded.
    text = section_text[:8000]
    sentences = _split_sentences(text)
    if len(sentences) < 4:
        return None

    numbered = "\n".join(f"{i+1}. {s}" for i, s in enumerate(sentences))
    messages = [
        {
            "role": "system",
            "content": (
                "You are a document segmentation engine. "
                "Return JSON only. Do not rewrite source text."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Section title: {section_title}\n"
                f"Max characters per segment: {max_chars}\n\n"
                "Numbered sentences:\n"
                f"{numbered}\n\n"
                "Identify distinct semantic topics. Keep related rules and exceptions together. "
                "Return JSON of the form:\n"
                '{'
                '"segments":[{"title":"...","start_sentence":1,"end_sentence":3,"reason":"..."}]'
                "}"
            ),
        },
    ]
    try:
        data = llm.chat_json(messages, temperature=0.0, max_tokens=1200)
        segments = data.get("segments")
        if not isinstance(segments, list) or not segments:
            return None
        cleaned = []
        for seg in segments:
            start = int(seg.get("start_sentence", 0))
            end = int(seg.get("end_sentence", 0))
            if start < 1 or end < start or end > len(sentences):
                continue
            cleaned.append(
                {
                    "title": str(seg.get("title") or section_title),
                    "start_sentence": start,
                    "end_sentence": end,
                    "reason": str(seg.get("reason") or ""),
                    "text": " ".join(sentences[start - 1 : end]),
                }
            )
        return cleaned or None
    except Exception:
        logger.exception("LLM-assisted chunking failed for section=%s", section_title)
        return None


def _split_sentences(text: str) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    for ch in text:
        buf.append(ch)
        if ch in ".?!" and len(buf) > 40:
            parts.append("".join(buf).strip())
            buf = []
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p]
