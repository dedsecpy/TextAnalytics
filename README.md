> **Not legal advice.** DocIntel extracts and summarizes clauses for study and review. Check every answer against the source document before you act on it.

# DocIntel

Legal-document workstation for a Text Analytics end-semester project: ingest a contract (or similar PDF / DOCX / TXT / image), label clauses, pull sentence-scoped verified facts, rewrite clauses in plain English, and answer questions with page-cited evidence.

| | |
|---|---|
| UI | http://localhost:8000/ |
| OpenAPI | http://localhost:8000/docs |
| Health | http://localhost:8000/health |
| Deeper diagrams | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Product scope | [PRODUCT.md](PRODUCT.md) |
| UI language | [DESIGN.md](DESIGN.md) |

---

## 1. Project Overview

Contracts bury the numbers that matter. Notice periods, liability caps, governing law, payment milestones. Digging them out by hand is slow and easy to get wrong.

DocIntel turns that into a short loop:

1. Upload a document.
2. Index it (extract → chunk → classify → embed → facts).
3. Open Overview / Clauses / Ask in the static UI.
4. Read grounded answers with source pages and verified field values.

**Core capabilities (verified in this repo):**

- Hybrid text extraction: native PDF/DOCX, Sarvam OCR when pages are sparse, optional Tesseract
- Hierarchical parent/child chunking with section titles preserved
- Clause classification via a trained scikit-learn pipeline (`backend/models/clause_classifier/`)
- Verified fact engine: sentence evidence, corroboration, optional LLM discovery
- Plain-language clause summaries checked against source excerpts
- Agentic RAG (plan → retrieve → reflect → synthesize → verify) when `AGENTIC_RAG` is on
- Grounded Q&A with citations, plus an extractive fallback when no LLM key is set
- Same-origin FastAPI process that serves both `/api`-style routes and `frontend/`

**Explicit non-goals** ([PRODUCT.md](PRODUCT.md)): landing-page marketing, end-user auth / SSO, multi-tenant billing UI.

---

## 2. How It Works & Architecture

One process: `uvicorn app.main:app`. The browser talks to FastAPI. FastAPI mounts static files from `frontend/` and routes work through a single `DocumentPipeline`.

### Ingest path (`POST /documents/ingest`)

1. Browser uploads multipart form (`file`, `document_type`, `force_ocr`, `ocr_language`).
2. FastAPI writes a temp file, then `DocumentPipeline.ingest_file` copies it under `backend/uploads/`.
3. Repository creates a document row (`pending` → `processing`).
4. `extract_document` pulls page text (native / Sarvam / Tesseract / hybrid).
5. `build_hierarchical_chunks` builds parent + child windows.
6. `ClauseClassifier.label_chunks` tags children.
7. `Embedder` vectors child text (Bedrock Titan V2 by default, or local / openai / hash).
8. Chunks and pages land in Postgres+pgvector, or SQLite if `DATABASE_URL` is missing.
9. Fact engine + optional LLM plain summaries enrich the clause report.
10. Document status becomes `ready`. UI refreshes the library list.

### Ask path (`POST /ask`)

1. UI posts `{ question, document_id, top_k?, include_clause_report? }`.
2. If `agentic_rag` is true, `AgenticRAG` decomposes, retrieves (vector + lexical cues), reflects, synthesizes, and verifies.
3. Otherwise: retrieve → rerank → `AnswerGenerator` (LLM chat, or extractive top passage).
4. Response includes answer text, sources with page ranges, optional clause payload, and agent trace metadata.

### System flowchart

