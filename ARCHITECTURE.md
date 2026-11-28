# Architecture

DocIntel is a **FastAPI + static UI** stack. One process serves the workstation
and the API. Ingest and Q&amp;A share a single orchestrator
(`DocumentPipeline`) over modular `core/` packages.

[← Back to README](README.md)

---

### Table of Contents

- [System overview](#system-overview)
- [Request lifecycles](#request-lifecycles)
- [Core modules](#core-modules)
- [Data model](#data-model)
- [Storage backends](#storage-backends)
- [External services](#external-services)
- [Frontend](#frontend)
- [Design principles](#design-principles)

---

## System overview

```mermaid
flowchart TB
  subgraph Client
    UI["frontend/<br/>HTML · CSS · JS"]
  end

  subgraph Process["uvicorn · app.main:app"]
    API["FastAPI routers<br/>/health · /documents · /ask"]
    Static["StaticFiles<br/>/ · /css · /js"]
    Pipe["DocumentPipeline<br/>app/services/pipeline.py"]
  end

  subgraph Core["app/core/*"]
    Ext["extraction"]
    Chunk["chunking"]
    Cls["classification"]
    Facts["facts"]
    Emb["embeddings"]
    Ret["retrieval"]
    QA["qa"]
    Sum["summarization"]
    Store["storage"]
  end

  subgraph Data
    PG[("Postgres + pgvector<br/>or SQLite fallback")]
    Disk[("uploads/")]
  end

  subgraph Cloud
    LLM["LLM<br/>Bedrock / OpenAI-compat"]
    Titan["Embeddings<br/>Titan V2 / hash"]
    OCR["OCR<br/>Sarvam · Tesseract"]
  end

  UI --> Static
  UI --> API
  API --> Pipe
  Pipe --> Ext & Chunk & Cls & Facts & Emb & Ret & QA & Sum & Store
  Ext --> OCR
  Emb --> Titan
  QA --> LLM
  Facts --> LLM
  Ret --> LLM
  Store --> PG
  Pipe --> Disk
```

---

## Request lifecycles

### Ingest (`POST /documents/ingest`)

```mermaid
sequenceDiagram
  actor User
  participant UI as Frontend
  participant API as FastAPI
  participant P as DocumentPipeline
  participant X as Hybrid Extract
  participant C as Chunk + Classify
  participant E as Embedder
  participant F as Facts / Intel
  participant DB as Repository

  User->>UI: Drop PDF/DOCX/TXT/image
  UI->>API: multipart ingest
  API->>P: ingest_file()
  P->>DB: create_document(PROCESSING)
  P->>X: extract_document()
  X-->>P: pages[], languages[]
  P->>DB: save_pages()
  P->>C: hierarchical chunks + clause labels
  P->>E: embed child chunks
  P->>DB: save_chunks(+vectors)
  P->>F: analyze_pages + optional LLM enrich
  F-->>P: facts, clauses, overview
  P->>DB: update READY + metadata
  P-->>API: IngestResponse
  API-->>UI: document + clauses + facts
```

**Stages in order**

1. Persist upload under `UPLOAD_DIR`
2. **Extract** — native text when dense enough; else Sarvam / Tesseract OCR
3. **Chunk** — hierarchical parent/child windows (`use_llm_assist=False` by default)
4. **Classify** — clause labels on children
5. **Embed** — child chunks only (parents reserved for future dual-level search)
6. **Facts** — verified sentence-scoped extraction; optional parallel LLM discovery + plain summaries
7. **Ready** — metadata: chunk counts, clause labels, extraction methods, fact count

### Ask (`POST /ask`)

```mermaid
flowchart LR
  Q[Question + document_id] --> A{AGENTIC_RAG?}
  A -->|yes| AR[AgenticRAG]
  A -->|no| RA[RetrievalAgent]

  AR --> Plan[Plan / decompose]
  Plan --> Loop[Retrieve → Reflect → Decide]
  Loop --> FactTool[Fact lookup tool]
  Loop --> Vec[Vector + keyword retrieval]
  FactTool --> Syn[Synthesize answer]
  Vec --> Syn
  Syn --> Verify[Self-verify groundedness]
  Verify -->|retry once| Loop
  Verify -->|ok / abstain| Out[AnswerResponse]

  RA --> Vec2[Retrieve + rerank]
  Vec2 --> Gen[AnswerGenerator]
  Gen --> Out

  Out --> Src[sources · pages · clauses? · facts?]
```

Agentic mode plans multi-hop questions, can call the **verified-fact tool**,
reranks evidence, synthesizes an answer, then checks that claims are grounded.
If verification fails, it retries once. Without an LLM, steps degrade to
deterministic fallbacks so the loop still completes.

### Clause report (`GET /documents/{id}/clauses`)

Rebuilds (or serves cached) `DocumentAnalysis`: units → facts → section-scoped
clause summaries, optionally overlaying stored plain-language rewrites after
verification against the original excerpt.

---

## Core modules

```mermaid
flowchart TB
  subgraph Orchestration
    Pipe[services/pipeline.py]
  end

  subgraph IngestPath["Ingest path"]
    hybrid[extraction/hybrid.py]
    pdf[extraction/pdf.py]
    docx[extraction/docx_extract.py]
    ocr[extraction/ocr.py]
    hier[chunking/hierarchical.py]
    struct[chunking/structural.py]
    clf[classification/clause_classifier.py]
    emb[embeddings/embedder.py]
  end

  subgraph IntelPath["Intelligence"]
    eng[facts/engine.py]
    fcls[facts/clauses.py]
    svc[facts/service.py]
    sum[summarization/summarizer.py]
  end

  subgraph QueryPath["Query path"]
    agent[retrieval/agent.py]
    agentic[retrieval/agentic.py]
    rerank[retrieval/reranker.py]
    gen[qa/generator.py]
  end

  subgraph Persist
    repo[storage/repository.py]
  end

  Pipe --> hybrid --> pdf & docx & ocr
  Pipe --> hier --> struct
  Pipe --> clf & emb & svc & sum
  svc --> eng & fcls
  Pipe --> agentic --> agent & rerank & gen
  Pipe --> repo
```

| Package | Responsibility |
|---------|----------------|
| `extraction/` | Hybrid page text: PDF, DOCX, images; OCR routing |
| `preprocessing/` | Text cleanup before chunking |
| `chunking/` | Hierarchical + structural windows; optional LLM assist |
| `classification/` | Clause labeling + field helpers |
| `facts/` | Units, verified facts, clause report, `DocumentIntelligence` cache |
| `embeddings/` | Bedrock Titan / OpenAI / local / hash providers |
| `retrieval/` | Hybrid retrieve, rerank, agentic plan–verify loop |
| `qa/` | Grounded answer generation + abstention heuristics |
| `summarization/` | Clause summaries + fact-preservation checks |
| `storage/` | Document/page/chunk CRUD; vector search |
| `llm.py` | Thin OpenAI-compatible client (Bedrock Mantle, etc.) |

---

## Data model

```mermaid
erDiagram
  documents ||--o{ document_pages : has
  documents ||--o{ document_sections : has
  documents ||--o{ document_chunks : has
  document_sections ||--o{ document_sections : parent_of
  document_sections ||--o{ document_chunks : contains
  document_chunks ||--o{ document_chunks : parent_child

  documents {
    uuid id PK
    text filename
    text mime_type
    text document_type
    text[] languages
    int page_count
    text status
    jsonb metadata
  }

  document_pages {
    uuid id PK
    uuid document_id FK
    int page_number
    text extracted_text
    text extraction_method
    text language
  }

  document_sections {
    uuid id PK
    uuid document_id FK
    uuid parent_id FK
    text title
    int level
  }

  document_chunks {
    uuid id PK
    uuid document_id FK
    uuid section_id FK
    uuid parent_chunk_id FK
    text chunk_text
    text chunk_type
    text clause_label
    vector embedding
    int page_start
    int page_end
  }
```

Canonical SQL: [`backend/sql/schema.sql`](backend/sql/schema.sql).

**Status machine:** `pending` → `processing` → `ready` | `failed`.

**Fact payload** (also mirrored in response models and document metadata):

| Field idea | Meaning |
|------------|---------|
| `field` / `normalized` | Canonical key + normalized value |
| Evidence span | Sentence/unit text that supports the value |
| Corroboration | Cross-checks across units where applicable |
| Source pages | Page anchors for UI citations |

---

## Storage backends

```mermaid
flowchart TD
  S[Settings.DATABASE_URL] --> Q{Postgres URL set?}
  Q -->|yes| PG[(Supabase / Postgres<br/>+ pgvector + pg_trgm)]
  Q -->|no| SQ[(Local SQLite<br/>dev fallback)]
  PG --> Repo[DocumentRepository]
  SQ --> Repo
```

- **Postgres path:** run `schema.sql` once (see
  [setup_db.md](backend/scripts/setup_db.md)).
- **SQLite path:** useful for demos without cloud DB; vector search quality
  and scale are limited compared to pgvector.
- Changing embedding dimension requires a matching column / re-ingest.

---

## External services

```mermaid
flowchart LR
  App[DocIntel] --> Mantle["LLM_BASE_URL<br/>e.g. Bedrock Mantle · Kimi"]
  App --> EmbAPI["Embedding provider<br/>Titan V2 / OpenAI / hash"]
  App --> Sarvam["Sarvam Document AI<br/>Indic + English OCR"]
  App --> Tess["Tesseract<br/>optional local OCR"]
  App --> SB["Supabase Postgres"]
```

| Concern | Default / recommended | Fallback |
|---------|----------------------|----------|
| LLM | Bedrock Mantle + Kimi thinking | Any OpenAI-compatible endpoint; agentic steps degrade without a key |
| Embeddings | `amazon.titan-embed-text-v2:0` (1024-d) | `hash` / local / OpenAI |
| OCR | Sarvam (`en-IN`, `hi-IN`, …) | Tesseract; native PDF text when dense |
| DB | Supabase + pgvector | SQLite |

---

## Frontend

```mermaid
flowchart LR
  Rail[Left rail<br/>library + ingest] --> Stage[Main stage]
  Stage --> O[Overview]
  Stage --> C[Clauses<br/>original ‖ plain English]
  Stage --> A[Ask<br/>answer + sources]

  JS[js/app.js] --> API["Same-origin /documents · /ask · /health"]
```

- Served by FastAPI mounts: `/`, `/css`, `/js`
- No build step; `js/config.js` holds API base (defaults to same origin)
- Health pill polls `/health`; ready docs show the chartreuse stamp

---

## Design principles

1. **One orchestrator** — routers stay thin; `DocumentPipeline` owns sequencing.
2. **Evidence first** — facts and answers carry page/unit anchors; UI shows them.
3. **Verify LLM prose** — plain summaries must pass `verify_summary` against
   excerpts and facts before sticking.
4. **Fail soft** — missing cloud deps should not brick listing/health; ingest
   and ask surface clear errors when extraction or retrieval cannot proceed.
5. **Re-ingest on embed change** — vectors are not migrated automatically.

---

## Related docs

| Doc | Role |
|-----|------|
| [README.md](README.md) | Install, config, API table |
| [PRODUCT.md](PRODUCT.md) | Jobs-to-be-done, users, non-goals |
| [DESIGN.md](DESIGN.md) | Visual tokens and layout rules |
| [backend/scripts/setup_db.md](backend/scripts/setup_db.md) | Supabase / pgvector setup |
