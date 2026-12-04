"""End-to-end ingest and query orchestration."""

from __future__ import annotations

import logging
import mimetypes
import shutil
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4

from app.config import Settings, get_settings
from app.core.chunking.hierarchical import build_hierarchical_chunks
from app.core.classification.clause_classifier import ClauseClassifier
from app.core.embeddings.embedder import Embedder
from app.core.extraction.hybrid import extract_document
from app.core.facts.clauses import facts_as_models, llm_plain_summaries, verify_summary
from app.core.facts.engine import facts_to_json
from app.core.facts.service import DocumentAnalysis, DocumentIntelligence
from app.core.llm import LLMClient
from app.core.qa.generator import AnswerGenerator
from app.core.retrieval.agent import RetrievalAgent
from app.core.retrieval.agentic import AgenticRAG
from app.core.storage.repository import DocumentRepository, get_repository
from app.core.summarization.summarizer import Summarizer
from app.models.schemas import (
    AnswerResponse,
    DocumentStatus,
    IngestResponse,
    PipelineInfo,
)

logger = logging.getLogger(__name__)


class DocumentPipeline:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.repo: DocumentRepository = get_repository(self.settings)
        self.embedder = Embedder(self.settings)
        self.classifier = ClauseClassifier(self.settings)
        self.summarizer = Summarizer()
        self.retriever = RetrievalAgent(self.repo, self.embedder, settings=self.settings)
        self.answerer = AnswerGenerator(self.settings)
        self.llm = LLMClient(self.settings)
        self.intel = DocumentIntelligence(self.repo, self.classifier, self.llm)
        self.agentic = AgenticRAG(
            self.repo,
            self.embedder,
            settings=self.settings,
            retriever=self.retriever,
            answerer=self.answerer,
            intel=self.intel,
        )

    def ingest_file(
        self,
        source_path: Path,
        *,
        document_type: str = "contract",
        force_ocr: bool = False,
        ocr_language: Optional[str] = None,
        original_name: Optional[str] = None,
    ) -> IngestResponse:
        source_path = Path(source_path)
        if not source_path.exists():
            raise FileNotFoundError(source_path)

        filename = original_name or source_path.name
        dest = self._persist_upload(source_path, filename)
        mime, _ = mimetypes.guess_type(filename)
        mime = mime or "application/octet-stream"

        doc = self.repo.create_document(
            filename=filename,
            original_path=str(dest),
            mime_type=mime,
            document_type=document_type,
        )
        self.repo.update_document(doc.id, status=DocumentStatus.PROCESSING)

        try:
            pages, languages = extract_document(
                dest,
                settings=self.settings,
                force_ocr=force_ocr,
                ocr_language=ocr_language,
            )
            if not any(p.text.strip() for p in pages):
                raise RuntimeError(
                    "No text extracted. Configure SARVAM_API_KEY / Tesseract for scanned PDFs."
                )

            self.repo.save_pages(doc.id, pages)
            # Prefer structure-first windows; LLM assist only as optional
            # enrichment for long unstructured sections (and can fail on
            # thinking models that return prose instead of JSON).
            _, chunks = build_hierarchical_chunks(
                pages,
                settings=self.settings,
                use_llm_assist=False,
            )
            chunks = self.classifier.label_chunks(chunks)

            # Embed child chunks primarily; parents optional for future dual-level search.
            to_embed_idx = [
                i for i, c in enumerate(chunks) if c.chunk_type == "child" and c.chunk_text.strip()
            ]
            vectors = self.embedder.embed_texts([chunks[i].chunk_text for i in to_embed_idx])
            for i, vector in zip(to_embed_idx, vectors):
                chunks[i].embedding = vector

            self.repo.save_chunks(doc.id, chunks)
            extraction_methods = sorted(
                {p.extraction_method for p in pages if p.extraction_method}
            )
            analysis, enrichment = self._analyze_with_enrichment(pages)
            clauses = analysis.clauses
            if not clauses:
                labeled_children = [c for c in chunks if c.chunk_type == "child"]
                clauses = self.summarizer.summarize_clauses(labeled_children)
            clause_labels = sorted({c.clause_type for c in clauses} | _collect_clause_labels(chunks))
            overview = _overview(original_name or filename, clauses, analysis)
            doc = self.repo.update_document(
                doc.id,
                status=DocumentStatus.READY,
                page_count=len(pages),
                languages=languages,
                metadata={
                    "chunk_count": len(chunks),
                    "child_chunks": len(to_embed_idx),
                    "clauses_found": clause_labels,
                    "extraction_methods": extraction_methods,
                    "fact_count": len(analysis.facts),
                    **enrichment,
                },
            )
            self.intel.remember(doc.id, analysis)
            return IngestResponse(
                document=doc,
                pages_processed=len(pages),
                chunks_created=len(chunks),
                clauses_found=clause_labels,
                extraction_methods=extraction_methods,
                languages=languages,
                clauses=clauses,
                facts=facts_as_models(analysis.facts),
                overview=overview,
                pipeline=self._pipeline_info(),
                message="Document ingested successfully",
            )
        except Exception as exc:
            logger.exception("Ingest failed for %s", filename)
            self.repo.update_document(
                doc.id,
                status=DocumentStatus.FAILED,
                error_message=str(exc),
            )
            raise

    def analyze_document(self, document_id: UUID) -> AnswerResponse:
        doc = self.repo.get_document(document_id)
        if not doc:
            raise FileNotFoundError(f"Document {document_id} not found")
        if doc.status != DocumentStatus.READY:
            raise RuntimeError(f"Document status is {doc.status.value}, expected ready")

        analysis, clauses, doc = self._document_report(document_id, doc)
        overview = _overview(doc.filename, clauses, analysis)
        meta = doc.metadata or {}
        return AnswerResponse(
            question="Clause analysis report",
            answer=overview,
            sources=[],
            clauses=clauses,
            facts=facts_as_models(analysis.facts) if analysis else [],
            abstained=False,
            retrieval_rounds=0,
            document=doc,
            extraction_methods=list(meta.get("extraction_methods") or []),
            languages=list(doc.languages or []),
            pages_processed=doc.page_count or 0,
            chunks_created=int(meta.get("chunk_count") or 0),
            pipeline=self._pipeline_info(),
        )

    def export_report_pdf(self, document_id: UUID) -> tuple[bytes, str]:
        """Build a branded PDF summary + plain-English clause table."""
        from app import __version__
        from app.core.reporting import build_analysis_pdf

        report = self.analyze_document(document_id)
        doc = report.document
        filename = (doc.filename if doc else None) or "document"
        stem = Path(filename).stem or "document"
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in stem)[:64]
        pdf_name = f"DocIntel_Report_{safe}.pdf"
        pdf_bytes = build_analysis_pdf(
            document=doc,
            overview=report.answer or "",
            clauses=report.clauses or [],
            facts=report.facts or [],
            pages_processed=report.pages_processed or 0,
            languages=report.languages or [],
            extraction_methods=report.extraction_methods or [],
            app_version=__version__,
        )
        return pdf_bytes, pdf_name

    # ------------------------------------------------------------ analysis
    def _analyze_with_enrichment(self, pages) -> tuple[DocumentAnalysis, dict]:
        """Verified facts + clause report, then optional LLM discovery and plain-language rewrite in parallel."""
        from concurrent.futures import ThreadPoolExecutor

        analysis = self.intel.analyze_pages(pages)
        enrichment: dict = {}
        if not self.llm.available:
            return analysis, enrichment
        jobs = {}
        with ThreadPoolExecutor(max_workers=2) as pool:
            if self.settings.fact_llm_discovery:
                jobs["facts"] = pool.submit(self.intel.discover, analysis)
            if self.settings.llm_plain_summaries and analysis.clauses:
                jobs["summaries"] = pool.submit(llm_plain_summaries, self.llm, analysis.clauses)
            results = {}
            for name, fut in jobs.items():
                try:
                    results[name] = fut.result()
                except Exception:
                    logger.exception("Enrichment step %s failed", name)
        llm_facts = results.get("facts") or []
        rewritten = {c.clause_type: (c.plain_summary, c.summary_check) for c in analysis.clauses}
        if llm_facts:
            analysis = self.intel.analyze_pages(pages, extra_facts=llm_facts)
            for clause in analysis.clauses:
                if clause.clause_type in rewritten:
                    summary, check = rewritten[clause.clause_type]
                    if verify_summary(summary, clause.original_excerpt, clause.facts)[0]:
                        clause.plain_summary, clause.summary_check = summary, check
        enrichment["llm_facts"] = facts_to_json(llm_facts)
        enrichment["plain_summaries"] = {
            c.clause_type: {"summary": c.plain_summary, "check": c.summary_check}
            for c in analysis.clauses
            if (c.summary_check or "").startswith("plain-language")
        }
        return analysis, enrichment

    def _document_report(self, document_id: UUID, doc=None):
        doc = doc or self.repo.get_document(document_id)
        analysis = self.intel.for_document(document_id)
        if analysis is None or not analysis.clauses:
            chunks = self.classifier.label_chunks(self.repo.get_child_chunks(document_id))
            return analysis, self.summarizer.summarize_clauses(chunks), doc
        meta = dict(doc.metadata or {})
        stored = meta.get("plain_summaries")
        if stored is None and self.settings.llm_plain_summaries and self.llm.available:
            llm_plain_summaries(self.llm, analysis.clauses)
            stored = {
                c.clause_type: {"summary": c.plain_summary, "check": c.summary_check}
                for c in analysis.clauses
                if (c.summary_check or "").startswith("plain-language")
            }
            meta["plain_summaries"] = stored
            meta["fact_count"] = len(analysis.facts)
            doc = self.repo.update_document(document_id, metadata=meta)
        for clause in analysis.clauses:
            item = (stored or {}).get(clause.clause_type)
            if item and verify_summary(item.get("summary", ""), clause.original_excerpt, clause.facts)[0]:
                clause.plain_summary = item["summary"]
                clause.summary_check = item.get("check")
        return analysis, analysis.clauses, doc

    def ask(
        self,
        question: str,
        *,
        document_id: Optional[UUID] = None,
        top_k: Optional[int] = None,
        include_clause_report: bool = False,
    ) -> AnswerResponse:
        sub_questions: list[str] = []
        trace = []
        grounded = None
        confidence = None
        used_facts: list = []
        if self.settings.agentic_rag:
            result = self.agentic.run(question, document_id=document_id, top_k=top_k)
            sources = result["sources"]
            answer = result["answer"]
            abstained = result["abstained"]
            rounds = result["rounds"]
            sub_questions = result["sub_questions"]
            trace = result["trace"]
            grounded = result["grounded"]
            confidence = result["confidence"]
            used_facts = result.get("facts") or []
        else:
            sources, rounds = self.retriever.retrieve(
                question,
                document_id=document_id,
                top_k=top_k,
            )
            answer, abstained = self.answerer.generate(question, sources)

        clauses = []
        doc = None
        extraction_methods: list[str] = []
        languages: list[str] = []
        pages_processed = 0
        chunks_created = 0
        if document_id is not None:
            doc = self.repo.get_document(document_id)
            if doc:
                meta = doc.metadata or {}
                extraction_methods = list(meta.get("extraction_methods") or [])
                languages = list(doc.languages or [])
                pages_processed = doc.page_count or 0
                chunks_created = int(meta.get("chunk_count") or 0)
            if include_clause_report and doc:
                _, clauses, doc = self._document_report(document_id, doc)
        return AnswerResponse(
            question=question,
            answer=answer,
            sources=sources,
            clauses=clauses,
            abstained=abstained,
            retrieval_rounds=rounds,
            document=doc,
            extraction_methods=extraction_methods,
            languages=languages,
            pages_processed=pages_processed,
            chunks_created=chunks_created,
            pipeline=self._pipeline_info(),
            sub_questions=sub_questions,
            agent_trace=trace,
            grounded=grounded,
            confidence=confidence,
            facts=used_facts,
        )

    def _pipeline_info(self) -> PipelineInfo:
        return PipelineInfo(
            embedding_provider=self.settings.embedding_provider,
            embedding_model=self.settings.embedding_model,
            llm_model=self.settings.llm_model,
            llm_configured=self.settings.has_llm(),
            classifier="section-scoped router + verified fact engine (sentence evidence, cross-checked)",
        )

    def _persist_upload(self, source_path: Path, filename: str) -> Path:
        safe_name = Path(filename).name
        dest_dir = self.settings.upload_path / str(uuid4())
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / safe_name
        if source_path.resolve() != dest.resolve():
            shutil.copy2(source_path, dest)
        return dest


