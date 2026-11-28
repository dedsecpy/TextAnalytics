"""
Verified fact engine.

Pipeline for every field:
  1. Units      — the document is split into sentences / table rows, each tagged
                  with page + section (no retrieval windows, no cross-section text).
  2. Extract    — a value is taken ONLY from a sentence that states it, via anchored
                  patterns ("cure within {DUR}") so neighbouring numbers never leak in.
  3. Validate   — value must occur verbatim inside the evidence sentence, and the
                  evidence must occur verbatim inside the document.
  4. Relate    — every other mention is classified: corroboration, different
                  scenario / obligation / party / tier / period, duplicate, or a
                  true contradiction. Only true contradictions are conflicts.
  5. Discover   — optional LLM pass for documents outside the registry; every LLM
                  fact must quote the document verbatim and is dropped otherwise.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from app.core.chunking.structural import is_heading_line, strip_heading_markup
from app.core.preprocessing.clean import (
    PAGE_NUMBER_RE,
    sanitize_extracted_text,
    strip_repeated_lines,
)
from app.models.schemas import PageExtraction

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------- values
_WORD_NUMS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100,
}
_WORD_NUM_RE = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|hundred)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?"
)
NUM = rf"(?<![\d.,])(?:\d{{1,4}}(?:\.\d+)?|{_WORD_NUM_RE})"
DUR_CORE = (
    rf"{NUM}(?:\s*\(\s*\d{{1,4}}\s*\))?(?:\s*-\s*|\s+)"
    r"(?:calendar\s+|business\s+|working\s+|banking\s+|consecutive\s+|clear\s+)?"
    r"(?:hours?|days?|weeks?|months?|years?)\b"
)
DATE_CORE = (
    r"(?:\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}\s+[A-Z][a-z]{2,8}\.?\s+\d{4}"
    r"|[A-Z][a-z]{2,8}\.?\s+\d{1,2},?\s+\d{4}|\d{4}-\d{2}-\d{2})"
)
MONEY_CORE = (
    r"(?:(?:INR|USD|EUR|GBP|AUD|CAD|SGD|AED|JPY|Rs\.?|₹|\$|€|£)\s?\d[\d,]*(?:\.\d+)?"
    r"(?:\s?(?:lakhs?|crores?|million|billion|thousand|bn|mn))?"
    r"|\d[\d,]*(?:\.\d+)?\s?(?:INR|USD|EUR|GBP|rupees|dollars|euros))"
)
PCT_CORE = (
    r"\d+(?:\.\d+)?\s?%(?:\s*(?:per|a|each|every)\s+(?:month|annum|year|week|day)"
    r"|\s*(?:monthly|annually|per\s+annum|p\.a\.))?"
)
_PLACEHOLDERS = {
    "{DUR}": rf"(?P<v>{DUR_CORE})",
    "{MONEY}": rf"(?P<v>{MONEY_CORE})",
    "{PCT}": rf"(?P<v>{PCT_CORE})",
    "{DATE}": rf"(?P<v>{DATE_CORE})",
}
_KIND_CORE = {"duration": DUR_CORE, "money": MONEY_CORE, "percent": PCT_CORE}


def _num(token: str) -> Optional[float]:
    token = token.strip().lower()
    if re.fullmatch(r"\d+(?:\.\d+)?", token):
        return float(token)
    parts = re.split(r"[- ]", token)
    total = 0
    for part in parts:
        if part not in _WORD_NUMS:
            return None
        total = total * 100 if part == "hundred" and total else total + _WORD_NUMS[part]
    return float(total)


def normalize_value(kind: str, value: str) -> str:
    v = value.strip().lower()
    if kind == "duration":
        paren = re.search(r"\(\s*(\d+)\s*\)", v)
        m = re.match(rf"({_WORD_NUM_RE}|\d+(?:\.\d+)?)(?=[\s\-(]|$)", v)
        n = float(paren.group(1)) if paren else (_num(m.group(1)) if m else None)
        unit = re.search(r"(hour|day|week|month|year)", v)
        qual = "business" if re.search(r"business|working|banking", v) else (
            "calendar" if "calendar" in v else ""
        )
        if n is None or not unit:
            return v
        return f"{n:g} {unit.group(1)}{(' ' + qual) if qual else ''}"
    if kind == "money":
        cur = "INR" if re.search(r"inr|rs|₹|rupee", v) else "USD" if re.search(r"usd|\$|dollar", v) else (
            "EUR" if re.search(r"eur|€", v) else "GBP" if re.search(r"gbp|£", v) else ""
        )
        digits = re.search(r"\d[\d,]*(?:\.\d+)?", v)
        amount = float(digits.group(0).replace(",", "")) if digits else 0.0
        mult = {"lakh": 1e5, "crore": 1e7, "million": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "thousand": 1e3}
        for word, factor in mult.items():
            if re.search(rf"\b{word}s?\b", v):
                amount *= factor
        return f"{cur} {amount:g}".strip()
    if kind == "percent":
        n = re.search(r"\d+(?:\.\d+)?", v)
        period = re.search(r"month|annum|year|week|day", v)
        per = {"annum": "year"}.get(period.group(0), period.group(0)) if period else ""
        return f"{float(n.group(0)):g}%{('/' + per) if per else ''}" if n else v
    return re.sub(r"[^a-z0-9]+", " ", v).strip()


def _keys_agree(kind: str, a: str, b: str) -> bool:
    if a == b:
        return True
    if kind == "duration":
        pa, pb = a.split(" "), b.split(" ")
        # "45 day" agrees with "45 day calendar"; business vs calendar is a conflict.
        return pa[:2] == pb[:2] and (len(pa) == 2 or len(pb) == 2)
    if kind == "percent":
        return a.split("/")[0] == b.split("/")[0] and ("/" not in a or "/" not in b)
    if kind == "text":
        return a in b or b in a
    return False


# ---------------------------------------------------------------------- units
@dataclass
class Unit:
    uid: int
    text: str
    page: int
    section: str
    section_index: int
    kind: str  # sentence | row


@dataclass
class Section:
    index: int
    title: str
    page_start: int
    page_end: int
    unit_ids: List[int] = field(default_factory=list)


_ABBREV = re.compile(
    r"(?:\b(?:Pvt|Ltd|Inc|Co|Corp|No|Nos|Rs|Sec|Art|Cl|Mr|Mrs|Ms|Dr|St|vs|etc|approx|Fig|Eq|Ref|Vol|pp|al|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
    r"|\be\.g|\bi\.e|\b[A-Z])$"
)
_KV_SPLIT = re.compile(r"(?<=[.;])\s+(?=[a-z][a-z/&\-' ]{1,40}:\s)")
_KV_RE = re.compile(r"^[A-Za-z][\w/&\-' ]{1,40}:\s+\S")
_BOUNDARY = re.compile(r"[.!?](?=\s+[\"“(\[]?[A-Z0-9])")


def split_sentences(text: str) -> List[Tuple[int, str]]:
    """Return (start_offset, sentence) pairs; abbreviation-aware."""
    out: List[Tuple[int, str]] = []
    start = 0
    for m in _BOUNDARY.finditer(text):
        head = text[start : m.start()]
        if _ABBREV.search(head):
            continue
        sent = text[start : m.end()].strip()
        if sent:
            out.append((start, sent))
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append((start, tail))
    return out


def prepare_pages(pages: Sequence[PageExtraction]) -> List[Tuple[int, str]]:
    texts = strip_repeated_lines([sanitize_extracted_text(p.text) for p in pages])
    return [(p.page_number, t) for p, t in zip(pages, texts)]


def build_units(pages: Sequence[PageExtraction]) -> Tuple[List[Unit], List[Section]]:
    units: List[Unit] = []
    first_page = pages[0].page_number if pages else 1
    sections: List[Section] = [Section(0, "Preamble", first_page, first_page)]
    para: List[Tuple[str, int]] = []

    def add_unit(text: str, page: int, kind: str) -> None:
        sec = sections[-1]
        unit = Unit(len(units), text, page, sec.title, sec.index, kind)
        units.append(unit)
        sec.unit_ids.append(unit.uid)
        sec.page_end = max(sec.page_end, page)

    def flush() -> None:
        if not para:
            return
        joined = ""
        offsets: List[Tuple[int, int]] = []
        for line, page in para:
            if joined.endswith("-") and line[:1].islower():
                joined = joined[:-1]
            elif joined:
                joined += " "
            offsets.append((len(joined), page))
            joined += line
        for start, sent in split_sentences(joined):
            page = offsets[0][1]
            for off, pg in offsets:
                if off <= start:
                    page = pg
            for piece in _KV_SPLIT.split(sent):
                piece = piece.strip()
                if piece:
                    add_unit(piece, page, "kv" if _KV_RE.match(piece) else "sentence")
        para.clear()

    for page_no, text in prepare_pages(pages):
        for raw in text.split("\n"):
            line, _ = strip_heading_markup(raw)
            if not line:
                flush()
                continue
            if PAGE_NUMBER_RE.match(line) or "not legal advice" in line.lower():
                continue
            ok, title = is_heading_line(raw)
            if ok and title:
                flush()
                sections.append(Section(len(sections), title, page_no, page_no))
                continue
            if " | " in line:
                flush()
                add_unit(line, page_no, "row")
                continue
            para.append((line, page_no))
        flush()
    flush()
    sections = [s for s in sections if s.unit_ids or s.index > 0]
    return units, sections


# ---------------------------------------------------------------------- specs
@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    clause_type: str
    kind: str  # duration | money | percent | text
    anchors: Tuple[str, ...]
    require: str = ""
    avoid: str = ""
    table: str = ""
    ask: str = ""


def _s(name, label, clause_type, kind, anchors, require="", avoid="", table="", ask=""):
    return FieldSpec(name, label, clause_type, kind, tuple(anchors), require, avoid, table, ask)


FIELD_SPECS: Tuple[FieldSpec, ...] = (
    # ----- termination
    _s("termination_notice", "Termination notice period", "termination", "duration", [
        r"terminat\w*[^.]{0,80}?\b(?:by giving|giving|upon|on|with|after|providing)\s+(?:at least\s+|not less than\s+|a minimum of\s+)?{DUR}['’]?\s*(?:prior\s+|advance\s+)?(?:written\s+)?notice",
        r"{DUR}['’]?\s*(?:prior\s+|advance\s+)?(?:written\s+)?notice[^.]{0,60}?terminat",
        r"terminat\w*[^.]{0,60}?\bnotice(?:\s+period)?\s+(?:of|is|shall be)\s+{DUR}",
        r"\b(?:convenience\s+)?termination\s+(?:notice\s+)?(?:is\s+|of\s+|:\s*)?{DUR}",
    ], avoid=r"\bcure|suspen|force majeure|event continues|overdue",
       table=r"termination notice|notice period|convenience termination|termination for convenience",
       ask="terminate termination convenience notice period"),
    _s("cure_period", "Cure period for material breach", "termination", "duration", [
        r"\bcure\w*[^.]{0,60}?\bwithin\s+{DUR}",
        r"{DUR}[^.]{0,40}?\bto\s+(?:cure|remedy)\b",
        r"\bremed(?:y|ied)\b[^.]{0,40}?\bwithin\s+{DUR}",
        r"\buncured\s+(?:for\s+)?(?:a period of\s+)?{DUR}",
        r"\b(?:breach\s+)?cure\s+(?:period\s+)?(?:is\s+|of\s+|:\s*)?{DUR}",
    ], require=r"breach|cure|default", table=r"\bcure", ask="cure breach material remedy period"),
    _s("termination_immediate", "Immediate termination triggers", "termination", "text", [
        r"terminate\s+(?:this agreement\s+)?immediately\s+(?:if|upon|where|in the event)\s+(?P<v>[^.]+)",
    ], ask="terminate immediately insolvent insolvency"),
    _s("termination_payment", "Payment due on termination", "termination", "text", [
        r"\b(?:upon|on|after) termination,?\s+(?P<v>[^.]*\bpay[^.]*)",
    ], ask="termination pay completed work expenses"),
    # ----- payment
    _s("total_fee", "Total fee", "payment", "money", [
        r"\b(?:total|aggregate|overall)\s+(?:project\s+|contract\s+)?(?:fees?|price|consideration|contract value|cost|amount|payable)\s+(?:is\s+|of\s+|shall be\s+|will be\s+|amounts to\s+|:\s*)?(?:of\s+)?{MONEY}",
        r"\b(?:fees?|price|consideration)\s+(?:of|is)\s+{MONEY}[^.]{0,30}\b(?:in total|total)\b",
    ], table=r"total (?:project )?fee|contract value|total price", ask="total fee price cost contract value"),
    _s("installments", "Instalments", "payment", "text", [
        r"(?P<v>\b(?:in\s+)?(?:\w+\s+){0,2}(?:equal\s+)?(?:installments?|instalments?)\s+of\s+" + MONEY_CORE + r"(?:\s+each)?)",
    ], ask="installment instalment amount"),
    _s("invoice_payment_period", "Invoice payment period", "payment", "duration", [
        r"\binvoices?\b[^.]{0,40}?\b(?:payable|due|paid|settled)\s+(?:within|in)\s+{DUR}",
        r"\bpayment\b[^.]{0,30}?\b(?:due|made)\s+within\s+{DUR}",
        r"\bwithin\s+{DUR}\s+(?:of|from|after)\s+(?:the\s+)?(?:receipt|date)\s+of\s+(?:the\s+|an?\s+)?invoice",
    ], avoid=r"dispute", table=r"invoice payment|payment period|payment terms",
       ask="invoice payable payment due within period days"),
    _s("invoice_dispute_period", "Invoice dispute window", "payment", "duration", [
        r"\bdispute\w*\s+(?:an?\s+|the\s+|any\s+)?invoices?[^.]{0,40}?\bwithin\s+{DUR}",
    ], table=r"invoice dispute", ask="dispute invoice window"),
    _s("late_interest", "Late payment interest", "payment", "percent", [
        r"\binterest\s+(?:at|of)\s+(?:the rate of\s+|a rate of\s+)?{PCT}",
        r"\blate (?:fee|payment charge|charge)s?\s+(?:of|is|at)\s+{PCT}",
        r"\boverdue[^.]{0,40}?\b{PCT}",
    ], table=r"late interest|late fee|interest", ask="late interest overdue fee rate"),
    # ----- confidentiality
    _s("confidentiality_duration", "Confidentiality duration", "confidentiality", "duration", [
        r"\bconfidential\w*[^.]{0,60}?\b(?:last|lasts|continue|continues|survive|survives|remain|remains|apply|applies|in force|in effect)\b[^.]{0,20}?\b(?:for\s+)?(?:a period of\s+)?{DUR}",
        r"\bconfidential\w*[^.]{0,80}?\bfor\s+(?:a period of\s+)?{DUR}\s+(?:after|following|from|beyond)",
    ], table=r"confidentiality", ask="confidentiality duration how long last years"),
    _s("trade_secret_term", "Trade secret protection", "confidentiality", "text", [
        r"\btrade secrets?\b[^.]{0,60}?\b(?P<v>(?:for as long as|as long as|so long as)[^.]+|indefinitely|in perpetuity|perpetually)",
    ], ask="trade secrets protected how long"),
    # ----- security / data
    _s("data_breach_notice", "Personal-data breach notification", "data_protection", "duration", [
        r"\bpersonal[- ]data\s+breach[^.]{0,80}?\bwithin\s+{DUR}",
        r"\bbreach notification[^.]{0,40}?\bwithin\s+{DUR}",
    ], require=r"breach", avoid=r"\bcure\b|security incident", table=r"data breach|breach notice",
       ask="personal data breach notification hours"),
    _s("security_incident_notice", "Security incident notification", "security", "duration", [
        r"\b(?:security\s+)?incident\w*[^.]{0,100}?\b(?:report\w*|notif\w*|inform\w*|disclos\w*)\b[^.]{0,20}?\bwithin\s+{DUR}",
        r"\b(?:report|notify|inform)\w*[^.]{0,40}?\b(?:security\s+)?incident\w*[^.]{0,40}?\bwithin\s+{DUR}",
        r"\bincident notification\s+(?:within\s+)?{DUR}",
    ], require=r"incident", avoid=r"\bcure\b|personal[- ]data", table=r"incident notice|security incident",
       ask="security incident report notify hours"),
    _s("data_return_deletion", "Data return / deletion period", "data_protection", "duration", [
        r"\b(?:returned|deleted|destroyed|erased|return|delete|destroy|erase)\b[^.]{0,40}?\bwithin\s+{DUR}",
    ], table=r"deletion|data return|return/deletion", ask="data return delete deletion termination"),
    _s("data_training_restriction", "Data use restriction", "data_protection", "text", [
        r"(?P<v>\b(?:shall|must|will|may)\s+not\s+use\s+[^.]*\b(?:train|training)\b[^.]*)",
    ], ask="train ai models data use"),
    # ----- warranty / acceptance / support
    _s("warranty_period", "Warranty period", "warranty", "duration", [
        r"\bwarrant\w*[^.]{0,160}?\b(?:for|during)\s+(?:a period of\s+)?{DUR}\s+(?:after|from|following|of)",
        r"\bwarranty period\s+(?:of|is)\s+{DUR}",
    ], table=r"warranty", ask="warranty period conform"),
    _s("acceptance_review_period", "Milestone acceptance review", "acceptance", "duration", [
        r"\b(?:has|have|within|shall have)\s+{DUR}\s+(?:after|from|following|of)\s+(?:the\s+)?(?:delivery|receipt|submission)[^.]{0,80}?\b(?:accept|test|review|reject)",
        r"\b(?:accept\w*|review)\s+(?:period|window)\s+(?:of|is)\s+{DUR}",
    ], table=r"acceptance", ask="acceptance review test milestone accept"),
    _s("support_period", "Defect support period", "support", "duration", [
        r"\b(?:provide|offer|furnish)\w*\s+{DUR}\s+of\s+[^.]{0,40}?\b(?:support|maintenance)",
        r"\b(?:support|maintenance)\b[^.]{0,40}?\bfor\s+(?:a period of\s+)?{DUR}",
    ], avoid=r"suspen|bronze|silver|gold|platinum", table=r"defect support|support period",
       ask="support defect correction maintenance period"),
    # ----- renewal / suspension
    _s("renewal_terms", "Renewal", "renewal", "text", [
        r"(?P<v>\b(?:does not|shall not|will not|doesn't)\s+(?:automatically\s+|auto-?)renew)",
        r"(?P<v>\b(?:automatically|auto-?)\s*renews?\b[^.;]*)",
    ], table=r"renewal", ask="renew renewal automatically"),
    _s("suspension_notice", "Suspension notice", "suspension", "duration", [
        r"\bsuspen\w*[^.]{0,120}?\b(?:at least\s+|not less than\s+)?{DUR}['’]?\s*(?:prior\s+|advance\s+)?(?:written\s+)?notice",
    ], table=r"suspension", ask="suspend suspension notice"),
    _s("suspension_trigger", "Suspension trigger (overdue)", "suspension", "duration", [
        r"\bmore than\s+{DUR}\s+(?:overdue|past due|late|in arrears)",
    ], require=r"suspen", ask="suspend overdue invoices trigger"),
    # ----- disputes / law
    _s("governing_law", "Governing law", "governing_law", "text", [
        r"\bgoverned by\s+(?:and construed in accordance with\s+)?(?:the\s+)?laws?\s+of\s+(?P<v>(?:the\s+)?[A-Z][A-Za-z]+(?:[ ,]+[A-Z][A-Za-z]+){0,4})",
        r"(?P<v>\b[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})\s+laws?\s+(?:applies|apply|governs|govern|shall apply|shall govern)",
    ], ask="governing law laws governed applies"),
    _s("jurisdiction", "Courts / jurisdiction", "governing_law", "text", [
        r"(?P<v>\b[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})\s+courts?\s+(?:have|has|shall have|will have)\s+(?:exclusive\s+|non-exclusive\s+)?jurisdiction",
        r"\b(?:exclusive\s+)?jurisdiction\s+of\s+(?:the\s+)?courts\s+(?:of|at|in)\s+(?P<v>[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})",
    ], ask="courts jurisdiction exclusive"),
    _s("dispute_negotiation_period", "Good-faith negotiation period", "dispute_resolution", "duration", [
        r"\b(?:disputes?|discuss\w*|negotiat\w*|escalat\w*)\b[^.]{0,60}?\b(?:for|within)\s+(?:a period of\s+)?{DUR}",
        r"\bnegotiation period\s+(?:is\s+|of\s+|:\s*)?{DUR}",
    ], require=r"dispute|good faith|negotiat|escalat", avoid=r"invoice", ask="dispute negotiation good faith discussed"),
    _s("arbitration_seat", "Arbitration seat", "dispute_resolution", "text", [
        r"\barbitration\b[^.]{0,40}?\b(?:seated|held|venue|seat)\b\s*(?:shall be\s+)?(?:in|at)\s+(?P<v>[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})",
        r"\bseat of (?:the\s+)?arbitration\s+(?:shall be|is|will be)\s+(?P<v>[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})",
        r"\barbitration seat\s*(?:is\s+|:\s*)?(?P<v>[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})",
    ], ask="arbitration seat seated where venue"),
    _s("arbitration_language", "Arbitration language", "dispute_resolution", "text", [
        r"\bconducted in\s+(?P<v>[A-Z][a-z]+)\b",
        r"\blanguage\s*(?:is\s+|:\s*)?(?P<v>[A-Z][a-z]+)\b",
    ], require=r"arbitrat", ask="arbitration language"),
    _s("arbitrator_count", "Arbitrators", "dispute_resolution", "text", [
        r"\b(?P<v>(?:one|a sole|a single|sole|single|three|\d+)\s+arbitrators?)",
    ], ask="arbitrator arbitrators appointed"),
    # ----- liability
    _s("liability_cap", "Liability cap", "liability", "text", [
        r"\bliabilit\w*[^.]{0,80}?\b(?:capped at|limited to|shall not exceed|will not exceed|not exceed)\s+(?P<v>[^.;]+)",
    ], ask="liability cap limit limitation"),
    _s("liability_cap_exclusions", "Exclusions from liability cap", "liability", "text", [
        r"\b(?:cap|limitation|limits?)\b[^.]{0,30}?\b(?:does not|do not|shall not|will not)\s+apply\s+to\s+(?P<v>[^.]+)",
        r"\bexclu\w+\s+from\s+the\s+(?:liability\s+)?cap\b\s*(?:are|include)?\s*:?\s*(?P<v>[^.]+)",
        r"\bcap\s+(?:excludes|does not cover|carves out)\s+(?P<v>[^.]+)",
    ], ask="excluded exclusions liability cap not apply"),
    _s("consequential_loss", "Consequential loss", "liability", "text", [
        r"(?P<v>\b(?:neither party|no party)\b[^.]{0,40}?\bliable for\s+(?:any\s+)?(?:indirect|consequential)[^.]+)",
    ], ask="indirect consequential loss lost profits"),
    # ----- force majeure / notices
    _s("force_majeure_termination", "Force majeure termination threshold", "force_majeure", "duration", [
        r"\b(?:event|force majeure|delay)\w*[^.]{0,40}?\bcontinues?\s+(?:for\s+)?(?:more than|longer than|over|beyond)\s+{DUR}",
    ], ask="force majeure event continues terminate"),
    _s("notice_addresses", "Notice addresses", "notices", "text", [
        r"\bnotices?\s+shall be sent to\s+(?P<v>[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?:\s*(?:and|,)\s*[\w.+-]+@[\w-]+(?:\.[\w-]+)+)*)",
        r"\bsent to\s+(?P<v>[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?:\s*(?:and|,)\s*[\w.+-]+@[\w-]+(?:\.[\w-]+)+)*)",
    ], ask="notices email address sent"),
    # ----- IP
    _s("ip_ownership", "Deliverable ownership", "intellectual_property", "text", [
        r"(?P<v>\b(?:the\s+)?(?:Client|Customer|Company|Supplier|Provider|Licensor|Licensee|[A-Z][a-zA-Z]+)\s+(?:owns|shall own|will own)\s+[^.]+)",
    ], ask="own owns ownership deliverables intellectual property"),
    _s("ip_license", "Licence grant", "intellectual_property", "text", [
        r"\bgrants?\s+(?:to\s+)?(?:the\s+)?\w+\s+(?:a|an)\s+(?P<v>[^.]*licen[cs]e[^.]*)",
    ], ask="license licence grant background"),
    # ----- term / audit / operations
    _s("initial_term", "Initial term", "renewal", "duration", [
        r"\binitial term\s+(?:is\s+|of\s+|shall be\s+|:\s*)?{DUR}",
        r"\bterm of (?:this agreement\s+)?(?:is\s+|shall be\s+)?{DUR}",
    ], ask="initial term length duration agreement"),
    _s("renewal_period", "Renewal period", "renewal", "duration", [
        r"\brenew\w*\s+(?:are|is|of|for|by)\s+(?:successive\s+|additional\s+|further\s+)?{DUR}",
    ], ask="renewal period renewals length"),
    _s("non_renewal_notice", "Non-renewal notice", "renewal", "duration", [
        r"\bnon-?renewal\s+notice\s+(?:is\s+|of\s+|:\s*)?{DUR}",
        r"\bnotice of non-?renewal[^.]{0,30}?{DUR}",
        r"{DUR}['’]?\s*(?:prior\s+)?(?:written\s+)?notice of non-?renewal",
    ], ask="non-renewal notice before term end"),
    _s("audit_notice", "Audit notice", "obligations", "duration", [
        r"\baudit\w*[^.]{0,60}?{DUR}['’]?\s*(?:prior\s+|advance\s+)?(?:written\s+)?notice",
    ], ask="audit notice"),
    _s("audit_frequency", "Audit frequency", "obligations", "text", [
        r"\baudit\w*\s+(?P<v>once (?:annually|a year|per year|every \w+)|annually|quarterly|twice a year|once per \w+)",
    ], ask="audit how often frequency annually"),
    _s("patch_window", "Critical patch window", "security", "duration", [
        r"\bpatch\w*\s+(?:within|in)\s+{DUR}",
    ], ask="patch critical vulnerability within"),
    _s("retention_period", "Data retention period", "data_protection", "duration", [
        r"\b(?:data\s+)?retention\s+(?:period\s+)?(?:is\s+|of\s+|:\s*)?{DUR}",
        r"{DUR}\s+retention\b",
        r"\bretain(?:s|ed|ing)?\s+(?:personal\s+)?data\s+(?:for\s+)?(?:a period of\s+)?{DUR}",
    ], avoid=r"evidence|logs?\b|backup", ask="data retention retained how long"),
    _s("evidence_retention", "Evidence retention", "security", "duration", [
        r"\bevidence\s+retain\w*\s+{DUR}",
        r"\bretain\w*\s+{DUR}[^.]{0,20}?\bevidence",
        r"\bevidence[^.]{0,40}?{DUR}",
    ], ask="evidence retained logs how long"),
    _s("early_payment_discount", "Early payment discount", "payment", "percent", [
        r"\bdiscount\s+(?:of\s+)?{PCT}",
        r"{PCT}\s+discount",
    ], ask="discount early payment"),
    _s("price_increase_cap", "Price increase cap", "payment", "percent", [
        r"\bincrease\w*\s+(?:is\s+|are\s+|shall be\s+)?(?:capped|limited)\s+(?:at|to)\s+{PCT}",
    ], ask="renewal price increase cap"),
    _s("recurring_fee", "Recurring / annual fee", "payment", "money", [
        r"\b(?:annual|monthly|yearly|subscription|licen[cs]e)\s+fees?\s+(?:is\s+|of\s+|:\s*)?{MONEY}",
    ], ask="annual fee monthly subscription fee"),
    _s("delivery_deadline", "Delivery deadline", "obligations", "text", [
        r"\bdel[i1l]ver\w*[^.]{0,60}?\bby\s+{DATE}",
        r"\bdeadline\s*(?:is\s+|:\s*)?{DATE}",
    ], ask="deliver deadline due date by when"),
    # ----- research / reports
    _s("reported_metric", "Reported metric", "results", "text", [
        r"(?P<v>\b(?:Recall|Precision|F1|F-1|Accuracy|BLEU|ROUGE(?:-[L12])?|MRR|nDCG|NDCG|AUC|mAP|EM|Exact Match|Hit(?:s)?)(?:@\d+)?\s*(?:=|of|:|is)\s*\d+(?:\.\d+)?%?)",
    ], ask="recall precision accuracy result score metric performance"),
    _s("baseline_metric", "Baseline", "results", "text", [
        r"\bbaseline\s*(?:=|of|:|is|achieves|scores)\s*(?P<v>\d+(?:\.\d+)?%?)",
    ], ask="baseline compared"),
    _s("dataset_size", "Dataset / sample size", "methodology", "text", [
        r"\b(?:benchmark|dataset|corpus|study|survey|sample|evaluation set|test set)\s+(?:has|contains|includes|comprises|consists of|of)\s+(?P<v>\d[\d,]*\s+[a-z]+)",
        r"\b(?P<v>\d[\d,]*\s+(?:participants|respondents|subjects|patients))\b",
    ], ask="how many questions dataset sample size participants"),
    _s("limitations", "Limitations", "limitations", "text", [
        r"(?P<v>[^.]+?)\s+limit\w*\s+(?:the\s+)?generali[sz]\w*",
        r"\blimitations?\s+(?:include|are|:)\s+(?P<v>[^.]+)",
    ], ask="limitations limit generalization weaknesses"),
    # ----- general
    _s("effective_date", "Effective date", "general", "text", [
        r"\beffective date\s*[:\-]?\s*(?:is\s+|of\s+)?(?P<v>\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}\s+[A-Z][a-z]+\s+\d{4}|[A-Z][a-z]+\s+\d{1,2},?\s+\d{4})",
    ], ask="effective date start"),
    _s("party_client", "Client", "general", "text", [
        r"\b(?:Client|Customer|Buyer)\s*:\s*(?P<v>[A-Z][\w&.,'\- ]+?(?:Pvt\.?\s*Ltd\.?|Ltd\.?|Limited|Inc\.?|LLC|LLP|Corp\.?|GmbH|PLC))",
    ], ask="client customer party who"),
    _s("party_provider", "Service provider", "general", "text", [
        r"\b(?:Service Provider|Provider|Supplier|Vendor|Contractor)\s*:\s*(?P<v>[A-Z][\w&.,'\- ]+?(?:Pvt\.?\s*Ltd\.?|Ltd\.?|Limited|Inc\.?|LLC|LLP|Corp\.?|GmbH|PLC))",
    ], ask="provider supplier vendor party who"),
    _s("project_period", "Project period", "general", "text", [
        r"\b(?:project|estimated project|contract|engagement)\s+(?:period|term)\s+(?:is|shall be|will be)\s+(?P<v>[^.]*?\d{4}[^.]*?\d{4})",
    ], ask="project period timeline start end"),
)

SPEC_BY_NAME: Dict[str, FieldSpec] = {s.name: s for s in FIELD_SPECS}
_COMPILED: Dict[str, List[re.Pattern]] = {}


def _compiled(spec: FieldSpec) -> List[re.Pattern]:
    if spec.name not in _COMPILED:
        pats = []
        for anchor in spec.anchors:
            for key, rep in _PLACEHOLDERS.items():
                anchor = anchor.replace(key, rep)
            pats.append(re.compile(anchor, re.IGNORECASE))
        _COMPILED[spec.name] = pats
    return _COMPILED[spec.name]


# ---------------------------------------------------------------------- facts
_TEST_CASE_RE = re.compile(r"test case\s+(\d+)\s*[—\-–:]\s*(.+)$", re.I)
_TIER_RE = re.compile(
    r"^\s*(Bronze|Silver|Gold|Platinum|Basic|Premium|Enterprise)\s*:\s*(.+)$",
    re.I,
)
_ROLE_RE = re.compile(
    r"(Operations Director|Technical contact|legal contact|notice contact|"
    r"Synthetic contact|primary contact|billing contact|Client|Supplier|Provider|"
    r"Customer|Vendor)",
    re.I,
)
_OBLIGATION_CUES = (
    ("personal_data_breach", re.compile(r"personal[- ]data\s+breach|data\s+breach", re.I)),
    ("security_incident", re.compile(r"security\s+incident|\bincident\s+notification|\bincident\b", re.I)),
    ("evidence_retention", re.compile(r"evidence\s+retain|logs?\s+retain|records?\s+retain", re.I)),
    ("data_retention", re.compile(r"\bretention\b|retain(?:ed|s)?\s+(?:for|data)", re.I)),
    ("data_deletion", re.compile(r"delet|return(?:ed|)\s+or\s+delet", re.I)),
    ("termination_notice", re.compile(r"terminat\w*.{0,40}notice|convenience", re.I)),
    ("cure", re.compile(r"\bcure\b|uncured|material breach", re.I)),
    ("suspension", re.compile(r"suspen", re.I)),
    ("invoice", re.compile(r"invoice|payable|payment period", re.I)),
    ("warranty", re.compile(r"warrant", re.I)),
    ("support", re.compile(r"support|maintenance|defect-correction", re.I)),
    ("delivery", re.compile(r"del[i1l]ver|deadline", re.I)),
)


@dataclass
class Fact:
    field: str
    label: str
    clause_type: str
    kind: str
    value: str
    normalized: str
    evidence: str
    page: int
    section: str
    section_index: int
    method: str
    confidence: float
    verified: bool = True
    scenario: str = ""
    party: str = ""
    role: str = ""
    tier: str = ""
    relation: str = "primary"
    # Non-contradicting alternatives (different scenario / party / tier / …).
    related: List[Dict] = field(default_factory=list)
    corroborated_by: List[Dict] = field(default_factory=list)
    # Only true contradictions or unresolved same-context clashes.
    conflicts: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class _Cand:
    value: str
    unit: Unit
    method: str  # anchored | table | llm_verified | structured
    scenario: str = ""
    party: str = ""
    role: str = ""
    tier: str = ""
    obligation: str = ""


def _scenario_of(unit: Unit) -> str:
    title = unit.section or ""
    m = _TEST_CASE_RE.search(title)
    if m:
        topic = re.sub(r"\s*[—\-–]\s*Retrieval Variant$", "", m.group(2).strip(), flags=re.I)
        return f"T{int(m.group(1)):02d} — {topic}"
    return title.strip()


def _tier_of(text: str) -> str:
    m = _TIER_RE.match(text.strip())
    return m.group(1).title() if m else ""


def _role_of(text: str) -> str:
    m = _ROLE_RE.search(text)
    if not m:
        return ""
    role = m.group(1).strip()
    if role.lower() == "synthetic contact":
        # Prefer the job title after the name when present.
        job = re.search(r",\s*([A-Z][A-Za-z ]{3,40}),\s*[\w.+-]+@", text)
        return job.group(1).strip() if job else "Contact"
    return role


def _party_of(text: str) -> str:
    m = re.search(
        r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s*,\s*(?:Operations|Technical|Director)",
        text,
    )
    if m:
        return m.group(1)
    m = re.search(r"(?:contact|Director)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", text, re.I)
    return m.group(1) if m else ""


def _obligation_of(text: str) -> str:
    for name, rx in _OBLIGATION_CUES:
        if rx.search(text):
            return name
    return ""


def _enrich_cand(cand: _Cand) -> _Cand:
    cand.scenario = cand.scenario or _scenario_of(cand.unit)
    cand.tier = cand.tier or _tier_of(cand.unit.text)
    cand.role = cand.role or _role_of(cand.unit.text)
    cand.party = cand.party or _party_of(cand.unit.text)
    cand.obligation = cand.obligation or _obligation_of(cand.unit.text)
    return cand


def _test_case_num(title: str) -> Optional[int]:
    m = re.search(r"test case\s+(\d+)", title or "", re.I)
    return int(m.group(1)) if m else None


def classify_relation(a: _Cand, b: _Cand, kind: str) -> str:
    """How two candidate values for the same field relate."""
    same_value = _keys_agree(kind, normalize_value(kind, a.value), normalize_value(kind, b.value))
    if same_value:
        if a.unit.section_index == b.unit.section_index and a.unit.uid != b.unit.uid:
            return "corroboration"
        if a.unit.section_index != b.unit.section_index:
            return "corroboration"
        return "duplicate"

    ta, tb = _test_case_num(a.unit.section), _test_case_num(b.unit.section)
    if ta is not None and tb is not None and ta != tb:
        return "different_scenario"
    if a.scenario and b.scenario and a.scenario != b.scenario and (ta or tb):
        return "different_scenario"

    if a.tier and b.tier and a.tier != b.tier:
        return "different_tier"
    if a.role and b.role and a.role.lower() != b.role.lower():
        return "different_party"
    if a.party and b.party and a.party.lower() != b.party.lower():
        return "different_party"
    if a.obligation and b.obligation and a.obligation != b.obligation:
        return "different_obligation"

    if a.unit.section_index != b.unit.section_index:
        # Same contract heading family on adjacent pages → likely true conflict or period.
        fa = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", a.unit.section or "").lower()
        fb = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", b.unit.section or "").lower()
        if fa and fb and fa != fb:
            return "different_scenario"
        return "unresolved"

    # Same section, different values — intentional conflict corpus cases land here.
    return "true_contradiction"


def _clean_value(value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip(" ,;:")
    return value.rstrip(".") if not value.endswith(("Ltd.", "Inc.", "Corp.")) else value


def _verbatim(value: str, evidence: str) -> bool:
    norm = lambda s: re.sub(r"\s+", " ", s.replace("’", "'")).strip().lower()
    return norm(value) in norm(evidence)


def _table_cells(text: str) -> Tuple[str, str]:
    if " | " not in text and ":" in text:
        label, _, cell = text.partition(":")
        return label.strip(), cell.strip()
    cells = [c.strip() for c in text.split("|")]
    return (cells[0], " | ".join(cells[1:])) if len(cells) > 1 else (text, "")


class FactEngine:
    """Deterministic, evidence-first fact extraction over any document."""

    def __init__(self, specs: Sequence[FieldSpec] = FIELD_SPECS) -> None:
        self.specs = list(specs)

    # ------------------------------------------------------------ extraction
    def extract(self, units: Sequence[Unit]) -> List[Fact]:
        facts: List[Fact] = []
        for spec in self.specs:
            facts.extend(self._extract_field(spec, units))
        facts.extend(self._extract_tiers(units))
        facts.extend(self._extract_contacts(units))
        return facts

    def _candidates(self, spec: FieldSpec, units: Sequence[Unit]) -> List[_Cand]:
        cands: List[_Cand] = []
        require = re.compile(spec.require, re.I) if spec.require else None
        avoid = re.compile(spec.avoid, re.I) if spec.avoid else None
        table = re.compile(spec.table, re.I) if spec.table else None
        for unit in units:
            if unit.kind in ("row", "kv") and table:
                label, cell = _table_cells(unit.text)
                matched = bool(cell) and (
                    table.search(label)
                    or (len(label.split()) <= 3 and table.search(unit.section))
                )
                if matched:
                    core = _KIND_CORE.get(spec.kind)
                    if core:
                        m = re.search(core, cell, re.I)
                        if m:
                            cands.append(_enrich_cand(_Cand(_clean_value(m.group(0)), unit, "table")))
                    elif spec.kind == "text":
                        cands.append(_enrich_cand(_Cand(_clean_value(cell), unit, "table")))
            if unit.kind == "row":
                continue
            if require and not require.search(unit.text):
                continue
            if avoid and avoid.search(unit.text):
                continue
            # Tier table rows are handled by _extract_tiers — don't flatten them.
            if _TIER_RE.match(unit.text.strip()) and spec.name in {
                "support_period", "acceptance_review_period", "warranty_period"
            }:
                continue
            for pat in _compiled(spec):
                m = pat.search(unit.text)
                if m:
                    value = _clean_value(m.group("v"))
                    if value and _verbatim(value, unit.text):
                        cands.append(_enrich_cand(_Cand(value, unit, "anchored")))
                    break
        return cands

    def _extract_field(self, spec: FieldSpec, units: Sequence[Unit]) -> List[Fact]:
        cands = self._candidates(spec, units)
        if not cands:
            return []
        groups: List[List[_Cand]] = []
        for cand in cands:
            key = normalize_value(spec.kind, cand.value)
            for group in groups:
                if _keys_agree(spec.kind, key, normalize_value(spec.kind, group[0].value)):
                    group.append(cand)
                    break
            else:
                groups.append([cand])

        primaries: List[Tuple[_Cand, List[_Cand]]] = []
        for group in groups:
            prose = [c for c in group if c.method != "table"]
            primary = prose[0] if prose else group[0]
            primaries.append((primary, group))
        # Canonical = earliest page / earliest section among non-variant scenarios.
        primaries.sort(
            key=lambda item: (
                1 if "retrieval variant" in (item[0].unit.section or "").lower() else 0,
                item[0].unit.page,
                item[0].unit.section_index,
                item[0].unit.uid,
            )
        )

        facts: List[Fact] = []
        for idx, (primary, group) in enumerate(primaries):
            support = [c for c in group if c is not primary and c.unit.uid != primary.unit.uid]
            related: List[Dict] = []
            conflicts: List[Dict] = []
            for other, _ in primaries:
                if other is primary:
                    continue
                relation = classify_relation(primary, other, spec.kind)
                payload = _ref(other, relation=relation)
                if relation in {"true_contradiction", "unresolved"}:
                    conflicts.append(payload)
                elif relation == "corroboration":
                    support.append(other)
                else:
                    related.append(payload)
            base = {"anchored": 0.9, "table": 0.8, "llm_verified": 0.75, "structured": 0.92}.get(
                primary.method, 0.85
            )
            if support:
                base += 0.08
            if conflicts:
                base -= 0.15
            # Secondary scenarios keep high confidence — they are not wrong, just other contexts.
            relation = "primary" if idx == 0 else (
                classify_relation(primaries[0][0], primary, spec.kind)
                if primaries
                else "related"
            )
            if relation == "corroboration":
                relation = "primary"
            facts.append(
                Fact(
                    field=spec.name,
                    label=spec.label if not primary.tier else f"{spec.label} ({primary.tier})",
                    clause_type=spec.clause_type,
                    kind=spec.kind,
                    value=primary.value,
                    normalized=normalize_value(spec.kind, primary.value),
                    evidence=primary.unit.text,
                    page=primary.unit.page,
                    section=primary.unit.section,
                    section_index=primary.unit.section_index,
                    method=primary.method,
                    confidence=round(max(0.35, min(0.99, base)), 2),
                    scenario=primary.scenario,
                    party=primary.party,
                    role=primary.role,
                    tier=primary.tier,
                    relation=relation,
                    related=related[:6],
                    corroborated_by=[_ref(c, relation="corroboration") for c in support[:4]],
                    conflicts=conflicts[:4],
                )
            )
        return facts

    def _extract_tiers(self, units: Sequence[Unit]) -> List[Fact]:
        """Preserve Bronze/Silver/Gold style tables as related structured facts."""
        out: List[Fact] = []
        for unit in units:
            m = _TIER_RE.match(unit.text.strip())
            if not m:
                continue
            tier = m.group(1).title()
            rest = m.group(2).strip()
            dur = re.search(DUR_CORE, rest, re.I)
            money = re.search(MONEY_CORE, rest, re.I)
            value = _clean_value(rest)
            out.append(
                Fact(
                    field="support_tier",
                    label=f"{tier} support tier",
                    clause_type="support",
                    kind="text",
                    value=value,
                    normalized=normalize_value("text", value),
                    evidence=unit.text,
                    page=unit.page,
                    section=unit.section,
                    section_index=unit.section_index,
                    method="structured",
                    confidence=0.95,
                    scenario=_scenario_of(unit),
                    tier=tier,
                    relation="primary",
                )
            )
            if dur:
                dval = _clean_value(dur.group(0))
                out.append(
                    Fact(
                        field="support_response_time",
                        label=f"{tier} response time",
                        clause_type="support",
                        kind="duration",
                        value=dval,
                        normalized=normalize_value("duration", dval),
                        evidence=unit.text,
                        page=unit.page,
                        section=unit.section,
                        section_index=unit.section_index,
                        method="structured",
                        confidence=0.95,
                        scenario=_scenario_of(unit),
                        tier=tier,
                        relation="primary",
                    )
                )
            if money:
                mval = _clean_value(money.group(0))
                out.append(
                    Fact(
                        field="support_monthly_cost",
                        label=f"{tier} monthly cost",
                        clause_type="support",
                        kind="money",
                        value=mval,
                        normalized=normalize_value("money", mval),
                        evidence=unit.text,
                        page=unit.page,
                        section=unit.section,
                        section_index=unit.section_index,
                        method="structured",
                        confidence=0.95,
                        scenario=_scenario_of(unit),
                        tier=tier,
                        relation="primary",
                    )
                )
        # Link tiers as related-to-each-other, not conflicts.
        tiers = [f for f in out if f.field == "support_tier"]
        for f in tiers:
            f.related = [
                {
                    "value": o.value,
                    "page": o.page,
                    "section": o.section,
                    "method": o.method,
                    "evidence": o.evidence[:300],
                    "relation": "different_tier",
                    "tier": o.tier,
                }
                for o in tiers
                if o is not f
            ]
        return out

    def _extract_contacts(self, units: Sequence[Unit]) -> List[Fact]:
        """Each email keeps its role/party — never collapse contacts into one conflicted field."""
        out: List[Fact] = []
        email_re = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
        for unit in units:
            # Contract-style "Notices shall be sent to a@x and b@y" is one address list.
            if re.search(r"notices?\s+shall be sent to", unit.text, re.I):
                continue
            for em in email_re.findall(unit.text):
                role = _role_of(unit.text) or "Contact"
                party = _party_of(unit.text)
                out.append(
                    Fact(
                        field="notice_contact",
                        label=f"{role} email" if role else "Notice email",
                        clause_type="notices",
                        kind="text",
                        value=em,
                        normalized=em.lower(),
                        evidence=unit.text,
                        page=unit.page,
                        section=unit.section,
                        section_index=unit.section_index,
                        method="structured",
                        confidence=0.95,
                        scenario=_scenario_of(unit),
                        party=party,
                        role=role,
                        relation="primary",
                    )
                )
        for f in out:
            f.related = [
                {
                    "value": o.value,
                    "page": o.page,
                    "section": o.section,
                    "method": o.method,
                    "evidence": o.evidence[:300],
                    "relation": "different_party",
                    "role": o.role,
                    "party": o.party,
                }
                for o in out
                if o is not f
            ]
        return out

    # ------------------------------------------------------- LLM discovery
    def discover_with_llm(
        self,
        llm,
        units: Sequence[Unit],
        existing: Sequence[Fact],
        *,
        max_chars: int = 14000,
        max_facts: int = 25,
    ) -> List[Fact]:
        """Ask the LLM for extra facts; keep only those quoting the document verbatim."""
        if not getattr(llm, "available", False) or not units:
            return []
        lines, size = [], 0
        for u in units:
            piece = f"[p{u.page}] {u.text}"
            if size + len(piece) > max_chars:
                break
            lines.append(piece)
            size += len(piece)
        known = {(f.field, f.normalized) for f in existing}
        try:
            data = llm.chat_json(
                [
                    {
                        "role": "system",
                        "content": (
                            "You extract key facts from any document (contract, research paper, "
                            "policy, report). Facts are concrete values: durations, deadlines, "
                            "amounts, percentages, dates, parties, places, metrics, datasets, "
                            "sample sizes, results, obligations. For each fact copy the exact "
                            "sentence from the text as `quote` (verbatim, no edits) and the value "
                            "exactly as written inside that quote. Return JSON only: "
                            '{"facts":[{"field":"snake_case_name","label":"Short label",'
                            '"value":"...","quote":"..."}]}'
                        ),
                    },
                    {"role": "user", "content": "\n".join(lines)},
                ],
                temperature=0.0,
                max_tokens=6000,
            )
        except Exception:
            logger.exception("LLM fact discovery failed")
            return []
        items = data.get("facts") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        out: List[Fact] = []
        for item in items[: max_facts * 2]:
            if not isinstance(item, dict):
                continue
            value = _clean_value(str(item.get("value") or ""))
            quote = str(item.get("quote") or "").strip()
            if not value or not quote:
                continue
            unit = _find_unit_for_quote(units, quote, value)
            if unit is None:
                continue  # hallucinated or paraphrased quote → rejected
            name = re.sub(r"[^a-z0-9_]+", "_", str(item.get("field") or "fact").lower()).strip("_")[:48] or "fact"
            norm = normalize_value("text", value)
            if any(norm == k[1] or (name == k[0]) for k in known):
                continue
            if any(_same_claim(f, unit, value) for f in existing):
                continue
            known.add((name, norm))
            out.append(
                Fact(
                    field=name,
                    label=str(item.get("label") or name.replace("_", " ").title())[:60],
                    clause_type="general",
                    kind="text",
                    value=value,
                    normalized=norm,
                    evidence=unit.text,
                    page=unit.page,
                    section=unit.section,
                    section_index=unit.section_index,
                    method="llm_verified",
                    confidence=0.75,
                )
            )
            if len(out) >= max_facts:
                break
        return out

    # ----------------------------------------------------------------- QA
    @staticmethod
    def lookup(question: str, facts: Sequence[Fact], *, limit: int = 4) -> List[Tuple[Fact, float]]:
        q = _stems(question)
        if not q:
            return []
        scored = []
        for fact in facts:
            spec = SPEC_BY_NAME.get(fact.field)
            hint = f"{fact.label} {fact.field.replace('_', ' ')} {spec.ask if spec else ''}"
            overlap = q & _stems(hint)
            if not overlap:
                continue
            score = len(overlap) / max(2, min(len(q), 6))
            if fact.conflicts:
                score *= 0.9
            scored.append((fact, round(min(1.0, score), 3)))
        scored.sort(key=lambda x: (-x[1], -x[0].confidence))
        return [s for s in scored if s[1] >= 0.34][:limit]


_STOP = {"what", "which", "when", "where", "does", "that", "this", "with", "from", "have",
         "there", "under", "agreement", "contract", "document", "party", "parties", "much",
         "many", "long", "after", "before", "into", "about", "shall", "will", "they", "their"}


def _stems(text: str) -> set:
    return {w[:6] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in _STOP}


def _ref(c: _Cand, *, relation: str = "") -> Dict:
    return {
        "value": c.value,
        "page": c.unit.page,
        "section": c.unit.section,
        "method": c.method,
        "evidence": c.unit.text[:300],
        "relation": relation,
        "scenario": c.scenario,
        "role": c.role,
        "party": c.party,
        "tier": c.tier,
    }


def _same_claim(fact: Fact, unit: Unit, value: str) -> bool:
    if fact.evidence != unit.text:
        return False
    a, b = fact.value.lower(), value.lower()
    if a in b or b in a:
        return True
    nums_a = set(re.findall(r"\d+(?:[.,]\d+)*", fact.normalized + " " + a))
    nums_b = set(re.findall(r"\d+(?:[.,]\d+)*", b))
    return bool(nums_b) and nums_b <= nums_a


def _find_unit_for_quote(units: Sequence[Unit], quote: str, value: str) -> Optional[Unit]:
    norm = lambda s: re.sub(r"[^a-z0-9%]+", " ", s.lower()).strip()
    q = norm(quote)
    v = norm(value)
    if not q or not v or v not in q:
        return None
    for unit in units:
        u = norm(unit.text)
        if q in u or (len(u) > 20 and u in q):
            return unit if v in u else None
    return None


def facts_from_pages(pages: Sequence[PageExtraction]) -> Tuple[List[Fact], List[Unit], List[Section]]:
    units, sections = build_units(pages)
    return FactEngine().extract(units), units, sections


def facts_to_json(facts: Iterable[Fact]) -> List[Dict]:
    return [f.to_dict() for f in facts]


def facts_from_json(items: Iterable[Dict]) -> List[Fact]:
    out = []
    for item in items or []:
        try:
            out.append(Fact(**item))
        except TypeError:
            continue
    return out


__all__ = [
    "FIELD_SPECS",
    "Fact",
    "FactEngine",
    "Section",
    "Unit",
    "build_units",
    "facts_from_pages",
    "facts_from_json",
    "facts_to_json",
    "normalize_value",
    "split_sentences",
]
