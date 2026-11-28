# DocIntel

> Start here for scope. Install & API → [README.md](README.md) · diagrams → [ARCHITECTURE.md](ARCHITECTURE.md) · UI → [DESIGN.md](DESIGN.md).

## Product
Document intelligence tool for a Text Analytics end-semester project: ingest contracts (and similar docs), extract/classify clauses, summarize in plain language, and answer questions with citations.

## Users
Students presenting a TA project; reviewers who need to upload a doc and immediately ask “what’s the termination notice?”

## Primary jobs
1. Index a document (PDF/DOCX/TXT/image)
2. Select an indexed document
3. Ask a grounded question or run a clause report
4. Read answer + sources with page references

## Mode
Operate (task UI, not marketing)

## Constraints / assumptions
- Frontend: static HTML/CSS/JS served by FastAPI
- Backend already provides `/documents`, `/ask`, `/health`
- Multilingual OCR optional via Sarvam; LLM via Bedrock Kimi; embeddings via Titan V2
- Must not present as legal advice

## Non-goals
Landing-page storytelling, auth, multi-tenant billing UI