```mermaid
flowchart TB
  subgraph Client
    UI["frontend/<br/>index.html · css · js"]
  end

  subgraph Process["uvicorn · app.main:app"]
    Static["StaticFiles / · /css · /js"]
    API["Routers<br/>/health · /documents · /ask"]
    Pipe["DocumentPipeline<br/>app/services/pipeline.py"]
  end

  subgraph Core["app/core"]
    Ext["extraction"]
    Chunk["chunking"]
    Cls["classification"]
    Facts["facts"]
    Emb["embeddings"]
    Ret["retrieval / agentic"]
    QA["qa"]
    Sum["summarization"]
    Store["storage"]
  end

  subgraph Data
    PG[("Postgres + pgvector<br/>or SQLite fallback")]
    Disk[("backend/uploads")]
  end

  subgraph External
    LLM["LLM OpenAI-compatible<br/>api.openai.com or Bedrock Mantle"]
    Titan["Embeddings<br/>Bedrock Titan V2"]
    OCR["OCR<br/>Sarvam · Tesseract"]
  end

  UI --> Static
  UI --> API
  API --> Pipe
  Pipe --> Ext
  Pipe --> Chunk
  Pipe --> Cls
  Pipe --> Facts
  Pipe --> Emb
  Pipe --> Ret
  Pipe --> QA
  Pipe --> Sum
  Pipe --> Store
  Ext --> OCR
  Emb --> Titan
  Facts --> LLM
  QA --> LLM
  Ret --> LLM
  Store --> PG
  Pipe --> Disk
```

