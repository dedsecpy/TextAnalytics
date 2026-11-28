"""
Section-scoped clause report.

Each clause card is pinned to ONE primary section. Related test cases / scenarios
are never merged into the excerpt. Competing values keep their context
(scenario, role, tier, party) and are classified — not blindly called conflicts.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from app.core.facts.engine import (
    DUR_CORE,
    Fact,
    Section,
    Unit,
    _keys_agree,
    _test_case_num,
    normalize_value,
)
from app.core.summarization.summarizer import _looks_like_meta
from app.models.schemas import ClauseSummary, VerifiedFact

logger = logging.getLogger(__name__)

TITLE_ROUTES: Tuple[Tuple[str, str], ...] = (
    ("termination", r"terminat|\bcure\b|material breach|exit"),
    ("liability", r"liabilit|limitation of"),
    ("indemnification", r"indemn"),
    ("confidentiality", r"confidential|non-?disclosure|\bnda\b|protected info"),
    ("payment", r"payment|\bfees?\b|invoice|compensation|pricing|charges|refund|late fee|currency|milestone"),
    ("intellectual_property", r"intellectual property|\bip\b|ownership|licen[cs]e"),
    ("data_protection", r"data protection|privacy|personal data|data deletion|data retention|data breach|gdpr|data processing|negation"),
    ("security", r"security|(?<!data )incident|encryption|access control"),
    ("warranty", r"warrant"),
    ("acceptance", r"acceptance"),
    ("support", r"(?<!service )support|maintenance|service levels?|\bsla\b|table:\s*support"),
    ("renewal", r"renewal|\bterm\b(?! sheet)"),
    ("suspension", r"suspension"),
    ("dispute_resolution", r"dispute|arbitrat|mediat"),
    ("governing_law", r"governing law|jurisdiction|applicable law"),
    ("force_majeure", r"force majeure"),
    ("notices", r"notices?\b|contacts?"),
    ("obligations", r"scope|obligations|deliverables|services|audit|qualified deadline|service limits"),
    ("abstract", r"^abstract$|summary$"),
    ("methodology", r"method|approach|experimental setup|research method"),
    ("results", r"results?|findings|evaluation"),
    ("limitations", r"limitations?|threats to validity"),
    ("conclusion", r"conclusion|future work"),
)
_TITLE_RX = [(label, re.compile(rx, re.I)) for label, rx in TITLE_ROUTES]
SKIP_TITLES = re.compile(
    r"quick reference|table of contents|^contents$|^preamble$|references|bibliography|appendix|"
    r"acknowledg|signature|(?:agreement|contract)$|"
    r"cross-reference|unsupported|ocr noise|multi-hop|negation|exception|"
    r"qualified deadline|conflict$|dates and currency",
    re.I,
)
SENTENCE_CUES: Dict[str, re.Pattern] = {
    k: re.compile(v, re.I)
    for k, v in {
        "termination": r"terminat|cure|breach|insolven",
        "liability": r"liab|\bcap\b|consequential|lost profits|indirect",
        "indemnification": r"indemnif|hold harmless|defend",
        "confidentiality": r"confidential|trade secret|disclos",
        "payment": r"\bfees?\b|invoice|payable|payment|interest|INR|USD|\$|milestone|refund",
        "intellectual_property": r"\bown|licen[cs]e|intellectual|deliverables|pre-existing|know-how",
        "data_protection": r"\bdata\b|privacy|personal|deleted|returned|retain|lawful authority",
        "security": r"security|encrypt|access control|incident|safeguard|vulnerab|patch",
        "warranty": r"warrant|conform|defects? caused|without other warranties",
        "acceptance": r"accept|review period|milestone|defect reports|resubmit|test",
        "support": r"support|maintenance|new features|billed separately|bronze|silver|gold",
        "renewal": r"renew|expires?|extend|initial term",
        "suspension": r"suspen",
        "dispute_resolution": r"dispute|arbitrat|mediat|good faith|negotiat",
        "governing_law": r"governed by|laws? of|\blaw\b|jurisdiction|courts?",
        "force_majeure": r"force majeure|beyond (?:its |their )?reasonable control|event continues|mitigat",
        "notices": r"notices? shall|sent to|@|address|delivery confirmation|contact",
    }.items()
}
PRIORITY = ["termination", "liability", "confidentiality", "indemnification", "payment"]
VARIANT_RE = re.compile(r"retrieval variant", re.I)

_PLAIN = [
    (r"\bshall not\b", "must not"),
    (r"\bshall\b", "must"),
    (r"\bin the event that\b", "if"),
    (r"\bpursuant to\b", "under"),
    (r"\bin accordance with\b", "under"),
    (r"\bprior to\b", "before"),
    (r"\bnotwithstanding\b", "despite"),
    (r"\bcommence(s)?\b", r"start\1"),
    (r"\bhereunder\b|\bherein\b|\bhereby\b", ""),
    (r"\bthis Agreement\b", "the agreement"),
    (r"\bthe Agreement\b", "the agreement"),
]


@dataclass
class _Block:
    section: Section
    units: List[Unit]
    score: float
    routing: str
    order: int = 0
    labels: List[str] = field(default_factory=list)


def _route_title(title: str) -> List[str]:
    clean = re.sub(r"^(?:test case\s+\d+\s*[—\-–:]\s*|\d+(?:\.\d+)*\.?\s*)", "", title, flags=re.I)
    clean = re.sub(r"\s*[—\-–]\s*retrieval variant$", "", clean, flags=re.I)
    return [label for label, rx in _TITLE_RX if rx.search(clean)]


def _assign_sentences(units: List[Unit], labels: List[str]) -> Dict[str, List[Unit]]:
    out: Dict[str, List[Unit]] = {lab: [] for lab in labels}
    if len(labels) == 1:
        out[labels[0]] = list(units)
        return out
    last = labels[0]
    for unit in units:
        hits = [lab for lab in labels if SENTENCE_CUES.get(lab) and SENTENCE_CUES[lab].search(unit.text)]
        if len(hits) > 1 and last in hits:
            hits = [last]
        targets = hits or [last]
        for lab in targets:
            out[lab].append(unit)
        last = targets[0]
    for lab in labels:
        if not out[lab]:
            out[lab] = list(units)
    return out


def plain_rewrite(sentence: str) -> str:
    text = sentence
    for pattern, rep in _PLAIN:
        text = re.sub(pattern, rep, text, flags=re.I if pattern.islower() else 0)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text[:1].upper() + text[1:] if text else text


def value_preserved(value: str, summary: str) -> bool:
    low = summary.lower()
    if value.lower() in low or plain_rewrite(value).lower() in low:
        return True
    nums = re.findall(r"\d+(?:[.,]\d+)*", value)
    if nums:
        return all(n in summary for n in nums)
    words = {w for w in re.findall(r"[a-z]{4,}", value.lower())}
    return bool(words) and len(words & set(re.findall(r"[a-z]{4,}", low))) / len(words) >= 0.8


def _pick_primary_block(
    blocks: List[_Block],
    *,
    facts: Sequence[Fact] = (),
    label: str = "",
) -> _Block:
    """One section only — never merge distant / different TEST CASE scenarios."""

    def richness(b: _Block) -> int:
        return sum(
            1
            for f in facts
            if f.section_index == b.section.index
            and (f.clause_type == label or f.field.startswith("support_") or f.field == "notice_contact")
        )

    def title_hit(b: _Block) -> int:
        title = (b.section.title or "").lower()
        token = label.replace("_", " ").split()[0] if label else ""
        return 1 if token and token in title else 0

    ranked = sorted(
        blocks,
        key=lambda b: (
            1 if VARIANT_RE.search(b.section.title or "") else 0,
            -title_hit(b),
            -richness(b),
            -b.score,
            b.section.page_start or 10**9,
            b.order,
        ),
    )
    return ranked[0]


def _compatible_neighbor(primary: _Block, other: _Block) -> bool:
    """Only merge if same page neighborhood AND same test-case / heading family."""
    if primary.section.index == other.section.index:
        return True
    pa, pb = primary.section.page_start or 0, other.section.page_start or 0
    if abs(pa - pb) > 1:
        return False
    ta, tb = _test_case_num(primary.section.title), _test_case_num(other.section.title)
    if ta is not None or tb is not None:
        return ta == tb
    # Contract docs: allow adjacent continuation of the same numbered section only.
    return False


def _summarize(
    units: List[Unit],
    facts: List[Fact],
    *,
    related: Sequence[Fact] = (),
    max_sentences: int = 6,
) -> Tuple[str, str]:
    """Build a source-faithful summary that preserves every in-scope verified value."""
    sentences = [u for u in units if u.kind != "row"]
    tiers = [f for f in facts if f.field in {"support_tier", "support_response_time", "support_monthly_cost"} and f.tier]
    contacts = [f for f in facts if f.field == "notice_contact"]

    if tiers:
        # Group by tier — preserve the relationship table.
        by_tier: Dict[str, List[Fact]] = {}
        for f in tiers:
            by_tier.setdefault(f.tier, []).append(f)
        lines = []
        for tier, items in by_tier.items():
            bits = []
            for f in items:
                if f.field == "support_tier":
                    bits.append(f.value)
                elif f.field == "support_response_time":
                    bits.append(f"response {f.value}")
                elif f.field == "support_monthly_cost":
                    bits.append(f"cost {f.value}")
            # Prefer the full tier line if present.
            full = next((f.value for f in items if f.field == "support_tier"), None)
            lines.append(f"{tier}: {full}" if full else f"{tier}: {', '.join(bits)}")
        summary = "Support tiers — " + "; ".join(lines) + "."
        return summary, f"{len(by_tier)} support tiers preserved"

    if contacts:
        parts = []
        for f in contacts:
            who = f.party or f.role or "Contact"
            role = f" ({f.role})" if f.role and f.party else ""
            parts.append(f"{who}{role}: {f.value}")
        # Prefer role-aware prose.
        if len(parts) == 1:
            summary = f"Notices go to {parts[0]}."
        else:
            summary = "Contacts — " + "; ".join(parts) + "."
        # Keep surrounding obligation sentences if any.
        extra = [plain_rewrite(u.text) for u in sentences if "@" not in u.text and len(u.text) > 40][:2]
        if extra:
            summary = " ".join(extra) + " " + summary
        return summary, f"{len(contacts)} contacts preserved with roles"

    if len(sentences) <= max_sentences:
        chosen = list(sentences)
    else:
        fact_units = {f.evidence for f in facts}
        chosen = [u for u in sentences if u.text in fact_units]
        for u in sentences:
            if len(chosen) >= max_sentences:
                break
            if u in chosen or len(u.text) < 25:
                continue
            if re.search(r"\b(?:must|shall|may|will|not|only|except|unless|if|neither|no)\b", u.text, re.I):
                chosen.append(u)
        if not chosen:
            chosen = sentences[:max_sentences]
    chosen.sort(key=lambda u: u.uid)
    summary = " ".join(plain_rewrite(u.text) for u in chosen)
    # Only require preservation for primary facts in this card (not related scenarios).
    scope = [f for f in facts if f.relation in {"primary", "corroboration", ""} or not f.related]
    scope = [f for f in facts if f.section_index == (facts[0].section_index if facts else -1)] or facts
    missing = [f for f in scope if f.kind != "text" and not value_preserved(f.value, summary)]
    if missing:
        summary += " Key terms: " + "; ".join(
            f"{f.label}: {f.value}" + (f" [{f.tier}]" if f.tier else "") for f in missing
        ) + "."
    if related:
        bits = []
        for f in related:
            tag = f.scenario or f.section or "related"
            bits.append(f"{f.label} ({tag}): {f.value}")
        summary += " Related scenarios — " + "; ".join(bits[:6]) + "."
    note = f"{len(facts)} verified value(s) preserved" if facts else "no numeric facts in clause"
    if related:
        note += f"; {len(related)} related scenario fact(s) cited"
    return summary, note


def _fact_model(f: Fact) -> VerifiedFact:
    data = f.to_dict()
    # FactRef lists only need the shared keys; extras are fine if schema allows Dict-like.
    return VerifiedFact(**{k: v for k, v in data.items() if k in VerifiedFact.model_fields})


def build_clause_report(
    units: Sequence[Unit],
    sections: Sequence[Section],
    facts: Sequence[Fact],
    *,
    classifier=None,
    max_blocks_per_type: int = 1,
    excerpt_chars: int = 1600,
) -> List[ClauseSummary]:
    by_uid = {u.uid: u for u in units}
    blocks: Dict[str, List[_Block]] = {}
    order = 0
    for sec in sections:
        if SKIP_TITLES.search(sec.title or ""):
            continue
        sec_units = [by_uid[i] for i in sec.unit_ids if by_uid[i].kind != "row"]
        if not sec_units:
            continue
        labels = _route_title(sec.title)
        routing = "heading"
        score = 0.95
        if not labels and classifier is not None:
            text = " ".join(u.text for u in sec_units)
            ranked = [
                (lab, sc)
                for lab, sc in classifier.predict_multi(text)
                if lab != "other" and sc >= 0.6
            ][:2]
            labels = [lab for lab, _ in ranked]
            routing = "content"
            score = 0.6 * (ranked[0][1] if ranked else 0)
        if not labels:
            continue
        for lab, lab_units in _assign_sentences(sec_units, labels).items():
            order += 1
            blocks.setdefault(lab, []).append(_Block(sec, lab_units, score, routing, order, labels))

    ordered = sorted(
        blocks,
        key=lambda lab: (
            PRIORITY.index(lab) if lab in PRIORITY else len(PRIORITY),
            min(b.order for b in blocks[lab]),
        ),
    )
    report: List[ClauseSummary] = []
    for lab in ordered:
        primary = _pick_primary_block(blocks[lab], facts=facts, label=lab)
        chosen = [primary]
        # Optional: same-page neighbors only (never cross TEST CASE / distant pages).
        if max_blocks_per_type > 1:
            for b in sorted(blocks[lab], key=lambda x: x.order):
                if b is primary:
                    continue
                if len(chosen) >= max_blocks_per_type:
                    break
                if _compatible_neighbor(primary, b):
                    chosen.append(b)

        seen_text: set = set()
        card_units: List[Unit] = []
        for block in chosen:
            for u in block.units:
                key = u.text.strip().lower()
                if key in seen_text:
                    continue
                seen_text.add(key)
                card_units.append(u)

        section_ids = {b.section.index for b in chosen}
        card_texts = {u.text for u in card_units}
        # Facts must live in THIS section — no cross-scenario contamination of the excerpt.
        card_facts = [
            f
            for f in facts
            if f.method != "llm_verified"
            and f.section_index in section_ids
            and (
                f.clause_type == lab
                or f.evidence in card_texts
                or f.field.startswith("support_")
                or f.field == "notice_contact"
            )
        ]
        combined = set().union(*(b.labels for b in chosen))
        if lab in combined and len(combined) > 1:
            card_facts = [
                f
                for f in card_facts
                if f.clause_type == lab
                or f.clause_type not in combined
                or f.evidence in card_texts
            ]

        # Related scenarios (other TEST CASEs of the same label): keep as tagged facts
        # for the overview / key-terms line, NEVER merge their text into the excerpt.
        other_section_ids = {
            b.section.index for b in blocks[lab] if b.section.index not in section_ids
        }
        related_facts = [
            f
            for f in facts
            if f.method != "llm_verified"
            and f.section_index in other_section_ids
            and f.clause_type == lab
            and f.relation in {"primary", "different_scenario", "different_obligation", "different_tier", "different_party"}
        ]
        # Prefer one primary fact per field from related scenarios.
        seen_rel = set()
        related_unique: List[Fact] = []
        for f in sorted(related_facts, key=lambda x: (x.page, x.section_index)):
            key = (f.field, f.normalized, f.scenario)
            if key in seen_rel:
                continue
            # Skip retrieval-variant duplicates of the same value.
            if "retrieval variant" in (f.section or "").lower() and any(
                r.field == f.field and r.normalized == f.normalized for r in related_unique
            ):
                continue
            seen_rel.add(key)
            related_unique.append(f)
        related_unique = related_unique[:8]

        excerpt = _excerpt(card_units, excerpt_chars)
        summary, note = _summarize(card_units, card_facts, related=related_unique)
        pages = [u.page for u in card_units] or [chosen[0].section.page_start]
        conf = primary.score
        if card_facts:
            conf = min(
                0.99,
                (conf + sum(f.confidence for f in card_facts) / len(card_facts)) / 2 + 0.03,
            )
        # Related scenarios are listed in fact.related — not merged into this card.
        fact_models = [_fact_model(f) for f in card_facts]
        for f in related_unique:
            model = _fact_model(f)
            if model.relation == "primary":
                model.relation = "different_scenario"
            fact_models.append(model)
        report.append(
            ClauseSummary(
                clause_type=lab,
                original_excerpt=excerpt,
                plain_summary=summary,
                page_start=min(p for p in pages if p is not None) if pages else None,
                page_end=max(p for p in pages if p is not None) if pages else None,
                confidence=round(conf, 2),
                extracted_fields=_fields_for_card(card_facts, related_unique),
                facts=fact_models,
                section_title=primary.section.title,
                routing=primary.routing,
                summary_check=note,
            )
        )
    return report


def _fields_for_card(primary: Sequence[Fact], related: Sequence[Fact] = ()) -> Dict[str, str]:
    """Primary section values win; related scenarios get scenario-tagged keys."""
    out: Dict[str, str] = {}
    for f in primary:
        key = f.role if f.field == "notice_contact" and f.role else f.label
        out[key] = f.value
    for f in related:
        key = f.role if f.field == "notice_contact" and f.role else f.label
        if key in out:
            tag = f.scenario or f.section or "related"
            key = f"{key} ({tag})"
        out[key] = f.value
    return out


def _excerpt(units: List[Unit], limit: int) -> str:
    out: List[str] = []
    size = 0
    for u in units:
        if size + len(u.text) > limit and out:
            out.append("…")
            break
        out.append(u.text)
        size += len(u.text) + 1
    return " ".join(out)


def _fact_in_text(fact, text: str) -> bool:
    if getattr(fact, "tier", None):
        # Tiered facts: accept if tier name + key number survive.
        if fact.tier.lower() in text.lower() and value_preserved(fact.value, text):
            return True
        nums = re.findall(r"\d+(?:[.,]\d+)*", fact.value)
        return bool(nums) and all(n in text for n in nums) and fact.tier.lower() in text.lower()
    if fact.kind == "duration":
        for m in re.finditer(DUR_CORE, text, re.I):
            if _keys_agree("duration", normalize_value("duration", m.group(0)), fact.normalized):
                return True
        return False
    return value_preserved(fact.value, text)


def verify_summary(summary: str, source: str, facts: Sequence) -> Tuple[bool, str]:
    """Fact gate for generated summaries: all verified values kept, no invented numbers."""
    text = (summary or "").strip()
    if len(text) < 20 or len(text) > 1200:
        return False, "length out of range"
    if _looks_like_meta(text) or re.match(r"^(?:i |let me|okay|the user)", text, re.I):
        return False, "reasoning leak"
    numbers = lambda s: {n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)*", s)}
    invented = numbers(text) - numbers(source) - numbers(" ".join(f.normalized for f in facts))
    if invented:
        return False, f"invented numbers {sorted(invented)}"
    # Tiered / multi-contact cards: check structure, not every duration as independent.
    scoped = [f for f in facts if getattr(f, "relation", "primary") in {"primary", "corroboration", ""}]
    if not scoped:
        scoped = list(facts)
    tiers = [f for f in scoped if getattr(f, "tier", None) and f.field == "support_tier"]
    if tiers:
        missing_tiers = [f.tier for f in tiers if f.tier.lower() not in text.lower()]
        if missing_tiers:
            return False, f"dropped tiers {missing_tiers}"
        return True, "ok"
    contacts = [f for f in scoped if f.field == "notice_contact"]
    if contacts:
        missing = [f.value for f in contacts if f.value.lower() not in text.lower()]
        if missing:
            return False, f"dropped contacts {missing}"
        return True, "ok"
    missing = [f.value for f in scoped if f.kind != "text" and not _fact_in_text(f, text)]
    if missing:
        return False, f"dropped {missing}"
    return True, "ok"


def llm_plain_summaries(llm, clauses: List[ClauseSummary]) -> List[ClauseSummary]:
    """One batched LLM rewrite; each card keeps its deterministic summary unless the draft passes the gate."""
    if llm is None or not getattr(llm, "available", False) or not clauses:
        return clauses
    payload = [
        {
            "clause_type": c.clause_type,
            "section": c.section_title,
            "text": c.original_excerpt[:900],
            "facts": [
                {
                    "label": f.label,
                    "value": f.value,
                    "tier": f.tier,
                    "role": f.role,
                    "party": f.party,
                    "scenario": f.scenario,
                }
                for f in c.facts
            ],
        }
        for c in clauses
    ]
    try:
        data = llm.chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "Rewrite each clause in plain English for a non-lawyer in 1-4 short sentences. "
                        "Keep every number, duration, amount, percentage, party, place, tier and contact "
                        "exactly as given in `facts`. If facts include tiers (Bronze/Silver/Gold) or "
                        "multiple contacts with roles, preserve every one. Stay inside this section only. "
                        "Do not add anything that is not in `text` or `facts`. No commentary. "
                        'Return JSON only: {"summaries": {"<clause_type>": "<summary>"}}'
                    ),
                },
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            temperature=0.0,
            max_tokens=8000,
        )
    except Exception:
        logger.exception("LLM plain-language rewrite failed; keeping deterministic summaries")
        return clauses
    drafts = (data or {}).get("summaries") if isinstance(data, dict) else None
    if not isinstance(drafts, dict):
        return clauses
    for clause in clauses:
        draft = drafts.get(clause.clause_type)
        if not isinstance(draft, str):
            continue
        ok, reason = verify_summary(draft, clause.original_excerpt, clause.facts)
        if ok:
            clause.plain_summary = draft.strip()
            clause.summary_check = f"plain-language rewrite; {len(clause.facts)} verified value(s) checked"
        else:
            clause.summary_check = f"rewrite rejected ({reason}); showing source-faithful summary"
    return clauses


def facts_as_models(facts: Sequence[Fact], *, min_confidence: float = 0.0) -> List[VerifiedFact]:
    return [_fact_model(f) for f in facts if f.confidence >= min_confidence]


__all__ = ["build_clause_report", "facts_as_models", "llm_plain_summaries", "plain_rewrite", "verify_summary"]
