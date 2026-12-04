"""Build DocIntel project presentation from the official course template."""
from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(r"E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics")
TEMPLATE = Path(r"C:\Users\Work\Downloads\project template.pptx")
OUT = ROOT / "DocIntel_Project_Presentation.pptx"
OUT_ALT = ROOT / "DocIntel_Project_Presentation_fixed.pptx"

ARCH_IMG = ROOT / "results" / "plots" / "report" / "01_system_overview_clean.png"
RES_IMG_A = ROOT / "results" / "plots" / "report" / "standard" / "viva_baseline_vs_optimized_f1.png"
RES_IMG_B = ROOT / "results" / "plots" / "report" / "standard" / "viva_course_focus_prf_bars.png"
# Fallbacks if viva charts missing
if not RES_IMG_A.exists():
    RES_IMG_A = ROOT / "results" / "plots" / "report" / "standard" / "baseline_vs_optimized_f1_bars.png"
if not RES_IMG_B.exists():
    RES_IMG_B = ROOT / "results" / "plots" / "report" / "standard" / "headline_micro_f1_bars.png"

TITLE_RGB = RGBColor(0x1A, 0x1A, 0x2E)  # dark text on gold bar if needed
BODY_RGB = RGBColor(0x20, 0x20, 0x20)


def set_run_font(run, *, size_pt=None, bold=None, name=None, color=None, preset_color=None):
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    rPr = run._r.get_or_add_rPr()
    if name is not None:
        run.font.name = name
        latin = rPr.find(qn("a:latin"))
        if latin is None:
            latin = rPr.makeelement(qn("a:latin"), {})
            rPr.append(latin)
        latin.set("typeface", name)
    if preset_color is not None:
        # Match template title slide: <a:solidFill><a:prstClr val="white"/></a:solidFill>
        for child in list(rPr):
            if child.tag == qn("a:solidFill"):
                rPr.remove(child)
        solid = rPr.makeelement(qn("a:solidFill"), {})
        prst = solid.makeelement(qn("a:prstClr"), {"val": preset_color})
        solid.append(prst)
        # insert near start of rPr (before latin if present)
        rPr.insert(0, solid)
    elif color is not None:
        run.font.color.rgb = color


def clear_text_frame(tf):
    tf.clear()
    # leave one empty paragraph
    p = tf.paragraphs[0]
    p.text = ""
    return tf


def fill_bullets(tf, bullets, *, font_size=16, bold_first=False, space_after=6):
    """bullets: list[str] or list[tuple[str,int]] where int is level."""
    clear_text_frame(tf)
    first = True
    for item in bullets:
        if isinstance(item, tuple):
            text, level = item
        else:
            text, level = item, 0
        if first:
            p = tf.paragraphs[0]
            first = False
        else:
            p = tf.add_paragraph()
        p.text = text
        p.level = level
        p.space_after = Pt(space_after)
        p.alignment = PP_ALIGN.LEFT
        for run in p.runs:
            set_run_font(
                run,
                size_pt=font_size if level == 0 else max(font_size - 1, 12),
                bold=bold_first and level == 0 and text.endswith(":"),
                name="Calibri",
                color=BODY_RGB,
            )


def set_title(slide, text):
    for sh in slide.shapes:
        if sh.is_placeholder and sh.placeholder_format.idx == 0:
            # sometimes title is idx 0
            pass
        if sh.has_text_frame and "Title" in sh.name:
            tf = sh.text_frame
            tf.clear()
            p = tf.paragraphs[0]
            p.text = text
            for run in p.runs:
                set_run_font(run, size_pt=28, bold=True, name="Calibri")
            return
    # fallback: second placeholder often title
    for sh in slide.shapes:
        if sh.has_text_frame and "Title" in sh.name.lower():
            sh.text_frame.paragraphs[0].text = text
            return


def content_placeholder(slide):
    for sh in slide.shapes:
        if sh.has_text_frame and "Content Placeholder" in sh.name:
            return sh
    # idx 1 content
    for sh in slide.shapes:
        if sh.is_placeholder and sh.placeholder_format.idx == 1:
            return sh
    raise RuntimeError("No content placeholder")


def title_placeholder(slide):
    for sh in slide.shapes:
        if sh.has_text_frame and sh.name.startswith("Title"):
            return sh
    for sh in slide.shapes:
        if sh.is_placeholder and sh.placeholder_format.type is not None:
            # TITLE type often 1
            if "Title" in sh.name:
                return sh
    raise RuntimeError("No title placeholder")


def remove_shape(shape):
    sp = shape._element
    sp.getparent().remove(sp)


def replace_picture(slide, new_path: Path):
    """Replace the first picture on the slide; return new picture shape bounds."""
    pics = [sh for sh in slide.shapes if sh.shape_type is not None and sh.shape_type == 13]
    if not pics:
        return None
    pic = pics[0]
    left, top, width, height = pic.left, pic.top, pic.width, pic.height
    remove_shape(pic)
    return slide.shapes.add_picture(str(new_path), left, top, width=width, height=height)


