from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_pipeline
from app.models.schemas import AnswerResponse, QueryRequest
from app.services.pipeline import DocumentPipeline

router = APIRouter(tags=["query"])


@router.post("/ask", response_model=AnswerResponse)
def ask_question(
    body: QueryRequest,
    pipeline: DocumentPipeline = Depends(get_pipeline),
):
    try:
        return pipeline.ask(
            body.question,
            document_id=body.document_id,
            top_k=body.top_k,
            include_clause_report=body.include_clause_report,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/documents/{document_id}/clauses", response_model=AnswerResponse)
def clause_report(
    document_id: UUID,
    pipeline: DocumentPipeline = Depends(get_pipeline),
):
    try:
        return pipeline.analyze_document(document_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
