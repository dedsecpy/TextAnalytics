# Literature Survey: Legal Document Intelligence, Clause Analytics, and Grounded RAG

**Project context:** DocIntel — a Text Analytics end-semester system for contract ingest, clause classification, verified fact extraction, grounded Q&A, and PDF reporting  
**Course:** 23AID472 Text Analytics  
**Document type:** Literature review / survey  
**Date:** December 2026  
**Scope:** Research closely related to DocIntel’s pipeline (extract → chunk → classify → facts → agentic RAG → cite → summarize/export)

---

## 1. Introduction and Motivation

Commercial contracts and related semi-structured legal documents are long, dense, and costly to review by hand. Automating **clause identification**, **structured fact extraction**, **plain-language summarization**, and **evidence-grounded question answering** has therefore become a central theme in Legal NLP.

DocIntel implements an end-to-end workstation that:

1. Ingests PDF/DOCX/TXT/image documents (native text + OCR),
2. Builds hierarchical parent/child chunks,
3. Labels clauses with curated categories,
4. Extracts sentence-scoped **verified facts** with evidence,
5. Answers questions via **agentic RAG** with citations and optional abstention,
6. Exports an official PDF summary.

This survey reviews prior work along those axes, contrasts approaches with DocIntel, and identifies open research gaps. Full PDFs of surveyed open-access papers are stored under [`pdfs/`](pdfs/).

---

## 2. Survey Methodology

| Dimension | Choice |
|-----------|--------|
| Focus systems | Contract/legal clause IE, legal NLI, RAG / agentic RAG, hierarchical chunking, legal summarization, claim grounding |
| Sources | arXiv, ACL Anthology, NeurIPS Datasets & Benchmarks, peer-reviewed AI & Law venues |
| Inclusion | English-language work on contracts/legal docs **or** general RAG methods directly used by DocIntel-style pipelines |
| Exclusion | Pure statutory case-law reasoning with no document-ingest angle; closed commercial product whitepapers without methods |
| Coverage window | Core classics (2017–2021) + recent agentic/grounded RAG (2024–2026) |
| Paper count | **24** primary PDFs downloaded; surveyed thematically below |

Search themes mapped to DocIntel modules:

| DocIntel capability | Literature theme |
|---------------------|------------------|
| Clause classification | LCC, CUAD, LEDGAR, CLAUDETTE, LexGLUE |
| Fact / span extraction | Contract element extraction, seq2seq legal IE, ContractNLI evidence |
| Hierarchical chunking | HiChunk, MacRAG, HRR, parent–child RAG |
| Grounded / agentic Q&A | RAG, Self-RAG, CRAG, Legal-R1, L-MARS, Legal-DC, GANDR, CiteGuard |
| Plain summaries / reports | Plain English contract summarization, ContraSum, legal summarization surveys |

---

## 3. Taxonomic Overview of Related Work

```text
Legal Document Intelligence
├── Clause / provision classification
│   ├── Topic / type labeling (LEDGAR, NDA clause taxonomies)
│   ├── Salient span extraction (CUAD)
│   ├── Risk / unfairness detection (CLAUDETTE)
│   └── Deontic labels (obligation / prohibition)
├── Document-level understanding
│   ├── Contract NLI + evidence (ContractNLI)
│   └── Benchmarks (LexGLUE)
├── Information extraction & facts
│   ├── Sequence tagging / BiLSTM-CRF
│   └── Generative / seq2seq IE with provenance
├── Retrieval-augmented & agentic QA
│   ├── Classic RAG
│   ├── Reflective / corrective RAG (Self-RAG, CRAG)
│   └── Legal multi-agent & citation audit systems
├── Chunking & long-document retrieval
│   └── Hierarchical / multi-scale parent–child indexing
└── Summarization & reporting
    ├── Plain-English / abstractive simplification
    └── Party-specific obligation summaries
```

---

## 4. Clause Classification and Contract Understanding

### 4.1 CUAD — Contract Understanding Atticus Dataset (Hendrycks et al., 2021)

