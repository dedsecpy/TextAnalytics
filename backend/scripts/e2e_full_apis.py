"""Full E2E: Bedrock embeddings + Kimi LLM + Sarvam OCR (when needed) vs professor brief."""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from uuid import UUID

import httpx
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402

API = "http://127.0.0.1:8000"
DIGITAL = ROOT.parent / "test" / "multilingual_document_intelligence_test_50_pages.pdf"
SCANNED = ROOT.parent / "test" / "multilingual_document_intelligence_test_50_pages_scanned.pdf"
OUT = ROOT / "data" / "e2e_full_apis_result.json"

REQUIRED = {"termination", "liability", "confidentiality"}

QA = [
    {
        "id": "REQ-T",
        "q": "What is the termination notice period?",
        "any": ["30", "thirty"],
        "all": ["day"],
    },
    {
        "id": "REQ-C",
        "q": "What are the confidentiality obligations and how long do they last?",
        "any": ["5 year", "five year", "5 years", "five years", "5-year", "five-year"],
        "all": [],
    },
    {
        "id": "REQ-L",
        "q": "What is the limitation of liability cap?",
        "any": ["12 month", "twelve month", "preceding 12", "prior 12"],
        "all": [],
    },
    {
        "id": "Q02",
        "q": "What is the cure period for material breach?",
        "any": ["10", "ten"],
        "all": ["business"],
    },
    {
        "id": "Q06",
        "q": "What is excluded from the liability cap?",
        "any": ["fraud", "willful", "confidential"],
        "all": [],
    },
]


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").lower()).strip()


def looks_like_cot(text: str) -> bool:
    t = norm(text)
    return any(
        t.startswith(p)
        for p in (
            "the user wants me",
            "the user asked me",
            "let me structure",
            "i need to rewrite",
            "okay, i need",
        )
    )


def wait_health(client: httpx.Client, timeout: float = 60.0) -> dict:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            r = client.get("/health")
            if r.status_code == 200:
                return r.json()
            last = r.text
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
        time.sleep(1)
    raise RuntimeError(f"API not healthy: {last}")


def make_scanned_slice(src: Path, pages: int = 3) -> Path:
    """Small scanned slice so Sarvam is exercised without OCR'ing all 50 pages."""
    out = ROOT / "data" / f"sarvam_ocr_slice_{pages}p.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(src))
    writer = PdfWriter()
    for i in range(min(pages, len(reader.pages))):
        writer.add_page(reader.pages[i])
    with out.open("wb") as f:
        writer.write(f)
    return out


def upload(
    client: httpx.Client,
    path: Path,
    *,
    force_ocr: bool = False,
    document_type: str = "contract",
) -> dict:
    with path.open("rb") as f:
        files = {"file": (path.name, f, "application/pdf")}
        data = {
            "document_type": document_type,
            "force_ocr": "true" if force_ocr else "false",
        }
        # Ingest can take several minutes (embed + summarize).
        r = client.post("/documents/ingest", files=files, data=data, timeout=900.0)
    r.raise_for_status()
    return r.json()


def ask(client: httpx.Client, question: str, document_id: str) -> dict:
    r = client.post(
        "/ask",
        json={
            "question": question,
            "document_id": document_id,
            "include_clause_report": False,
        },
        timeout=180.0,
    )
    r.raise_for_status()
    return r.json()


def score_qa(item: dict, answer: str, sources: list) -> dict:
    ok_any = True if not item["any"] else any(norm(n) in norm(answer) for n in item["any"])
    ok_all = all(norm(n) in norm(answer) for n in item["all"]) if item["all"] else True
    has_cite = bool(sources) and any(
        (s.get("page_start") is not None) for s in sources
    )
    return {
        "id": item["id"],
        "passed": ok_any and ok_all and has_cite,
        "content_ok": ok_any and ok_all,
        "citation_ok": has_cite,
        "answer_preview": (answer or "")[:240],
        "pages": [s.get("page_start") for s in (sources or [])[:5]],
    }


def evaluate_clauses(payload: dict) -> list[dict]:
    clauses = payload.get("clauses") or []
    by_type = {norm(c.get("clause_type", "")): c for c in clauses}
    checks = []
    for req in sorted(REQUIRED):
        c = by_type.get(req)
        summary = (c or {}).get("plain_summary") or ""
        original = (c or {}).get("original_excerpt") or ""
        ok = bool(c) and len(summary) > 20 and len(original) > 20 and not looks_like_cot(summary)
        checks.append(
            {
                "type": req,
                "passed": ok,
                "present": c is not None,
                "has_plain_summary": len(summary) > 20,
                "has_original": len(original) > 20,
                "summary_is_plain_not_cot": not looks_like_cot(summary),
                "summary_preview": summary[:180],
                "fields": (c or {}).get("extracted_fields"),
            }
        )
    return checks


