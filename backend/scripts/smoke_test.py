"""Offline smoke test: ingest sample contract and ask a question."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.pipeline import DocumentPipeline


def main() -> None:
    sample = ROOT / "data" / "samples" / "sample_employment_agreement.txt"
    pipeline = DocumentPipeline()
    print("Ingesting", sample)
    result = pipeline.ingest_file(sample, document_type="contract")
    print("Document ID:", result.document.id)
    print("Pages:", result.pages_processed, "Chunks:", result.chunks_created)
    print("Clauses:", result.clauses_found)

    report = pipeline.analyze_document(result.document.id)
    print("\nClause report overview:", report.answer)
    for clause in report.clauses:
        print(f"- {clause.clause_type}: {clause.plain_summary[:140]}...")

    answer = pipeline.ask(
        "What is the termination notice period, and can the company terminate immediately?",
        document_id=result.document.id,
    )
    print("\nQ&A answer:\n", answer.answer)
    print("Sources:", len(answer.sources), "rounds:", answer.retrieval_rounds)


if __name__ == "__main__":
    main()
