"""Live API check: clause report facts + agentic QA on the re-indexed test1 contract."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
DOC = sys.argv[1] if len(sys.argv) > 1 else "c9a20e99-4914-4c18-a3ae-66200d2ea180"
ROOT = Path(__file__).resolve().parent.parent

CARD_GT = {
    "termination": {"Termination notice period": "45 days", "Cure period for material breach": "12 business days"},
    "confidentiality": {"Confidentiality duration": "four years"},
    "payment": {"Total fee": "INR 500,000", "Invoice payment period": "20 calendar days", "Late payment interest": "1% per month", "Invoice dispute window": "10 calendar days"},
    "security": {"Security incident notification": "36 hours"},
    "data_protection": {"Data return / deletion period": "45 days"},
    "warranty": {"Warranty period": "60 days"},
    "acceptance": {"Milestone acceptance review": "8 business days"},
    "support": {"Defect support period": "90 days"},
    "suspension": {"Suspension notice": "7 days", "Suspension trigger (overdue)": "30 days"},
    "dispute_resolution": {"Good-faith negotiation period": "20 calendar days", "Arbitration seat": "Chennai"},
    "governing_law": {"Governing law": "Tamil Nadu, India"},
    "force_majeure": {"Force majeure termination threshold": "60 days"},
}
QUESTIONS = [
    ("What is the cure period for material breach?", ["12 business days"]),
    ("How quickly must a security incident be reported?", ["36 hours"]),
    ("Within how many days must client data be returned or deleted after termination?", ["45 days"]),
    ("How long is defect-correction support after deployment?", ["90 days"]),
    ("How long must disputes be negotiated before arbitration, and where is arbitration seated?", ["20 calendar days", "Chennai"]),
    ("When can BluePeak suspend services and how much notice is required?", ["30 days", "7 days"]),
    ("Who is the CEO of BluePeak?", None),
]


def main() -> None:
    out = {"doc": DOC, "cards": [], "qa": []}
    with httpx.Client(timeout=600) as client:
        t0 = time.time()
        report = client.get(f"{BASE}/documents/{DOC}/clauses").json()
        print(f"clause report in {time.time() - t0:.1f}s: {report.get('answer')}")
        cards = {c["clause_type"]: c for c in report.get("clauses", [])}
        card_ok = card_total = 0
        for ctype, expected in CARD_GT.items():
            card = cards.get(ctype)
            fields = (card or {}).get("extracted_fields", {})
            for label, value in expected.items():
                card_total += 1
                ok = bool(card) and value.lower() in str(fields.get(label, "")).lower()
                card_ok += ok
                print(f"  [{'PASS' if ok else 'FAIL'}] {ctype:18s} {label:38s} -> {fields.get(label)!r}")
                out["cards"].append({"type": ctype, "label": label, "ok": ok, "got": fields.get(label)})
            if card:
                print(f"      summary ({card.get('summary_check')}): {card['plain_summary'][:220]}")
        print(f"CARD FIELDS: {card_ok}/{card_total}")

        qa_ok = 0
        for q, needles in QUESTIONS:
            t0 = time.time()
            r = client.post(f"{BASE}/ask", json={"question": q, "document_id": DOC, "include_clause_report": False}).json()
            ans = r.get("answer", "")
            if needles is None:
                ok = bool(r.get("abstained")) or any(k in ans.lower() for k in ("not stated", "not mention", "does not", "no information", "not found", "not specified"))
            else:
                ok = all(n.lower() in ans.lower() for n in needles)
            qa_ok += ok
            facts = [f"{f['label']}={f['value']}" for f in r.get("facts", [])]
            print(f"\n[{'PASS' if ok else 'FAIL'}] {q}  ({time.time() - t0:.0f}s, grounded={r.get('grounded')}, conf={r.get('confidence')})")
            print("   answer:", ans[:300].replace("\n", " "))
            print("   facts used:", facts)
            out["qa"].append({"q": q, "ok": ok, "answer": ans, "facts": facts, "grounded": r.get("grounded")})
        print(f"\nQA: {qa_ok}/{len(QUESTIONS)}")
        out["summary"] = {"cards": f"{card_ok}/{card_total}", "qa": f"{qa_ok}/{len(QUESTIONS)}"}
    (ROOT / "data" / "e2e_facts_api_result.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