def main():
    assert TEMPLATE.exists(), TEMPLATE
    assert ARCH_IMG.exists(), ARCH_IMG
    prs = Presentation(str(TEMPLATE))
    slides = list(prs.slides)

    # ---------- SLIDE 1: Title ----------
    # Template: white Georgia text on maroon (#B8114F). Keep placeholder shapes; only replace text.
    WHITE = "white"
    s1 = slides[0]
    for sh in s1.shapes:
        if sh.name == "Rectangle 9":
            # Keep template geometry; slightly taller so subtitle lines fit
            sh.height = Inches(1.55)
            tf = sh.text_frame
            tf.clear()
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            run = p.add_run()
            run.text = "DocIntel: A Legal Document Clause Extractor and Summarizer"
            set_run_font(run, size_pt=28, bold=False, name="Georgia", preset_color=WHITE)
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.CENTER
            r2 = p2.add_run()
            r2.text = "Text Analytics (23AID472)  ·  V Semester Project"
            set_run_font(r2, size_pt=16, bold=False, name="Georgia", preset_color=WHITE)
            p3 = tf.add_paragraph()
            p3.alignment = PP_ALIGN.CENTER
            r3 = p3.add_run()
            r3.text = "Amrita School of Artificial Intelligence, Bengaluru  ·  December 2026"
            set_run_font(r3, size_pt=14, bold=False, name="Georgia", preset_color=WHITE)
        if sh.name == "TextBox 7":
            tf = sh.text_frame
            tf.clear()
            tf.word_wrap = True
            lines = [
                ("Team Members", True, 14),
                ("Aejaz Ahmad Ansari  —  BL.AI.U4AID24078", False, 12),
                ("Mutyala Jahnavi Sai  —  BL.AI.U4AID24047", False, 12),
                ("Divyesh Shanmugarajah  —  BL.AI.U4AID24083", False, 12),
            ]
            first = True
            for text, bold, size in lines:
                p = tf.paragraphs[0] if first else tf.add_paragraph()
                first = False
                p.alignment = PP_ALIGN.LEFT
                p.space_after = Pt(3)
                run = p.add_run()
                run.text = text
                set_run_font(run, size_pt=size, bold=bold, name="Georgia", preset_color=WHITE)

    # ---------- SLIDE 2: Introduction ----------
    s2 = slides[1]
    title_placeholder(s2).text_frame.paragraphs[0].text = "Introduction"
    fill_bullets(
        content_placeholder(s2).text_frame,
        [
            "DocIntel is a document-intelligence workstation for contracts and similar semi-structured legal documents.",
            "End-to-end Text Analytics pipeline: ingest → extract → hierarchical chunk → classify clauses → verified facts → grounded Q&A → PDF export.",
            "Supported inputs: PDF, DOCX, TXT, and images (native text + OCR fallback via Sarvam / Tesseract).",
            "Primary user jobs: index a document, open the clause report, ask questions with page citations (Ponyo Ask rail), download an official PDF summary.",
            "Design principles: grounded answers with evidence (abstain when weak); sentence-scoped facts over free-text vibes; graceful degradation without LLM / cloud DB.",
            "Stack: FastAPI + static HTML/CSS/JS UI (same origin); Postgres/pgvector or SQLite; OpenAI-compatible LLM; Titan / OpenAI / hash embeddings.",
            "Disclaimer: study/review aid only — not legal advice; always verify against the source document.",
        ],
        font_size=15,
        space_after=8,
    )

    # ---------- SLIDE 3: Problem statement ----------
    s3 = slides[2]
    title_placeholder(s3).text_frame.paragraphs[0].text = "Problem Statement"
    fill_bullets(
        content_placeholder(s3).text_frame,
        [
            "Commercial contracts bury critical rules (termination, liability, confidentiality) in long, specialised legal language.",
            "Manual line-by-line review is slow; keyword search (Ctrl+F) fails when the drafter’s phrasing is unknown.",
            "Course brief: extract key clauses, produce plain-language summaries, and support a legal-tech style portfolio workflow.",
            "Academic benchmarks (e.g., CUAD) advance span/clause tasks, but few operable systems jointly deliver:",
            ("hierarchical indexing + clause labels,", 1),
            ("evidence-linked structured facts,", 1),
            ("faithfulness-checked plain-language summaries,", 1),
            ("citation-grounded Q&A with abstention, and PDF export in one pipeline.", 1),
            "Need: a locally runnable, viva-explainable open stack that can also be evaluated on a public contract benchmark.",
        ],
        font_size=15,
        space_after=7,
    )

    # ---------- SLIDE 4: Summary of Literature ----------
    s4 = slides[3]
    title_placeholder(s4).text_frame.paragraphs[0].text = "Summary of Literature"
    fill_bullets(
        content_placeholder(s4).text_frame,
        [
            "Contract benchmarks: CUAD (Hendrycks et al., 2021) — 510 contracts, ~13k annotations, 41 clause categories; LEDGAR (Tuggener et al., 2020); LexGLUE (Chalkidis et al., 2022).",
            "Clause / element IE: CLAUDETTE unfair-clause detection (Lippi et al., 2019); BiLSTM contract-element and obligation/prohibition models (Chalkidis et al., 2017–2018); NDA clause ML (McCarroll et al., 2025).",
            "Evidence & NLI: ContractNLI (Koreeda & Manning, 2021) — document-level hypotheses with evidence spans and NotMentioned ≈ abstention.",
            "Long-document retrieval: hierarchical / multi-scale chunking (HiChunk, MacRAG, HRR, 2025) — parent–child structure improves RAG over flat windows.",
            "Grounded / agentic QA: classic RAG (Lewis et al., 2020); Self-RAG (Asai et al., 2024); CRAG; legal systems Legal-DC/LegRAG, L-MARS, Legal-R1, GANDR, CiteGuard-RAG.",
            "Plain-language summarization: Manor & Li (2019); ContraSum party-specific summaries (2022); legal summarization surveys (Akter et al., 2025).",
            "Survey corpus for this project: 24 open-access PDFs archived under docs/literature/pdfs/.",
        ],
        font_size=14,
        space_after=6,
    )

    # ---------- SLIDE 5: Research Gap ----------
    s5 = slides[4]
    title_placeholder(s5).text_frame.paragraphs[0].text = "Research Gap"
    fill_bullets(
        content_placeholder(s5).text_frame,
        [
            "Benchmark vs product: CUAD/LEDGAR-style work solves one task; few ship an ingest → ask → export workstation.",
            "Facts undervalued: numbers/dates often incidental NER — not corroborated, reusable facts with evidence spans.",
            "Groundedness under failure: chatty RAG can invent clauses; verification / abstention (Self-RAG, CRAG, GANDR) is not standard in student demos.",
            "Flat chunking on long contracts: hierarchy and section titles are underexploited outside recent HiChunk/MacRAG-style work.",
            "Scanned / Indic documents: English EDGAR corpora dominate; practical OCR (Sarvam + Tesseract) is rarely part of the research pipeline.",
            "DocIntel’s position: one modular pipeline combining hybrid OCR, parent/child chunks, clause classification, verified facts, agentic grounded Q&A, and branded PDF + UI — for Text Analytics, not production legal advice.",
        ],
        font_size=15,
        space_after=8,
    )

    # ---------- SLIDE 6: Proposed Methodology ----------
    s6 = slides[5]
    title_placeholder(s6).text_frame.paragraphs[0].text = "Proposed Methodology"
    cp6 = content_placeholder(s6)
    # Keep text in a top band; place architecture diagram below (avoid overlap with template sample pic).
    pics = [sh for sh in s6.shapes if sh.shape_type == 13]
    for pic in pics:
        remove_shape(pic)
    cp6.left = Inches(0.35)
    cp6.top = Inches(0.95)
    cp6.width = Inches(12.5)
    cp6.height = Inches(2.15)
    fill_bullets(
        cp6.text_frame,
        [
            "Orchestrator: DocumentPipeline (FastAPI) — thin routers; shared ingest / ask / clauses / PDF paths.",
            "Ingest: hybrid extract (native PDF/DOCX → Sarvam/Tesseract OCR) → hierarchical parent/child chunks → clause classify → embed children → verified facts (+ optional LLM enrich).",
            "Ask: Agentic RAG (plan → retrieve → reflect → fact tool → synthesize → self-verify; retry once) with deterministic fallbacks if LLM is unavailable.",
            "Export: ReportLab official PDF (overview, facts, plain-English clause schedule).  UI: library drawer, Overview/Clauses, Ponyo Ask rail, Download PDF.",
            "Modules: extraction · chunking · classification · facts · embeddings · retrieval/QA · summarization · reporting · storage (Postgres/pgvector or SQLite).",
        ],
        font_size=13,
        space_after=4,
    )
    img_top = cp6.top + cp6.height + Inches(0.05)
    img_h = prs.slide_height - img_top - Inches(0.55)
    img_w = Inches(10.2)
    img_left = (prs.slide_width - img_w) // 2
    s6.shapes.add_picture(str(ARCH_IMG), img_left, img_top, width=img_w, height=img_h)

    # ---------- SLIDE 7: Data Description ----------
    s7 = slides[6]
    title_placeholder(s7).text_frame.paragraphs[0].text = "Data Description"
    fill_bullets(
        content_placeholder(s7).text_frame,
        [
            "Primary benchmark: CUAD v1 (Atticus Project / Hendrycks et al., 2021) — 510 commercial contracts; ~13,101 expert annotations across 41 clause categories.",
            "Evaluation mapping (7 DocIntel labels ↔ CUAD gold spans): governing_law, intellectual_property, liability, payment, renewal, termination, warranty.",
            "Course-focus labels: termination, liability, confidentiality (plus wider portfolio tags: payment, IP, indemnification, governing law, renewal, warranty).",
            "Baseline run successfully scored 499/510 contracts; upstream ingest succeeded on 509/510 (99.8%).",
            "Class imbalance (document-level support examples): Governing Law 428; Termination 277; Liability 285; Warranty only 75 — rare labels hurt precision/macro averages.",
            "Runtime / demo inputs: PDF, DOCX, TXT, images; pages stored with extraction method and quality; vectors in pgvector (or SQLite fallback).",
            "Fixture checks: curated fact-extraction cases + strict QA checklist (confidentiality / liability / termination probes with citations).",
        ],
        font_size=14,
        space_after=6,
    )

    # ---------- SLIDE 8: Results and Analysis ----------
    s8 = slides[7]
    title_placeholder(s8).text_frame.paragraphs[0].text = "Results and Analysis"
    cp = content_placeholder(s8)
    cp.left = Inches(0.35)
    cp.top = Inches(0.95)
    cp.width = Inches(12.5)
    cp.height = Inches(2.55)
    fill_bullets(
        cp.text_frame,
        [
            "Baseline CUAD (keyword/router): micro-F1 0.743 · macro-F1 0.713 · Hamming accuracy 0.649 · micro-P 0.597 / micro-R 0.985 (high recall; false positives dominate).",
            "Optimised TF–IDF multi-label (OOF): core suite (governing_law, IP, liability) micro-F1 0.914 (Hamming 0.888); Liability F1 0.900; IP 0.837; governing_law ≈ 0.971.",
            "Full 7-label suite OOF micro-F1 0.808 (above baseline 0.743). Upstream pipeline clause micro-F1 0.697 (P 0.617 / R 0.801).",
            "Fact-fixture accuracy 1.00; strict checklist PASS (7/7 QA probes with citations). Soft CUAD span-answer match ~0.091 — verified facts handle notice periods/caps better.",
            "Takeaway: optimisation lifts precision–recall balance on core labels; rare classes (e.g., warranty) remain hard; end-to-end demo path is operational.",
        ],
        font_size=13,
        space_after=4,
    )
    gap = Inches(0.08)
    img_top = cp.top + cp.height + gap
    img_h = prs.slide_height - img_top - Inches(0.55)
    half_w = int((prs.slide_width - Inches(0.9)) / 2)
    left1 = Inches(0.35)
    left2 = left1 + half_w + Inches(0.15)
    if RES_IMG_A.exists():
        s8.shapes.add_picture(str(RES_IMG_A), left1, img_top, width=half_w, height=img_h)
    if RES_IMG_B.exists():
        s8.shapes.add_picture(str(RES_IMG_B), left2, img_top, width=half_w, height=img_h)

    # ---------- SLIDE 9: References ----------
    s9 = slides[8]
    title_placeholder(s9).text_frame.paragraphs[0].text = "References"
    fill_bullets(
        content_placeholder(s9).text_frame,
        [
            "[1] D. Hendrycks et al., “CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review,” NeurIPS Datasets and Benchmarks, 2021.",
            "[5] P. Lewis et al., “Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks,” NeurIPS, 2020.",
            "[7] D. Tuggener et al., “LEDGAR… Legal Provisions in Contracts,” LREC, 2020.",
            "[8] I. Chalkidis et al., “LexGLUE…,” ACL, 2022.",
            "[10] M. Lippi et al., “CLAUDETTE…,” Artif. Intell. Law, 2019.",
            "[12] Y. Koreeda & C. D. Manning, “ContractNLI…,” Findings of EMNLP, 2021.",
            "[13] L. Manor & J. J. Li, “Plain English Summarization of Contracts,” NLLP, 2019.",
            "[15] A. Asai et al., “Self-RAG…,” ICLR, 2024.",
            "[17] Y. Li et al., “Legal-DC: Benchmarking RAG for Legal Documents,” arXiv:2603.11772, 2026.",
            "[19] W. Lu et al., “HiChunk… Hierarchical Chunking,” arXiv:2509.11552, 2025.",
            "Full bibliography: project report References [1]–[36] (also docs/literature/).",
        ],
        font_size=12,
        space_after=4,
    )

    try:
        prs.save(str(OUT))
        print("Wrote", OUT)
    except PermissionError:
        prs.save(str(OUT_ALT))
        print("Primary file locked; wrote", OUT_ALT)


if __name__ == "__main__":
    main()
