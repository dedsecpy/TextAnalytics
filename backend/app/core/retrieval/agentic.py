"""
Agentic RAG orchestrator.

Goes beyond single-shot retrieval: it plans, decomposes multi-hop questions,
runs an iterative retrieve → reflect → decide loop, synthesizes a grounded
answer, then self-verifies that answer against the evidence and retries once
if it is not grounded.

Document-type agnostic: works for contracts, research papers, or any
semi-structured document. All LLM steps degrade to deterministic fallbacks so
the loop still runs without a model.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from app.config import Settings, get_settings
from app.core.embeddings.embedder import Embedder
from app.core.llm import LLMClient
from app.core.qa.generator import AnswerGenerator, _looks_like_abstention
from app.core.retrieval.agent import RetrievalAgent
from app.core.retrieval.reranker import rerank
from app.core.storage.repository import DocumentRepository
from app.models.schemas import AgentStep, RetrievedChunk

logger = logging.getLogger(__name__)


class AgenticRAG:
    def __init__(
        self,
        repo: DocumentRepository,
        embedder: Embedder,
        *,
        settings: Optional[Settings] = None,
        retriever: Optional[RetrievalAgent] = None,
        answerer: Optional[AnswerGenerator] = None,
        intel=None,
    ) -> None:
        self.settings = settings or get_settings()
        self.repo = repo
        self.embedder = embedder
        self.retriever = retriever or RetrievalAgent(repo, embedder, settings=self.settings)
        self.answerer = answerer or AnswerGenerator(self.settings)
        self.llm = LLMClient(self.settings)
        self.intel = intel
        self.max_steps = getattr(self.settings, "agent_max_steps", 6)

    # ------------------------------------------------------------ fact tool
    def _fact_lookup(
        self, queries: List[str], document_id: Optional[UUID]
    ) -> Tuple[List[RetrievedChunk], List[Dict]]:
        """Verified-fact tool: sentence-level values with evidence, cross-checked at ingest."""
        if self.intel is None or document_id is None:
            return [], []
        try:
            analysis = self.intel.for_document(document_id)
        except Exception:
            logger.exception("Fact lookup failed")
            return [], []
        if analysis is None or not analysis.facts:
            return [], []
        picked: Dict[Tuple[str, str], Tuple[object, float]] = {}
        for q in queries:
            for fact, score in self.intel.engine.lookup(q, analysis.facts):
                key = (fact.field, fact.normalized)
                if key not in picked or picked[key][1] < score:
                    picked[key] = (fact, score)
        chunks: List[RetrievedChunk] = []
        used: List[Dict] = []
        for fact, score in sorted(picked.values(), key=lambda x: -x[1])[:5]:
            note = ""
            if fact.corroborated_by:
                refs = ", ".join(f"p.{r['page']}" for r in fact.corroborated_by[:2])
                note = f" Cross-checked against {refs}."
            if fact.conflicts:
                alts = "; ".join(f"{r['value']} (p.{r['page']}, {r['section']})" for r in fact.conflicts[:3])
                note += f" Other values stated elsewhere: {alts}."
            chunks.append(
                RetrievedChunk(
                    document_id=document_id,
                    chunk_text=(
                        f"Verified fact — {fact.label}: {fact.value}. "
                        f'Source sentence (page {fact.page}, {fact.section}): "{fact.evidence}"{note}'
                    ),
                    chunk_title="verified fact",
                    section_title=fact.section,
                    clause_label=fact.clause_type,
                    page_start=fact.page,
                    page_end=fact.page,
                    score=round(0.9 + 0.1 * score, 3),
                )
            )
            used.append(fact.to_dict())
        return chunks, used

    # ------------------------------------------------------------------ run
    def run(
        self,
        question: str,
        *,
        document_id: Optional[UUID] = None,
        top_k: Optional[int] = None,
    ) -> Dict:
        trace: List[AgentStep] = []
        step = 0

        # 1) Plan: decompose into sub-questions (multi-hop aware).
        sub_questions = self._decompose(question)
        step += 1
        trace.append(
            AgentStep(
                step=step,
                action="decompose",
                detail=f"Planned {len(sub_questions)} sub-question(s).",
                decision="multi-hop" if len(sub_questions) > 1 else "single-hop",
            )
        )

        # 2) Verified-fact tool before free-text search.
        fact_chunks, used_facts = self._fact_lookup([question, *sub_questions], document_id)
        step += 1
        trace.append(
            AgentStep(
                step=step,
                action="facts",
                detail=(
                    f"Matched {len(fact_chunks)} verified fact(s): "
                    + ", ".join(f"{f['label']} = {f['value']}" for f in used_facts[:4])
                    if fact_chunks
                    else "No verified fact matches; relying on retrieval."
                ),
                hits=len(fact_chunks),
                decision="facts found" if fact_chunks else "none",
            )
        )

        # 3) Iterative retrieval per sub-question with reflection.
        gathered: List[RetrievedChunk] = []
        seen = set()
        total_rounds = 0
        for sq in sub_questions:
            hits, rounds = self.retriever.retrieve(
                sq, document_id=document_id, top_k=top_k
            )
            total_rounds += rounds
            step += 1
            trace.append(
                AgentStep(
                    step=step,
                    action="search",
                    detail=f"Retrieved for sub-question.",
                    query=sq,
                    hits=len(hits),
                )
            )
            for h in hits:
                key = str(h.id) if h.id else h.chunk_text[:80]
                if key not in seen:
                    seen.add(key)
                    gathered.append(h)

            # Reflect: is this sub-question covered?
            covered, reason = self._reflect(sq, hits)
            step += 1
            trace.append(
                AgentStep(
                    step=step,
                    action="reflect",
                    detail=reason,
                    query=sq,
                    decision="sufficient" if covered else "insufficient",
                )
            )
            if not covered and step < self.max_steps:
                extra = self._followup_query(sq, hits)
                if extra:
                    more = self.retriever._search(
                        extra, document_id=document_id, top_k=top_k or self.settings.retrieval_top_k
                    )
                    step += 1
                    trace.append(
                        AgentStep(
                            step=step,
                            action="retry",
                            detail="Expanded search after weak coverage.",
                            query=extra,
                            hits=len(more),
                        )
                    )
                    for h in more:
                        key = str(h.id) if h.id else h.chunk_text[:80]
                        if key not in seen:
                            seen.add(key)
                            gathered.append(h)

        # 4) Rank the free-text evidence, then pin verified facts on top.
        ranked = fact_chunks + rerank(question, gathered, top_k=max(self.settings.rerank_top_k, 6))

        # 5) Synthesize grounded answer.
        answer, abstained = self.answerer.generate(question, ranked)
        step += 1
        trace.append(
            AgentStep(
                step=step,
                action="synthesize",
                detail="Generated grounded answer from merged evidence.",
                hits=len(ranked),
            )
        )

        # 6) Self-verify groundedness; one retry with wider net if ungrounded.
        grounded, vreason = self._verify(question, answer, ranked, abstained)
        step += 1
        trace.append(
            AgentStep(
                step=step,
                action="verify",
                detail=vreason,
                decision="grounded" if grounded else "ungrounded",
            )
        )
        if not grounded and not abstained and step < self.max_steps + 2:
            wider = self.retriever._search(
                question,
                document_id=document_id,
                top_k=(top_k or self.settings.retrieval_top_k) * 2,
            )
            for h in wider:
                key = str(h.id) if h.id else h.chunk_text[:80]
                if key not in seen:
                    seen.add(key)
                    gathered.append(h)
            ranked = fact_chunks + rerank(question, gathered, top_k=max(self.settings.rerank_top_k, 8))
            answer, abstained = self.answerer.generate(question, ranked)
            grounded, vreason = self._verify(question, answer, ranked, abstained)
            step += 1
            trace.append(
                AgentStep(
                    step=step,
                    action="retry",
                    detail="Re-synthesized after wider retrieval. " + vreason,
                    decision="grounded" if grounded else "ungrounded",
                    hits=len(ranked),
                )
            )

        confidence = self._confidence(ranked, grounded, abstained)
        if fact_chunks and grounded and not abstained:
            confidence = max(confidence, round(max(f["confidence"] for f in used_facts), 2))
        return {
            "facts": used_facts,
            "answer": answer,
            "sources": ranked,
            "abstained": abstained,
            "rounds": max(total_rounds, 1),
            "sub_questions": sub_questions,
            "trace": trace,
            "grounded": grounded,
            "confidence": confidence,
        }

    # -------------------------------------------------------------- planning
    def _decompose(self, question: str) -> List[str]:
        q = question.strip()
        if self.llm.available:
            try:
                data = self.llm.chat_json(
                    [
                        {
                            "role": "system",
                            "content": (
                                "You plan retrieval for a document QA agent that works on "
                                "contracts, research papers, and other semi-structured documents. "
                                "Break the user's question into 1-3 atomic sub-questions that can "
                                "each be answered by one passage. If the question is already atomic, "
                                "return it unchanged. Return JSON only: "
                                '{"sub_questions": ["...", "..."]}'
                            ),
                        },
                        {"role": "user", "content": q},
                    ],
                    temperature=0.0,
                    max_tokens=300,
                )
                if isinstance(data, dict):
                    subs = data.get("sub_questions")
                    if isinstance(subs, list):
                        cleaned = [str(s).strip() for s in subs if str(s).strip()]
                        if cleaned:
                            return cleaned[:3]
            except Exception:
                logger.exception("Decompose failed; using deterministic split")
        return self._deterministic_split(q)

    @staticmethod
    def _deterministic_split(question: str) -> List[str]:
        # Split on conjunctions / multiple question marks for a cheap multi-hop.
        parts = re.split(r"\s+and\s+|\s*;\s*|\?\s+", question)
        parts = [p.strip(" ?.") for p in parts if len(p.strip(" ?.")) > 8]
        if len(parts) >= 2:
            return [p if p.endswith("?") else p + "?" for p in parts][:3]
        return [question.strip()]

    # ------------------------------------------------------------- reflection
    def _reflect(self, sub_question: str, hits: List[RetrievedChunk]) -> Tuple[bool, str]:
        if not hits:
            return False, "No passages retrieved."
        top = hits[0]
        if top.score >= 0.5:
            return True, f"Top passage score {top.score:.2f} covers the sub-question."
        q_terms = {t for t in re.findall(r"[a-z0-9]{4,}", sub_question.lower())}
        for h in hits[:3]:
            overlap = q_terms.intersection(set(re.findall(r"[a-z0-9]{4,}", h.chunk_text.lower())))
            if len(overlap) >= 2:
                return True, f"Lexical overlap ({len(overlap)} terms) supports coverage."
        return False, f"Weak coverage (top score {top.score:.2f})."

    def _followup_query(self, sub_question: str, hits: List[RetrievedChunk]) -> Optional[str]:
        if not self.llm.available:
            return f"{sub_question} definition conditions exceptions"
        evidence = "\n".join(h.chunk_text[:200] for h in hits[:2]) or "(none)"
        try:
            out = self.llm.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "The current evidence is weak. Propose ONE better search query "
                            "to find the missing information. Return only the query."
                        ),
                    },
                    {"role": "user", "content": f"Sub-question: {sub_question}\nEvidence:\n{evidence}"},
                ],
                temperature=0.0,
                max_tokens=60,
            )
            out = (out or "").strip().strip('"')
            return out or None
        except Exception:
            logger.exception("Follow-up query failed")
            return None

    # ----------------------------------------------------------- verification
    def _verify(
        self,
        question: str,
        answer: str,
        sources: List[RetrievedChunk],
        abstained: bool,
    ) -> Tuple[bool, str]:
        if abstained:
            return True, "Agent abstained; nothing to hallucinate."
        if not sources:
            return False, "No evidence backing the answer."
        if not self.llm.available:
            # Lexical grounding check: key numbers in answer should appear in evidence.
            nums = set(re.findall(r"\d+", answer))
            ev = " ".join(s.chunk_text for s in sources)
            ev_nums = set(re.findall(r"\d+", ev))
            if nums and not nums.issubset(ev_nums | {""}):
                missing = nums - ev_nums
                return False, f"Numbers {sorted(missing)} not found in evidence."
            return True, "Lexical grounding check passed."
        evidence = "\n\n".join(
            f"[{i+1}] {s.chunk_text[:700]}" for i, s in enumerate(sources[:10])
        )
        try:
            data = self.llm.chat_json(
                [
                    {
                        "role": "system",
                        "content": (
                            "You are a strict fact-checker. Decide whether EVERY claim in the "
                            "answer is supported by the evidence. Return JSON only: "
                            '{"grounded": true/false, "reason": "short"}'
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Answer:\n{answer}\n\nEvidence:\n{evidence}",
                    },
                ],
                temperature=0.0,
                max_tokens=1500,
            )
            if isinstance(data, dict) and "grounded" in data:
                grounded = bool(data.get("grounded"))
                return grounded, str(data.get("reason") or "")[:200]
        except Exception:
            logger.exception("Verification failed; defaulting to lexical check")
        return self._lexical_grounding(answer, sources)

    @staticmethod
    def _lexical_grounding(answer: str, sources: List[RetrievedChunk]) -> Tuple[bool, str]:
        nums = set(re.findall(r"\d+(?:[.,]\d+)?", answer))
        ev_nums = set(re.findall(r"\d+(?:[.,]\d+)?", " ".join(s.chunk_text for s in sources)))
        missing = nums - ev_nums
        if missing:
            return False, f"Lexical check: numbers {sorted(missing)} not found in evidence."
        return True, "Lexical check: every number in the answer appears in the evidence."

    @staticmethod
    def _confidence(
        sources: List[RetrievedChunk], grounded: Optional[bool], abstained: bool
    ) -> float:
        if abstained:
            return 0.2
        if not sources:
            return 0.1
        top = min(0.95, max(0.3, float(sources[0].score)))
        if grounded is False:
            top *= 0.5
        return round(top, 2)
