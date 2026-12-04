from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from app.api.deps import get_pipeline
from app.config import get_settings
from app.models.schemas import DocumentInfo, IngestResponse
from app.services.pipeline import DocumentPipeline

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("", response_model=List[DocumentInfo])
def list_documents(pipeline: DocumentPipeline = Depends(get_pipeline)):
    return pipeline.repo.list_documents()


@router.get("/{document_id}/report.pdf")
def download_report_pdf(
    document_id: UUID,
    pipeline: DocumentPipeline = Depends(get_pipeline),
):
    """Official DocIntel PDF: human-readable summary + plain-English clause table."""
    try:
        pdf_bytes, pdf_name = pipeline.export_report_pdf(document_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{pdf_name}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{document_id}", response_model=DocumentInfo)
def get_document(document_id: UUID, pipeline: DocumentPipeline = Depends(get_pipeline)):
    doc = pipeline.repo.get_document(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


def _as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


@router.post("/ingest", response_model=IngestResponse)
async def ingest_document(
    file: UploadFile = File(...),
    document_type: str = Form("contract"),
    force_ocr: str = Form("false"),
    ocr_language: Optional[str] = Form(None),
    pipeline: DocumentPipeline = Depends(get_pipeline),
):
    settings = get_settings()
    suffix = Path(file.filename or "upload.bin").suffix.lower()
    allowed = {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg"}
    if suffix not in allowed:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {suffix}")

    data = await file.read()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(status_code=400, detail="File exceeds MAX_UPLOAD_MB")

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)

    try:
        return pipeline.ingest_file(
            tmp_path,
            document_type=document_type,
            force_ocr=_as_bool(force_ocr),
            ocr_language=ocr_language,
            original_name=file.filename or tmp_path.name,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)
