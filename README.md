# DocIntel — Legal Document Clause Extractor & Summarizer

Split into a **Python backend** and an **HTML/CSS/JS frontend**.

```
TA End Sem/
├── frontend/          # HTML · CSS · JS UI
│   ├── index.html
│   ├── css/styles.css
│   └── js/
├── backend/           # FastAPI · NLP pipeline · .env
│   ├── app/
│   ├── sql/schema.sql
│   ├── scripts/
│   ├── data/
│   ├── .env
│   └── requirements-lite.txt
├── .venv/
└── run_api.ps1
```

## Quick start (Python 3.11)

```powershell
cd "D:\TA End Sem"
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements-lite.txt
pip install "psycopg[binary]" pgvector
# Edit backend\.env with Supabase + Bedrock keys
.\run_api.ps1
```

Open:

- UI → http://localhost:8000/
- API docs → http://localhost:8000/docs
- Health → http://localhost:8000/health

## Backend `.env`

Lives in `backend/.env` (never commit it):

- Supabase: `SUPABASE_URL`, keys, `DATABASE_URL`
- LLM: Bedrock Mantle + `moonshotai.kimi-k2-thinking`
- Embeddings: `amazon.titan-embed-text-v2:0`
- Optional: `SARVAM_API_KEY` for Indic OCR

## Smoke test

```powershell
cd backend
..\.\.venv\Scripts\python.exe scripts\smoke_test.py
```

## Notes

- Frontend is static files served by FastAPI (same origin).
- Streamlit UI was removed in favor of `frontend/`.
- Re-ingest documents after changing embedding provider.