**PDF:** [`pdfs/01_Hendrycks_2021_CUAD.pdf`](pdfs/01_Hendrycks_2021_CUAD.pdf) · arXiv:[2103.06268](https://arxiv.org/abs/2103.06268)

CUAD provides **510 commercial contracts** with **~13,101 expert annotations** across **41 clause categories** (termination, governing law, anti-assignment, etc.). The task is span extraction: highlight the text lawyers should review for each label. Transformer models show nascent performance that depends strongly on architecture and training size; the authors emphasize large remaining headroom.

**Relevance to DocIntel:** DocIntel’s clause taxonomy and CUAD evaluation scripts align directly with this benchmark. DocIntel differs by embedding clause labels inside a full ingest → facts → RAG → PDF product loop rather than treating extraction as a standalone benchmark task.

### 4.2 LEDGAR — Multi-label Provision Classification (Tuggener et al., 2020)

**PDF:** [`pdfs/02_Tuggener_2020_LEDGAR.pdf`](pdfs/02_Tuggener_2020_LEDGAR.pdf) · ACL Anthology [2020.lrec-1.155](https://aclanthology.org/2020.lrec-1.155/)

LEDGAR scrapes SEC EDGAR Exhibit-10 contracts into a large multilabel corpus (~100k provisions, >12k labels in the raw crawl; LexGLUE uses a cleaned 100-class subset). It established large-scale **topic classification of contract paragraphs** as a standard Legal NLP task.

**Relevance:** Supports DocIntel’s design choice of classifying clause/chunk units rather than only answering free-form questions. LEDGAR is document-provision classification; DocIntel adds hierarchical chunks, confidence scores, and downstream fact/Q&A reuse.

### 4.3 CLAUDETTE — Unfair Clause Detection (Lippi et al., 2019)

**PDF:** [`pdfs/04_Lippi_2019_CLAUDETTE.pdf`](pdfs/04_Lippi_2019_CLAUDETTE.pdf) · arXiv:[1805.01217](https://arxiv.org/abs/1805.01217)

CLAUDETTE detects **potentially unfair clauses** in online Terms of Service (sentence classification; ensemble ~81% F1). Categories include unilateral change, jurisdiction, arbitration, etc.

**Relevance:** Shows early production-oriented clause risk detection. DocIntel focuses on **descriptive clause typing + facts + grounded QA**, not consumer-unfairness labeling, but shares the sentence/clause unit of analysis.

### 4.4 Contract Element Extraction & Deontic Classification (Chalkidis et al., 2017–2018)

**PDFs:**

- [`pdfs/05_Chalkidis_2017_Contract_Element_Extraction.pdf`](pdfs/05_Chalkidis_2017_Contract_Element_Extraction.pdf)
- [`pdfs/06_Chalkidis_2018_Obligation_Prohibition_Hierarchical_RNN.pdf`](pdfs/06_Chalkidis_2018_Obligation_Prohibition_Hierarchical_RNN.pdf) · arXiv:[1805.03871](https://arxiv.org/abs/1805.03871)

BiLSTM (+ CRF / stacked LSTM) models outperform earlier sliding-window classifiers for extracting contract elements (parties, dates, governing law). Hierarchical BiLSTMs with self-attention improve **obligation / prohibition** sentence classification by capturing discourse beyond a single sentence.

**Relevance:** Direct methodological ancestors of DocIntel’s clause classifier and fact engine. DocIntel modernizes the stack (embeddings + optional LLM enrichment) while keeping the same insight: **legal meaning is often sentence- and section-scoped**.

### 4.5 NDA Clause Classification (McCarroll et al., 2025)

**PDF:** [`pdfs/23_McCarroll_2025_NDA_Clause_Classification.pdf`](pdfs/23_McCarroll_2025_NDA_Clause_Classification.pdf)

Empirical study of 26 mutually exclusive NDA clause classes. On a **small imbalanced** set, SVM/XGBoost beat LSTM even with pretrained embeddings—reminding practitioners that deep models are not automatically best for scarce legal labels.

**Relevance:** Justifies DocIntel’s hybrid stance (deterministic/lightweight classifiers with optional LLM assist) and graceful degradation without an LLM.

### 4.6 Survey of Legal Contract Classification (2025)

**PDF:** [`pdfs/07_Survey_2025_Legal_Contract_Classification.pdf`](pdfs/07_Survey_2025_Legal_Contract_Classification.pdf) · arXiv:[2507.21108](https://arxiv.org/abs/2507.21108)

First comprehensive LCC survey: seven classification task types, fourteen English contract datasets, and a taxonomy of Traditional ML → Deep Learning → Transformers, plus evaluation practices and limits.

**Relevance:** Meta-framework for positioning DocIntel’s clause module within the wider LCC landscape.

### 4.7 LexGLUE (Chalkidis et al., 2021/2022)

**PDF:** [`pdfs/08_Chalkidis_2021_LexGLUE.pdf`](pdfs/08_Chalkidis_2021_LexGLUE.pdf) · arXiv:[2110.00976](https://arxiv.org/abs/2110.00976)

LexGLUE aggregates seven English legal NLU tasks (including LEDGAR) into a standardized benchmark and shows legal-domain pretrained models generally outperform generic ones.

**Relevance:** Broader evaluation context; DocIntel’s CUAD-oriented eval is complementary rather than LexGLUE-complete.

---

## 5. Document-Level Inference and Evidence

### 5.1 ContractNLI (Koreeda & Manning, 2021)

**PDF:** [`pdfs/03_Koreeda_Manning_2021_ContractNLI.pdf`](pdfs/03_Koreeda_Manning_2021_ContractNLI.pdf) · arXiv:[2110.01799](https://arxiv.org/abs/2110.01799)

607 NDAs annotated for **document-level NLI** over 17 fixed hypotheses (Entailment / Contradiction / NotMentioned) **plus evidence spans**. Strong baselines treat evidence as multi-label span classification and use careful segmentation for long contracts. Linguistic phenomena such as negation-by-exception make the task hard.

**Relevance:** Closest academic cousin to DocIntel’s “answer only from evidence / abstain when missing” philosophy. DocIntel operationalizes a similar grounding idea via RAG + fact tools + self-verify rather than fixed-hypothesis NLI.

### 5.2 Sequence-to-Sequence Legal IE (Palmaka / related 2022 work)

**PDF:** [`pdfs/20_Palmaka_2022_Seq2Seq_Legal_IE.pdf`](pdfs/20_Palmaka_2022_Seq2Seq_Legal_IE.pdf) · arXiv:[2201.05658](https://arxiv.org/abs/2201.05658)

Seq2seq models jointly extract fields into structured answers and introduce **sentence-ID sentinels** so generative outputs remain auditable against source text.

**Relevance:** Conceptual match to DocIntel’s verified facts (value + evidence span / page). DocIntel emphasizes corroboration and sentence-scoped extraction rather than pure generative decoding.

---

## 6. Retrieval-Augmented and Agentic Question Answering

### 6.1 Foundational RAG (Lewis et al., 2020)

**PDF:** [`pdfs/09_Lewis_2020_RAG.pdf`](pdfs/09_Lewis_2020_RAG.pdf) · arXiv:[2005.11401](https://arxiv.org/abs/2005.11401)

Combines a neural retriever (DPR-style non-parametric memory) with a seq2seq generator. Established retrieve-then-generate as the default pattern for knowledge-intensive NLP.

**Relevance:** Architectural root of DocIntel’s `/ask` path (vector + keyword retrieve → generate with sources).

### 6.2 Self-RAG (Asai et al., 2024)

**PDF:** [`pdfs/10_Asai_2024_SelfRAG.pdf`](pdfs/10_Asai_2024_SelfRAG.pdf) · arXiv:[2310.11511](https://arxiv.org/abs/2310.11511)

Trains an LM to **adaptively retrieve** and emit **reflection tokens** that critique relevance, support, and utility—improving factuality and citation quality versus naïve RAG.

**Relevance:** Parallel to DocIntel’s plan → retrieve → reflect → answer → self-verify loop (`AGENTIC_RAG`).

### 6.3 CRAG — Corrective RAG (Yan et al., 2024)

**PDF:** [`pdfs/11_Yan_2024_CRAG.pdf`](pdfs/11_Yan_2024_CRAG.pdf) · arXiv:[2401.15884](https://arxiv.org/abs/2401.15884)

A retrieval evaluator triggers Correct / Incorrect / Ambiguous actions, optionally discarding bad retrievals, refining knowledge strips, or falling back to broader search.

**Relevance:** Motivates DocIntel’s retry-on-failed-verification and abstention when evidence is weak.

### 6.4 Legal-R1 — Agentic Evidence-Based Legal Reasoning (2026)

**PDF:** [`pdfs/12_LegalR1_2026_Agentic_Legal_Retrieval.pdf`](pdfs/12_LegalR1_2026_Agentic_Legal_Retrieval.pdf) · arXiv:[2610.18611](https://arxiv.org/abs/2610.18611)  
*(download may require retry if arXiv rate-limits; abstract/HTML always available)*

Multi-agent workflow (Lawyer / Legal Assistant / Judge) for authority-aware retrieval and grounded answers on Chinese legal benchmarks.

**Relevance:** Same agentic decomposition idea as DocIntel, but oriented to statutes/precedent rather than a single uploaded contract workstation.

### 6.5 L-MARS — Legal Multi-Agent System with Citation Audit (2025)

**PDF:** [`pdfs/13_LMARS_2025_Legal_MultiAgent_Citation.pdf`](pdfs/13_LMARS_2025_Legal_MultiAgent_Citation.pdf) · arXiv:[2509.00761](https://arxiv.org/abs/2509.00761)

Shows that multi-turn judge loops improve **citation faithfulness** far more than raw accuracy; introduces Faith-Search to repair unreachable citations.

**Relevance:** Reinforces DocIntel’s product mantra “grounded by default” and page-linked sources over fluent but uncited answers.

### 6.6 Legal-DC / LegRAG (2026)

**PDF:** [`pdfs/24_LegalDC_2026_Legal_Document_RAG.pdf`](pdfs/24_LegalDC_2026_Legal_Document_RAG.pdf) · arXiv:[2603.11772](https://arxiv.org/abs/2603.11772)

Benchmark of 480 legal documents / 2,475 QA pairs with clause-level references, plus LegRAG: clause-aware indexing, dual-path retrieval, and generate–verify–re-retrieve self-reflection.

**Relevance:** Extremely close system paper to DocIntel’s RAG design (clause-aware chunks + self-reflection). DocIntel additionally ships verified facts, OCR hybrid extract, and PDF export UI.

### 6.7 GANDR — Claim Auditing for Legal Answers (2026)

**PDF:** [`pdfs/22_GANDR_2026_Claim_Auditing_Legal_Answers.pdf`](pdfs/22_GANDR_2026_Claim_Auditing_Legal_Answers.pdf) · arXiv:[2609.10293](https://arxiv.org/abs/2609.10293)

Argues whole-answer scores hide fabricated citations; proposes **per-claim** verification for legal answer generation.

**Relevance:** Aligns with DocIntel’s fact tool + self-verify step; suggests a future hardening path (claim-level audit in the agent trace).

### 6.8 CiteGuard-RAG (2026)

**PDF:** [`pdfs/21_CiteGuardRAG_2026_Evidence_Grounded_QA.pdf`](pdfs/21_CiteGuardRAG_2026_Evidence_Grounded_QA.pdf) · arXiv:[2609.15830](https://arxiv.org/abs/2609.15830)

Validation-centered grounded QA; ablations show grounded accuracy collapses when validation is removed even if retrieval stays fixed.

**Relevance:** Empirical support for DocIntel keeping verification as a first-class stage, not an optional polish.

---

## 7. Hierarchical Chunking and Long-Document Retrieval

### 7.1 HiChunk (2025)

**PDF:** [`pdfs/14_HiChunk_2025_Hierarchical_Chunking.pdf`](pdfs/14_HiChunk_2025_Hierarchical_Chunking.pdf) · arXiv:[2509.11552](https://arxiv.org/abs/2509.11552)

Introduces HiCBench and a multi-level chunking framework with Auto-Merge upward aggregation, arguing that chunk quality is under-evaluated in standard RAG benchmarks.

### 7.2 MacRAG (2025)

**PDF:** [`pdfs/15_MacRAG_2025_MultiScale_RAG.pdf`](pdfs/15_MacRAG_2025_MultiScale_RAG.pdf) · arXiv:[2505.06569](https://arxiv.org/abs/2505.06569)

Compress → slice → scale-up: retrieve fine slices, map to parent chunks, re-rank, and expand context adaptively.

### 7.3 Hierarchical Re-ranker Retriever — HRR (2025)

**PDF:** [`pdfs/16_HRR_2025_Hierarchical_Reranker.pdf`](pdfs/16_HRR_2025_Hierarchical_Reranker.pdf) · arXiv:[2503.02401](https://arxiv.org/abs/2503.02401)

Sentence / mid-size children for precision retrieval; larger parents for generation context, with hierarchical re-ranking.

**Relevance (all three):** DocIntel’s **parent/child hierarchical chunking** (embed children; preserve section-aware parents) sits squarely in this emerging consensus. Research confirms the design DocIntel already uses in production code.

---

## 8. Legal / Contract Summarization

### 8.1 Plain English Summarization of Contracts (Manor & Li, 2019)

**PDF:** [`pdfs/17_Manor_Li_2019_Plain_English_Contract_Summarization.pdf`](pdfs/17_Manor_Li_2019_Plain_English_Contract_Summarization.pdf) · arXiv:[1906.00424](https://arxiv.org/abs/1906.00424)

Defines plain-English summarization of unilateral contracts; shows extractive baselines fail because the task needs abstraction, compression, and style transfer.

### 8.2 ContraSum — Party-Specific Obligation Summaries (2022)

**PDF:** [`pdfs/18_ContraSum_2022_Party_Specific_Contract_Summary.pdf`](pdfs/18_ContraSum_2022_Party_Specific_Contract_Summary.pdf) · arXiv:[2212.09825](https://arxiv.org/abs/2212.09825)

Extractive system that categorizes obligations / entitlements / prohibitions per party and ranks importance via expert pairwise comparisons (~293k pairs on leases).

### 8.3 Legal Summarization Survey (Akter et al., 2025)

**PDF:** [`pdfs/19_Akter_2025_Legal_Summarization_Survey.pdf`](pdfs/19_Akter_2025_Legal_Summarization_Survey.pdf) · arXiv:[2501.17830](https://arxiv.org/abs/2501.17830)

Systematic survey of 120+ transformer-era legal summarization papers: extractive / abstractive / hybrid methods, datasets, and evaluation challenges.

**Relevance:** DocIntel’s plain-language clause summaries (`LLM_PLAIN_SUMMARIES`) with **verify-before-keep** against the original excerpt follow the literature’s caution that unconstrained abstraction drifts from the source.

---

## 9. Comparative Analysis vs DocIntel

| System / Paper | Domain | Clause labels | Structured facts | Hierarchical chunks | Grounded QA | Self-verify / abstain | End-user report UI |
|----------------|--------|---------------|------------------|---------------------|-------------|------------------------|--------------------|
| CUAD baselines | Contracts | ✓ (41 spans) | ✗ | ✗ | ✗ | ✗ | ✗ |
| LEDGAR classifiers | Contracts | ✓ (topics) | ✗ | ✗ | ✗ | ✗ | ✗ |
| CLAUDETTE | ToS unfairness | ✓ (risk) | ✗ | ✗ | ✗ | ✗ | limited |
| ContractNLI | NDAs | via hypotheses | evidence spans | segmentation | NLI not free QA | NotMentioned ≈ abstain | ✗ |
| Classic RAG | General | ✗ | ✗ | flat chunks | ✓ | weak | ✗ |
| Self-RAG / CRAG | General | ✗ | ✗ | varies | ✓ | ✓ | ✗ |
| Legal-DC / LegRAG | Legal docs | clause-aware index | references | clause split | ✓ | ✓ | research |
| L-MARS / Legal-R1 | Legal QA | indirect | citation audit | agentic | ✓ | ✓ | research |
| **DocIntel (this project)** | Contracts (+scans) | ✓ curated | ✓ verified facts | ✓ parent/child | ✓ agentic RAG | ✓ retry/abstain | ✓ PDF + UI |

**DocIntel’s distinctive combination:** hybrid OCR ingest + hierarchical indexing + clause classification + **verified fact engine** + agentic grounded QA + official PDF export in one student-deployable stack.

---

## 10. Research Gaps and How DocIntel Addresses Them

1. **Benchmark vs product gap** — Many papers release datasets/models without an operable ingest UI. DocIntel closes this for classroom demonstration.
2. **Facts as first-class citizens** — Prior work often treats numbers/dates as incidental NER; DocIntel stores corroborated sentence-scoped facts reused by Q&A and reports.
3. **Groundedness under failure** — Self-RAG/CRAG/GANDR show verification matters; DocIntel adopts plan–retrieve–reflect–verify with deterministic fallbacks when the LLM is down.
4. **Chunking undervalued** — HiChunk/MacRAG/HRR show hierarchy helps; DocIntel implements parent/child windows with section titles preserved.
5. **Multilingual / scanned contracts** — Academic English EDGAR corpora dominate; DocIntel adds Sarvam Indic OCR + Tesseract fallback (practical gap-filling).
6. **Open evaluation debt** — Stronger claim-level citation audits (GANDR/CiteGuard) and broader LexGLUE-style suites remain future work beyond CUAD-oriented scripts.

---

## 11. Synthesis for the Project Report

Across a decade of Legal NLP, the field moved from **rule/sliding-window extractors → BiLSTM-CRF → Transformers on CUAD/LEDGAR/ContractNLI → RAG → reflective/agentic grounded systems**. DocIntel sits at the recent end of that trajectory: it is not a single-task model paper, but an **integrated document-intelligence architecture** that reuses the best ideas from each strand:

- **CUAD / LEDGAR / Chalkidis** → what to label and extract,
- **ContractNLI / seq2seq IE** → evidence and abstention,
- **Lewis / Self-RAG / CRAG / Legal-DC** → how to ask safely,
- **HiChunk / MacRAG / HRR** → how to chunk long contracts,
- **Manor & Li / ContraSum** → how to explain clauses in plain language.

Together, the surveyed literature validates DocIntel’s design choices and clarifies where academic benchmarks end and an engineering workstation must begin.

---

## 12. Paper Inventory (Downloaded PDFs)

All files live in [`docs/literature/pdfs/`](pdfs/).

| # | File | Citation key / topic | Venue / ID |
|---|------|----------------------|------------|
| 01 | `01_Hendrycks_2021_CUAD.pdf` | CUAD contract review dataset | NeurIPS Datasets 2021; arXiv:2103.06268 |
| 02 | `02_Tuggener_2020_LEDGAR.pdf` | LEDGAR provision classification | LREC 2020 |
| 03 | `03_Koreeda_Manning_2021_ContractNLI.pdf` | ContractNLI | Findings EMNLP 2021; arXiv:2110.01799 |
| 04 | `04_Lippi_2019_CLAUDETTE.pdf` | Unfair ToS clause detection | AI & Law; arXiv:1805.01217 |
| 05 | `05_Chalkidis_2017_Contract_Element_Extraction.pdf` | BiLSTM contract element IE | JURIX 2017 |
| 06 | `06_Chalkidis_2018_Obligation_Prohibition_Hierarchical_RNN.pdf` | Obligation/prohibition H-RNN | ACL 2018; arXiv:1805.03871 |
| 07 | `07_Survey_2025_Legal_Contract_Classification.pdf` | LCC survey | AI Review; arXiv:2507.21108 |
| 08 | `08_Chalkidis_2021_LexGLUE.pdf` | LexGLUE benchmark | ACL 2022; arXiv:2110.00976 |
| 09 | `09_Lewis_2020_RAG.pdf` | Foundational RAG | NeurIPS 2020; arXiv:2005.11401 |
| 10 | `10_Asai_2024_SelfRAG.pdf` | Self-RAG | ICLR 2024; arXiv:2310.11511 |
| 11 | `11_Yan_2024_CRAG.pdf` | Corrective RAG | arXiv:2401.15884 |
| 12 | `12_LegalR1_2026_Agentic_Legal_Retrieval.pdf` | Legal-R1 agentic retrieval | arXiv:2610.18611 |
| 13 | `13_LMARS_2025_Legal_MultiAgent_Citation.pdf` | L-MARS citation faithfulness | arXiv:2509.00761 |
| 14 | `14_HiChunk_2025_Hierarchical_Chunking.pdf` | HiChunk / HiCBench | arXiv:2509.11552 |
| 15 | `15_MacRAG_2025_MultiScale_RAG.pdf` | MacRAG multi-scale context | arXiv:2505.06569 |
| 16 | `16_HRR_2025_Hierarchical_Reranker.pdf` | Hierarchical Re-ranker Retriever | arXiv:2503.02401 |
| 17 | `17_Manor_Li_2019_Plain_English_Contract_Summarization.pdf` | Plain English contract summaries | arXiv:1906.00424 |
| 18 | `18_ContraSum_2022_Party_Specific_Contract_Summary.pdf` | ContraSum party-specific summary | arXiv:2212.09825 |
| 19 | `19_Akter_2025_Legal_Summarization_Survey.pdf` | Legal summarization survey | arXiv:2501.17830 |
| 20 | `20_Palmaka_2022_Seq2Seq_Legal_IE.pdf` | Seq2seq legal/registration IE | arXiv:2201.05658 |
| 21 | `21_CiteGuardRAG_2026_Evidence_Grounded_QA.pdf` | CiteGuard-RAG | arXiv:2609.15830 |
| 22 | `22_GANDR_2026_Claim_Auditing_Legal_Answers.pdf` | GANDR claim auditing | arXiv:2609.10293 |
| 23 | `23_McCarroll_2025_NDA_Clause_Classification.pdf` | NDA clause ML comparison | SN Computer Science 2025 |
| 24 | `24_LegalDC_2026_Legal_Document_RAG.pdf` | Legal-DC / LegRAG | arXiv:2603.11772 |

---

## 13. Suggested BibTeX Seeds (for the report)

```bibtex
@inproceedings{hendrycks2021cuad,
  title={CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review},
  author={Hendrycks, Dan and Burns, Collin and Chen, Anya and Ball, Spencer},
  booktitle={NeurIPS Datasets and Benchmarks},
  year={2021}
}
@inproceedings{tuggener2020ledgar,
  title={{LEDGAR}: A Large-Scale Multi-label Corpus for Text Classification of Legal Provisions in Contracts},
  author={Tuggener, Don and von D{\"a}niken, Pius and Peetz, Thomas and Cieliebak, Mark},
  booktitle={LREC},
  year={2020}
}
@inproceedings{koreeda2021contractnli,
  title={{ContractNLI}: A Dataset for Document-level Natural Language Inference for Contracts},
  author={Koreeda, Yuta and Manning, Christopher D.},
  booktitle={Findings of EMNLP},
  year={2021}
}
@inproceedings{lewis2020rag,
  title={Retrieval-Augmented Generation for Knowledge-Intensive {NLP} Tasks},
  author={Lewis, Patrick and others},
  booktitle={NeurIPS},
  year={2020}
}
@inproceedings{asai2024selfrag,
  title={{Self-RAG}: Learning to Retrieve, Generate, and Critique through Self-Reflection},
  author={Asai, Akari and Wu, Zeqiu and Wang, Yizhong and Sil, Avirup and Hajishirzi, Hannaneh},
  booktitle={ICLR},
  year={2024}
}
```

*(Full BibTeX for all 24 entries can be expanded from the arXiv/ACL IDs in §12.)*

---

## 14. References (Inline List)

1. Hendrycks et al. (2021). *CUAD*. NeurIPS Datasets.  
2. Tuggener et al. (2020). *LEDGAR*. LREC.  
3. Koreeda & Manning (2021). *ContractNLI*. Findings of EMNLP.  
4. Lippi et al. (2019). *CLAUDETTE*. Artificial Intelligence and Law.  
5. Chalkidis et al. (2017). Deep learning for contract element extraction. JURIX.  
6. Chalkidis et al. (2018). Obligation and prohibition extraction using hierarchical RNNs. ACL.  
7. Survey of classification tasks for legal contracts (2025). Artificial Intelligence Review / arXiv:2507.21108.  
8. Chalkidis et al. (2022). *LexGLUE*. ACL.  
9. Lewis et al. (2020). Retrieval-Augmented Generation. NeurIPS.  
10. Asai et al. (2024). *Self-RAG*. ICLR.  
11. Yan et al. (2024). Corrective Retrieval Augmented Generation. arXiv:2401.15884.  
12. Legal-R1 (2026). Agentic retrieval for evidence-based legal reasoning. arXiv:2610.18611.  
13. L-MARS (2025). Legal multi-agent system with citation-faithfulness audit. arXiv:2509.00761.  
14. HiChunk (2025). Hierarchical chunking for RAG. arXiv:2509.11552.  
15. MacRAG (2025). Multi-scale adaptive context RAG. arXiv:2505.06569.  
16. HRR (2025). Hierarchical Re-ranker Retriever. arXiv:2503.02401.  
17. Manor & Li (2019). Plain English summarization of contracts.  
18. ContraSum (2022). Party-specific contract summarization. arXiv:2212.09825.  
19. Akter et al. (2025). Comprehensive survey on legal summarization. arXiv:2501.17830.  
20. Seq2seq models for legal/registration IE (2022). arXiv:2201.05658.  
21. CiteGuard-RAG (2026). Validation-centered evidence-grounded QA. arXiv:2609.15830.  
22. GANDR (2026). Claim auditing for verifiable legal answers. arXiv:2609.10293.  
23. McCarroll et al. (2025). Shallow vs deep learning for NDA clause classification.  
24. Legal-DC / LegRAG (2026). Benchmarking RAG for legal documents. arXiv:2603.11772.

---

*End of literature survey. Companion artifacts: open-access PDFs in `docs/literature/pdfs/`.*
