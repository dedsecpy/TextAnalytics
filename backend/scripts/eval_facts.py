"""Score the verified fact engine against ground truth (test1 contract + 50-page corpus)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.core.facts.engine import facts_from_pages
from app.core.storage.repository import get_repository

# field -> list of substrings that must ALL appear in the extracted value (case-insensitive)
TEST1_GT = {
    "termination_notice": ["45 days"],
    "cure_period": ["12 business days"],
    "confidentiality_duration": ["four years"],
    "trade_secret_term": ["as long as"],
    "total_fee": ["500,000"],
    "invoice_payment_period": ["20 calendar days"],
    "late_interest": ["1%", "month"],
    "invoice_dispute_period": ["10 calendar days"],
    "security_incident_notice": ["36 hours"],
    "data_return_deletion": ["45 days"],
    "warranty_period": ["60 days"],
    "support_period": ["90 days"],
    "acceptance_review_period": ["8 business days"],
    "governing_law": ["Tamil Nadu"],
    "arbitration_seat": ["Chennai"],
    "dispute_negotiation_period": ["20 calendar days"],
    "suspension_notice": ["7 days"],
    "suspension_trigger": ["30 days"],
    "renewal_terms": ["not automatically renew"],
    "force_majeure_termination": ["60 days"],
    "liability_cap": ["fees paid or payable"],
    "liability_cap_exclusions": ["fraud"],
    "effective_date": ["01/04/2026"],
}
CORPUS50_GT = {
    "termination_notice": ["30", "days"],
    "cure_period": ["10 business days"],
    "confidentiality_duration": ["5 years"],
    "total_fee": ["240,000"],
    "installments": ["80,000"],
    "invoice_payment_period": ["15 days"],
    "late_interest": ["1.25%"],
    "suspension_notice": ["7 days"],
    "liability_cap": ["12 months"],
    "liability_cap_exclusions": ["fraud"],
    "data_breach_notice": ["72 hours"],
    "security_incident_notice": ["24 hours"],
    "data_return_deletion": ["30 days"],
    "governing_law": ["Karnataka"],
    "jurisdiction": ["Bengaluru"],
    "dispute_negotiation_period": ["20 days"],
    "arbitration_seat": ["Bengaluru"],
    "arbitration_language": ["English"],
    "arbitrator_count": ["sole arbitrator"],
    "audit_notice": ["15 business days"],
    "audit_frequency": ["annually"],
    "initial_term": ["12 months"],
    "renewal_period": ["6 months"],
    "non_renewal_notice": ["45 days"],
    "data_training_restriction": ["not use"],
    "early_payment_discount": ["12%"],
    "price_increase_cap": ["8%"],
    "recurring_fee": ["1,500,000"],
    "patch_window": ["72 hours"],
    "reported_metric": ["0.86"],
    "baseline_metric": ["0.71"],
    "dataset_size": ["120 questions"],
    "limitations": ["small sample"],
}
DOCS = {
    "test1 native (1714c102)": ("1714c102", TEST1_GT),
    "test1 OCR-mixed (c9a20e99)": ("c9a20e99-4914-4c18-a3ae-66200d2ea180", TEST1_GT),
    "50-page corpus (364bf931)": ("364bf931-6496-4c27-bfd1-1b73d5bedde1", CORPUS50_GT),
}


def resolve(repo, prefix: str) -> UUID:
    if len(prefix) == 36:
        return UUID(prefix)
    for doc in repo.list_documents(limit=200):
        if str(doc.id).startswith(prefix):
            return doc.id
    raise SystemExit(f"document {prefix} not found")


def main() -> None:
    repo = get_repository(get_settings())
    report = {}
    total_ok = total = 0
    for name, (prefix, gt) in DOCS.items():
        doc_id = resolve(repo, prefix)
        facts, units, sections = facts_from_pages(repo.get_pages(doc_id))
        by_field = {}
        for f in facts:
            by_field.setdefault(f.field, []).append(f)
        print(f"\n=== {name}: {len(units)} units, {len(sections)} sections, {len(facts)} facts")
        rows = []
        for fld, needles in gt.items():
            got = by_field.get(fld, [])
            primary = got[0] if got else None
            ok = bool(primary) and all(n.lower() in primary.value.lower() for n in needles)
            total += 1
            total_ok += ok
            rows.append({
                "field": fld,
                "ok": ok,
                "value": primary.value if primary else None,
                "page": primary.page if primary else None,
                "section": primary.section if primary else None,
                "confidence": primary.confidence if primary else None,
                "corroborated": bool(primary and primary.corroborated_by),
                "conflicts": [c["value"] for c in primary.conflicts] if primary else [],
            })
            mark = "PASS" if ok else "FAIL"
            extra = ""
            if primary:
                extra = f"p{primary.page} conf={primary.confidence} corr={len(primary.corroborated_by)} conf_with={[c['value'] for c in primary.conflicts]}"
            print(f"[{mark}] {fld:28s} -> {primary.value if primary else None!r:45s} {extra}")
        report[name] = rows
    acc = total_ok / max(total, 1)
    print(f"\nFIELD ACCURACY: {total_ok}/{total} = {acc:.1%}")
    out = ROOT / "data" / "eval_facts_result.json"
    out.write_text(json.dumps({"accuracy": acc, "docs": report}, indent=2), encoding="utf-8")
    print("Saved:", out)


if __name__ == "__main__":
    main()