def _overview(filename: str, clauses: list, analysis: Optional[DocumentAnalysis]) -> str:
    if not clauses:
        return f"Processed {filename}; no strong clause matches yet."
    facts = analysis.facts if analysis else []
    corroborated = sum(1 for f in facts if f.corroborated_by)
    related = sum(1 for f in facts if f.related)
    conflicts = sum(1 for f in facts if f.conflicts)
    msg = f"Found {len(clauses)} clause types and {len(facts)} verified facts in {filename}"
    if corroborated:
        msg += f"; {corroborated} cross-checked against a second mention"
    if related:
        msg += f"; {related} with related values in other scenarios/roles/tiers"
    if conflicts:
        msg += f"; {conflicts} true contradiction(s) flagged"
    return msg + "."


def _collect_clause_labels(chunks: list) -> set[str]:
    found: set[str] = set()
    for chunk in chunks:
        if getattr(chunk, "chunk_type", None) != "child":
            continue
        meta_labels = (getattr(chunk, "metadata", None) or {}).get("clause_labels") or []
        if isinstance(meta_labels, list) and meta_labels:
            for item in meta_labels:
                if isinstance(item, dict):
                    lab = str(item.get("label") or "").lower().strip()
                    if lab and lab != "other":
                        found.add(lab)
            continue
        lab = (getattr(chunk, "clause_label", None) or "").lower().strip()
        if lab and lab != "other":
            found.add(lab)
    return found

