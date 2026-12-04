# -*- coding: utf-8 -*-
"""Generate Amrita-format Text Analytics project report for DocIntel."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor, Twips

ROOT = Path(r"E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics")
TEMPLATE = Path(r"C:\Users\Work\Downloads\Template - Report - CSE-AID.docx")
CV_REF = Path(r"E:\Computer Vision Documents\Team 19 Project Report (Amrita Format).docx")
FIGS = ROOT / "results" / "plots" / "report"
MM = FIGS / "mermaid"
STD = FIGS / "standard"
OUT = ROOT / "Team 19 Report.docx"
OUT_FALLBACK = ROOT / "Team 19 Report_v2.docx"
OUT_ARCHIVE = ROOT / "DocIntel_Project_Report_Text_Analytics.docx"

TEAM = [
    ("BL.AI.U4AID24078", "Aejaz Ahmad Ansari"),
    ("BL.AI.U4AID24047", "Mutyala Jahnavi Sai"),
    ("BL.AI.U4AID24083", "Divyesh Shanmugarajah"),
]

TITLE = "Legal Document Clause Extractor and Summarizer (DocIntel)"
COURSE = "TEXT ANALYTICS (23AID472)"


def set_run_font(run, size=12, bold=False, italic=False, name="Times New Roman"):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor(0, 0, 0)


def add_para(
    doc,
    text="",
    *,
    size=12,
    bold=False,
    italic=False,
    align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    space_after=8,
    space_before=0,
    line_spacing=1.5,
    first_line=0.0,
):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.space_before = Pt(space_before)
    pf.line_spacing = line_spacing
    if first_line:
        pf.first_line_indent = Inches(first_line)
    if text:
        run = p.add_run(text)
        set_run_font(run, size=size, bold=bold, italic=italic)
    return p


def add_runs(p, parts):
    """parts: list of (text, bold, italic, size)"""
    for text, bold, italic, size in parts:
        run = p.add_run(text)
        set_run_font(run, size=size, bold=bold, italic=italic)


def chapter_title(doc, chapter_no, title):
    add_para(
        doc,
        f"CHAPTER - {chapter_no}",
        size=16,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_before=12,
        space_after=6,
        line_spacing=1.5,
    )
    add_para(
        doc,
        title,
        size=16,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=18,
        line_spacing=1.5,
    )


def section_heading(doc, text):
    add_para(
        doc,
        text,
        size=13,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        space_before=14,
        space_after=8,
        line_spacing=1.5,
    )


def body(doc, text):
    add_para(doc, text, size=12, first_line=0.3, space_after=8, line_spacing=1.5)


def bullet(doc, text, level=0):
    p = add_para(doc, "", size=12, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=4, line_spacing=1.3)
    p.paragraph_format.left_indent = Inches(0.35 + 0.25 * level)
    p.paragraph_format.first_line_indent = Inches(-0.2)
    run = p.add_run(f"•  {text}")
    set_run_font(run, size=12)


def page_break(doc):
    doc.add_page_break()


def add_table(doc, headers, rows, col_widths=None):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(h)
        set_run_font(run, size=10, bold=True)
    for r_i, row in enumerate(rows):
        for c_i, val in enumerate(row):
            cell = table.rows[r_i + 1].cells[c_i]
            cell.text = ""
            p = cell.paragraphs[0]
            run = p.add_run(str(val))
            set_run_font(run, size=10)
    if col_widths:
        for row in table.rows:
            for i, w in enumerate(col_widths):
                row.cells[i].width = Inches(w)
    add_para(doc, "", space_after=6)
    return table


def caption(doc, text):
    add_para(
        doc,
        text,
        size=10,
        italic=True,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_before=2,
        space_after=8,
        line_spacing=1.1,
    )


def add_figure(doc, path: Path, caption_text: str, width=4.85):
    if not path.exists():
        body(doc, f"[Figure missing: {path.name}]")
        caption(doc, caption_text)
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run()
    run.add_picture(str(path), width=Inches(width))
    caption(doc, caption_text)


def set_header(section, text):
    header = section.header
    header.is_linked_to_previous = False
    p = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run(text)
    set_run_font(run, size=9, italic=True)


def copy_section_page_setup(dst_section, src_section):
    dst_section.page_width = src_section.page_width
    dst_section.page_height = src_section.page_height
    dst_section.left_margin = src_section.left_margin
    dst_section.right_margin = src_section.right_margin
    dst_section.top_margin = src_section.top_margin
    dst_section.bottom_margin = src_section.bottom_margin
    dst_section.header_distance = src_section.header_distance
    dst_section.footer_distance = src_section.footer_distance


def build():
    tmpl = Document(str(TEMPLATE))
    doc = Document()

    # Match template page setup
    copy_section_page_setup(doc.sections[0], tmpl.sections[0])

    # Normal style defaults
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(12)
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")

    # ---------- TITLE PAGE ----------
    for _ in range(2):
        add_para(doc, "", space_after=0, line_spacing=1.0)

    add_para(
        doc,
        TITLE,
        size=16,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=18,
        line_spacing=1.3,
    )
    add_para(
        doc,
        "A PROJECT REPORT",
        size=14,
        bold=False,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=12,
    )
    add_para(
        doc,
        "Submitted by",
        size=14,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=10,
    )

    # Team table (as in CV report)
    team_table = doc.add_table(rows=3, cols=2)
    for i, (roll, name) in enumerate(TEAM):
        team_table.rows[i].cells[0].text = ""
        team_table.rows[i].cells[1].text = ""
        p0 = team_table.rows[i].cells[0].paragraphs[0]
        p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r0 = p0.add_run(roll)
        set_run_font(r0, size=12, bold=False)
        p1 = team_table.rows[i].cells[1].paragraphs[0]
        p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r1 = p1.add_run(name)
        set_run_font(r1, size=12, bold=False)
    # remove borders
    tbl = team_table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement("w:tblPr")
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblPr.append(borders)

    add_para(doc, "", space_after=8)
    add_para(
        doc,
        "in partial fulfillment of the academic requirements for the V Semester course",
        size=12,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=8,
        line_spacing=1.3,
    )
    add_para(
        doc,
        COURSE,
        size=14,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=14,
    )
    add_para(doc, "BACHELOR OF TECHNOLOGY", size=13, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    add_para(doc, "IN", size=12, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    add_para(
        doc,
        "ARTIFICIAL INTELLIGENCE AND DATA SCIENCE",
        size=13,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=28,
    )
    add_para(
        doc,
        "AMRITA SCHOOL OF ARTIFICIAL INTELLIGENCE, BENGALURU",
        size=12,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=2,
    )
    add_para(
        doc,
        "AMRITA VISHWA VIDYAPEETHAM",
        size=12,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=2,
    )
    add_para(
        doc,
        "BENGALURU 560035",
        size=12,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=10,
    )
    add_para(
        doc,
        "DECEMBER 2026",
        size=12,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=0,
    )

    # ---------- ABSTRACT ----------
    page_break(doc)
    set_header(doc.sections[0], "Dept. of AI, Bengaluru  |  23AID472 Text Analytics  |  Team 19")
    add_para(doc, "ABSTRACT", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=14)

    abstract = (
        "Manual review of commercial contracts remains time-consuming because critical "
        "provisions—such as termination, limitation of liability, and confidentiality—are "
        "embedded in long, semi-structured documents written in specialised legal language. "
        "Existing academic benchmarks advance clause span detection and provision "
        "classification, yet few end-to-end systems jointly deliver hierarchical indexing, "
        "evidence-linked structured facts, faithfulness-checked plain-language summaries, and "
        "citation-grounded question answering in a single operable pipeline. This paper "
        "presents DocIntel, a document-intelligence architecture for contract text analytics. "
        "Uploaded PDF, DOCX, TXT, and image documents are processed through hybrid "
        "native/OCR extraction, parent–child hierarchical chunking, multi-label clause "
        "classification, sentence-scoped verified fact extraction, optional verified "
        "plain-language rewriting, and an agentic retrieval-augmented generation (RAG) loop "
        "that plans, retrieves, reflects, answers, and self-verifies before citing page-level "
        "sources or abstaining under weak evidence. On the Contract Understanding Atticus "
        "Dataset (CUAD) v1, a high-recall keyword baseline attains micro-F1 of 0.743, while an "
        "optimised TF–IDF multi-label classifier reaches out-of-fold micro-F1 of 0.914 on a "
        "core suite (governing law, intellectual property, liability) and 0.808 on a broader "
        "seven-label suite. An upstream end-to-end ingest evaluation mirroring the deployed "
        "workstation yields clause micro-F1 of 0.697 at 99.8% ingest success. Controlled fact "
        "fixtures achieve 100% field accuracy, and a strict checklist covering required "
        "clauses, summaries, and cited QA probes passes in full. The results indicate that "
        "integrating verified facts with reflective RAG improves usable contract "
        "understanding beyond classification scores alone, while remaining suitable for "
        "study and review rather than legal advice."
    )
    body(doc, abstract)
    add_para(doc, "", space_after=8)
    p = add_para(doc, "", align=WD_ALIGN_PARAGRAPH.LEFT, space_after=4)
    add_runs(p, [("Index Terms—", True, False, 12), (
        "Legal text analytics, contract understanding, clause classification, CUAD, "
        "hierarchical chunking, verified information extraction, retrieval-augmented "
        "generation, grounded question answering, plain-language summarization.",
        False, False, 12,
    )])

    # ---------- TOC ----------
    page_break(doc)
    add_para(doc, "TABLE OF CONTENTS", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=16)

    toc = [
        ("ABSTRACT", "i"),
        ("LIST OF FIGURES", "ii"),
        ("LIST OF TABLES", "iii"),
        ("CHAPTER 1 - INTRODUCTION", "1"),
        ("1.1 Problem background", "1"),
        ("1.2 Motivation", "2"),
        ("1.3 Objectives", "3"),
        ("1.4 Scope and limitations", "3"),
        ("1.5 Organisation of the report", "4"),
        ("CHAPTER 2 - LITERATURE REVIEW", "5"),
        ("2.1 Survey methodology", "5"),
        ("2.2 Contract understanding benchmarks", "5"),
        ("2.3 Clause classification and information extraction", "6"),
        ("2.4 Hierarchical chunking for long documents", "7"),
        ("2.5 Summarisation and plain-language rewriting", "8"),
        ("2.6 Retrieval-augmented and agentic grounded QA", "8"),
        ("2.7 Research gaps and our position", "10"),
        ("CHAPTER 3 - PROPOSED METHODOLOGY", "9"),
        ("3.1 System overview", "9"),
        ("3.2 Document extraction and OCR", "10"),
        ("3.3 Hierarchical chunking", "11"),
        ("3.4 Clause classification", "12"),
        ("3.5 Verified fact engine", "13"),
        ("3.6 Summarisation and PDF export", "14"),
        ("3.7 Grounded question answering", "14"),
        ("3.8 Storage backends", "15"),
        ("3.9 External services", "16"),
        ("3.10 Frontend workstation", "16"),
        ("3.11 Software requirements", "17"),
        ("3.12 Hardware requirements", "18"),
        ("CHAPTER 4 - RESULTS AND DISCUSSION", "19"),
        ("4.1 High-level design and UI snapshot", "19"),
        ("4.2 Low-level design", "20"),
        ("4.3 Baseline CUAD evaluation", "21"),
        ("4.4 Optimised classifier evaluation", "22"),
        ("4.5 Threshold behaviour (ROC and PR)", "23"),
        ("4.6 Support imbalance and error structure", "24"),
        ("4.7 Upstream pipeline and fixture checks", "25"),
        ("4.8 Demonstration system", "26"),
        ("CHAPTER 5 - CONCLUSION", "27"),
        ("5.1 Summary of findings", "27"),
        ("5.2 Contributions", "28"),
        ("5.3 Future work", "28"),
        ("REFERENCES", "29"),
        ("APPENDIX A - Sample API usage", "31"),
        ("APPENDIX B - How to run the workstation", "32"),
    ]
    for title, page in toc:
        p = add_para(doc, "", align=WD_ALIGN_PARAGRAPH.LEFT, space_after=3, line_spacing=1.15)
        indent = 0.0
        if title[0].isdigit() and "." in title[:4]:
            indent = 0.25
        p.paragraph_format.left_indent = Inches(indent)
        # tab with dots
        p.paragraph_format.tab_stops.add_tab_stop(Inches(5.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        run = p.add_run(f"{title}\t{page}")
        set_run_font(run, size=11, bold=title.startswith("CHAPTER") or title in {"ABSTRACT", "REFERENCES", "LIST OF FIGURES", "LIST OF TABLES"} or title.startswith("APPENDIX"))

    # ---------- LIST OF FIGURES ----------
    page_break(doc)
    add_para(doc, "LIST OF FIGURES", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=14)
    figures_list = [
        ("Figure 3.1", "High-level system architecture"),
        ("Figure 3.2", "Ask / agentic RAG flow"),
        ("Figure 3.3", "Storage backends"),
        ("Figure 3.4", "External services"),
        ("Figure 3.5", "Frontend flow"),
        ("Figure 3.6", "Supabase / Postgres data model schema"),
        ("Figure 4.1", "DocIntel workstation homepage snapshot"),
        ("Figure 4.2", "Baseline CUAD Precision / Recall / F1 by label"),
        ("Figure 4.3", "Binary confusion matrices for Termination and Liability"),
        ("Figure 4.4", "Baseline vs optimised OOF F1 comparison"),
        ("Figure 4.5", "ROC curves for Termination and Liability"),
        ("Figure 4.6", "Precision–Recall curves for Termination and Liability"),
        ("Figure 4.7", "CUAD label support / class imbalance"),
        ("Figure 4.8", "Confusion counts heatmap (TN / FP / FN / TP)"),
    ]
    for code, name in figures_list:
        p = add_para(doc, f"{code}  {name}", size=11, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=3, line_spacing=1.15)

    # ---------- LIST OF TABLES ----------
    page_break(doc)
    add_para(doc, "LIST OF TABLES", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=14)
    tables_list = [
        ("Table 2.1", "Literature themes mapped to DocIntel modules"),
        ("Table 2.2", "Related systems versus DocIntel capabilities"),
        ("Table 2.3", "Research gaps and DocIntel responses"),
        ("Table 3.1", "Primary clause labels used in the portfolio taxonomy"),
        ("Table 3.2", "Software stack"),
        ("Table 3.3", "Hardware used during development and evaluation"),
        ("Table 4.1", "Baseline CUAD per-label scores"),
        ("Table 4.2", "Optimised core-suite out-of-fold scores"),
        ("Table 4.3", "Upstream end-to-end clause detection headline"),
        ("Table 4.4", "Strict checklist and fact-fixture outcomes"),
        ("Table 4.5", "API endpoints exposed by the workstation"),
    ]
    for code, name in tables_list:
        add_para(doc, f"{code}  {name}", size=11, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=3, line_spacing=1.15)

    # ===================== CHAPTER 1 =====================
    page_break(doc)
    chapter_title(doc, 1, "INTRODUCTION")

    section_heading(doc, "1.1 Problem background")
    body(
        doc,
        "Legal documents are a familiar example of semi-structured text. They have headings, "
        "numbered clauses, defined terms, and repeated boilerplate, yet the phrasing of any one "
        "obligation can wander across half a page. People who are not lawyers still meet these "
        "documents every semester: internship offers, NDAs for project work, vendor agreements "
        "for college events, and sample contracts in Text Analytics assignments. Reading them "
        "line by line is slow. Searching with Ctrl+F helps only when you already know the exact "
        "phrase the drafter used. Benchmarks such as CUAD show that even expert annotators "
        "treat clause review as a careful span-finding problem rather than skimming [1].",
    )
    body(
        doc,
        "The course problem statement asks for a system that extracts key clauses such as "
        "termination, liability, and confidentiality, then produces plain-language summaries "
        "useful for a legal-tech style portfolio. Contracts are the concrete case. The same "
        "idea applies to research papers (extract method, dataset, and result blocks), policy "
        "manuals, or any document family where sections recur and a reader wants structured "
        "answers instead of a wall of text.",
    )
    body(
        doc,
        "Existing commercial tools exist, but a course project cannot simply wrap a black-box "
        "SaaS API and call it done. We needed something we could run locally, explain in a viva, "
        "and evaluate on a public benchmark. That pushed us toward an open stack: hybrid "
        "extraction, classical plus learned clause labels, a fact layer that keeps numbers "
        "attached to evidence sentences, and a question-answering path that cites pages.",
    )

    section_heading(doc, "1.2 Motivation")
    body(
        doc,
        "Three observations shaped the design. First, summarising an entire contract into one "
        "paragraph usually drops the numbers that matter: notice periods, cure windows, liability "
        "caps, confidentiality durations. Second, classification alone is not enough for a "
        "reviewer. Knowing that a chunk is 'termination' still leaves the reader staring at "
        "legal English. Third, LLM answers without retrieval tend to invent tidy clauses that "
        "were never in the file. For academic honesty and for user trust, the system should "
        "prefer abstention over fabrication.",
    )
    body(
        doc,
        "We also wanted the interface to feel like a case file rather than a chatbot toy. Upload "
        "a document, watch it become ready, open a clause schedule in plain English, ask a "
        "specific question in a side rail, and download a branded PDF report. That workflow "
        "matches how we actually reviewed documents while building the project.",
    )

    section_heading(doc, "1.3 Objectives")
    body(doc, "The project objectives were stated as follows.")
    bullet(doc, "Build an ingest pipeline for PDF, DOCX, TXT, and image uploads with native text extraction and OCR fallback.")
    bullet(doc, "Segment documents into hierarchical chunks that preserve section titles where possible.")
    bullet(doc, "Classify chunks into clause types with emphasis on termination, liability, and confidentiality, plus a wider portfolio taxonomy.")
    bullet(doc, "Extract sentence-scoped verified facts (notice periods, caps, dates, parties) with evidence spans.")
    bullet(doc, "Generate plain-language clause summaries and allow the reader to expand the original excerpt.")
    bullet(doc, "Answer document-grounded questions with source chunks and page references; abstain when evidence is weak.")
    bullet(doc, "Export an official PDF summary and evaluate clause detection on CUAD plus fixture-based fact and QA checks.")

    section_heading(doc, "1.4 Scope and limitations")
    body(
        doc,
        "DocIntel analyses documents offline after upload. It does not give legal advice, does "
        "not replace a solicitor, and does not claim courtroom-grade clause interpretation. "
        "Multi-tenant authentication, billing, and enterprise redaction workflows are out of "
        "scope. OCR quality depends on scan quality and on whether Sarvam or Tesseract is "
        "configured. Vector search quality depends on the embedding provider; changing embedding "
        "dimension requires re-ingest. Some CUAD labels (for example warranty duration answers) "
        "remain hard for soft span matching even when the surrounding clause type is detected.",
    )
    body(
        doc,
        "The UI is a static HTML/CSS/JS workstation served by the same FastAPI process. There is "
        "no separate SPA build. Optional LLM features (agentic RAG, plain-summary rewrites, fact "
        "discovery) degrade to deterministic paths when keys are missing, which is useful for "
        "demos but changes answer style.",
    )

    section_heading(doc, "1.5 Organisation of the report")
    body(
        doc,
        "Chapter 2 is a structured literature survey covering contract benchmarks (CUAD, "
        "LEDGAR, ContractNLI, LexGLUE), clause classification and information extraction, "
        "hierarchical chunking, plain-language summarisation, and retrieval-augmented / "
        "agentic grounded question answering, ending with an explicit gap analysis against "
        "DocIntel. Chapter 3 describes the proposed methodology with the high-level "
        "architecture figure plus ARCHITECTURE.md diagrams (ask flow, storage, external "
        "services, frontend), plus software and hardware requirements. Chapter 4 presents "
        "the UI snapshot, design discussion, and standard CUAD / upstream / fact evaluation "
        "charts. Chapter 5 concludes and lists future work. Appendices cover API samples and "
        "run instructions. Open-access PDFs for the surveyed papers are archived under "
        "docs/literature/pdfs/ in the project repository.",
    )

    # ===================== CHAPTER 2 =====================
    page_break(doc)
    chapter_title(doc, 2, "LITERATURE REVIEW")

    body(
        doc,
        "This chapter surveys research that is closest to DocIntel: legal contract "
        "understanding, clause and provision classification, evidence-grounded information "
        "extraction, hierarchical document chunking, plain-language summarisation, and "
        "retrieval-augmented / agentic question answering. The goal is not an encyclopaedia of "
        "all Legal NLP, but a focused comparison that justifies design choices in Chapters 3 "
        "and 4. Companion open-access PDFs are stored under docs/literature/pdfs/.",
    )

    section_heading(doc, "2.1 Survey methodology")
    body(
        doc,
        "We included English-language peer-reviewed papers and widely cited preprints that "
        "(i) operate on contracts or closely related legal documents, or (ii) introduce RAG / "
        "groundedness methods that DocIntel reuses. Pure statutory case-law reasoning without "
        "a document-ingest angle was de-emphasised. Sources spanned arXiv, ACL Anthology, "
        "NeurIPS Datasets and Benchmarks, and Artificial Intelligence and Law. Coverage "
        "combines foundational datasets from 2017–2021 with reflective and agentic RAG work "
        "from 2024–2026. Table 2.1 maps DocIntel modules to the literature themes used below.",
    )
    add_para(
        doc,
        "Table 2.1 Literature themes mapped to DocIntel modules",
        size=11,
        bold=True,
        italic=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=6,
    )
    add_table(
        doc,
        ["DocIntel module", "Literature theme", "Key citations"],
        [
            ["Clause classification", "LCC / CUAD / LEDGAR / CLAUDETTE", "[1], [7], [8], [10]"],
            ["Fact / span extraction", "Contract IE, ContractNLI evidence", "[9], [11], [12]"],
            ["Hierarchical chunking", "Parent–child / multi-scale RAG", "[19], [20], [21]"],
            ["Grounded / agentic QA", "RAG, Self-RAG, CRAG, legal agents", "[5], [15]–[18], [22], [23]"],
            ["Plain summaries / PDF", "Plain-English & legal summarisation", "[4], [13], [14], [24]"],
        ],
        col_widths=[1.6, 2.0, 1.6],
    )

    section_heading(doc, "2.2 Contract understanding benchmarks")
    body(
        doc,
        "Hendrycks et al. introduced CUAD (Contract Understanding Atticus Dataset): 510 "
        "commercial contracts with more than 13,000 expert annotations across 41 clause "
        "categories such as termination, governing law, and anti-assignment [1], [25]. The "
        "task is to highlight spans that lawyers should review. Transformer baselines show "
        "nascent but incomplete performance, which makes CUAD a demanding and public "
        "scoreboard for student systems. DocIntel uses CUAD both as an evaluation corpus and "
        "as inspiration for its portfolio clause taxonomy.",
    )
    body(
        doc,
        "LEDGAR established large-scale multi-label classification of contract provisions "
        "scraped from SEC EDGAR filings [7]. LexGLUE later packaged LEDGAR with other English "
        "legal NLU tasks into a standardised benchmark and showed that legal-domain encoders "
        "often outperform generic ones [8]. ContractNLI reframed review as document-level "
        "natural language inference over fixed hypotheses on 607 NDAs, requiring both a "
        "three-way label (Entailment / Contradiction / NotMentioned) and evidence spans [12]. "
        "NotMentioned is conceptually close to DocIntel's abstention when a fact is absent. "
        "Together, CUAD, LEDGAR, LexGLUE, and ContractNLI show that modern contract NLP is "
        "measured by span quality, multi-label topic accuracy, and evidence-linked decisions—"
        "not by fluent chat alone.",
    )

    section_heading(doc, "2.3 Clause classification and information extraction")
    body(
        doc,
        "Classical clause typing combines pattern lexicons with bag-of-words or TF-IDF "
        "classifiers. Linear models in scikit-learn remain competitive when legal vocabulary "
        "is stable and labelled data is moderate [2]. Chalkidis et al. showed that BiLSTM "
        "(optionally with CRF) outperforms earlier sliding-window extractors for contract "
        "elements such as parties, dates, and governing law [9], and that hierarchical "
        "BiLSTMs with self-attention improve obligation and prohibition sentence "
        "classification by using discourse beyond a single sentence [11]. LEGAL-BERT "
        "further demonstrated the value of in-domain pretraining for legal classification "
        "[3]. CLAUDETTE treated unfair Terms-of-Service clauses as sentence classification "
        "and reached roughly 81% F1 with an ensemble, proving early production-oriented "
        "clause risk detectors [10].",
    )
    body(
        doc,
        "A 2025 survey of Legal Contract Classification (LCC) organises seven classification "
        "task types, fourteen English contract datasets, and a methodology taxonomy from "
        "traditional ML through deep learning to Transformers [26]. Empirically, McCarroll "
        "et al. found that SVM and XGBoost can still beat LSTM on a small, imbalanced NDA "
        "clause set even with pretrained embeddings [27]. That result supports DocIntel's "
        "hybrid stance: a high-recall keyword router plus a trained TF-IDF multi-label head "
        "for calibrated CUAD-mapped scores, with optional LLM enrichment rather than an "
        "LLM-only classifier. Multi-label settings matter because one paragraph may mix "
        "termination with confidentiality survival; hierarchical section titles help "
        "disambiguate such cases [7], [11].",
    )
    body(
        doc,
        "Beyond classification, sequence-to-sequence information extraction for legal and "
        "registration documents can emit structured fields and align them to sentence IDs so "
        "outputs remain auditable [28]. DocIntel's verified fact engine follows the same "
        "provenance intuition: every numeric or structured value (notice period, cap, date, "
        "party) should carry a sentence-scoped evidence span that the UI, Q&A tool, and PDF "
        "exporter can reuse.",
    )

    section_heading(doc, "2.4 Hierarchical chunking for long documents")
    body(
        doc,
        "Long contracts break flat sliding-window RAG. Recent work converges on multi-scale "
        "indexing: retrieve fine child chunks for precision, then expand to parent contexts "
        "for coherent generation. HiChunk argues that chunk quality is under-evaluated in "
        "standard RAG benchmarks and proposes multi-level structuring with Auto-Merge upward "
        "aggregation [19]. MacRAG compresses, slices, and scale-ups context by mapping "
        "retrieved slices to parent chunks and re-ranking [20]. Hierarchical Re-ranker "
        "Retriever (HRR) similarly pairs sentence- or mid-size children with larger parents "
        "[21]. DocIntel adopts parent/child hierarchical chunking with section titles "
        "preserved: children are embedded and classified; parents remain available for "
        "future dual-level search. This is a deliberate alignment with the emerging "
        "long-document RAG consensus rather than an ad-hoc window size.",
    )

    section_heading(doc, "2.5 Summarisation and plain-language rewriting")
    body(
        doc,
        "Manor and Li defined plain-English summarisation of unilateral contracts and showed "
        "that unsupervised extractive methods fail when the task needs abstraction, "
        "compression, and style transfer [13]. ContraSum produces party-specific extractive "
        "summaries of obligations, entitlements, and prohibitions using expert pairwise "
        "importance comparisons [14]. Broader legal summarisation surveys catalogue "
        "extractive, abstractive, and hybrid transformer-era methods and stress evaluation "
        "difficulty [24]. Across this line of work, the recurring failure mode is factual "
        "drift: changing 'thirty (30) days' into 'two weeks' or dropping carve-outs from a "
        "liability cap. Faithfulness studies in abstractive summarisation argue for checking "
        "generated prose against source spans before display [4]. DocIntel therefore leads "
        "with deterministic templates, treats LLM plain summaries as optional, and keeps "
        "rewrites only after verification against the excerpt and extracted facts.",
    )

    section_heading(doc, "2.6 Retrieval-augmented and agentic grounded QA")
    body(
        doc,
        "Lewis et al. established retrieval-augmented generation (RAG): a neural retriever "
        "supplies non-parametric memory to a seq2seq generator for knowledge-intensive NLP "
        "[5]. For contracts, hybrid dense-plus-keyword retrieval is especially useful because "
        "exact phrases such as 'Limitation of Liability' are strong lexical signals. Self-RAG "
        "trains a language model to retrieve on demand and emit reflection tokens that "
        "critique relevance, support, and utility, improving factuality and citation quality "
        "versus naïve RAG [15]. Corrective RAG (CRAG) adds a retrieval evaluator that "
        "triggers Correct / Incorrect / Ambiguous actions, refining or discarding passages "
        "before generation [16].",
    )
    body(
        doc,
        "Legal-specific systems push the same ideas further. Legal-DC / LegRAG couples "
        "clause-aware indexing with generate–verify–re-retrieve self-reflection on a "
        "dedicated legal-document QA benchmark [17]. L-MARS shows that multi-turn judge "
        "loops improve citation faithfulness more than raw answer accuracy and introduces "
        "repairs for unreachable citations [18]. Legal-R1 decomposes evidence seeking into "
        "Lawyer / Assistant / Judge agents for authority-aware retrieval [22]. GANDR and "
        "CiteGuard-RAG argue that whole-answer scores hide fabricated or loosely matched "
        "citations and that per-claim validation is required for verifiable legal answers "
        "[23], [29]. DocIntel's default AGENTIC_RAG path—plan, retrieve, reflect, answer, "
        "self-verify, with a verified-fact tool and one retry—is deliberately patterned "
        "after this reflective lineage, while still falling back to retrieve-and-generate or "
        "extractive answers when an LLM key is missing.",
    )

    section_heading(doc, "2.7 Research gaps and our position")
    body(
        doc,
        "Table 2.2 contrasts representative prior work with DocIntel. Benchmark papers excel "
        "at one task (span extraction, provision topics, or NLI) but rarely ship an operable "
        "ingest–ask–export workstation. General RAG papers improve grounding but do not "
        "model contract clause cards or reusable structured facts. Few student demos expose "
        "a fact layer shared by the UI and a branded PDF report. Table 2.3 turns those "
        "observations into the gaps we scoped against.",
    )
    add_para(
        doc,
        "Table 2.2 Related systems versus DocIntel capabilities",
        size=11,
        bold=True,
        italic=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=6,
    )
    add_table(
        doc,
        ["System / line of work", "Clauses", "Facts", "Hierarchy", "Grounded QA", "Report UI"],
        [
            ["CUAD baselines [1]", "Yes", "No", "No", "No", "No"],
            ["LEDGAR classifiers [7]", "Yes", "No", "No", "No", "No"],
            ["ContractNLI [12]", "Via hyp.", "Evidence", "Segm.", "NLI", "No"],
            ["Classic RAG [5]", "No", "No", "Flat", "Yes", "No"],
            ["Self-RAG / CRAG [15],[16]", "No", "No", "Varies", "Yes+verify", "No"],
            ["Legal-DC / LegRAG [17]", "Clause idx", "Refs", "Clause", "Yes+verify", "Research"],
            ["DocIntel (this work)", "Yes", "Verified", "Parent/child", "Agentic", "PDF+UI"],
        ],
        col_widths=[1.55, 0.7, 0.75, 0.85, 0.95, 0.7],
    )
    add_para(
        doc,
        "Table 2.3 Research gaps and DocIntel responses",
        size=11,
        bold=True,
        italic=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=6,
    )
    add_table(
        doc,
        ["Gap in existing demos / papers", "What we needed", "What DocIntel does"],
        [
            [
                "Clause labels without readable summaries [13],[14]",
                "Plain English first, original on demand",
                "Templates + verified LLM rewrite option",
            ],
            [
                "Chat answers without citations [5],[18],[23]",
                "Page-grounded Q&A with abstention",
                "Hybrid retrieval + agentic verify loop",
            ],
            [
                "Numbers lost in free-text summaries [4],[28]",
                "Reusable structured facts with evidence",
                "Sentence-scoped verified fact engine",
            ],
            [
                "Flat chunks on long contracts [19]–[21]",
                "Section-aware hierarchical indexing",
                "Parent/child windows + section titles",
            ],
            [
                "Contracts only as a one-off script [1],[7]",
                "Reusable ingest for semi-structured docs",
                "Modular extract–chunk–classify–ask–PDF path",
            ],
        ],
        col_widths=[1.85, 1.55, 1.8],
    )
    body(
        doc,
        "In short, the literature validates DocIntel's stack: CUAD-style clause evaluation "
        "[1], classical-plus-neural classification pragmatism [2], [9], [27], hierarchical "
        "chunking [19]–[21], faithfulness-checked plain language [4], [13], and reflective "
        "RAG [15]–[18]. Our contribution is the integrated workstation that reuses those "
        "ideas end to end for the Text Analytics brief, without claiming to be a production "
        "legal platform or legal advice.",
    )

    # ===================== CHAPTER 3 =====================
    page_break(doc)
    chapter_title(doc, 3, "PROPOSED METHODOLOGY")

    section_heading(doc, "3.1 System overview")
    body(
        doc,
        "DocIntel is a single FastAPI process that serves both the JSON API and the static "
        "workstation. The orchestrator is DocumentPipeline in backend/app/services/pipeline.py. "
        "Routers stay thin: they validate uploads or ask payloads, then call the pipeline. "
        "Ingest, clause report, ask, and PDF export share that one orchestrator so fact "
        "payloads do not drift between views. Preferred demo path uses Supabase/pgvector, "
        "Titan or equivalent embeddings, and an OpenAI-compatible LLM, with graceful "
        "fallbacks when a dependency is missing.",
    )
    body(
        doc,
        "Figure 3.1 is the high-level system architecture used in this report. The frontend and "
        "FastAPI DocumentPipeline sit at the top. A request-path branch splits ingest "
        "(extract, chunk, embed, classify, facts) from ask (retrieve, qa, LLM). Both paths "
        "meet at Persist and Export, which writes to Postgres/pgvector or SQLite, stores files "
        "under uploads/, and calls cloud services for LLM, Titan embeddings, and OCR.",
    )
    add_figure(
        doc,
        FIGS / "01_system_overview_clean.png",
        "Figure 3.1 High-level system architecture",
        width=4.2,
    )

    section_heading(doc, "3.2 Document extraction and OCR")
    body(
        doc,
        "Uploads land under UPLOAD_DIR/{document_id}/. Hybrid extraction prefers native PDF or "
        "DOCX text when a page has enough characters. Sparse or image-only pages route to Sarvam "
        "Document AI when a key is present, otherwise to local Tesseract. Language hints "
        "(for example en-IN, hi-IN) travel with the OCR call. Each page record stores the "
        "extraction method and a rough quality signal so later debugging can explain why a scan "
        "looked empty in the UI. Failures mark the document failed with an error string rather "
        "than leaving a silent half-index.",
    )

    section_heading(doc, "3.3 Hierarchical chunking")
    body(
        doc,
        "Flat sliding windows lose heading context. Following the parent–child / multi-scale "
        "RAG literature [19]–[21], we build hierarchical parent/child chunks: parents hold "
        "broader section windows; children are the units embedded for retrieval. Structural "
        "heuristics look for numbered headings and all-caps titles common in contracts. "
        "Optional LLM-assisted boundary detection exists but stays off by default to keep "
        "ingest deterministic and cheap for CUAD sweeps.",
    )
    body(
        doc,
        "Children carry clause labels and embeddings. Parents are reserved for future dual-level "
        "search. Preprocessing cleans soft hyphens and repeated whitespace before windows are "
        "cut so TF-IDF and embeddings see cleaner tokens.",
    )

    section_heading(doc, "3.4 Clause classification")
    body(
        doc,
        "The professor brief requires termination, liability, and confidentiality. The portfolio "
        "taxonomy expands to labels such as payment, intellectual property, indemnification, "
        "governing law, renewal, and warranty. Table 3.1 lists the primary labels. Classification "
        "is multi-label: a chunk may receive more than one tag with confidence scores.",
    )
    add_para(doc, "Table 3.1 Primary clause labels used in the portfolio taxonomy", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Label", "Typical cues", "Course focus"],
        [
            ["termination", "terminate, cure, without cause, notice", "Yes"],
            ["liability", "limitation of liability, consequential, cap", "Yes"],
            ["confidentiality", "confidential, non-disclosure, trade secret", "Yes"],
            ["payment", "invoice, fee, overdue, milestone", "Portfolio"],
            ["intellectual_property", "license, ownership, work product", "Portfolio"],
            ["indemnification", "indemnify, hold harmless", "Portfolio"],
            ["governing_law", "governed by, laws of", "Eval / CUAD"],
            ["renewal / warranty", "renewal term, warranty duration", "Eval / CUAD"],
        ],
    )
    body(
        doc,
        "Implementation combines a keyword multi-label router with an optional TF-IDF model "
        "(logistic regression / linear SVM / multinomial NB pipelines in "
        "clause_classifier.py and train_clause_classifier.py). Keywords keep recall high on "
        "obvious language. The trained head improves precision on CUAD-mapped categories after "
        "threshold tuning. Section-scoped routing reduces false hits from incidental word use "
        "outside the relevant heading.",
    )

    section_heading(doc, "3.5 Verified fact engine")
    body(
        doc,
        "Facts are field-value pairs with evidence, in the spirit of provenance-aware legal IE "
        "[12], [28]. Examples include termination_notice = 30 calendar days, liability cap = "
        "fees paid in the prior 12 months, confidentiality duration = 5 years. Extraction runs "
        "at sentence or unit scope, normalises values, and records corroboration when multiple "
        "units agree. Optional LLM discovery (FACT_LLM_DISCOVERY) proposes additional fields "
        "in parallel; accepted proposals still need evidence text.",
    )
    body(
        doc,
        "The fact layer feeds three consumers: the Overview tab, the clause report cards, and "
        "the PDF exporter. Q&A can call a fact-lookup tool inside the agentic loop so that a "
        "question about notice period does not depend only on vector neighbours that happened "
        "to mention 'terminate'.",
    )

    section_heading(doc, "3.6 Summarisation and PDF export")
    body(
        doc,
        "Each detected clause type receives a plain-language summary, addressing the "
        "plain-English contract summarisation problem [13], [14]. Deterministic templates "
        "stitch extracted fields into short sentences. When LLM_PLAIN_SUMMARIES is enabled, a "
        "rewrite is generated and passed through verify_summary against the original excerpt "
        "and facts, following faithfulness guidance [4]; failed rewrites are discarded. The UI "
        "shows plain text first and expands the original excerpt on toggle so reviewers can "
        "audit the model.",
    )
    body(
        doc,
        "GET /documents/{id}/report.pdf calls export_report_pdf, re-analyses or reuses "
        "DocumentAnalysis, then renders an A4 ReportLab file (letterhead, overview, top facts, "
        "plain-English clause schedule). The document must be in ready status or the API returns "
        "409.",
    )

    section_heading(doc, "3.7 Grounded question answering")
    body(
        doc,
        "POST /ask accepts document_id, question, and optional top_k. Building on classical RAG "
        "[5] and reflective / corrective variants [15], [16], AGENTIC_RAG plans sub-questions, "
        "retrieves with hybrid search, may call the verified-fact tool, synthesises an answer, "
        "and self-verifies groundedness in the spirit of Legal-DC / L-MARS-style loops "
        "[17], [18]. One retry is allowed when verification fails; the system can abstain when "
        "evidence is weak, echoing ContractNLI's NotMentioned regime [12]. Without an LLM, "
        "the path degrades to retrieval plus extractive or template answers. Responses include "
        "sources, page ranges, optional agent_trace, and by default the clause/fact payload "
        "(include_clause_report=true). Figure 3.2 shows the ask path from ARCHITECTURE.md.",
    )
    add_figure(
        doc,
        MM / "03_ask_flow.png",
        "Figure 3.2 Ask / agentic RAG flow",
        width=4.9,
    )

    section_heading(doc, "3.8 Storage backends")
    body(
        doc,
        "Figure 3.3 is the storage-backends diagram from ARCHITECTURE.md. Settings.DATABASE_URL "
        "decides the path. If a Postgres URL is set, DocumentRepository talks to Supabase / "
        "Postgres with pgvector and pg_trgm. If not, the same repository falls back to local "
        "SQLite for demos. Postgres needs schema.sql applied once. SQLite is fine for a viva "
        "laptop without cloud credentials, but vector search quality and scale are limited. "
        "Changing embedding dimension requires a matching column and a re-ingest.",
    )
    add_figure(
        doc,
        MM / "06_storage_backends.png",
        "Figure 3.3 Storage backends",
        width=4.4,
    )
    body(
        doc,
        "Figure 3.6 shows the live public schema used in Supabase: documents, document_pages, "
        "document_sections, and document_chunks (with embedding + tsv for hybrid search).",
    )
    add_figure(
        doc,
        FIGS / "supabase_schema.png",
        "Figure 3.6 Supabase / Postgres data model schema",
        width=4.9,
    )

    section_heading(doc, "3.9 External services")
    body(
        doc,
        "Figure 3.4 is the external-services diagram from ARCHITECTURE.md. DocIntel calls an "
        "OpenAI-compatible LLM (default gpt-5.4-mini class), an embedding provider (Titan V2 / "
        "OpenAI / hash), Sarvam Document AI for Indic and English OCR, optional local Tesseract, "
        "and Supabase Postgres. Feature flags AGENTIC_RAG, FACT_LLM_DISCOVERY, and "
        "LLM_PLAIN_SUMMARIES control how often the LLM is hit during ingest and ask.",
    )
    add_figure(
        doc,
        MM / "07_external_services.png",
        "Figure 3.4 External services",
        width=4.9,
    )

    section_heading(doc, "3.10 Frontend workstation")
    body(
        doc,
        "Figure 3.5 is the frontend flow from ARCHITECTURE.md. The static UI moves from splash "
        "to upload to results. Results open Overview and Clauses tabs, plus Download PDF. A left "
        "drawer holds the document library. Ask lives in the Ponyo right rail and posts to "
        "/ask. js/app.js talks to /documents, /ask, and report.pdf on the same origin, so there "
        "is no SPA build step and no CORS pain in the happy path.",
    )
    add_figure(
        doc,
        MM / "08_frontend.png",
        "Figure 3.5 Frontend flow",
        width=4.9,
    )
    body(
        doc,
        "Clauses lead with plain-language summary; \"Show original info\" expands the excerpt. "
        "The Ponyo rail shows answer text, Reasoning (agent_trace), and Sources with page "
        "anchors. A pipeline FAB surfaces last-analysis provider, model, and OCR details when "
        "reviewers ask how a document was processed.",
    )

    section_heading(doc, "3.11 Software requirements")
    add_para(doc, "Table 3.2 Software stack", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Component", "Choice / version notes"],
        [
            ["Language", "Python 3.11+"],
            ["API / server", "FastAPI, Uvicorn"],
            ["UI", "Static HTML, CSS, JS (Sora + IBM Plex Mono)"],
            ["Database", "Postgres + pgvector (Supabase) or SQLite fallback"],
            ["ML / NLP", "scikit-learn, joblib; optional sentence-transformers"],
            ["LLM", "OpenAI-compatible API (default gpt-5.4-mini class models)"],
            ["Embeddings", "Amazon Titan V2 1024-d, OpenAI, local, or hash"],
            ["OCR", "Sarvam Document AI; Tesseract fallback"],
            ["PDF export", "ReportLab"],
            ["Eval data", "CUAD v1; local fixture contracts"],
        ],
    )

    section_heading(doc, "3.12 Hardware requirements")
    add_para(doc, "Table 3.3 Hardware used during development and evaluation", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Resource", "Minimum for demo", "Notes from our runs"],
        [
            ["CPU", "4 cores", "CUAD upstream sweep used 12 workers"],
            ["RAM", "8 GB", "16 GB comfortable with OCR + embeddings"],
            ["Disk", "2 GB free", "Uploads + CUAD text corpus need more"],
            ["GPU", "Not required", "Hash/Titan API path avoids local GPU"],
            ["Network", "Optional", "Needed for LLM, Sarvam, Supabase, Titan"],
        ],
    )
    body(
        doc,
        "Development and evaluation were done on Windows 10/11 with Python 3.11 virtual "
        "environments. The workstation opens at http://localhost:8000/ when run_api.ps1 starts "
        "Uvicorn.",
    )

    # ===================== CHAPTER 4 =====================
    page_break(doc)
    chapter_title(doc, 4, "RESULTS AND DISCUSSION")

    section_heading(doc, "4.1 High-level design and UI snapshot")
    body(
        doc,
        "At a high level the product is a case-file workstation. The left drawer lists indexed "
        "documents. The main stage switches between Overview and Clauses. Ask lives in the Ponyo "
        "right rail rather than as a third competing tab. Ready state uses a chartreuse stamp on "
        "a cobalt/graphite visual language described in DESIGN.md. This separation keeps "
        "browsing clauses and asking questions from fighting for the same vertical space.",
    )
    body(
        doc,
        "Figure 4.1 is a snapshot of the live DocIntel homepage. The hero asks the user to open "
        "a contract, the centre card accepts PDF/DOCX/TXT/image uploads with Force OCR, document "
        "type, and OCR language controls, and the Ponyo rail on the right explains grounded ask "
        "behaviour before a document is selected. The top bar keeps the disclaimer that the tool "
        "assists reading only and is not legal advice.",
    )
    add_figure(
        doc,
        FIGS / "ui_homepage_snapshot.png",
        "Figure 4.1 DocIntel workstation homepage snapshot",
        width=4.8,
    )
    body(
        doc,
        "The backend mirrors that product shape. Ingest writes durable page and chunk rows. "
        "Clause analysis reads those rows and materialises DocumentAnalysis. Ask never mutates "
        "the document; it only retrieves and generates. PDF export reuses analysis so the "
        "download matches the Clauses tab.",
    )

    section_heading(doc, "4.2 Low-level design")
    body(
        doc,
        "Low-level modules sit under backend/app/core/: extraction, preprocessing, chunking, "
        "classification, facts, embeddings, retrieval, qa, summarization, reporting, and storage. "
        "Schemas live in Pydantic models. Settings load from backend/.env. Feature flags "
        "AGENTIC_RAG, FACT_LLM_DISCOVERY, and LLM_PLAIN_SUMMARIES control enrichment cost. "
        "Storage uses document_chunks.embedding for semantic search and tsv for keyword search, "
        "joined through a match_chunks style RPC on Postgres.",
    )
    body(
        doc,
        "Status values follow pending → processing → ready | failed. Re-opening a document from "
        "the library calls GET /documents/{id}/clauses, which rebuilds or serves cached analysis. "
        "This matters for demos: a reviewer can leave and return without re-uploading.",
    )

    section_heading(doc, "4.3 Baseline CUAD evaluation")
    body(
        doc,
        "We evaluated clause detection on CUAD v1 with 510 contracts requested and 499 documents "
        "successfully scored in the baseline keyword/router-oriented run. Labels evaluated "
        "included governing_law, intellectual_property, liability, payment, renewal, "
        "termination, and warranty. Micro-averaged precision was 0.597, recall 0.985, and F1 "
        "0.743. Macro F1 was 0.713. Hamming accuracy was 0.649. Table 4.1 reports per-label "
        "scores. The pattern is clear: recall is excellent; precision suffers on sparse or "
        "ambiguous categories such as warranty.",
    )
    add_para(doc, "Table 4.1 Baseline CUAD per-label scores", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Label", "Precision", "Recall", "F1", "Support"],
        [
            ["governing_law", "0.957", "0.986", "0.971", "428"],
            ["intellectual_property", "0.678", "0.993", "0.806", "293"],
            ["liability", "0.653", "0.996", "0.789", "285"],
            ["payment", "0.593", "0.985", "0.740", "269"],
            ["renewal", "0.471", "0.931", "0.626", "175"],
            ["termination", "0.611", "0.993", "0.757", "277"],
            ["warranty", "0.176", "1.000", "0.299", "75"],
            ["micro average", "0.597", "0.985", "0.743", "1802"],
        ],
    )
    body(
        doc,
        "Figure 4.2 is the core viva chart: Precision, Recall, and F1 for every CUAD-mapped "
        "label in the baseline run. Termination and Liability (course-critical) are shaded. "
        "CUAD's public label map used here does not include a dedicated confidentiality class; "
        "confidentiality was checked on fixture contracts in the strict checklist (Table 4.4) "
        "instead. Soft answer matching on CUAD span fields stayed weak overall (~0.091), which "
        "is why notice periods and caps are handled by the verified fact engine.",
    )
    add_figure(doc, STD / "viva_baseline_prf_bars.png", "Figure 4.2 Baseline CUAD Precision / Recall / F1 by label")

    body(
        doc,
        "Figure 4.3 shows binary confusion matrices for Termination and Liability at document "
        "level (Absent vs Present). High recall appears as few false negatives; false positives "
        "are the main error mode for both labels. Figure 4.8 later expands TN/FP/FN/TP counts "
        "across all evaluated labels.",
    )
    add_figure(
        doc,
        STD / "viva_confusion_termination_liability.png",
        "Figure 4.3 Binary confusion matrices for Termination and Liability",
    )

    section_heading(doc, "4.4 Optimised classifier evaluation")
    body(
        doc,
        "Training a TF-IDF multi-label classifier with out-of-fold evaluation improved the "
        "precision-recall balance. On the core suite (governing_law, intellectual_property, "
        "liability) mean micro-F1 reached 0.913 with OOF micro-F1 0.914 and Hamming accuracy "
        "0.888. Table 4.2 lists OOF per-label scores. Liability F1 rose to 0.900; intellectual "
        "property reached 0.837; governing law remained near 0.971.",
    )
    add_para(doc, "Table 4.2 Optimised core-suite out-of-fold scores", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Label", "Precision", "Recall", "F1", "Support"],
        [
            ["governing_law", "0.965", "0.977", "0.971", "428"],
            ["intellectual_property", "0.866", "0.810", "0.837", "279"],
            ["liability", "0.936", "0.867", "0.900", "285"],
            ["micro average", "0.930", "0.898", "0.914", "-"],
            ["macro average", "0.922", "0.884", "0.903", "-"],
        ],
    )
    body(
        doc,
        "The secondary full suite (seven labels including termination, payment, renewal, "
        "warranty) reached OOF micro-F1 0.808, above the baseline micro-F1 of 0.743. "
        "Figure 4.4 compares baseline F1 to optimised OOF F1 label by label.",
    )
    add_figure(doc, STD / "viva_baseline_vs_optimized_f1.png", "Figure 4.4 Baseline vs optimised OOF F1 comparison")

    section_heading(doc, "4.5 Threshold behaviour (ROC and PR)")
    body(
        doc,
        "Figure 4.5 and Figure 4.6 report ROC and Precision–Recall curves for Termination and "
        "Liability using the baseline hard document-level decisions as scores. The curves are "
        "necessarily coarse (one operating point family), but they show the high-TPR / "
        "non-trivial FPR trade-off that matches the confusion matrices: the system rarely "
        "misses these clauses and pays for that with extra false positives. Average precision "
        "and ROC-AUC are annotated on each panel.",
    )
    add_figure(doc, STD / "viva_roc_termination_liability.png", "Figure 4.5 ROC curves for Termination and Liability")
    add_figure(
        doc,
        STD / "viva_pr_termination_liability.png",
        "Figure 4.6 Precision–Recall curves for Termination and Liability",
    )

    section_heading(doc, "4.6 Support imbalance and error structure")
    body(
        doc,
        "Figure 4.7 shows how many CUAD contracts contain each gold label. Governing Law is "
        "common (428); Warranty is rare (75). That imbalance explains why Warranty can post "
        "perfect recall with very low precision and still hurt macro averages. Figure 4.8 is the "
        "full TN/FP/FN/TP count heatmap used when a reviewer asks what is getting confused.",
    )
    add_figure(doc, STD / "viva_label_support_bars.png", "Figure 4.7 CUAD label support / class imbalance")
    add_figure(
        doc,
        STD / "viva_confusion_counts_heatmap.png",
        "Figure 4.8 Confusion counts heatmap (TN / FP / FN / TP)",
    )

    section_heading(doc, "4.7 Upstream pipeline and fixture checks")
    body(
        doc,
        "Upstream evaluation runs DocumentPipeline.ingest_file on 510 CUAD contracts (fast "
        "mode). Ingest success was 509/510 (99.8%). Clause micro-F1 was 0.697 (precision 0.617, "
        "recall 0.801). Table 4.3 summarises the headline. Fixture fact accuracy was 1.00 and "
        "the strict checklist passed 7/7 QA probes with citations, including confidentiality, "
        "liability, and termination summaries (Table 4.4).",
    )
    add_para(doc, "Table 4.3 Upstream end-to-end clause detection headline", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Metric", "Value"],
        [
            ["Contracts evaluated", "510"],
            ["Ingest success rate", "99.8%"],
            ["Clause micro-F1", "0.697"],
            ["Clause micro precision / recall", "0.617 / 0.801"],
            ["Macro F1", "0.642"],
            ["Optimised core OOF micro-F1", "0.914"],
            ["Baseline micro-F1", "0.743"],
        ],
    )
    add_para(doc, "Table 4.4 Strict checklist and fact-fixture outcomes", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Check", "Result"],
        [
            ["Fact fixture field accuracy", "1.00"],
            ["Strict overall", "PASS"],
            ["Required clause types detected", "Yes (confidentiality, liability, termination)"],
            ["Plain summaries present", "Yes"],
            ["QA probes", "7 / 7 passed"],
            ["Citation checks on QA", "Passed"],
        ],
    )

    section_heading(doc, "4.8 Demonstration system")
    body(
        doc,
        "The shipped demo path is: start the API, open the UI, upload a sample employment or "
        "services agreement, wait for the ready stamp, inspect Overview facts, open Clauses for "
        "plain-language cards, ask 'What is the termination notice period?' in the Ponyo rail, "
        "and download report.pdf. Table 4.5 lists the endpoints the UI depends on.",
    )
    add_para(doc, "Table 4.5 API endpoints exposed by the workstation", size=11, bold=True, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_table(
        doc,
        ["Method", "Path", "Purpose"],
        [
            ["GET", "/health", "Liveness and dependency hints"],
            ["POST", "/documents/ingest", "Upload and index"],
            ["GET", "/documents", "List library"],
            ["GET", "/documents/{id}/clauses", "Clause + fact report"],
            ["GET", "/documents/{id}/report.pdf", "Official PDF summary"],
            ["POST", "/ask", "Grounded question answering"],
        ],
    )
    body(
        doc,
        "Discussion. The largest practical win for the course brief is the combination of "
        "clause cards and cited QA on termination, liability, and confidentiality, which "
        "mirrors the literature's shift from isolated classification [1], [7] toward "
        "evidence-grounded answering [5], [15], [17]. The largest technical lesson from CUAD "
        "is that micro-F1 can look healthy while span-level answer matching stays poor unless "
        "facts are modelled explicitly [1], [28]. Upstream F1 sitting below OOF F1 is not a "
        "contradiction; it measures a broader live taxonomy and a different operating point, "
        "consistent with LCC survey warnings about task mismatch [26]. We treat the optimised "
        "head as the classifier result and the upstream run as the system result.",
    )

    # ===================== CHAPTER 5 =====================
    page_break(doc)
    chapter_title(doc, 5, "CONCLUSION")

    section_heading(doc, "5.1 Summary of findings")
    body(
        doc,
        "We built DocIntel as a Text Analytics end-semester workstation for legal document "
        "clause extraction and summarisation, with the same pipeline usable for other "
        "semi-structured document families. Hybrid extraction, hierarchical chunking, "
        "multi-label clause classification, a verified fact engine, plain-language summaries, "
        "grounded Q&A, and PDF export are wired through one FastAPI orchestrator and a static "
        "case-file UI.",
    )
    body(
        doc,
        "On CUAD, a high-recall baseline reached micro-F1 0.743. An optimised TF-IDF multi-label "
        "model reached core OOF micro-F1 0.914 and full-suite 0.808. The upstream pipeline "
        "ingested 99.8% of 510 contracts with clause micro-F1 0.697 in a fast configuration. "
        "Fact fixtures scored perfectly on targeted fields, and the strict clause/QA checklist "
        "passed. Those numbers support the claim that the system meets the course problem "
        "statement for termination, liability, and confidentiality review aids, while staying "
        "clear that it is not legal advice.",
    )

    section_heading(doc, "5.2 Contributions")
    bullet(doc, "An end-to-end open workstation (ingest → classify → facts → ask → PDF) aligned to the Text Analytics brief.")
    bullet(doc, "A fact-first design that keeps notice periods and caps attached to evidence and reused across UI and export.")
    bullet(doc, "CUAD baseline and optimised evaluations plus an upstream pipeline sweep that mirrors the UI path.")
    bullet(doc, "Graceful degradation when LLM, OCR, or Postgres are missing, which kept demos runnable during development.")

    section_heading(doc, "5.3 Future work")
    body(
        doc,
        "Several extensions follow directly from the literature gaps in Chapter 2. Fine-tuning "
        "a long-context or LEGAL-BERT-style encoder [3] on CUAD spans [1] should lift rare "
        "labels such as warranty without giving up the fact verifier. Enabling dual-level "
        "retrieval over parent and child chunks would complete the HiChunk / MacRAG / HRR "
        "design we already index for [19]–[21]. Claim-level citation audits in the style of "
        "GANDR and CiteGuard-RAG [23], [29] could harden the agent trace beyond whole-answer "
        "self-verify. Domain packs for research papers (methods, datasets, metrics) would "
        "prove the semi-structured generalisation claim more directly. On the product side, "
        "redaction presets and side-by-side contract comparison would move the portfolio "
        "closer to industry review tools while remaining outside the current academic scope.",
    )

    # ===================== REFERENCES =====================
    page_break(doc)
    add_para(doc, "REFERENCES", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=14)

    refs = [
        '[1] D. Hendrycks, C. Burns, A. Chen, and S. Ball, "CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review," in Proc. NeurIPS Datasets and Benchmarks Track, 2021. [Online]. Available: https://arxiv.org/abs/2103.06268',
        '[2] F. Pedregosa et al., "Scikit-learn: Machine Learning in Python," J. Mach. Learn. Res., vol. 12, pp. 2825–2830, 2011.',
        '[3] I. Chalkidis, M. Fergadiotis, P. Malakasiotis, N. Aletras, and I. Androutsopoulos, "LEGAL-BERT: The Muppets straight out of Law School," in Findings of EMNLP, pp. 2898–2904, 2020.',
        '[4] J. Maynez, S. Narayan, B. Bohnet, and R. McDonald, "On Faithfulness and Factuality in Abstractive Summarization," in Proc. ACL, pp. 1906–1919, 2020.',
        '[5] P. Lewis et al., "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks," in Proc. NeurIPS, vol. 33, pp. 9459–9474, 2020.',
        '[6] T. Wolf et al., "Transformers: State-of-the-Art Natural Language Processing," in Proc. EMNLP System Demonstrations, pp. 38–45, 2020.',
        '[7] D. Tuggener, P. von Däniken, T. Peetz, and M. Cieliebak, "LEDGAR: A Large-Scale Multi-label Corpus for Text Classification of Legal Provisions in Contracts," in Proc. LREC, pp. 1235–1241, 2020.',
        '[8] I. Chalkidis et al., "LexGLUE: A Benchmark Dataset for Legal Language Understanding in English," in Proc. ACL, pp. 4310–4330, 2022.',
        '[9] I. Chalkidis, I. Androutsopoulos, and A. Michos, "Extracting Contract Elements," in Proc. ICAIL, 2017; extended as "A Deep Learning Approach to Contract Element Extraction," JURIX, 2017.',
        '[10] M. Lippi et al., "CLAUDETTE: An Automated Detector of Potentially Unfair Clauses in Online Terms of Service," Artif. Intell. Law, vol. 27, pp. 117–139, 2019.',
        '[11] I. Chalkidis, I. Androutsopoulos, and A. Michos, "Obligation and Prohibition Extraction Using Hierarchical RNNs," in Proc. ACL (Short Papers), pp. 254–259, 2018.',
        '[12] Y. Koreeda and C. D. Manning, "ContractNLI: A Dataset for Document-level Natural Language Inference for Contracts," in Findings of EMNLP, pp. 1907–1919, 2021.',
        '[13] L. Manor and J. J. Li, "Plain English Summarization of Contracts," in Proc. Natural Legal Language Processing Workshop, 2019. [Online]. Available: https://arxiv.org/abs/1906.00424',
        '[14] A. Sancheti, A. Garimella, B. V. Srinivasan, and R. Rudinger, "What to Read in a Contract? Party-Specific Summarization of Legal Obligations, Entitlements, and Prohibitions," arXiv:2212.09825, 2022.',
        '[15] A. Asai, Z. Wu, Y. Wang, A. Sil, and H. Hajishirzi, "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection," in Proc. ICLR, 2024.',
        '[16] S.-Q. Yan, J.-C. Gu, Y. Zhu, and Z.-H. Ling, "Corrective Retrieval Augmented Generation," arXiv:2401.15884, 2024.',
        '[17] Y. Li, Q. Lan, L. Zhang, and L. Zhang, "Legal-DC: Benchmarking Retrieval-Augmented Generation for Legal Documents," arXiv:2603.11772, 2026.',
        '[18] B. Yuan and Z. Wang, "L-MARS: Legal Multi-Agent System with Agentic Search and Citation-Faithfulness Audit," arXiv:2509.00761, 2025.',
        '[19] W. Lu, K. Chen, R. Qiao, and X. Sun, "HiChunk: Evaluating and Enhancing Retrieval-Augmented Generation with Hierarchical Chunking," arXiv:2509.11552, 2025.',
        '[20] W. Lim et al., "MacRAG: Compress, Slice, and Scale-up for Multi-Scale Adaptive Context RAG," arXiv:2505.06569, 2025.',
        '[21] A. Singh and P. Mohapatra, "Hierarchical Re-ranker Retriever (HRR)," arXiv:2503.02401, 2025.',
        '[22] H. Pang, J. Han, J. Chen, W. Xiao, and B. Wang, "Legal-R1: Agentic Retrieval for Evidence-Based Legal Reasoning," arXiv:2610.18611, 2026.',
        '[23] C. Qian, Y. Wang, Y. Chen, L. Wu, and A. Stathopoulos, "GANDR: Claim Auditing for Verifiable Legal Answer Generation," arXiv:2609.10293, 2026.',
        '[24] M. Akter, E. Çano, E. Weber, D. Dobler, and I. Habernal, "A Comprehensive Survey on Legal Summarization: Challenges and Future Directions," arXiv:2501.17830, 2025.',
        '[25] The Atticus Project, "CUAD dataset release," Zenodo, 2021. [Online]. Available: https://zenodo.org/records/4595826',
        '[26] A. Singh, A. Joshi, J. Jiang, and H. Paik, "A Survey of Classification Tasks and Approaches for Legal Contracts," Artif. Intell. Rev.; arXiv:2507.21108, 2025.',
        '[27] N. McCarroll et al., "Evaluating Shallow and Deep Learning Strategies for Legal Text Classification of Clauses in Non-Disclosure Agreements," SN Comput. Sci., vol. 6, Art. no. 784, 2025.',
        '[28] R. Pires, F. C. de Souza, G. Rosa, R. A. Lotufo, and R. Nogueira, "Sequence-to-Sequence Models for Extracting Information from Registration and Legal Documents," arXiv:2201.05658, 2022.',
        '[29] S. Barua, G. Hong, H. Dursunoglu, C. Rodgers, and A. Fong, "CiteGuard-RAG: A Validation-Centered AI System for Evidence-Grounded Question Answering," arXiv:2609.15830, 2026.',
        '[30] FastAPI documentation. [Online]. Available: https://fastapi.tiangolo.com/',
        '[31] pgvector extension for PostgreSQL. [Online]. Available: https://github.com/pgvector/pgvector',
        '[32] ReportLab User Guide. [Online]. Available: https://www.reportlab.com/docs/reportlab-userguide.pdf',
        '[33] Tesseract OCR. [Online]. Available: https://github.com/tesseract-ocr/tesseract',
        '[34] Sarvam AI Document API documentation. [Online]. Available: https://docs.sarvam.ai/',
        '[35] OpenAI API reference. [Online]. Available: https://platform.openai.com/docs/api-reference',
        '[36] Amazon Titan Text Embeddings documentation (AWS Bedrock). [Online]. Available: https://docs.aws.amazon.com/bedrock/',
    ]
    for r in refs:
        p = add_para(doc, r, size=10, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_after=6, line_spacing=1.15)
        p.paragraph_format.left_indent = Inches(0.3)
        p.paragraph_format.first_line_indent = Inches(-0.3)

    # ===================== APPENDIX A =====================
    page_break(doc)
    add_para(doc, "APPENDIX A", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    add_para(doc, "Sample API usage", size=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=14)
    body(
        doc,
        "After the server is running, interactive documentation is available at "
        "http://localhost:8000/docs. A typical ask body looks like the JSON below.",
    )
    code = (
        '{\n'
        '  "question": "What is the termination notice period?",\n'
        '  "document_id": "<uuid>",\n'
        '  "top_k": 12,\n'
        '  "include_clause_report": true\n'
        '}'
    )
    p = add_para(doc, code, size=10, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=10, line_spacing=1.1)
    p.paragraph_format.left_indent = Inches(0.2)
    body(
        doc,
        "Ingest uses multipart form fields: file, document_type, force_ocr, and ocr_language. "
        "Health checks return dependency hints so a missing DATABASE_URL or LLM key is visible "
        "before a viva demo.",
    )

    # ===================== APPENDIX B =====================
    page_break(doc)
    add_para(doc, "APPENDIX B", size=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    add_para(doc, "How to run the workstation", size=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=14)
    body(doc, "From the repository root on Windows PowerShell:")
    for line in [
        "py -3.11 -m venv .venv",
        ".\\.venv\\Scripts\\Activate.ps1",
        "pip install -r backend\\requirements-lite.txt",
        "copy backend\\.env.example backend\\.env   # then edit secrets",
        ".\\run_api.ps1",
        "Open http://localhost:8000/",
    ]:
        bullet(doc, line)
    body(
        doc,
        "Apply backend/sql/schema.sql on Supabase when using Postgres. Smoke tests live under "
        "backend/scripts/smoke_test.py. Evaluation scripts include eval_cuad.py, "
        "train_clause_classifier.py, eval_facts.py, and strict_eval_50.py. Team members listed "
        "on the title page are Aejaz Ahmad Ansari (BL.AI.U4AID24078), Mutyala Jahnavi Sai "
        "(BL.AI.U4AID24047), and Divyesh Shanmugarajah (BL.AI.U4AID24083).",
    )

    saved = None
    for target in (OUT, OUT_FALLBACK, OUT_ARCHIVE):
        try:
            doc.save(str(target))
            saved = target
            print("Wrote", target)
            break
        except PermissionError:
            print("Locked, trying next:", target)
            continue
    if saved is None:
        raise PermissionError("Could not write report; close Word and retry.")
    # Keep an archive copy when primary is Team 19 Report
    if saved == OUT:
        try:
            import shutil
            shutil.copy2(OUT, OUT_ARCHIVE)
            print("Also archived", OUT_ARCHIVE)
        except Exception as exc:
            print("Archive copy skipped:", exc)


if __name__ == "__main__":
    build()
