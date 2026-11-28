"""Lightweight information extraction from clause text via regex."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

NOTICE_RE = re.compile(
    r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|"
    r"thirty|forty|forty-five|sixty|ninety)\s*[-\s]?\s*"
    r"(calendar\s+|business\s+)?(days?|months?|years?|hours?)",
    re.IGNORECASE,
)
MONEY_RE = re.compile(
    r"(?:USD|INR|Rs\.?|₹|\$)\s?([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?|\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
PARTY_RE = re.compile(
    r"\b(either party|both parties|the company|the employee|the contractor|"
    r"the receiving party|the disclosing party|the supplier|the client|"
    r"BluePeak|service provider)\b",
    re.IGNORECASE,
)
GOVERNING_LAW_RE = re.compile(
    r"(?:governed by|laws? of)\s+([A-Z][A-Za-z ,]+?)(?:\.|,|;|$)",
    re.IGNORECASE,
)
ARBITRATION_RE = re.compile(
    r"arbitration(?:\s+in|\s+at|\s+seated in)?\s+([A-Z][A-Za-z ]{2,40})",
    re.IGNORECASE,
)
INTEREST_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*%\s*(?:per\s+)?(month|annum|year|annually)",
    re.IGNORECASE,
)


def extract_clause_fields(clause_type: str, text: str) -> Dict[str, Any]:
    fields: Dict[str, Any] = {}
    durations = [m.group(0) for m in NOTICE_RE.finditer(text)]
    if durations:
        fields["durations"] = _uniq(durations)[:8]
        fields["duration"] = durations[0]

    money = MONEY_RE.findall(text)
    if money:
        fields["amounts"] = money[:6]

    percents = PERCENT_RE.findall(text)
    if percents:
        fields["percentages"] = percents[:6]

    parties = PARTY_RE.findall(text)
    if parties:
        fields["parties_mentioned"] = _uniq(parties)

    interest = INTEREST_RE.search(text)
    if interest:
        fields["late_interest"] = interest.group(0)

    law = GOVERNING_LAW_RE.search(text)
    if law:
        fields["governing_law"] = law.group(1).strip(" ,;")

    arb = ARBITRATION_RE.search(text)
    if arb:
        fields["arbitration_location"] = arb.group(1).strip(" ,;")

    ctype = (clause_type or "").lower()
    if ctype == "termination":
        notice = _best_duration(
            durations,
            text,
            must_any=("for convenience", "convenience"),
            prefer_any=("written notice", "giving"),
            window=45,
        )
        cure = _best_duration(
            durations,
            text,
            must_any=("cure", "fails to cure", "cure within"),
            prefer_any=("business", "breach"),
            window=45,
        )
        if notice:
            fields["notice_period"] = notice
            fields["duration"] = notice
        if cure:
            fields["cure_period"] = cure
    elif ctype == "payment":
        if money:
            fields["payment_amounts"] = money[:6]
        invoice = _best_duration(
            durations,
            text,
            must_any=("payable within", "invoices are payable", "invoice"),
            prefer_any=("calendar",),
            window=50,
        )
        if invoice:
            fields["invoice_due"] = invoice
            fields["duration"] = invoice
    elif ctype == "confidentiality":
        conf = _best_duration(
            durations,
            text,
            must_any=("year",),
            prefer_any=("after termination", "last for", "continues", "confidentiality"),
            window=50,
        )
        if conf:
            fields["confidentiality_duration"] = conf
            fields["duration"] = conf
    elif ctype == "warranty":
        war = _best_duration(
            durations,
            text,
            must_any=("warrant", "conform"),
            prefer_any=("after acceptance",),
            window=50,
        ) or (durations[0] if durations else None)
        if war:
            fields["warranty_period"] = war
            fields["duration"] = war
    elif ctype == "support":
        support = _best_duration(
            durations,
            text,
            must_any=("support", "defect-correction", "defect correction"),
            prefer_any=("after final", "deployment", "provide"),
            avoid_any=("delivery", "accept it", "review period"),
            window=40,
        )
        if support:
            fields["support_period"] = support
            fields["duration"] = support
    elif ctype == "security":
        incident = _best_duration(
            durations,
            text,
            must_any=("hours", "incident", "reported within"),
            prefer_any=("discovery", "security"),
            window=50,
        )
        deletion = _best_duration(
            durations,
            text,
            must_any=("returned or deleted", "deleted within", "returned", "deleted"),
            prefer_any=("client data", "on termination"),
            avoid_any=("hours", "incident", "reported"),
            window=50,
        )
        if incident:
            fields["incident_notification"] = incident
            fields["duration"] = incident
        if deletion:
            fields["data_return_or_deletion"] = deletion
    elif ctype == "data_protection":
        deletion = _best_duration(
            durations,
            text,
            must_any=("returned or deleted", "deleted", "personal data"),
            prefer_any=("within", "after termination"),
            avoid_any=("hours", "force majeure", "beyond reasonable"),
            window=50,
        )
        if deletion:
            fields["deletion_or_retention"] = deletion
            fields["duration"] = deletion
    elif ctype == "acceptance":
        review = _best_duration(
            durations,
            text,
            must_any=("accept", "delivery of a milestone", "review"),
            prefer_any=("business days", "deemed"),
            avoid_any=("support", "defect-correction", "deployment"),
            window=45,
        )
        if review:
            fields["review_period"] = review
            fields["duration"] = review
    elif ctype == "liability" and durations:
        cap = _best_duration(
            durations,
            text,
            must_any=("prior", "preceding", "12 month", "months"),
            prefer_any=("fees paid", "cap"),
            window=50,
        )
        if cap:
            fields["liability_cap_period"] = cap

    return fields


def _uniq(values: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for v in values:
        key = v.lower()
        if key not in seen:
            seen.add(key)
            out.append(v)
    return out


def _best_duration(
    durations: List[str],
    text: str,
    *,
    must_any: tuple[str, ...] = (),
    prefer_any: tuple[str, ...] = (),
    avoid_any: tuple[str, ...] = (),
    window: int = 50,
) -> Optional[str]:
    """Pick the duration whose local window best matches semantic cues."""
    if not durations:
        return None
    lower = text.lower()
    best: Optional[str] = None
    best_score = -10**9
    for d in durations:
        idx = lower.find(d.lower())
        if idx < 0:
            continue
        span = lower[max(0, idx - window) : idx + len(d) + window]
        if must_any and not any(c in span for c in must_any):
            continue
        if avoid_any and any(c in span for c in avoid_any):
            continue
        score = 0
        score += sum(3 for c in must_any if c in span)
        score += sum(1 for c in prefer_any if c in span)
        if "hour" in d.lower():
            score += 2
        if score > best_score:
            best_score = score
            best = d
    return best
