"""Grounded answer generation with citations / abstention."""

from __future__ import annotations

import logging
from typing import List, Optional

from app.config import Settings, get_settings
from app.core.llm import LLMClient
from app.models.schemas import RetrievedChunk

logger = logging.getLogger(__name__)


class AnswerGenerator:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.llm = LLMClient(self.settings)

    def generate(self, question: str, sources: List[RetrievedChunk]) -> tuple[str, bool]:
        if not sources:
            return (
                "I could not find sufficient evidence in the uploaded document to answer that.",
                True,
            )

        if not self.llm.available:
            return self._extractive_answer(question, sources), False

        context_blocks = []
        for i, src in enumerate(sources, start=1):
            page = src.page_start or "?"
            section = src.section_title or src.chunk_title or "Section"
            body = src.parent_text or src.chunk_text
            context_blocks.append(
                f"[{i}] Page {page} · {section}\n{body[:1800]}"
            )
        context = "\n\n".join(context_blocks)

        messages = [
            {
                "role": "system",
                "content": (
                    "You are Ponyo, DocIntel's unpaid lawyer — a friendly, slightly playful document guide. "
                    "You help people understand the uploaded contract using ONLY the provided evidence "
                    "from the document analysis (retrieved passages, clause context, and verified facts). "
                    "Write in plain, everyday language — short sentences, warm and clear, like a helpful "
                    "junior lawyer who refuses to bill anyone. Avoid jargon unless you briefly explain it. "
                    "You may sign off vibe as Ponyo occasionally, but never invent credentials or legal advice. "
                    "Lead with the direct answer in 1–2 short sentences, then add structure when it helps. "
                    "When listing amounts, dates, conditions, or multiple points, use a short Markdown bullet list "
                    "(`- **Label:** detail`). Bold key terms and figures with **double asterisks**. "
                    "Keep formatting light — no headings, no tables, no code fences. "
                    "Include concrete numbers, dates, durations, amounts, and named exceptions from the evidence. "
                    "Cite sources inline as [1], [2], etc. "
                    "If the evidence is not enough, say so honestly and what is missing. "
                    "Do not give legal advice; only explain what the document itself says. "
                    "Do not narrate your reasoning or say 'Final answer:'. Just reply to the user."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\n"
                    f"Evidence from the analyzed document:\n{context}"
                ),
            },
        ]
        try:
            # Thinking models burn tokens on hidden reasoning — keep headroom.
            answer = self.llm.chat(messages, temperature=0.1, max_tokens=1200)
            abstained = _looks_like_abstention(answer)
            return answer, abstained
        except Exception:
            logger.exception("LLM answer generation failed")
            return self._extractive_answer(question, sources), False

    def _extractive_answer(
        self, question: str, sources: List[RetrievedChunk]
    ) -> str:
        top = sources[0]
        page = top.page_start or "?"
        section = top.section_title or top.chunk_title or "Relevant section"
        excerpt = (top.parent_text or top.chunk_text).strip()
        excerpt = excerpt if len(excerpt) <= 600 else excerpt[:597] + "..."
        return (
            f"Based on the document (page {page}, {section}):\n\n{excerpt}\n\n"
            f"(LLM is not configured — showing the top retrieved passage for: {question})"
        )


def _looks_like_abstention(answer: str) -> bool:
    lower = answer.lower()
    markers = [
        "could not find",
        "cannot find",
        "not find sufficient",
        "no evidence",
        "not mentioned",
        "insufficient evidence",
    ]
    return any(m in lower for m in markers)
