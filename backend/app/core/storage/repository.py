"""Document persistence: Postgres/pgvector when configured, else local SQLite."""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from uuid import UUID

import numpy as np

from app.config import ROOT_DIR, Settings, get_settings
from app.models.schemas import (
    ChunkRecord,
    DocumentInfo,
    DocumentStatus,
    PageExtraction,
    RetrievedChunk,
)

logger = logging.getLogger(__name__)


def _pg_safe_text(value: Optional[str]) -> Optional[str]:
    """Strip NUL bytes — Postgres text/jsonb reject 0x00 from some PDF extractions."""
    if value is None:
        return None
    return value.replace("\x00", "")


class DocumentRepository:
    def create_document(
        self,
        *,
        filename: str,
        original_path: str,
        mime_type: str,
        document_type: str = "contract",
    ) -> DocumentInfo:
        raise NotImplementedError

    def update_document(self, document_id: UUID, **fields: Any) -> DocumentInfo:
        raise NotImplementedError

    def get_document(self, document_id: UUID) -> Optional[DocumentInfo]:
        raise NotImplementedError

    def list_documents(self, limit: int = 50) -> List[DocumentInfo]:
        raise NotImplementedError

    def save_pages(self, document_id: UUID, pages: Sequence[PageExtraction]) -> None:
        raise NotImplementedError

    def save_chunks(self, document_id: UUID, chunks: Sequence[ChunkRecord]) -> List[str]:
        raise NotImplementedError

    def hybrid_search(
        self,
        query_embedding: Sequence[float],
        *,
        query_text: str,
        document_id: Optional[UUID] = None,
        top_k: int = 12,
    ) -> List[RetrievedChunk]:
        raise NotImplementedError

    def get_chunk(self, chunk_id: UUID) -> Optional[RetrievedChunk]:
        raise NotImplementedError

    def get_child_chunks(self, document_id: UUID) -> List[ChunkRecord]:
        raise NotImplementedError

    def get_pages(self, document_id: UUID) -> List[PageExtraction]:
        raise NotImplementedError