def main() -> None:
    settings = get_settings()
    print("Digital PDF:", DIGITAL.exists(), DIGITAL)
    print("Scanned PDF:", SCANNED.exists(), SCANNED)
    print("LLM:", settings.has_llm(), settings.llm_model)
    print("Sarvam:", settings.has_sarvam())
    print("DB:", settings.has_database())
    print("Embed:", settings.embedding_provider, settings.embedding_model)

    hard_fail: list[str] = []
    report: dict = {"apis": {}, "digital": {}, "sarvam_ocr": {}, "hard_fail": []}

    with httpx.Client(base_url=API) as client:
        health = wait_health(client)
        print("\n=== HEALTH ===")
        print(json.dumps(health, indent=2))
        report["apis"] = {
            "health": health,
            "llm": bool(health.get("llm_configured")),
            "sarvam": bool(health.get("sarvam_configured")),
            "database": bool(health.get("database_configured")),
            "embedding": health.get("embedding_provider"),
            "embedding_model": health.get("embedding_model"),
        }
        if not report["apis"]["llm"]:
            hard_fail.append("LLM not configured")
        if not report["apis"]["database"]:
            hard_fail.append("Database not configured")
        if health.get("embedding_provider") != "bedrock":
            hard_fail.append("Bedrock embeddings not active")
        if not report["apis"]["sarvam"]:
            hard_fail.append("Sarvam not configured (needed for OCR path)")

        # --- Digital path: native extract + Titan embed + Kimi summaries/QA ---
        print("\n=== DIGITAL INGEST (native + Bedrock + LLM) ===")
        if not DIGITAL.exists():
            hard_fail.append("digital test PDF missing")
        else:
            digital = upload(client, DIGITAL, force_ocr=False)
            doc = digital.get("document") or {}
            doc_id = str(doc.get("id"))
            print("document_id:", doc_id)
            print("status:", doc.get("status"))
            print("pages:", digital.get("pages_processed"))
            print("chunks:", digital.get("chunks_created"))
            print("methods:", digital.get("extraction_methods"))
            print("clauses_found:", digital.get("clauses_found"))

            clause_checks = evaluate_clauses(digital)
            for c in clause_checks:
                mark = "PASS" if c["passed"] else "FAIL"
                print(f"[{mark}] clause {c['type']}: {c['summary_preview']!r}")

            print("\n=== DIGITAL QA ===")
            qa_results = []
            for item in QA:
                resp = ask(client, item["q"], doc_id)
                scored = score_qa(item, resp.get("answer", ""), resp.get("sources") or [])
                qa_results.append(scored)
                mark = "PASS" if scored["passed"] else "FAIL"
                print(f"[{mark}] {item['id']} {item['q']}")
                print(" ", scored["answer_preview"].replace("\n", " "))

            methods = set(digital.get("extraction_methods") or [])
            report["digital"] = {
                "document_id": doc_id,
                "pages": digital.get("pages_processed"),
                "chunks": digital.get("chunks_created"),
                "extraction_methods": digital.get("extraction_methods"),
                "clauses_found": digital.get("clauses_found"),
                "clause_checks": clause_checks,
                "qa_results": qa_results,
                "pipeline": digital.get("pipeline"),
            }
            if digital.get("pages_processed") != 50:
                hard_fail.append("digital page_count != 50")
            if "native" not in methods:
                hard_fail.append("digital path did not use native extraction")
            if not all(c["passed"] for c in clause_checks):
                hard_fail.append("digital missing plain summaries for required clauses")
            if not all(r["passed"] for r in qa_results):
                hard_fail.append("digital required QA failed")

        # --- Sarvam OCR path on a small scanned slice (credits-conscious) ---
        print("\n=== SARVAM OCR SLICE (force_ocr) ===")
        if not SCANNED.exists():
            hard_fail.append("scanned test PDF missing")
        elif not settings.has_sarvam():
            print("Skipping Sarvam path — key missing")
        else:
            slice_pdf = make_scanned_slice(SCANNED, pages=3)
            print("slice:", slice_pdf)
            try:
                ocr_doc = upload(client, slice_pdf, force_ocr=True)
                methods = set(ocr_doc.get("extraction_methods") or [])
                sarvam_used = any("sarvam" in m or m == "page_ocr" for m in methods) or (
                    "sarvam_ocr" in methods
                )
                # Accept sarvam_ocr explicitly, or any non-native method under force_ocr.
                if not sarvam_used and methods and methods != {"native"}:
                    sarvam_used = True
                print("status:", (ocr_doc.get("document") or {}).get("status"))
                print("pages:", ocr_doc.get("pages_processed"))
                print("methods:", ocr_doc.get("extraction_methods"))
                print("clauses_found:", ocr_doc.get("clauses_found"))
                report["sarvam_ocr"] = {
                    "document_id": str((ocr_doc.get("document") or {}).get("id")),
                    "pages": ocr_doc.get("pages_processed"),
                    "extraction_methods": ocr_doc.get("extraction_methods"),
                    "clauses_found": ocr_doc.get("clauses_found"),
                    "sarvam_or_ocr_used": sarvam_used,
                    "slice_pages": 3,
                }
                if not sarvam_used:
                    hard_fail.append(
                        f"force_ocr did not use Sarvam/OCR methods: {sorted(methods)}"
                    )
                # Slice should still surface at least termination from pages 1-3.
                found = {norm(x) for x in (ocr_doc.get("clauses_found") or [])}
                if "termination" not in found and "confidentiality" not in found:
                    hard_fail.append(
                        "OCR slice produced neither termination nor confidentiality"
                    )
            except Exception as exc:  # noqa: BLE001
                hard_fail.append(f"Sarvam OCR path failed: {exc}")
                report["sarvam_ocr"] = {"error": str(exc)}

    overall = "PASS" if not hard_fail else "FAIL"
    report["overall"] = overall
    report["hard_fail"] = hard_fail
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n=== FULL E2E VERDICT ===", overall)
    for f in hard_fail:
        print(" -", f)
    print("Saved:", OUT)
    raise SystemExit(0 if overall == "PASS" else 1)


if __name__ == "__main__":
    main()
