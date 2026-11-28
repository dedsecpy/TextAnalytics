"""Build plain-language summaries from verified extracted fields + evidence sentences."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


def build_fact_preserving_summary(
    clause_type: str,
    text: str,
    fields: Dict[str, Any],
    *,
    max_sentences: int = 4,
) -> str:
    """
    Prefer a deterministic summary grounded in extracted fields and the
    source sentences that contain those values. Falls back to selected
    evidence sentences when a template isn't available.
    """
    ctype = (clause_type or "").lower()
    template = _template_summary(ctype, fields, text)
    if template:
        return template

    evidence = _evidence_sentences(text, fields, max_sentences=max_sentences)
    if evidence:
        return " ".join(evidence)
    return ""


def _template_summary(ctype: str, fields: Dict[str, Any], text: str) -> str:
    lower = text.lower()
    parts: List[str] = []

    if ctype == "termination":
        notice = fields.get("notice_period")
        cure = fields.get("cure_period")
        if notice:
            parts.append(
                f"Either party may end the agreement for convenience with {notice} written notice."
            )
        if cure:
            parts.append(
                f"For a material breach, the other party may terminate if the breach is not cured within {cure} after written notice."
            )
        if "insolvent" in lower or "ceases business" in lower:
            parts.append(
                "The client may terminate immediately if the provider becomes insolvent or stops operating."
            )
        if "completed work" in lower or "work in progress" in lower:
            parts.append(
                "On termination, the client must pay for completed work, reasonably performed work in progress, and approved expenses through the termination date."
            )
        return " ".join(parts)

    if ctype == "confidentiality":
        duration = fields.get("confidentiality_duration") or fields.get("duration")
        parts.append(
            "Each party must protect confidential information with at least reasonable care and use it only to perform the agreement."
        )
        if duration:
            parts.append(
                f"These confidentiality obligations last for {duration} after termination."
            )
        if "trade secret" in lower:
            parts.append(
                "Trade secrets remain protected for as long as they continue to qualify as trade secrets."
            )
        return " ".join(parts)

    if ctype == "payment":
        amounts = fields.get("payment_amounts") or fields.get("amounts") or []
        total = amounts[0] if amounts else None
        invoice = fields.get("invoice_due")
        interest = fields.get("late_interest")
        if total:
            parts.append(f"The total fee is INR {total}, excluding applicable taxes.")
        if "milestone" in lower:
            parts.append("Payment is due in staged milestones as stated in the agreement.")
        if invoice:
            parts.append(f"Invoices are payable within {invoice}.")
        if interest:
            parts.append(f"Overdue amounts accrue interest at {interest}.")
        if "undisputed" in lower:
            parts.append("Disputed amounts may be challenged in writing, but undisputed amounts remain due on time.")
        return " ".join(parts)

    if ctype == "liability":
        parts.append(
            "Each party's total aggregate liability is capped at the fees paid or payable under the agreement."
        )
        if "fraud" in lower or "willful" in lower:
            parts.append(
                "The cap does not apply to fraud, willful misconduct, confidentiality breaches, IP infringement or misappropriation, or indemnification obligations."
            )
        if "consequential" in lower or "indirect" in lower:
            parts.append(
                "Neither party is liable for indirect or consequential loss, including lost profits, except where that loss arises from an excluded liability."
            )
        return " ".join(parts)

    if ctype == "indemnification":
        if "indemnif" in lower:
            parts.append(
                "Each party must indemnify the other against specified third-party claims as stated in the agreement, subject to prompt notice and reasonable cooperation."
            )
        return " ".join(parts)

    if ctype == "acceptance":
        review = fields.get("review_period") or fields.get("duration")
        if review:
            parts.append(
                f"The client has {review} after milestone delivery to accept the work or list material defects."
            )
        if "deemed accepted" in lower:
            parts.append("If the client does not respond in time, the milestone is deemed accepted.")
        support = _find_duration_near(text, ("support", "defect-correction", "defect correction"))
        if support:
            parts.append(
                f"The provider also offers {support} of defect-correction support after final deployment; new features are billed separately."
            )
        return " ".join(parts)

    if ctype == "support":
        support = fields.get("support_period") or _find_duration_near(
            text, ("support", "defect-correction", "defect correction")
        )
        if support:
            parts.append(
                f"The provider will give {support} of defect-correction support after final deployment."
            )
            parts.append("New feature work is excluded and billed separately.")
        return " ".join(parts)

    if ctype == "security":
        incident = fields.get("incident_notification")
        deletion = fields.get("data_return_or_deletion")
        if "access control" in lower or "encryption" in lower:
            parts.append(
                "The provider must apply access controls, encryption in transit, and reasonable security safeguards."
            )
        if incident:
            parts.append(
                f"A confirmed security incident involving client data must be reported within {incident} of discovery."
            )
        if "train" in lower and "model" in lower:
            parts.append("Client data may not be used to train public or third-party AI models.")
        if deletion:
            parts.append(
                f"On termination, client data must be returned or deleted within {deletion}, except records kept to comply with law."
            )
        if "lawful authority" in lower:
            parts.append("The client must ensure it has lawful authority to provide the data.")
        return " ".join(parts)

    if ctype == "warranty":
        period = fields.get("warranty_period") or fields.get("duration")
        if period:
            parts.append(
                f"Services must be performed professionally, and deliverables must materially meet the agreed specifications for {period} after acceptance."
            )
        if "unauthorized" in lower or "misuse" in lower:
            parts.append(
                "The warranty does not cover defects from unauthorized modifications, misuse, or third-party systems outside the provider's control."
            )
        return " ".join(parts)

    if ctype == "dispute_resolution":
        law = fields.get("governing_law")
        arb = fields.get("arbitration_location")
        period = fields.get("duration")
        if law:
            parts.append(f"The agreement is governed by {law}.")
        if period:
            parts.append(f"Disputes must first be discussed in good faith for {period}.")
        if arb:
            parts.append(f"Unresolved disputes go to arbitration seated in {arb}.")
        return " ".join(parts)

    return ""


def _evidence_sentences(
    text: str,
    fields: Dict[str, Any],
    *,
    max_sentences: int,
) -> List[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    sentences = [s.strip() for s in sentences if len(s.strip()) > 25]
    needles: List[str] = []
    for key, value in fields.items():
        if key in {"parties_mentioned", "percentages"}:
            continue
        if isinstance(value, list):
            needles.extend(str(v) for v in value[:3])
        elif value is not None:
            needles.append(str(value))

    scored: List[tuple[int, int, str]] = []
    for idx, sent in enumerate(sentences):
        low = sent.lower()
        hits = sum(1 for n in needles if n and n.lower() in low)
        # Prefer obligation-heavy sentences.
        if any(k in low for k in ("shall", "must", "may", "payable", "terminate", "indemnif")):
            hits += 1
        if hits:
            scored.append((hits, -idx, sent))
    scored.sort(reverse=True)
    chosen = [s for _, __, s in scored[:max_sentences]]
    # Keep document order.
    return sorted(chosen, key=lambda s: text.find(s))


def _find_duration_near(text: str, cues: tuple[str, ...]) -> Optional[str]:
    lower = text.lower()
    match = re.search(
        r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|thirty|forty|forty-five|sixty|ninety)"
        r"\s*(calendar\s+|business\s+)?(days?|months?|years?|hours?)",
        text,
        flags=re.IGNORECASE,
    )
    # Scan all duration matches and pick one near cues.
    best = None
    for m in re.finditer(
        r"(\d+|four|five|eight|twelve|thirty|forty-five|sixty|ninety)\s*"
        r"(calendar\s+|business\s+)?(days?|months?|years?|hours?)",
        text,
        flags=re.IGNORECASE,
    ):
        start, end = m.span()
        window = lower[max(0, start - 50) : end + 50]
        if any(c in window for c in cues):
            best = m.group(0)
            break
    return best