class LocalDocumentRepository(DocumentRepository):
    """SQLite + numpy cosine search. Works offline without Supabase."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.db_path = ROOT_DIR / "data" / "local_store.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    original_path TEXT,
                    mime_type TEXT,
                    document_type TEXT,
                    languages TEXT,
                    page_count INTEGER,
                    status TEXT,
                    error_message TEXT,
                    metadata TEXT,
                    created_at TEXT,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS document_pages (
                    id TEXT PRIMARY KEY,
                    document_id TEXT,
                    page_number INTEGER,
                    extracted_text TEXT,
                    extraction_method TEXT,
                    language TEXT,
                    quality_score REAL,
                    layout_data TEXT
                );
                CREATE TABLE IF NOT EXISTS document_chunks (
                    id TEXT PRIMARY KEY,
                    document_id TEXT,
                    parent_chunk_id TEXT,
                    chunk_text TEXT,
                    chunk_title TEXT,
                    section_title TEXT,
                    chunk_type TEXT,
                    clause_label TEXT,
                    clause_confidence REAL,
                    page_start INTEGER,
                    page_end INTEGER,
                    language TEXT,
                    token_estimate INTEGER,
                    metadata TEXT,
                    embedding BLOB
                );
                """
            )

    def create_document(
        self,
        *,
        filename: str,
        original_path: str,
        mime_type: str,
        document_type: str = "contract",
    ) -> DocumentInfo:
        doc_id = str(uuid.uuid4())
        now = _utcnow()
        info = DocumentInfo(
            id=UUID(doc_id),
            filename=filename,
            document_type=document_type,
            status=DocumentStatus.PENDING,
            created_at=now,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents
                (id, filename, original_path, mime_type, document_type, languages,
                 page_count, status, error_message, metadata, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    filename,
                    original_path,
                    mime_type,
                    document_type,
                    json.dumps([]),
                    0,
                    DocumentStatus.PENDING.value,
                    None,
                    json.dumps({}),
                    now.isoformat(),
                    now.isoformat(),
                ),
            )
        return info

    def update_document(self, document_id: UUID, **fields: Any) -> DocumentInfo:
        allowed = {
            "languages",
            "page_count",
            "status",
            "error_message",
            "metadata",
            "document_type",
        }
        sets = []
        values: List[Any] = []
        for key, value in fields.items():
            if key not in allowed:
                continue
            if key == "status" and isinstance(value, DocumentStatus):
                value = value.value
            if key in {"languages", "metadata"}:
                value = json.dumps(value)
            sets.append(f"{key} = ?")
            values.append(value)
        sets.append("updated_at = ?")
        values.append(_utcnow().isoformat())
        values.append(str(document_id))
        with self._connect() as conn:
            conn.execute(
                f"UPDATE documents SET {', '.join(sets)} WHERE id = ?",
                values,
            )
        doc = self.get_document(document_id)
        assert doc is not None
        return doc

    def get_document(self, document_id: UUID) -> Optional[DocumentInfo]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = ?", (str(document_id),)
            ).fetchone()
        return _row_to_doc(row) if row else None

    def list_documents(self, limit: int = 50) -> List[DocumentInfo]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM documents ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_row_to_doc(r) for r in rows]

    def save_pages(self, document_id: UUID, pages: Sequence[PageExtraction]) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM document_pages WHERE document_id = ?",
                (str(document_id),),
            )
            for page in pages:
                conn.execute(
                    """
                    INSERT INTO document_pages
                    (id, document_id, page_number, extracted_text, extraction_method,
                     language, quality_score, layout_data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        str(document_id),
                        page.page_number,
                        _pg_safe_text(page.text),
                        page.extraction_method,
                        page.language,
                        page.quality_score,
                        json.dumps(page.layout_data or {}),
                    ),
                )

    def save_chunks(self, document_id: UUID, chunks: Sequence[ChunkRecord]) -> List[str]:
        ids: List[str] = []
        parent_ids: Dict[int, str] = {}
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM document_chunks WHERE document_id = ?",
                (str(document_id),),
            )
            for idx, chunk in enumerate(chunks):
                chunk_id = str(uuid.uuid4())
                ids.append(chunk_id)
                if chunk.chunk_type == "parent":
                    parent_ids[idx] = chunk_id
                parent_chunk_id = None
                if chunk.parent_index is not None:
                    parent_chunk_id = parent_ids.get(chunk.parent_index)
                emb = None
                if chunk.embedding is not None:
                    emb = np.asarray(chunk.embedding, dtype=np.float32).tobytes()
                conn.execute(
                    """
                    INSERT INTO document_chunks
                    (id, document_id, parent_chunk_id, chunk_text, chunk_title,
                     section_title, chunk_type, clause_label, clause_confidence,
                     page_start, page_end, language, token_estimate, metadata, embedding)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk_id,
                        str(document_id),
                        parent_chunk_id,
                        _pg_safe_text(chunk.chunk_text),
                        _pg_safe_text(chunk.chunk_title),
                        _pg_safe_text(chunk.section_title),
                        chunk.chunk_type,
                        chunk.clause_label,
                        chunk.clause_confidence,
                        chunk.page_start,
                        chunk.page_end,
                        chunk.language,
                        chunk.token_estimate,
                        json.dumps(chunk.metadata or {}),
                        emb,
                    ),
                )
        return ids

    def hybrid_search(
        self,
        query_embedding: Sequence[float],
        *,
        query_text: str,
        document_id: Optional[UUID] = None,
        top_k: int = 12,
    ) -> List[RetrievedChunk]:
        with self._connect() as conn:
            if document_id:
                rows = conn.execute(
                    """
                    SELECT * FROM document_chunks
                    WHERE chunk_type = 'child' AND document_id = ? AND embedding IS NOT NULL
                    """,
                    (str(document_id),),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM document_chunks
                    WHERE chunk_type = 'child' AND embedding IS NOT NULL
                    """
                ).fetchall()

        if not rows:
            return []

        q = np.asarray(query_embedding, dtype=np.float32)
        q_norm = np.linalg.norm(q) + 1e-9
        terms = [t.lower() for t in query_text.split() if len(t) > 2]

        scored: List[RetrievedChunk] = []
        parent_cache: Dict[str, str] = {}
        with self._connect() as conn:
            for row in rows:
                emb = np.frombuffer(row["embedding"], dtype=np.float32)
                dense = float(np.dot(q, emb) / (q_norm * (np.linalg.norm(emb) + 1e-9)))
                text_l = (row["chunk_text"] or "").lower()
                lexical = sum(1 for t in terms if t in text_l) / max(len(terms), 1)
                score = 0.75 * dense + 0.25 * lexical
                parent_text = None
                if row["parent_chunk_id"]:
                    if row["parent_chunk_id"] not in parent_cache:
                        prow = conn.execute(
                            "SELECT chunk_text FROM document_chunks WHERE id = ?",
                            (row["parent_chunk_id"],),
                        ).fetchone()
                        parent_cache[row["parent_chunk_id"]] = (
                            prow["chunk_text"] if prow else ""
                        )
                    parent_text = parent_cache[row["parent_chunk_id"]]
                scored.append(
                    RetrievedChunk(
                        id=UUID(row["id"]),
                        document_id=UUID(row["document_id"]),
                        chunk_text=row["chunk_text"],
                        chunk_title=row["chunk_title"],
                        section_title=row["section_title"],
                        clause_label=row["clause_label"],
                        page_start=row["page_start"],
                        page_end=row["page_end"],
                        language=row["language"],
                        score=score,
                        parent_text=parent_text,
                    )
                )

        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[:top_k]

    def get_chunk(self, chunk_id: UUID) -> Optional[RetrievedChunk]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM document_chunks WHERE id = ?", (str(chunk_id),)
            ).fetchone()
        if not row:
            return None
        return RetrievedChunk(
            id=UUID(row["id"]),
            document_id=UUID(row["document_id"]),
            chunk_text=row["chunk_text"],
            chunk_title=row["chunk_title"],
            section_title=row["section_title"],
            clause_label=row["clause_label"],
            page_start=row["page_start"],
            page_end=row["page_end"],
            language=row["language"],
            score=1.0,
        )

    def get_child_chunks(self, document_id: UUID) -> List[ChunkRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM document_chunks
                WHERE document_id = ? AND chunk_type = 'child'
                ORDER BY page_start ASC
                """,
                (str(document_id),),
            ).fetchall()
        return [
            ChunkRecord(
                chunk_text=r["chunk_text"],
                chunk_title=r["chunk_title"],
                section_title=r["section_title"],
                chunk_type=r["chunk_type"],
                clause_label=r["clause_label"],
                clause_confidence=r["clause_confidence"],
                page_start=r["page_start"],
                page_end=r["page_end"],
                language=r["language"],
                token_estimate=r["token_estimate"],
                metadata=json.loads(r["metadata"] or "{}"),
            )
            for r in rows
        ]

    def get_pages(self, document_id: UUID) -> List[PageExtraction]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT page_number, extracted_text, extraction_method, language, quality_score
                FROM document_pages WHERE document_id = ? ORDER BY page_number ASC
                """,
                (str(document_id),),
            ).fetchall()
        return [
            PageExtraction(
                page_number=r["page_number"],
                text=r["extracted_text"] or "",
                extraction_method=r["extraction_method"] or "native",
                language=r["language"],
                quality_score=r["quality_score"],
            )
            for r in rows
        ]


class PostgresDocumentRepository(DocumentRepository):
    """Supabase Postgres + pgvector backend."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        if not self.settings.has_database():
            raise RuntimeError("DATABASE_URL is not configured")
        import psycopg
        from pgvector.psycopg import register_vector

        self._psycopg = psycopg
        self._register_vector = register_vector

    def _connect(self):
        conn = self._psycopg.connect(self.settings.database_url)
        self._register_vector(conn)
        return conn

    def create_document(
        self,
        *,
        filename: str,
        original_path: str,
        mime_type: str,
        document_type: str = "contract",
    ) -> DocumentInfo:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO documents (filename, original_path, mime_type, document_type, status)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, filename, document_type, languages, page_count, status,
                          error_message, metadata, created_at
                """,
                (filename, original_path, mime_type, document_type, DocumentStatus.PENDING.value),
            ).fetchone()
            conn.commit()
        return DocumentInfo(
            id=row[0],
            filename=row[1],
            document_type=row[2],
            languages=list(row[3] or []),
            page_count=row[4] or 0,
            status=DocumentStatus(row[5]),
            error_message=row[6],
            metadata=row[7] or {},
            created_at=row[8],
        )

    def update_document(self, document_id: UUID, **fields: Any) -> DocumentInfo:
        from psycopg.types.json import Json

        allowed = {
            "languages",
            "page_count",
            "status",
            "error_message",
            "metadata",
            "document_type",
        }
        sets = []
        values: List[Any] = []
        for key, value in fields.items():
            if key not in allowed:
                continue
            if key == "status" and isinstance(value, DocumentStatus):
                value = value.value
            if key == "metadata" and isinstance(value, dict):
                value = Json(value)
            if key == "languages" and isinstance(value, list):
                value = list(value)
            sets.append(f"{key} = %s")
            values.append(value)
        sets.append("updated_at = NOW()")
        values.append(document_id)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE documents SET {', '.join(sets)} WHERE id = %s",
                values,
            )
            conn.commit()
        doc = self.get_document(document_id)
        assert doc is not None
        return doc

    def get_document(self, document_id: UUID) -> Optional[DocumentInfo]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, filename, document_type, languages, page_count, status,
                       error_message, metadata, created_at
                FROM documents WHERE id = %s
                """,
                (document_id,),
            ).fetchone()
        if not row:
            return None
        return DocumentInfo(
            id=row[0],
            filename=row[1],
            document_type=row[2],
            languages=list(row[3] or []),
            page_count=row[4] or 0,
            status=DocumentStatus(row[5]),
            error_message=row[6],
            metadata=row[7] or {},
            created_at=row[8],
        )

    def list_documents(self, limit: int = 50) -> List[DocumentInfo]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, filename, document_type, languages, page_count, status,
                       error_message, metadata, created_at
                FROM documents ORDER BY created_at DESC LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [
            DocumentInfo(
                id=r[0],
                filename=r[1],
                document_type=r[2],
                languages=list(r[3] or []),
                page_count=r[4] or 0,
                status=DocumentStatus(r[5]),
                error_message=r[6],
                metadata=r[7] or {},
                created_at=r[8],
            )
            for r in rows
        ]

    def save_pages(self, document_id: UUID, pages: Sequence[PageExtraction]) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM document_pages WHERE document_id = %s", (document_id,)
            )
            for page in pages:
                conn.execute(
                    """
                    INSERT INTO document_pages
                    (document_id, page_number, extracted_text, extraction_method,
                     language, quality_score, layout_data)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        document_id,
                        page.page_number,
                        _pg_safe_text(page.text),
                        page.extraction_method,
                        page.language,
                        page.quality_score,
                        json.dumps(page.layout_data or {}),
                    ),
                )
            conn.commit()

    def save_chunks(self, document_id: UUID, chunks: Sequence[ChunkRecord]) -> List[str]:
        ids: List[str] = []
        parent_ids: Dict[int, Any] = {}
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM document_chunks WHERE document_id = %s", (document_id,)
            )
            for idx, chunk in enumerate(chunks):
                parent_chunk_id = None
                if chunk.parent_index is not None:
                    parent_chunk_id = parent_ids.get(chunk.parent_index)
                row = conn.execute(
                    """
                    INSERT INTO document_chunks
                    (document_id, parent_chunk_id, chunk_text, chunk_title, section_title,
                     chunk_type, clause_label, clause_confidence, page_start, page_end,
                     language, token_estimate, metadata, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                    RETURNING id
                    """,
                    (
                        document_id,
                        parent_chunk_id,
                        _pg_safe_text(chunk.chunk_text),
                        _pg_safe_text(chunk.chunk_title),
                        _pg_safe_text(chunk.section_title),
                        chunk.chunk_type,
                        chunk.clause_label,
                        chunk.clause_confidence,
                        chunk.page_start,
                        chunk.page_end,
                        chunk.language,
                        chunk.token_estimate,
                        json.dumps(chunk.metadata or {}),
                        chunk.embedding,
                    ),
                ).fetchone()
                chunk_id = row[0]
                ids.append(str(chunk_id))
                if chunk.chunk_type == "parent":
                    parent_ids[idx] = chunk_id
            conn.commit()
        return ids

    def hybrid_search(
        self,
        query_embedding: Sequence[float],
        *,
        query_text: str,
        document_id: Optional[UUID] = None,
        top_k: int = 12,
    ) -> List[RetrievedChunk]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM match_chunks(%s::vector, %s, %s, %s)
                """,
                (list(query_embedding), top_k, document_id, query_text),
            ).fetchall()

            # Expand parents for small-to-big context.
            results: List[RetrievedChunk] = []
            for r in rows:
                parent_text = None
                if r[2]:
                    prow = conn.execute(
                        "SELECT chunk_text FROM document_chunks WHERE id = %s",
                        (r[2],),
                    ).fetchone()
                    parent_text = prow[0] if prow else None
                score = float((r[12] or 0.0) + 0.15 * (r[13] or 0.0))
                results.append(
                    RetrievedChunk(
                        id=r[0],
                        document_id=r[1],
                        chunk_text=r[3],
                        chunk_title=r[4],
                        section_title=r[5],
                        clause_label=r[7],
                        page_start=r[8],
                        page_end=r[9],
                        language=r[10],
                        score=score,
                        parent_text=parent_text,
                    )
                )
        results.sort(key=lambda c: c.score, reverse=True)
        return results[:top_k]

    def get_chunk(self, chunk_id: UUID) -> Optional[RetrievedChunk]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, document_id, chunk_text, chunk_title, section_title,
                       clause_label, page_start, page_end, language
                FROM document_chunks WHERE id = %s
                """,
                (chunk_id,),
            ).fetchone()
        if not row:
            return None
        return RetrievedChunk(
            id=row[0],
            document_id=row[1],
            chunk_text=row[2],
            chunk_title=row[3],
            section_title=row[4],
            clause_label=row[5],
            page_start=row[6],
            page_end=row[7],
            language=row[8],
            score=1.0,
        )

    def get_child_chunks(self, document_id: UUID) -> List[ChunkRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT chunk_text, chunk_title, section_title, chunk_type, clause_label,
                       clause_confidence, page_start, page_end, language, token_estimate, metadata
                FROM document_chunks
                WHERE document_id = %s AND chunk_type = 'child'
                ORDER BY page_start ASC NULLS LAST
                """,
                (document_id,),
            ).fetchall()
        return [
            ChunkRecord(
                chunk_text=r[0],
                chunk_title=r[1],
                section_title=r[2],
                chunk_type=r[3],
                clause_label=r[4],
                clause_confidence=r[5],
                page_start=r[6],
                page_end=r[7],
                language=r[8],
                token_estimate=r[9],
                metadata=r[10] or {},
            )
            for r in rows
        ]

    def get_pages(self, document_id: UUID) -> List[PageExtraction]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT page_number, extracted_text, extraction_method, language, quality_score
                FROM document_pages WHERE document_id = %s ORDER BY page_number ASC
                """,
                (document_id,),
            ).fetchall()
        return [
            PageExtraction(
                page_number=r[0],
                text=r[1] or "",
                extraction_method=r[2] or "native",
                language=r[3],
                quality_score=r[4],
            )
            for r in rows
        ]


def get_repository(settings: Optional[Settings] = None) -> DocumentRepository:
    settings = settings or get_settings()
    if settings.has_database():
        try:
            return PostgresDocumentRepository(settings)
        except Exception:
            logger.exception("Postgres repository unavailable; using local SQLite store")
    logger.info("Using local SQLite document store at data/local_store.sqlite3")
    return LocalDocumentRepository(settings)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_doc(row: sqlite3.Row) -> DocumentInfo:
    return DocumentInfo(
        id=UUID(row["id"]),
        filename=row["filename"],
        document_type=row["document_type"] or "contract",
        languages=json.loads(row["languages"] or "[]"),
        page_count=row["page_count"] or 0,
        status=DocumentStatus(row["status"]),
        error_message=row["error_message"],
        metadata=json.loads(row["metadata"] or "{}"),
        created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else None,
    )
