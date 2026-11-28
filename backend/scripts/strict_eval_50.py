"""Strict evaluation against the professor brief + ground-truth checklist."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.services.pipeline import DocumentPipeline

PDF = ROOT.parent / "test" / "multilingual_document_intelligence_test_50_pages.pdf"

# Professor brief: termination, liability, confidentiality + plain summaries.
REQUIRED_CLAUSE_TYPES = {"termination", "liability", "confidentiality"}

QUESTIONS = [
    {
        "id": "REQ-T",
        "q": "What is the termination notice period?",
        "must_include_any": ["30", "thirty"],
        "must_include_all": ["day"],
        "forbid": [],
        "topic": "termination",
    },
    {
        "id": "Q02",
        "q": "What is the cure period for material breach?",
        "must_include_any": ["10", "ten"],
        "must_include_all": ["business"],
        "forbid": [],
        "topic": "termination/breach",
    },
    {
        "id": "REQ-C",
        "q": "What are the confidentiality obligations and how long do they last?",
        "must_include_any": [
            "5 year",
            "five year",
            "5 years",
            "five years",
            "5-year",
            "five-year",
        ],
        "must_include_all": [],
        "forbid": [],
        "topic": "confidentiality",
    },
    {
        "id": "REQ-L",
        "q": "What is the limitation of liability cap?",
        "must_include_any": ["12 month", "twelve month", "preceding 12", "prior 12"],
        "must_include_all": [],
        "forbid": [],
        "topic": "liability",
    },
    {
        "id": "Q06",
        "q": "What is excluded from the liability cap?",
        "must_include_any": ["fraud", "willful", "confidential"],
        "must_include_all": [],
        "forbid": [],
        "topic": "liability",
    },
    {
        "id": "Q03",
        "q": "What is the total contract fee and installment amount?",
        "must_include_any": ["240,000", "240000"],
        "must_include_all": [],
        "forbid": [],
        "topic": "payment",
    },
    {
        "id": "Q19",
        "q": "What is the supplier employee count?",
        "must_include_any": [
            "not stated",
            "not mentioned",
            "could not find",
            "insufficient",
            "do not know",
            "doesn't say",
            "does not say",
            "no evidence",
            "not find",
        ],
        "must_include_all": [],
        "forbid": [],
        "topic": "abstention",
        "expect_abstain": True,
    },
]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def contains_any(text: str, needles: list[str]) -> bool:
    t = norm(text)
    return any(norm(n) in t for n in needles)


def contains_all(text: str, needles: list[str]) -> bool:
    t = norm(text)
    return all(norm(n) in t for n in needles)


def score_answer(item: dict, answer: str, abstained: bool, sources: list) -> dict:
    ok_any = True if not item["must_include_any"] else contains_any(answer, item["must_include_any"])
    ok_all = contains_all(answer, item["must_include_all"]) if item["must_include_all"] else True
    ok_forbid = not any(norm(f) in norm(answer) for f in item.get("forbid", []))
    has_citation = bool(sources) and any(s.page_start is not None for s in sources)
    if item.get("expect_abstain"):
        ok_content = ok_any or abstained
    else:
        ok_content = ok_any and ok_all and ok_forbid
    passed = ok_content and (has_citation or item.get("expect_abstain"))
    return {
        "id": item["id"],
        "topic": item["topic"],
        "passed": passed,
        "content_ok": ok_content,
        "citation_ok": has_citation or bool(item.get("expect_abstain")),
        "abstained": abstained,
        "answer_preview": (answer or "")[:280],
        "source_pages": [s.page_start for s in sources[:5]],
    }


def main() -> None:
    if not PDF.exists():
        raise SystemExit(f"Missing PDF: {PDF}")

    settings = get_settings()
    print("PDF:", PDF)
    print("Embedding:", settings.embedding_provider, settings.embedding_model)
    print("LLM:", settings.llm_model, "configured=", settings.has_llm())
    print("DB:", settings.has_database())

    pipeline = DocumentPipeline(settings)
    print("\n=== INGEST ===")
    result = pipeline.ingest_file(PDF, document_type="contract")
    doc_id = result.document.id
    print("document_id:", doc_id)
    print("status:", result.document.status.value)
    print("pages:", result.pages_processed)
    print("chunks:", result.chunks_created)
    print("languages:", result.languages)
    print("extraction_methods:", result.extraction_methods)
    print("clauses_found:", result.clauses_found)

    page_ok = result.pages_processed == 50
    methods = set(result.extraction_methods or [])
    native_ok = bool(methods & {"native", "txt", "docx"}) and "sarvam_ocr" not in methods
    # Digital PDF should prefer native extraction.

    clause_types = {c.clause_type.lower() for c in (result.clauses or [])}
    # Also accept labels from clauses_found list
    clause_types |= {c.lower() for c in (result.clauses_found or [])}
    missing_required = sorted(REQUIRED_CLAUSE_TYPES - clause_types)

    print("\n=== CLAUSE REPORT (professor required types) ===")
    summaries = {c.clause_type.lower(): c for c in (result.clauses or [])}
    clause_checks = []
    for req in sorted(REQUIRED_CLAUSE_TYPES):
        c = summaries.get(req)
        present = c is not None
        has_summary = bool(c and c.plain_summary and len(c.plain_summary) > 20)
        has_original = bool(c and c.original_excerpt and len(c.original_excerpt) > 20)
        # Strict: summary should not equal original verbatim dump only — allow overlap but require plain summary field
        ok = present and has_summary and has_original
        clause_checks.append(
            {
                "type": req,
                "passed": ok,
                "present": present,
                "has_plain_summary": has_summary,
                "has_original": has_original,
                "confidence": None if not c else c.confidence,
                "summary_preview": None if not c else c.plain_summary[:180],
                "fields": None if not c else c.extracted_fields,
            }
        )
        print(f"[{'PASS' if ok else 'FAIL'}] {req}: present={present} summary={has_summary} original={has_original}")
        if c:
            print("  summary:", c.plain_summary[:160].replace("\n", " "))
            print("  fields:", c.extracted_fields)

    print("\n=== QA AGAINST GROUND TRUTH ===")
    qa_results = []
    for item in QUESTIONS:
        resp = pipeline.ask(
            item["q"],
            document_id=doc_id,
            include_clause_report=False,
        )
        scored = score_answer(item, resp.answer, resp.abstained, resp.sources)
        qa_results.append(scored)
        mark = "PASS" if scored["passed"] else "FAIL"
        print(f"[{mark}] {item['id']} {item['q']}")
        print("  answer:", scored["answer_preview"].replace("\n", " "))
        print("  pages:", scored["source_pages"], "abstained=", scored["abstained"])

    checklist = {
        "page_count_exactly_50": page_ok,
        "digital_prefers_native_extraction": native_ok,
        "required_clause_types_detected": len(missing_required) == 0,
        "missing_required_clause_types": missing_required,
        "clause_summaries_for_required_types": all(c["passed"] for c in clause_checks),
        "qa_pass_count": sum(1 for r in qa_results if r["passed"]),
        "qa_total": len(qa_results),
    }

    hard_fail = []
    if not checklist["page_count_exactly_50"]:
        hard_fail.append("page_count != 50")
    if not checklist["digital_prefers_native_extraction"]:
        hard_fail.append("digital PDF did not use native extraction")
    if not checklist["required_clause_types_detected"]:
        hard_fail.append(f"missing clause types: {missing_required}")
    if not checklist["clause_summaries_for_required_types"]:
        hard_fail.append("missing plain-language summaries for required clauses")
    # Strict: every professor-related QA must pass
    req_qa = [r for r in qa_results if r["id"].startswith("REQ") or r["id"] in {"Q02", "Q06"}]
    if not all(r["passed"] for r in req_qa):
        hard_fail.append("failed required clause QA questions")

    overall = "PASS" if not hard_fail else "FAIL"
    out = {
        "overall": overall,
        "hard_fail": hard_fail,
        "checklist": checklist,
        "clause_checks": clause_checks,
        "qa_results": qa_results,
        "document_id": str(doc_id),
    }
    out_path = ROOT / "data" / "strict_eval_50_result.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("\n=== STRICT VERDICT ===", overall)
    if hard_fail:
        print("Hard fails:")
        for f in hard_fail:
            print(" -", f)
    print("Saved:", out_path)
    raise SystemExit(0 if overall == "PASS" else 1)


if __name__ == "__main__":
    main()
