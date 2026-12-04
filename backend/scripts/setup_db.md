# Supabase / Postgres setup

> Schema details & ER diagram: [ARCHITECTURE.md](../../ARCHITECTURE.md#data-model) · full install: [README.md](../../README.md#install).

1. Create a Supabase project.
2. Copy **Project URL**, **anon key**, and **service role key** into `.env`.
3. Copy the **Database connection string** (URI) into `DATABASE_URL`.
4. In the Supabase SQL Editor, run everything in `sql/schema.sql`.
5. Confirm `pgvector` is enabled (`CREATE EXTENSION vector;`).
6. Restart the API (`.\run_api.ps1`). If `DATABASE_URL` is valid, DocIntel uses Postgres; otherwise it falls back to local SQLite.