More detail (module map, ERD, request lifecycles): [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 3. Authentication & SSO Flow

**There is no end-user login, OAuth2, SAML, OIDC, JWT session, or SSO in this repository.**

Evidence:

- [PRODUCT.md](PRODUCT.md) lists **auth** under non-goals.
- `backend/app/main.py` only adds open `CORSMiddleware` (`allow_origins=["*"]`).
- `backend/app/api/deps.py` returns a cached `DocumentPipeline`. No auth dependency.
- Routes under `/documents` and `/ask` accept requests with no `Authorization` header check.

What *does* use credentials are **outbound service keys** in `backend/.env`:

| Consumer | How |
|----------|-----|
| LLM (`app/core/llm.py`) | OpenAI Python client with `LLM_API_KEY` against `LLM_BASE_URL` |
| Bedrock embeddings (`app/core/embeddings/embedder.py`) | HTTP `Authorization: Bearer <key>` to Bedrock Runtime |
| Sarvam OCR | API key on Sarvam requests when configured |
| Supabase / Postgres | `DATABASE_URL` (+ optional `SUPABASE_*` keys for project metadata) |

Treat the local API as open on your machine. Do not expose port 8000 to the public internet without putting your own auth layer in front.

### Sequence diagram (actual local "login" = none, service keys only)

```mermaid
sequenceDiagram
  actor User
  participant Browser as Browser UI
  participant API as FastAPI app.main
  participant Pipe as DocumentPipeline
  participant DB as Postgres or SQLite
  participant Emb as Bedrock Titan
  participant LLM as OpenAI-compatible LLM

  Note over User,API: No user sign-in. Browser calls same-origin API directly.

  User->>Browser: Open http://localhost:8000/
  Browser->>API: GET /health
  API-->>Browser: status + llm/db/ocr flags

  User->>Browser: Index Document upload
  Browser->>API: POST /documents/ingest multipart
  API->>Pipe: ingest_file(...)
  Pipe->>DB: create + save pages/chunks
  Pipe->>Emb: embed child chunks Bearer API key
  Emb-->>Pipe: vectors
  Pipe->>LLM: optional fact discovery / plain summaries
  LLM-->>Pipe: JSON / text
  Pipe->>DB: mark ready + metadata
  Pipe-->>API: IngestResponse
  API-->>Browser: document id + clause/fact summary

  User->>Browser: Ask a question
  Browser->>API: POST /ask JSON no user token
  API->>Pipe: ask(question, document_id)
  Pipe->>DB: vector / chunk retrieve
  Pipe->>LLM: grounded chat completion
  LLM-->>Pipe: answer
  Pipe-->>API: AnswerResponse + sources
  API-->>Browser: grounded answer
```

---

## 4. Tech Stack & Key Dependencies

Sources: `backend/requirements.txt`, `backend/requirements-lite.txt`, `run_api.ps1`, `frontend/`.

| Category | Choice | Why it is here |
|----------|--------|----------------|
| Language | Python 3.11+ | Backend runtime (Windows wheels for `psycopg` work best on 3.11) |
| API | FastAPI, Uvicorn, python-multipart | HTTP API, reload server, file uploads |
| Settings | pydantic, pydantic-settings, python-dotenv | Typed config from `backend/.env` |
| HTTP client | httpx, openai, tenacity | Bedrock embed calls, chat completions, retries |
| Frontend | Static HTML / CSS / JS (`frontend/`) | Workstation UI served by FastAPI. No React/Node build |
| PDF / DOCX / images | pypdf, python-docx, Pillow, pymupdf | Native extract + page render for OCR fallback |
| OCR | Sarvam API, pytesseract, langdetect | Scanned / Indic pages and language hints |
| ML / NLP | scikit-learn, joblib, numpy, nltk, rank-bm25 | Clause classifier, local features, BM25-style cues |
| Local embeddings (optional) | sentence-transformers, torch | BGE-style local vectors when `EMBEDDING_PROVIDER=local` (full `requirements.txt` only) |
| Database | psycopg, pgvector, supabase SDK | Supabase Postgres + vector search |
| Fallback store | SQLite (`data/local_store.sqlite3`) | Works with no `DATABASE_URL` |
| Eval plots | matplotlib (`requirements-lite.txt`) | CUAD / eval script charts |
| Serialization | orjson, regex, tqdm | Fast JSON helpers, text ops, progress |

Install **lite** for demos that use remote embeddings. Install full `requirements.txt` only if you need local `sentence-transformers`.

---

## 5. Repository Structure

```text
TA End Sem/
├── frontend/                      # Static workstation (served by FastAPI)
│   ├── index.html
│   ├── assets/               # logo, Ponyo mascot
│   ├── css/styles.css
│   └── js/
│       ├── app.js                 # UI logic: ingest, library, ask
│       └── config.js              # DOCINTEL_API_BASE (same-origin default)
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI entry: routers + static mounts
│   │   ├── config.py              # Settings from .env
│   │   ├── api/
│   │   │   ├── deps.py            # get_pipeline()
│   │   │   └── routes/
│   │   │       ├── health.py      # GET /health
│   │   │       ├── documents.py   # /documents, /documents/ingest
│   │   │       └── query.py       # POST /ask, GET .../clauses
│   │   ├── services/pipeline.py   # Ingest + ask orchestrator
│   │   ├── models/schemas.py      # Request/response models
│   │   └── core/
│   │       ├── extraction/        # PDF, DOCX, OCR, hybrid
│   │       ├── preprocessing/     # Text cleanup
│   │       ├── chunking/          # Hierarchical (+ optional LLM assist)
│   │       ├── classification/    # Clause classifier + field helpers
│   │       ├── facts/             # Verified fact engine + clause report
│   │       ├── embeddings/        # Bedrock / openai / local / hash
│   │       ├── retrieval/         # Agent, agentic RAG, reranker
│   │       ├── qa/                # AnswerGenerator
│   │       ├── summarization/     # Clause summaries + fact preservation
│   │       ├── storage/           # Postgres/pgvector or SQLite
│   │       └── llm.py             # Chat client
│   ├── sql/schema.sql             # Supabase/Postgres schema (run in SQL editor)
│   ├── scripts/
│   │   ├── setup_db.md            # DB wiring notes
│   │   ├── smoke_test.py          # Offline ingest + ask on sample TXT
│   │   ├── e2e_full_apis.py       # Live Bedrock / LLM / OCR checks
│   │   ├── e2e_facts_api.py       # Facts path E2E
│   │   ├── eval_facts.py          # Fact-engine evaluation
│   │   ├── eval_cuad.py           # CUAD eval via DocumentPipeline
│   │   ├── strict_eval_50.py      # Strict checklist eval
│   │   └── train_clause_classifier.py
│   ├── models/clause_classifier/  # Trained joblib pipeline
│   ├── data/                      # Local SQLite, samples, eval outputs
│   ├── uploads/                   # Persisted uploads (gitignored)
│   ├── requirements.txt           # Full deps including torch / ST
│   ├── requirements-lite.txt      # API + remote-embed friendly set
│   └── .env.example               # Template for secrets
├── docs/                          # Extra docs assets (e.g. schema image)
├── results/                       # Checked-in eval artifacts / plots
├── test/                          # Local datasets (e.g. CUAD extract)
├── ARCHITECTURE.md
├── PRODUCT.md
├── DESIGN.md
├── run_api.ps1                    # Start uvicorn on :8000
├── run_ui.ps1                     # Alias → run_api.ps1
└── run_frontend_note.txt          # Reminder: UI is served by the API
```

There is **no** `package.json`. Frontend has no npm install step.

---

## 6. Environment Variables

Copy `backend/.env.example` → `backend/.env`. Values below match the example file and `app/config.py` defaults. Never commit `.env`.

| Key | Required? | Description | Example |
|-----|-----------|-------------|---------|
| `APP_NAME` | no | App title | `DocIntel` |
| `APP_ENV` | no | Environment label | `development` |
| `DEBUG` | no | Debug flag | `true` |
| `API_HOST` | no | Bind host | `0.0.0.0` |
| `API_PORT` | no | Bind port (script uses 8000) | `8000` |
| `UPLOAD_DIR` | no | Upload folder under `backend/` | `uploads` |
| `MAX_UPLOAD_MB` | no | Upload size cap | `50` |
| `SUPABASE_URL` | optional | Supabase project URL | `https://YOUR_PROJECT.supabase.co` |
| `SUPABASE_ANON_KEY` | optional | Anon key | `your_supabase_anon_key` |
| `SUPABASE_SERVICE_ROLE_KEY` | optional | Service role key | `your_supabase_service_role_key` |
| `DATABASE_URL` | recommended | Postgres URI. Empty → SQLite | `postgresql://postgres:...@db....supabase.co:5432/postgres` |
| `LLM_API_KEY` | for generative QA / enrich | OpenAI or Bedrock Mantle key | `sk-...` |
| `LLM_BASE_URL` | no | Chat Completions base | `https://api.openai.com/v1` |
| `LLM_MODEL` | no | Model id | `gpt-4o-mini` or Mantle model id |
| `LLM_TEMPERATURE` | no | Sampling temperature | `0.1` |
| `LLM_MAX_TOKENS` | no | Max completion budget | `4096` |
| `EMBEDDING_PROVIDER` | no | `bedrock` / `openai` / `local` / `hash` | `bedrock` |
| `EMBEDDING_MODEL` | no | Embedding model id | `amazon.titan-embed-text-v2:0` |
| `EMBEDDING_DIMENSION` | no | Vector size (must match schema) | `1024` |
| `EMBEDDING_REGION` | no | AWS region for Bedrock | `us-east-1` |
| `EMBEDDING_API_KEY` | for Bedrock embeds | Bearer key (do not leave blank if LLM key is OpenAI-only) | Bedrock API key |
| `SARVAM_API_KEY` | for Indic / scan OCR | Sarvam key | `your_sarvam_api_key` |
| `SARVAM_BASE_URL` | no | Sarvam API root | `https://api.sarvam.ai` |
| `OCR_DEFAULT_LANGUAGE` | no | OCR language hint | `en-IN` |
| `OCR_MIN_CHARS_PER_PAGE` | no | Native-text density threshold before OCR | `40` |
| `TESSERACT_CMD` | optional | Path to tesseract binary | empty, or Windows path |
| `TESSERACT_LANG` | optional | Tesseract langs | `eng+hin` |
| `RETRIEVAL_TOP_K` | no | Retrieve width | `12` |
| `RERANK_TOP_K` | no | Rerank keep | `5` |
| `MAX_AGENT_RETRIES` | no | Agent retry budget | `1` |
| `CHUNK_PARENT_MAX_CHARS` | no | Parent window size | `3500` |
| `CHUNK_CHILD_MAX_CHARS` | no | Child window size | `1200` |
| `CHUNK_CHILD_OVERLAP` | no | Child overlap | `120` |
| `CLAUSE_CATEGORIES` | no | Comma-separated label set | see `.env.example` |

Also honored by `Settings` (defaults in `config.py`, may be set in `.env`): `AGENTIC_RAG`, `FACT_LLM_DISCOVERY`, `LLM_PLAIN_SUMMARIES`, `AGENT_MAX_STEPS`.

> Re-ingest documents after changing `EMBEDDING_PROVIDER` or `EMBEDDING_DIMENSION`. Old vectors will not match new query vectors.

Database walkthrough: [backend/scripts/setup_db.md](backend/scripts/setup_db.md).

---

## 7. Getting Started

### Prerequisites

- Python **3.11+** (3.11 recommended on Windows)
- Git
- Optional: Supabase project with **pgvector**, OpenAI or Bedrock Mantle LLM key, Bedrock embed key, Sarvam key, local Tesseract

### Install (Windows PowerShell)

```powershell
cd "E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics"
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements-lite.txt
# If you use Supabase / Postgres:
pip install "psycopg[binary]" pgvector supabase

copy backend\.env.example backend\.env
# Edit backend\.env with real keys + DATABASE_URL

# In Supabase SQL Editor, run backend\sql\schema.sql
# (see backend\scripts\setup_db.md)
```

For local BGE embeddings via `sentence-transformers`, install `backend\requirements.txt` instead. That pull includes torch and is heavy.

### Run locally

```powershell
.\run_api.ps1
# equivalent: .\run_ui.ps1
```

That runs:

```text
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

from `backend/`.

Then open http://localhost:8000/ (UI) and http://localhost:8000/docs (OpenAPI).

### API surface (verified routes)

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/health` | Liveness + config flags |
| `GET` | `/documents` | List documents |
| `GET` | `/documents/{id}` | Document metadata |
| `POST` | `/documents/ingest` | Upload + index |
| `GET` | `/documents/{id}/clauses` | Clause report + facts |
| `POST` | `/ask` | Grounded Q&A |
| `GET` | `/` | Static UI |
| `GET` | `/api` | Small JSON root |

### Tests and eval scripts

There is **no** pytest suite in the project root. Verification is script-based under `backend/scripts/`:

```powershell
cd backend
..\.\.venv\Scripts\python.exe scripts\smoke_test.py

# Live API / provider checks (need real keys):
# ..\.\.venv\Scripts\python.exe scripts\e2e_full_apis.py
# ..\.\.venv\Scripts\python.exe scripts\e2e_facts_api.py

# Fact / checklist / CUAD evals:
# ..\.\.venv\Scripts\python.exe scripts\eval_facts.py
# ..\.\.venv\Scripts\python.exe scripts\strict_eval_50.py
# ..\.\.venv\Scripts\python.exe scripts\eval_cuad.py --fast --workers 12
```

`smoke_test.py` ingests `backend/data/samples/sample_employment_agreement.txt`, prints a clause report, and asks one termination question through `DocumentPipeline`.

### Getting unstuck

- Pipeline / storage diagrams → [ARCHITECTURE.md](ARCHITECTURE.md)
- Scope and non-goals → [PRODUCT.md](PRODUCT.md)
- DB wiring → [backend/scripts/setup_db.md](backend/scripts/setup_db.md)
- Scanned PDFs with empty text → set `SARVAM_API_KEY` or install Tesseract and set `TESSERACT_CMD`
- Live contract while the server runs → http://localhost:8000/docs
