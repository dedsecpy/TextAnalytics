> [!IMPORTANT]
> **Not legal advice.** DocIntel extracts and summarizes clauses for study and review.
> Always verify outputs against the source document before acting on them.

-----

<div align="center">

<img src="frontend/assets/docintel-logo.png" alt="DocIntel." width="280" />

[Install](#install) • [Architecture](ARCHITECTURE.md) • [Product](PRODUCT.md) • [Design](DESIGN.md) • [API](#api)

![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3D43F9?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white)
![Postgres + pgvector](https://img.shields.io/badge/Postgres-pgvector-336791?style=flat-square&logo=postgresql&logoColor=white)
![OpenAI](https://img.shields.io/badge/LLM-gpt--5.4--mini-412991?style=flat-square&logo=openai&logoColor=white)

**Legal document clause extractor, verified fact engine, and grounded Q&amp;A**

*Text Analytics end-semester project — ingest · classify · summarize · ask · export*

</div>

---

### Table of Contents

- [Introduction](#introduction)
- [Features](#features)
- [Repository layout](#repository-layout)
- [Prerequisites](#prerequisites)
- [Install](#install)
- [Configuration](#configuration)
- [API](#api)
- [Architecture](#architecture)
- [Smoke tests](#smoke-tests)
- [Design notes](#design-notes)
- [Getting help](#getting-help)

# Introduction

DocIntel is a document-intelligence workstation for contracts (and similar
semi-structured docs). Upload a PDF, DOCX, TXT, or image; it extracts text
(native or OCR), builds hierarchical chunks, labels clauses, pulls
**sentence-scoped verified facts**, answers questions with citations, and
exports a branded **PDF summary**.

Its design is guided by these mantras:

+ **Grounded by default.** Answers cite pages and evidence. The system can
  abstain when retrieval is weak instead of inventing clauses.
+ **Facts over vibes.** Numeric and structured fields (notice periods, caps,
  dates, parties) are extracted at sentence scope, corroborated, and reused
  by Q&amp;A, clause reports, and PDF export.
+ **Close to the metal.** A thin FastAPI shell, a single ingest/query
  pipeline, and static HTML/CSS/JS — no SPA framework tax.
+ **Degrade gracefully.** Missing LLM, OCR, or Postgres still yields a
  usable path (hash embeddings, SQLite fallback, deterministic classifiers).

> Primary jobs: **index a document → select it → ask (Ponyo rail) or open
> clauses → download PDF report → read answer + sources with page references.**

See [PRODUCT.md](PRODUCT.md) for users, constraints, and non-goals.

# Features

- **Hybrid extraction** — native PDF/DOCX text, Sarvam Indic OCR, optional
  Tesseract fallback for scanned pages and images.
- **Hierarchical chunking** — parent/child windows for structure-aware
  retrieval (section titles preserved).
- **Clause classification** — curated labels
  (`termination`, `confidentiality`, `liability`, …) with confidence scores.
- **Verified fact engine** — sentence-scoped values with evidence spans,
  corroboration, and optional LLM discovery enrichment
  (`FACT_LLM_DISCOVERY`).
- **Plain-language clause summaries** — plain English first; original excerpt
  on demand; optional LLM rewrites verified before keep
  (`LLM_PLAIN_SUMMARIES`).
- **Agentic RAG** — plan → retrieve → reflect → answer → self-verify loop,
  with a fact-lookup tool and deterministic fallbacks when the LLM is down
  (`AGENTIC_RAG`).
- **Grounded Q&amp;A** — answers with source chunks, page ranges, agent trace,
  and optional clause/fact payload (`include_clause_report`, default true).
- **Official PDF report** — `GET /documents/{id}/report.pdf` via ReportLab
  (overview, facts, plain-English clause schedule).
- **Case-file UI** — left drawer library, Overview · Clauses tabs, **Ponyo**
  Ask rail, Download PDF, pipeline details FAB
  ([DESIGN.md](DESIGN.md)).
- **Same-origin stack** — FastAPI serves the API *and* the static frontend
  (`/`, `/css`, `/js`, `/assets`).

# Repository layout

```
TextAnalytics/
├── frontend/                 # Static HTML · CSS · JS workstation
│   ├── index.html
│   ├── assets/               # logo, Ponyo mascot
│   ├── css/styles.css
│   └── js/{app,config}.js
├── backend/
│   ├── app/
│   │   ├── main.py           # FastAPI entry (API + static mounts)
│   │   ├── config.py         # Pydantic settings from .env
│   │   ├── api/routes/       # /health · /documents · /ask
│   │   ├── services/         # DocumentPipeline orchestration
│   │   ├── models/           # Pydantic schemas
│   │   └── core/
│   │       ├── extraction/   # PDF · DOCX · OCR · hybrid
│   │       ├── chunking/     # Hierarchical (+ optional LLM assist)
│   │       ├── classification/
│   │       ├── facts/        # Verified fact engine + clause report
│   │       ├── embeddings/
│   │       ├── retrieval/    # Agent + agentic RAG + reranker
│   │       ├── qa/
│   │       ├── summarization/
│   │       ├── reporting/    # Official PDF export (ReportLab)
│   │       └── storage/      # Postgres/pgvector or SQLite
│   ├── sql/schema.sql
│   ├── scripts/              # smoke · e2e · eval · CUAD · train
│   ├── requirements-lite.txt
│   ├── requirements.txt      # Full stack (torch / sentence-transformers)
│   └── .env                  # Secrets (never commit)
├── docs/                     # Schema screenshot, etc.
├── ARCHITECTURE.md           # Diagrams & data flow
├── PRODUCT.md
├── DESIGN.md
├── run_api.ps1
└── run_ui.ps1                # Alias → starts API (Streamlit removed)
```

# Prerequisites

- **Required**
  - Python **3.11+** (3.11 recommended on Windows for `psycopg` wheels)
  - Git
- **Optional, but recommended**
  - [Supabase](https://supabase.com) / Postgres with **pgvector**
  - OpenAI API key (`LLM_MODEL=gpt-5.4-mini` by default; any OpenAI-compatible LLM works)
  - [Sarvam](https://www.sarvam.ai) API key for Indic OCR
  - [Tesseract](https://github.com/tesseract-ocr/tesseract) for local OCR fallback

> [!WARNING]
> Re-ingest documents after changing `EMBEDDING_PROVIDER` or
> `EMBEDDING_DIMENSION`. Old vectors will not match new ones.

# Install

```powershell
cd "E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics"
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements-lite.txt
pip install "psycopg[binary]" pgvector

# Configure secrets
copy backend\.env.example backend\.env
# Edit backend\.env — Supabase + LLM + embeddings (+ optional Sarvam)

# Apply schema (Supabase SQL Editor) — see backend\scripts\setup_db.md
# Then start:
.\run_api.ps1
```

Open:

| Surface | URL |
|---------|-----|
| UI | http://localhost:8000/ |
| OpenAPI | http://localhost:8000/docs |
| Health | http://localhost:8000/health |
| API root | http://localhost:8000/api |

# Configuration

Secrets live in `backend/.env` (never commit it). Key groups:

| Group | Variables | Notes |
|-------|-----------|--------|
| App | `APP_NAME`, `API_PORT`, `MAX_UPLOAD_MB` | Defaults are fine for local demos |
| Database | `DATABASE_URL`, `SUPABASE_*` | Missing URL → SQLite fallback |
| LLM | `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | OpenAI `gpt-5.4-mini` (see `backend/.env`) |
| Embeddings | `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION` | Titan V2 @ 1024 dims |
| OCR | `SARVAM_API_KEY`, `TESSERACT_*` | Indic languages via Sarvam |
| Retrieval | `RETRIEVAL_TOP_K`, `RERANK_TOP_K`, `AGENTIC_RAG`, `AGENT_MAX_STEPS` | Agentic loop on by default |
| Enrichment | `FACT_LLM_DISCOVERY`, `LLM_PLAIN_SUMMARIES` | Parallel LLM facts + plain rewrites on ingest |

Database setup walkthrough: [backend/scripts/setup_db.md](backend/scripts/setup_db.md).

# API

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/health` | Liveness + dependency hints |
| `GET` | `/api` | App name, version, docs/health pointers |
| `GET` | `/documents` | List indexed documents |
| `GET` | `/documents/{id}` | Document metadata |
| `POST` | `/documents/ingest` | Upload + index (`multipart/form-data`) |
| `GET` | `/documents/{id}/clauses` | Clause report + facts (`AnswerResponse`) |
| `GET` | `/documents/{id}/report.pdf` | Official PDF summary (ReportLab) |
| `POST` | `/ask` | Grounded Q&amp;A (`document_id`, `question`, …) |
| `GET` | `/` | Static UI |
| `GET` | `/docs` | Interactive OpenAPI |

**Ingest form fields:** `file`, `document_type`, `force_ocr`, `ocr_language`.

**Ask body (JSON):**

```json
{
  "question": "What is the termination notice period?",
  "document_id": "uuid",
  "top_k": 12,
  "include_clause_report": true
}
```

# Architecture

Full diagrams, module map, and request lifecycles live in
**[ARCHITECTURE.md](ARCHITECTURE.md)**.

High-level flow:

```text
Upload → Extract → Chunk → Classify → Embed → Facts
                                              ↓
              PDF report ← Store ← Agentic RAG ← Ask
```

# Smoke tests

```powershell
cd backend
..\.\.venv\Scripts\python.exe scripts\smoke_test.py
# Optional deeper checks:
# ..\.\.venv\Scripts\python.exe scripts\e2e_full_apis.py
# ..\.\.venv\Scripts\python.exe scripts\e2e_facts_api.py
# ..\.\.venv\Scripts\python.exe scripts\eval_facts.py
# ..\.\.venv\Scripts\python.exe scripts\eval_cuad.py
```

# Design notes

- Frontend is static files served by FastAPI (same origin — no CORS pain in
  the happy path). Assets mount at `/assets`.
- Streamlit UI was removed; `run_ui.ps1` starts the API server.
- Ask is the **Ponyo right rail**, not a third results tab.
- Visual language: Sora + IBM Plex Mono, cobalt accent, chartreuse stamp for
  ready state — see [DESIGN.md](DESIGN.md).

# Getting help

+ Pipeline or retrieval quirks → start with [ARCHITECTURE.md](ARCHITECTURE.md)
+ Product scope / non-goals → [PRODUCT.md](PRODUCT.md)
+ DB wiring → [backend/scripts/setup_db.md](backend/scripts/setup_db.md)
+ Live API contract → http://localhost:8000/docs while the server is up
+ Ingest failures on scans → set `SARVAM_API_KEY` or install Tesseract and
  point `TESSERACT_CMD`

---

<div align="center">

**DocIntel** — extract · verify · ask · cite · export

</div>
