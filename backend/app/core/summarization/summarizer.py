"""Extractive (TextRank-like) + optional LLM abstractive plain-language summaries."""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from typing import List, Optional

from app.config import Settings, get_settings
from app.core.classification.extract_fields import extract_clause_fields
from app.core.llm import LLMClient
from app.core.preprocessing.clean import clean_clause_excerpt
from app.core.summarization.fact_preservation import build_fact_preserving_summary
from app.models.schemas import ChunkRecord, ClauseSummary

logger = logging.getLogger(__name__)


class Summarizer:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.llm = LLMClient(self.settings)

    def summarize_clauses(self, chunks: List[ChunkRecord]) -> List[ClauseSummary]:
        # Multi-label: keep the strongest child evidence per clause type.
        best: dict[str, tuple[ChunkRecord, float]] = {}
        for chunk in chunks:
            if chunk.chunk_type != "child":
                continue
            label_scores = _chunk_label_scores(chunk)
            for label, conf in label_scores:
                if label == "other":
                    continue
                # Drop weak multi-label noise (e.g. force-majeure table → data_protection).
                if conf < 0.35:
                    continue
                current = best.get(label)
                if current is None or conf > current[1]:
                    best[label] = (chunk, conf)

        # Professor brief types first, then the rest alphabetically.
        priority = ["termination", "liability", "confidentiality", "indemnification", "payment"]
        ordered = sorted(
            best.keys(),
            key=lambda lab: (
                priority.index(lab) if lab in priority else len(priority),
                lab,
            ),
        )

        summaries: List[ClauseSummary] = []
        for label in ordered:
            chunk, conf = best[label]
            source = clean_clause_excerpt(chunk.chunk_text)
            fields = extract_clause_fields(label, source)
            # Fact-preservation layer: verified fields → summary (no LLM omission).
            plain = build_fact_preserving_summary(label, source, fields)
            if not plain or len(plain) < 40:
                plain = extractive_summary(source, max_sentences=4)
            summaries.append(
                ClauseSummary(
                    clause_type=label,
                    original_excerpt=_trim(source, 1200),
                    plain_summary=plain,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    confidence=conf,
                    extracted_fields=fields,
                )
            )
        return summaries

    def plain_language(self, text: str, *, clause_type: str = "") -> str:
        fields = extract_clause_fields(clause_type, text)
        preserved = build_fact_preserving_summary(clause_type, text, fields)
        if preserved:
            return preserved
        return extractive_summary(text, max_sentences=4)


def extractive_summary(text: str, max_sentences: int = 3) -> str:
    """Simple TextRank-ish sentence scoring with TF cosine similarity."""
    sentences = _split_sentences(text)
    if len(sentences) <= max_sentences:
        return " ".join(sentences)

    tokens = [_tokenize(s) for s in sentences]
    n = len(sentences)
    scores = [0.0] * n
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            scores[i] += _tf_cosine(tokens[i], tokens[j])

    # Prefer earlier informative sentences slightly.
    ranked = sorted(
        range(n),
        key=lambda i: (scores[i] + (0.05 * (n - i) / n), len(sentences[i])),
        reverse=True,
    )
    chosen = sorted(ranked[:max_sentences])
    return " ".join(sentences[i] for i in chosen)


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 20]


def _tokenize(text: str) -> Counter:
    words = re.findall(r"[A-Za-z0-9']+", text.lower())
    stop = {
        "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "by",
        "with", "as", "at", "is", "are", "be", "this", "that", "such",
    }
    return Counter(w for w in words if w not in stop and len(w) > 2)


def _tf_cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    keys = set(a) | set(b)
    dot = sum(a[k] * b[k] for k in keys)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _chunk_label_scores(chunk: ChunkRecord) -> List[tuple[str, float]]:
    meta_labels = (chunk.metadata or {}).get("clause_labels") or []
    out: List[tuple[str, float]] = []
    if isinstance(meta_labels, list) and meta_labels:
        for item in meta_labels:
            if not isinstance(item, dict):
                continue
            lab = str(item.get("label") or "").lower().strip()
            if not lab:
                continue
            try:
                score = float(item.get("score") or 0.0)
            except (TypeError, ValueError):
                score = 0.0
            out.append((lab, score))
        return out
    lab = (chunk.clause_label or "other").lower()
    return [(lab, float(chunk.clause_confidence or 0.0))]


def _trim(text: str, n: int) -> str:
    text = text.strip()
    return text if len(text) <= n else text[: n - 3].rstrip() + "..."


_META_HINTS = (
    "attempt ",
    "let me ",
    "final check",
    "this flows",
    "this is good",
    "that's 3 sentences",
    "that's 2 sentences",
    "double-check",
    "verify:",
    "i can make",
    "all key details",
    "constraints:",
    "do not invent",
    "plain english for non-lawyer",
)


def _looks_like_meta(text: str) -> bool:
    lower = text.lower().strip()
    if any(lower.startswith(h) for h in _META_HINTS):
        return True
    hits = sum(1 for h in _META_HINTS if h in lower)
    return hits >= 2


def _clean_summary_output(text: str) -> str:
    """Strip thinking leaks / quoted drafts from summarizer output."""
    text = (text or "").strip()
    if not text:
        return ""
    # Prefer the last fenced/quoted draft if the model self-edited.
    quoted = re.findall(r'"([^"\n]{40,})"', text)
    if quoted and _looks_like_meta(text):
        return quoted[-1].strip()
    # Drop leading "Attempt N:" / checklist blocks; keep last solid paragraph.
    if _looks_like_meta(text):
        parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        for part in reversed(parts):
            cleaned = re.sub(r"^(?:Attempt\s*\d+\s*:|Final check\s*:)\s*", "", part, flags=re.I)
            cleaned = cleaned.strip().strip('"')
            if cleaned and not _looks_like_meta(cleaned) and len(cleaned) > 40:
                return cleaned
    return text
