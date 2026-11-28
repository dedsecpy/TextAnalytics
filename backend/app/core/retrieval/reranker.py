"""Lightweight lexical+semantic reranker (no extra model required)."""

from __future__ import annotations

import re
from typing import List

from app.models.schemas import RetrievedChunk


def rerank(query: str, chunks: List[RetrievedChunk], top_k: int) -> List[RetrievedChunk]:
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    # Keep section-number queries sticky.
    section_hits = set(re.findall(r"(?:section|clause|article)\s*[\d.]+", query.lower()))

    scored: List[RetrievedChunk] = []
    for chunk in chunks:
        text = f"{chunk.chunk_title or ''} {chunk.section_title or ''} {chunk.chunk_text}".lower()
        overlap = len(terms.intersection(set(re.findall(r"[a-z0-9]+", text))))
        bonus = 0.0
        for hit in section_hits:
            if hit.replace(" ", "") in text.replace(" ", ""):
                bonus += 0.2
        if chunk.clause_label and chunk.clause_label in query.lower():
            bonus += 0.1
        new_score = float(chunk.score) + 0.02 * overlap + bonus
        scored.append(chunk.model_copy(update={"score": new_score}))

    scored.sort(key=lambda c: c.score, reverse=True)
    return scored[:top_k]
