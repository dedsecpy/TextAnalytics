"""Document intelligence service: verified facts + section-scoped clause report, cached per document."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence
from uuid import UUID

from app.core.facts.clauses import build_clause_report
from app.core.facts.engine import Fact, FactEngine, Section, Unit, build_units, facts_from_json, facts_to_json
from app.models.schemas import ClauseSummary, PageExtraction

logger = logging.getLogger(__name__)


@dataclass
class DocumentAnalysis:
    units: List[Unit]
    sections: List[Section]
    facts: List[Fact]
    clauses: List[ClauseSummary]


class DocumentIntelligence:
    def __init__(self, repo, classifier=None, llm=None, *, max_cache: int = 32) -> None:
        self.repo = repo
        self.classifier = classifier
        self.llm = llm
        self.engine = FactEngine()
        self._cache: Dict[str, DocumentAnalysis] = {}
        self._lock = threading.Lock()
        self._max_cache = max_cache

    def analyze_pages(
        self,
        pages: Sequence[PageExtraction],
        *,
        extra_facts: Sequence[Fact] = (),
    ) -> DocumentAnalysis:
        units, sections = build_units(pages)
        facts = self.engine.extract(units)
        known = {(f.field, f.normalized) for f in facts}
        facts.extend(f for f in extra_facts if (f.field, f.normalized) not in known)
        clauses = build_clause_report(units, sections, facts, classifier=self.classifier)
        return DocumentAnalysis(units, sections, facts, clauses)

    def discover(self, analysis: DocumentAnalysis) -> List[Fact]:
        if self.llm is None:
            return []
        return self.engine.discover_with_llm(self.llm, analysis.units, analysis.facts)

    def for_document(self, document_id: UUID, *, refresh: bool = False) -> Optional[DocumentAnalysis]:
        key = str(document_id)
        with self._lock:
            if not refresh and key in self._cache:
                return self._cache[key]
        pages = self.repo.get_pages(document_id)
        if not pages:
            return None
        doc = self.repo.get_document(document_id)
        stored = facts_from_json(((doc.metadata or {}) if doc else {}).get("llm_facts") or [])
        analysis = self.analyze_pages(pages, extra_facts=stored)
        self.remember(document_id, analysis)
        return analysis

    def remember(self, document_id: UUID, analysis: DocumentAnalysis) -> None:
        with self._lock:
            if len(self._cache) >= self._max_cache:
                self._cache.pop(next(iter(self._cache)))
            self._cache[str(document_id)] = analysis


__all__ = ["DocumentAnalysis", "DocumentIntelligence", "facts_to_json"]
