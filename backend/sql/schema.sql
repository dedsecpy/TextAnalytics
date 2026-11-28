-- DocIntel schema for Supabase / Postgres + pgvector
-- Run in Supabase SQL Editor once per project.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- Documents
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename        TEXT NOT NULL,
    original_path   TEXT,
    mime_type       TEXT,
    document_type   TEXT DEFAULT 'contract',
    languages       TEXT[] DEFAULT '{}',
    page_count      INTEGER DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'pending',
    error_message   TEXT,
    metadata        JSONB DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
CREATE INDEX IF NOT EXISTS idx_documents_created_at ON documents(created_at DESC);

-- ---------------------------------------------------------------------------
-- Pages
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_pages (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id         UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number         INTEGER NOT NULL,
    extracted_text      TEXT NOT NULL DEFAULT '',
    extraction_method   TEXT NOT NULL DEFAULT 'native',
    language            TEXT,
    quality_score       REAL,
    layout_data         JSONB DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, page_number)
);

CREATE INDEX IF NOT EXISTS idx_document_pages_doc ON document_pages(document_id);

-- ---------------------------------------------------------------------------
-- Sections (document structure)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_sections (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    parent_id       UUID REFERENCES document_sections(id) ON DELETE SET NULL,
    title           TEXT NOT NULL,
    level           INTEGER NOT NULL DEFAULT 1,
    page_start      INTEGER,
    page_end        INTEGER,
    ord             INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_document_sections_doc ON document_sections(document_id);

-- ---------------------------------------------------------------------------
-- Chunks (hierarchical retrieval units)
-- embedding dimension must match EMBEDDING_DIMENSION in .env (BGE-M3 = 1024)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section_id      UUID REFERENCES document_sections(id) ON DELETE SET NULL,
    parent_chunk_id UUID REFERENCES document_chunks(id) ON DELETE SET NULL,
    chunk_text      TEXT NOT NULL,
    chunk_title     TEXT,
    section_title   TEXT,
    chunk_type      TEXT NOT NULL DEFAULT 'child',
    clause_label    TEXT,
    clause_confidence REAL,
    page_start      INTEGER,
    page_end        INTEGER,
    language        TEXT,
    token_estimate  INTEGER,
    metadata        JSONB DEFAULT '{}'::jsonb,
    embedding       vector(1024),
    tsv             tsvector GENERATED ALWAYS AS (
                        to_tsvector('english', coalesce(chunk_title, '') || ' ' || coalesce(chunk_text, ''))
                    ) STORED,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chunks_document ON document_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_parent ON document_chunks(parent_chunk_id);
CREATE INDEX IF NOT EXISTS idx_chunks_clause ON document_chunks(clause_label);
CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON document_chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding ON document_chunks
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ---------------------------------------------------------------------------
-- Hybrid search RPC: dense + lexical, filtered by document
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION match_chunks(
    query_embedding vector(1024),
    match_count     INTEGER DEFAULT 12,
    filter_document UUID DEFAULT NULL,
    full_text_query TEXT DEFAULT NULL
)
RETURNS TABLE (
    id              UUID,
    document_id     UUID,
    parent_chunk_id UUID,
    chunk_text      TEXT,
    chunk_title     TEXT,
    section_title   TEXT,
    chunk_type      TEXT,
    clause_label    TEXT,
    page_start      INTEGER,
    page_end        INTEGER,
    language        TEXT,
    metadata        JSONB,
    similarity      DOUBLE PRECISION,
    text_rank       DOUBLE PRECISION
)
LANGUAGE sql
STABLE
AS $$
    WITH dense AS (
        SELECT
            c.id,
            c.document_id,
            c.parent_chunk_id,
            c.chunk_text,
            c.chunk_title,
            c.section_title,
            c.chunk_type,
            c.clause_label,
            c.page_start,
            c.page_end,
            c.language,
            c.metadata,
            (1 - (c.embedding <=> query_embedding))::DOUBLE PRECISION AS similarity,
            0::DOUBLE PRECISION AS text_rank
        FROM document_chunks c
        WHERE c.embedding IS NOT NULL
          AND c.chunk_type = 'child'
          AND (filter_document IS NULL OR c.document_id = filter_document)
        ORDER BY c.embedding <=> query_embedding
        LIMIT GREATEST(match_count * 3, 20)
    ),
    lexical AS (
        SELECT
            c.id,
            c.document_id,
            c.parent_chunk_id,
            c.chunk_text,
            c.chunk_title,
            c.section_title,
            c.chunk_type,
            c.clause_label,
            c.page_start,
            c.page_end,
            c.language,
            c.metadata,
            0::DOUBLE PRECISION AS similarity,
            ts_rank_cd(c.tsv, websearch_to_tsquery('english', full_text_query))::DOUBLE PRECISION AS text_rank
        FROM document_chunks c
        WHERE full_text_query IS NOT NULL
          AND length(trim(full_text_query)) > 0
          AND c.chunk_type = 'child'
          AND (filter_document IS NULL OR c.document_id = filter_document)
          AND c.tsv @@ websearch_to_tsquery('english', full_text_query)
        ORDER BY text_rank DESC
        LIMIT GREATEST(match_count * 3, 20)
    ),
    merged AS (
        SELECT * FROM dense
        UNION ALL
        SELECT * FROM lexical
    )
    SELECT DISTINCT ON (m.id)
        m.id,
        m.document_id,
        m.parent_chunk_id,
        m.chunk_text,
        m.chunk_title,
        m.section_title,
        m.chunk_type,
        m.clause_label,
        m.page_start,
        m.page_end,
        m.language,
        m.metadata,
        MAX(m.similarity) OVER (PARTITION BY m.id) AS similarity,
        MAX(m.text_rank) OVER (PARTITION BY m.id) AS text_rank
    FROM merged m
    ORDER BY m.id, similarity DESC, text_rank DESC;
$$;

-- Helper: fetch parent chunk text for small-to-big expansion
CREATE OR REPLACE FUNCTION get_chunk_by_id(chunk_uuid UUID)
RETURNS SETOF document_chunks
LANGUAGE sql
STABLE
AS $$
    SELECT * FROM document_chunks WHERE id = chunk_uuid;
$$;
