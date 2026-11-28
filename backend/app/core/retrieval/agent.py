"""Bounded agentic retrieval: rewrite → hybrid search → rerank → optional retry."""

from __future__ import annotations

import logging
from typing import List, Optional, Tuple
from uuid import UUID

from app.config import Settings, get_settings
from app.core.embeddings.embedder import Embedder
from app.core.llm import LLMClient
from app.core.retrieval.reranker import rerank
from app.core.storage.repository import DocumentRepository
from app.models.schemas import RetrievedChunk

logger = logging.getLogger(__name__)


class RetrievalAgent:
    def __init__(
        self,
        repo: DocumentRepository,
        embedder: Embedder,
        *,
        settings: Optional[Settings] = None,
    ) -> None:
        self.repo = repo
        self.embedder = embedder
        self.settings = settings or get_settings()
        self.llm = LLMClient(self.settings)

    def retrieve(
        self,
        question: str,
        *,
        document_id: Optional[UUID] = None,
        top_k: Optional[int] = None,
    ) -> Tuple[List[RetrievedChunk], int]:
        top_k = top_k or self.settings.retrieval_top_k
        rerank_k = self.settings.rerank_top_k
        queries = self._plan_queries(question)

        rounds = 0
        merged: List[RetrievedChunk] = []
        seen = set()

        for query in queries:
            rounds += 1
            hits = self._search(query, document_id=document_id, top_k=top_k)
            for hit in hits:
                key = str(hit.id) if hit.id else hit.chunk_text[:80]
                if key in seen:
                    continue
                seen.add(key)
                merged.append(hit)

            ranked = rerank(question, merged, top_k=rerank_k)
            if self._evidence_sufficient(question, ranked):
                return ranked, rounds

            if rounds > self.settings.max_agent_retries:
                break

            # One refined retry if evidence is weak.
            refined = self._refine_query(question, ranked)
            if refined and refined not in queries:
                queries.append(refined)

        return rerank(question, merged, top_k=rerank_k), max(rounds, 1)

    def _search(
        self,
        query: str,
        *,
        document_id: Optional[UUID],
        top_k: int,
    ) -> List[RetrievedChunk]:
        embedding = self.embedder.embed_query(query)
        return self.repo.hybrid_search(
            embedding,
            query_text=query,
            document_id=document_id,
            top_k=top_k,
        )

    def _plan_queries(self, question: str) -> List[str]:
        queries = [question.strip()]
        # Deterministic expansions for legal-ish questions.
        lower = question.lower()
        expansions = []
        if "terminat" in lower or "fired" in lower or "end the" in lower:
            expansions.append("termination notice period material breach")
        if "confidential" in lower or "disclose" in lower or "secret" in lower:
            expansions.append("confidentiality non-disclosure proprietary information")
        if "liab" in lower or "damages" in lower or "indemn" in lower:
            expansions.append("liability indemnification damages limitation")
        if "pay" in lower or "fee" in lower or "invoice" in lower:
            expansions.append("payment fees invoice due date")

        for exp in expansions:
            if exp not in queries:
                queries.append(exp)

        if self.llm.available and (" and " in lower or "?" in question):
            try:
                rewritten = self.llm.chat(
                    [
                        {
                            "role": "system",
                            "content": (
                                "Rewrite the user question into one concise search query "
                                "for a contract/document retrieval system. "
                                "Return only the query text."
                            ),
                        },
                        {"role": "user", "content": question},
                    ],
                    temperature=0.0,
                    max_tokens=80,
                )
                if rewritten and rewritten.lower() not in {q.lower() for q in queries}:
                    queries.insert(1, rewritten)
            except Exception:
                logger.exception("Query rewrite failed")

        return queries[:4]

    def _evidence_sufficient(self, question: str, chunks: List[RetrievedChunk]) -> bool:
        if not chunks:
            return False
        if chunks[0].score >= 0.55:
            return True
        # Soft check: at least one chunk shares content words with the question.
        q_terms = {t for t in question.lower().split() if len(t) > 3}
        for chunk in chunks[:3]:
            text_terms = set(chunk.chunk_text.lower().split())
            if len(q_terms.intersection(text_terms)) >= 2:
                return True
        return False

    def _refine_query(self, question: str, chunks: List[RetrievedChunk]) -> Optional[str]:
        if not self.llm.available:
            return f"{question} contract clause conditions"
        evidence = "\n".join(c.chunk_text[:240] for c in chunks[:2]) or "(none)"
        try:
            return self.llm.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "Given a question and weak evidence, propose one better search query. "
                            "Return only the query."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Question: {question}\nEvidence:\n{evidence}",
                    },
                ],
                temperature=0.0,
                max_tokens=80,
            )
        except Exception:
            logger.exception("Query refinement failed")
            return None
