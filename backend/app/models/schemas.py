"""Pydantic models shared by API and pipeline."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class PageExtraction(BaseModel):
    page_number: int
    text: str
    extraction_method: str = "native"
    language: Optional[str] = None
    quality_score: Optional[float] = None
    layout_data: Dict[str, Any] = Field(default_factory=dict)


class SectionNode(BaseModel):
    title: str
    level: int = 1
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    text: str = ""
    children: List["SectionNode"] = Field(default_factory=list)


class ChunkRecord(BaseModel):
    chunk_text: str
    chunk_title: Optional[str] = None
    section_title: Optional[str] = None
    chunk_type: str = "child"
    clause_label: Optional[str] = None
    clause_confidence: Optional[float] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    language: Optional[str] = None
    token_estimate: Optional[int] = None
    parent_index: Optional[int] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    embedding: Optional[List[float]] = None


class DocumentInfo(BaseModel):
    id: UUID
    filename: str
    document_type: str = "contract"
    languages: List[str] = Field(default_factory=list)
    page_count: int = 0
    status: DocumentStatus = DocumentStatus.PENDING
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None


class PipelineInfo(BaseModel):
    embedding_provider: str = ""
    embedding_model: str = ""
    llm_model: str = ""
    llm_configured: bool = False
    ocr_provider: str = "sarvam/tesseract/native"
    chunking: str = "hierarchical structural + optional LLM assist"
    classifier: str = "multi-label keyword router + optional TF-IDF"
    retrieval: str = "agentic RAG: decompose → retrieve → reflect → verify"


class IngestResponse(BaseModel):
    document: DocumentInfo
    pages_processed: int = 0
    chunks_created: int = 0
    clauses_found: List[str] = Field(default_factory=list)
    extraction_methods: List[str] = Field(default_factory=list)
    languages: List[str] = Field(default_factory=list)
    clauses: List[ClauseSummary] = Field(default_factory=list)
    facts: List["VerifiedFact"] = Field(default_factory=list)
    overview: str = ""
    pipeline: Optional[PipelineInfo] = None
    message: str = "ok"


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2)
    document_id: Optional[UUID] = None
    top_k: Optional[int] = None
    include_clause_report: bool = True


class RetrievedChunk(BaseModel):
    id: Optional[UUID] = None
    document_id: Optional[UUID] = None
    chunk_text: str
    chunk_title: Optional[str] = None
    section_title: Optional[str] = None
    clause_label: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    language: Optional[str] = None
    score: float = 0.0
    parent_text: Optional[str] = None


class FactRef(BaseModel):
    value: str
    page: Optional[int] = None
    section: Optional[str] = None
    method: Optional[str] = None
    evidence: Optional[str] = None
    relation: Optional[str] = None
    scenario: Optional[str] = None
    role: Optional[str] = None
    party: Optional[str] = None
    tier: Optional[str] = None


class VerifiedFact(BaseModel):
    field: str
    label: str
    clause_type: str
    kind: str
    value: str
    normalized: str = ""
    evidence: str
    page: Optional[int] = None
    section: Optional[str] = None
    section_index: Optional[int] = None
    method: str  # anchored | table | llm_verified | structured
    confidence: float
    verified: bool = True
    scenario: str = ""
    party: str = ""
    role: str = ""
    tier: str = ""
    relation: str = "primary"
    related: List[FactRef] = Field(default_factory=list)
    corroborated_by: List[FactRef] = Field(default_factory=list)
    conflicts: List[FactRef] = Field(default_factory=list)


class ClauseSummary(BaseModel):
    clause_type: str
    original_excerpt: str
    plain_summary: str
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    confidence: Optional[float] = None
    extracted_fields: Dict[str, Any] = Field(default_factory=dict)
    facts: List[VerifiedFact] = Field(default_factory=list)
    section_title: Optional[str] = None
    routing: Optional[str] = None  # heading | content
    summary_check: Optional[str] = None


class AgentStep(BaseModel):
    step: int
    action: str  # plan | decompose | search | reflect | synthesize | verify | retry
    detail: str = ""
    query: Optional[str] = None
    hits: Optional[int] = None
    decision: Optional[str] = None  # sufficient | insufficient | grounded | ungrounded


class AnswerResponse(BaseModel):
    question: str
    answer: str
    sources: List[RetrievedChunk] = Field(default_factory=list)
    clauses: List[ClauseSummary] = Field(default_factory=list)
    abstained: bool = False
    retrieval_rounds: int = 1
    document: Optional[DocumentInfo] = None
    extraction_methods: List[str] = Field(default_factory=list)
    languages: List[str] = Field(default_factory=list)
    pages_processed: int = 0
    chunks_created: int = 0
    pipeline: Optional[PipelineInfo] = None
    sub_questions: List[str] = Field(default_factory=list)
    agent_trace: List[AgentStep] = Field(default_factory=list)
    grounded: Optional[bool] = None
    confidence: Optional[float] = None
    facts: List[VerifiedFact] = Field(default_factory=list)
