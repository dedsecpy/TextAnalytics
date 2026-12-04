# Architecture

DocIntel is a **FastAPI + static UI** stack. One process serves the workstation
and the API. Ingest, Q&amp;A, clause reports, and PDF export share a single
orchestrator (`DocumentPipeline`) over modular `core/` packages.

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
    UI["frontend/<br/>HTML · CSS · JS · assets"]
  end

  subgraph Process["uvicorn · app.main:app"]
    API["FastAPI routers<br/>/health · /documents · /ask · /api"]
    Static["StaticFiles<br/>/ · /css · /js · /assets"]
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
    Rep["reporting"]
  end

  subgraph Data
    PG[("Postgres + pgvector<br/>or SQLite fallback")]
    Disk[("uploads/")]
  end

  subgraph Cloud
    LLM["LLM<br/>OpenAI gpt-5.4-mini"]
    Titan["Embeddings<br/>Titan V2 / hash"]
    OCR["OCR<br/>Sarvam · Tesseract"]
  end

  UI --> Static
  UI --> API
  API --> Pipe
  Pipe --> Ext & Chunk & Cls & Facts & Emb & Ret & QA & Sum & Store & Rep
  Ext --> OCR
  Emb --> Titan
  QA --> LLM
  Facts --> LLM
  Ret --> LLM
  Store --> PG
  Pipe --> Disk
  Rep --> Disk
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

1. Persist upload under `UPLOAD_DIR/{uuid}/`
2. **Extract** — native text when dense enough; else Sarvam / Tesseract OCR
3. **Chunk** — hierarchical parent/child windows (`use_llm_assist=False` by default)
4. **Classify** — clause labels on children (section-scoped router)
5. **Embed** — child chunks only (parents reserved for future dual-level search)
6. **Facts** — verified sentence-scoped extraction; optional parallel LLM discovery
   (`FACT_LLM_DISCOVERY`) + plain summaries (`LLM_PLAIN_SUMMARIES`)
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

Agentic mode (`AGENTIC_RAG=true`, default) plans multi-hop questions, can call
the **verified-fact tool**, reranks evidence, synthesizes an answer, then checks
that claims are grounded. If verification fails, it retries once
(`MAX_AGENT_RETRIES`). Without an LLM, steps degrade to deterministic fallbacks
so the loop still completes. `include_clause_report` defaults to **true** and
attaches the clause/fact payload when a `document_id` is set.

### Clause report (`GET /documents/{id}/clauses`)

Rebuilds (or serves cached) `DocumentAnalysis`: units → facts → section-scoped
clause summaries, optionally overlaying stored plain-language rewrites after
verification against the original excerpt. Response shape is `AnswerResponse`
(question fixed to clause analysis).

### PDF report (`GET /documents/{id}/report.pdf`)

```mermaid
flowchart LR
  UI[Download PDF] --> R["GET /documents/{id}/report.pdf"]
  R --> P[export_report_pdf]
  P --> A[analyze_document]
  A --> PDF["reporting/build_analysis_pdf<br/>ReportLab A4"]
  PDF --> Out[application/pdf attachment]
```

Requires document status `ready` (else `409`). Builds a branded official summary:
letterhead, overview, top facts, schedule of clauses (plain English), attestation.
Uses ReportLab; logo from `core/reporting/assets/` or `frontend/assets/`.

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

  subgraph ExportPath["Export"]
    rep[reporting/pdf_report.py]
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
  Pipe --> rep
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
| `reporting/` | Official PDF export (`build_analysis_pdf`, ReportLab) |
| `storage/` | Document/page/chunk CRUD; vector search |
| `llm.py` | Thin OpenAI-compatible client (`LLM_BASE_URL` / `LLM_MODEL`) |

---

## Data model

Live Supabase / Postgres schema (public):

![DocIntel Supabase schema — documents, pages, sections, chunks](docs/supabase-schema.png)

Canonical SQL: [`backend/sql/schema.sql`](backend/sql/schema.sql).

| Table | Role |
|-------|------|
| `documents` | File metadata, status, languages, JSON `metadata` |
| `document_pages` | Per-page extracted text, OCR method, quality, layout |
| `document_sections` | Heading tree (`parent_id` self-FK), page span, order |
| `document_chunks` | Parent/child retrieval units, clause labels, `embedding` (pgvector) + `tsv` (full-text) |

**Relationships:** `documents` 1→N pages / sections / chunks · sections nest via `parent_id` · chunks nest via `parent_chunk_id` and optionally hang off `section_id`.

**Hybrid search:** semantic via `document_chunks.embedding` · keyword via `document_chunks.tsv` · RPC `match_chunks`.

**Status machine:** `pending` → `processing` → `ready` | `failed`.

**Fact payload** (also mirrored in response models and document `metadata`):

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
  App[DocIntel] --> OpenAI["LLM · OpenAI<br/>gpt-5.4-mini"]
  App --> EmbAPI["Embedding provider<br/>Titan V2 / OpenAI / hash"]
  App --> Sarvam["Sarvam Document AI<br/>Indic + English OCR"]
  App --> Tess["Tesseract<br/>optional local OCR"]
  App --> SB["Supabase Postgres"]
```

| Concern | Default / recommended | Fallback |
|---------|----------------------|----------|
| LLM | OpenAI `gpt-5.4-mini` (`api.openai.com`) | Any OpenAI-compatible endpoint; agentic / enrich steps degrade without a key |
| Embeddings | `amazon.titan-embed-text-v2:0` (1024-d) | `hash` / local / OpenAI |
| OCR | Sarvam (`en-IN`, `hi-IN`, …) | Tesseract; native PDF text when dense |
| DB | Supabase + pgvector | SQLite |
| PDF | ReportLab local render | — |

**Feature flags** (env / `Settings`):

| Flag | Default | Effect |
|------|---------|--------|
| `AGENTIC_RAG` | `true` | Plan–retrieve–verify loop vs plain retrieve+generate |
| `FACT_LLM_DISCOVERY` | `true` | Parallel LLM fact discovery on ingest |
| `LLM_PLAIN_SUMMARIES` | `true` | LLM plain-English clause rewrites (verified before keep) |
| `AGENT_MAX_STEPS` | `8` | Cap agentic loop steps |

---

## Frontend

```mermaid
flowchart LR
  Splash[Splash] --> Upload[Upload stage]
  Upload --> Results[Results stage]
  Results --> O[Overview tab]
  Results --> C[Clauses tab<br/>plain first · original on toggle]
  Results --> PDF[Download PDF]
  Rail[Left drawer<br/>library + new] --> Results
  Ponyo[Right rail · Ponyo Ask] --> AskAPI["POST /ask"]
  JS[js/app.js] --> API["/documents · /ask · report.pdf"]
```

- Served by FastAPI mounts: `/`, `/css`, `/js`, `/assets`
- No build step; `js/config.js` holds `DOCINTEL_API_BASE` (defaults to same origin)
- **Ask lives in the Ponyo right rail** (not a third main tab); shows answer,
  Reasoning (`agent_trace`), and Sources
- Clauses: plain-language summary primary; “Show original info” expands excerpt
- Results header **Download PDF** → `GET /documents/{id}/report.pdf`
- Pipeline FAB opens last-analysis provider/model/OCR details
- Session library: `GET /documents` + reopen via `GET /documents/{id}/clauses`

---

## Design principles

1. **One orchestrator** — routers stay thin; `DocumentPipeline` owns sequencing
   (ingest, ask, clause analysis, PDF export).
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
