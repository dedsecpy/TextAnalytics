"""
CUAD evaluation via real DocumentPipeline (ingest_file + ask).

Fast mode (default): same pipeline classes/path, but turns off expensive
optional LLM enrichment so the full 510-doc set can finish quickly:
  - fact_llm_discovery=False
  - llm_plain_summaries=False
  - agentic_rag=False  (single-shot retrieve + answer)
  - ocr_min_chars_per_page=0  (CUAD PDFs are text-native)

  python scripts/eval_cuad.py --reset --workers 6
  python scripts/eval_cuad.py --no-fast          # full LLM enrichment (slow)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Settings, get_settings  # noqa: E402
from app.services.pipeline import DocumentPipeline  # noqa: E402

REPO = ROOT.parent
CUAD_ROOT = REPO / "test" / "cuad" / "CUAD_v1"
OUT_DIR = ROOT / "data" / "cuad_eval"

_PROGRESS_LOCK = threading.Lock()

CUAD_TO_DOCINTEL: Dict[str, str] = {
    "Termination For Convenience": "termination",
    "Notice Period To Terminate Renewal": "termination",
    "Post-Termination Services": "termination",
    "Cap On Liability": "liability",
    "Uncapped Liability": "liability",
    "Liquidated Damages": "liability",
    "Ip Ownership Assignment": "intellectual_property",
    "Joint Ip Ownership": "intellectual_property",
    "License Grant": "intellectual_property",
    "Non-Transferable License": "intellectual_property",
    "Affiliate License-Licensor": "intellectual_property",
    "Affiliate License-Licensee": "intellectual_property",
    "Unlimited/All-You-Can-Eat-License": "intellectual_property",
    "Irrevocable Or Perpetual License": "intellectual_property",
    "Source Code Escrow": "intellectual_property",
    "Warranty Duration": "warranty",
    "Governing Law": "governing_law",
    "Audit Rights": "obligations",
    "Minimum Commitment": "payment",
    "Price Restrictions": "payment",
    "Revenue/Profit Sharing": "payment",
    "Volume Restriction": "payment",
    "Renewal Term": "renewal",
    "Non-Compete": "obligations",
    "No-Solicit Of Customers": "obligations",
    "No-Solicit Of Employees": "obligations",
    "Exclusivity": "obligations",
    "Insurance": "other",
    "Anti-Assignment": "other",
    "Change Of Control": "other",
    "Most Favored Nation": "other",
    "Rofr/Rofo/Rofn": "other",
    "Competitive Restriction Exception": "other",
    "Non-Disparagement": "other",
    "Covenant Not To Sue": "other",
    "Third Party Beneficiary": "other",
}

QA_PRIORITY = [
    "Cap On Liability",
    "Governing Law",
    "Termination For Convenience",
    "Notice Period To Terminate Renewal",
    "Warranty Duration",
    "License Grant",
    "Ip Ownership Assignment",
    "Audit Rights",
    "Renewal Term",
    "Post-Termination Services",
]

QA_PROMPTS = {
    "Cap On Liability": "What is the limitation or cap on liability?",
    "Governing Law": "What is the governing law of this contract?",
    "Termination For Convenience": "Can a party terminate for convenience, and under what terms?",
    "Notice Period To Terminate Renewal": "What notice period is required to terminate renewal?",
    "Warranty Duration": "What is the warranty duration?",
    "License Grant": "What license grant terms are in this contract?",
    "Ip Ownership Assignment": "Who owns the intellectual property / work product?",
    "Audit Rights": "What audit rights does this contract provide?",
    "Renewal Term": "What are the renewal term provisions?",
    "Post-Termination Services": "What post-termination services are required?",
}


def _norm(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(text: str) -> List[str]:
    return _norm(text).split()


def squad_em(prediction: str, golds: Sequence[str]) -> float:
    pred = _norm(prediction)
    return float(any(pred == _norm(g) for g in golds if g.strip()))


def squad_token_f1(prediction: str, golds: Sequence[str]) -> float:
    pred_toks = _tokens(prediction)
    if not pred_toks:
        return 0.0
    best = 0.0
    for gold in golds:
        gold_toks = _tokens(gold)
        if not gold_toks:
            continue
        common = Counter(pred_toks) & Counter(gold_toks)
        num = sum(common.values())
        if not num:
            continue
        p = num / len(pred_toks)
        r = num / len(gold_toks)
        best = max(best, (2 * p * r / (p + r)) if (p + r) else 0.0)
    return best


def contains_any_gold(prediction: str, golds: Sequence[str]) -> bool:
    pred = _norm(prediction)
    for g in golds:
        ng = _norm(g)
        if len(ng) >= 6 and (ng in pred or pred in ng):
            return True
        if 0 < len(ng) < 6 and ng in pred.split():
            return True
    return False


def extract_category(question: str) -> str:
    m = re.search(r'"([^"]+)"', question)
    return m.group(1) if m else question[:80]


def load_cuad(cuad_root: Path):
    data = json.loads((cuad_root / "CUAD_v1.json").read_text(encoding="utf-8"))
    return data["data"]


def resolve_file(title: str, index: Dict[str, Path]) -> Optional[Path]:
    key = title.lower().strip()
    if key in index:
        return index[key]
    for stem, path in index.items():
        if stem.startswith(key) or key.startswith(stem) or key in stem or stem in key:
            return path
    return None


def build_file_index(cuad_root: Path, prefer_txt: bool) -> Dict[str, Path]:
    """Prefer CUAD TXT (same text as PDF) for speed; fall back to PDF."""
    index: Dict[str, Path] = {}
    if prefer_txt:
        txt_dir = cuad_root / "full_contract_txt"
        if txt_dir.exists():
            for p in txt_dir.glob("*.txt"):
                index[p.stem.lower()] = p
    pdf_dir = cuad_root / "full_contract_pdf"
    for p in pdf_dir.rglob("*.pdf"):
        index.setdefault(p.stem.lower(), p)
    return index


def gt_for_doc(doc: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for para in doc.get("paragraphs") or []:
        for qa in para.get("qas") or []:
            cat = extract_category(qa.get("question") or "")
            answers = [a.get("text") or "" for a in (qa.get("answers") or []) if a.get("text")]
            out[cat] = {
                "answers": answers,
                "has_answer": (not qa.get("is_impossible")) and bool(answers),
            }
    return out


def mapped_gt_labels(gt: Dict[str, Dict[str, Any]]) -> Set[str]:
    labels: Set[str] = set()
    for cat, meta in gt.items():
        if meta.get("has_answer") and cat in CUAD_TO_DOCINTEL:
            labels.add(CUAD_TO_DOCINTEL[cat])
    return labels


def pick_qa(gt: Dict[str, Dict[str, Any]]) -> Optional[Tuple[str, str, List[str]]]:
    for cat in QA_PRIORITY:
        meta = gt.get(cat)
        if meta and meta.get("has_answer"):
            return cat, QA_PROMPTS[cat], list(meta["answers"])
    for cat, meta in gt.items():
        if cat in CUAD_TO_DOCINTEL and meta.get("has_answer"):
            return cat, QA_PROMPTS.get(cat, f"What does this contract say about {cat}?"), list(meta["answers"])
    return None


def score_set(pred: Set[str], gt: Set[str]) -> Dict[str, int]:
    universe = set(CUAD_TO_DOCINTEL.values())
    p, g = pred & universe, gt & universe
    return {"tp": len(p & g), "fp": len(p - g), "fn": len(g - p)}


def prf(tp: int, fp: int, fn: int) -> Dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def load_done(path: Path) -> Set[str]:
    done: Set[str] = set()
    if not path.exists():
        return done
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            done.add(json.loads(line)["title"])
        except Exception:
            continue
    return done


def append_row(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _PROGRESS_LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def apply_fast_settings(settings: Settings) -> Dict[str, Any]:
    """Same DocumentPipeline; strip network-heavy options for full-set throughput."""
    before = {
        "fact_llm_discovery": settings.fact_llm_discovery,
        "llm_plain_summaries": settings.llm_plain_summaries,
        "agentic_rag": settings.agentic_rag,
        "ocr_min_chars_per_page": settings.ocr_min_chars_per_page,
        "llm_max_tokens": settings.llm_max_tokens,
        "retrieval_top_k": settings.retrieval_top_k,
        "rerank_top_k": settings.rerank_top_k,
        "embedding_provider": settings.embedding_provider,
        "llm_api_key_set": bool(settings.llm_api_key),
        "database_url_set": bool(settings.database_url),
    }
    settings.fact_llm_discovery = False
    settings.llm_plain_summaries = False
    settings.agentic_rag = False
    settings.ocr_min_chars_per_page = 0
    settings.llm_max_tokens = min(settings.llm_max_tokens, 256)
    settings.retrieval_top_k = min(settings.retrieval_top_k, 6)
    settings.rerank_top_k = min(settings.rerank_top_k, 3)
    # Local hash vectors = no Bedrock round-trips; still goes through Embedder.
    settings.embedding_provider = "hash"
    # Extractive answers via pipeline.ask (AnswerGenerator fallback when LLM off).
    settings.llm_api_key = ""
    # Avoid remote DB latency/locks under parallel workers.
    settings.database_url = ""
    return {
        "before": before,
        "after": {
            "fact_llm_discovery": settings.fact_llm_discovery,
            "llm_plain_summaries": settings.llm_plain_summaries,
            "agentic_rag": settings.agentic_rag,
            "ocr_min_chars_per_page": settings.ocr_min_chars_per_page,
            "llm_max_tokens": settings.llm_max_tokens,
            "retrieval_top_k": settings.retrieval_top_k,
            "rerank_top_k": settings.rerank_top_k,
            "embedding_provider": settings.embedding_provider,
            "llm_api_key_set": bool(settings.llm_api_key),
            "database_url_set": bool(settings.database_url),
            "qa_mode": "extractive_via_pipeline.ask",
        },
    }


def aggregate(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    tp = fp = fn = 0
    per = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    ingest_ok = 0
    ingest_ms: List[float] = []
    ems: List[float] = []
    f1s: List[float] = []
    contain: List[float] = []
    abstain: List[float] = []
    ask_ms: List[float] = []

    for r in rows:
        if not r.get("ingest_ok"):
            continue
        ingest_ok += 1
        if r.get("ingest_ms") is not None:
            ingest_ms.append(float(r["ingest_ms"]))
        cs = r.get("clause_scores") or {}
        tp += cs.get("tp", 0)
        fp += cs.get("fp", 0)
        fn += cs.get("fn", 0)
        for lab, sc in (r.get("per_label") or {}).items():
            for k in ("tp", "fp", "fn"):
                per[lab][k] += sc.get(k, 0)
        qa = r.get("qa")
        if not qa or qa.get("error"):
            continue
        ems.append(float(qa.get("em") or 0.0))
        f1s.append(float(qa.get("f1") or 0.0))
        contain.append(1.0 if qa.get("contains_gold") else 0.0)
        abstain.append(1.0 if qa.get("abstained") else 0.0)
        if qa.get("ask_ms") is not None:
            ask_ms.append(float(qa["ask_ms"]))

    per_label = {
        lab: {**sc, **prf(sc["tp"], sc["fp"], sc["fn"]), "support": sc["tp"] + sc["fn"]}
        for lab, sc in sorted(per.items())
    }
    macro_f1 = (
        sum(v["f1"] for v in per_label.values()) / len(per_label) if per_label else 0.0
    )

    def _mean(xs: List[float]) -> Optional[float]:
        return sum(xs) / len(xs) if xs else None

    def _pct(xs: List[float], p: float) -> Optional[float]:
        if not xs:
            return None
        xs = sorted(xs)
        i = min(len(xs) - 1, max(0, int(round((p / 100.0) * (len(xs) - 1)))))
        return xs[i]

    micro = prf(tp, fp, fn)
    return {
        "n_documents": len(rows),
        "ingest_success": ingest_ok,
        "ingest_success_rate": ingest_ok / len(rows) if rows else 0.0,
        "clause_detection": {
            **micro,
            "micro_precision": micro["precision"],
            "micro_recall": micro["recall"],
            "micro_f1": micro["f1"],
            "macro_f1": macro_f1,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "per_label": per_label,
        },
        "qa": {
            "n": len(ems),
            "exact_match": _mean(ems),
            "token_f1": _mean(f1s),
            "contains_gold_rate": _mean(contain),
            "abstain_rate": _mean(abstain),
        },
        "latency_ms": {
            "ingest_mean": _mean(ingest_ms),
            "ingest_p50": _pct(ingest_ms, 50),
            "ingest_p95": _pct(ingest_ms, 95),
            "ask_mean": _mean(ask_ms),
            "ask_p50": _pct(ask_ms, 50),
            "ask_p95": _pct(ask_ms, 95),
        },
    }


def make_plots(summary: Dict[str, Any], rows: List[Dict[str, Any]], plots_dir: Path) -> List[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plots_dir.mkdir(parents=True, exist_ok=True)
    saved: List[str] = []

    per = summary["clause_detection"]["per_label"]
    if per:
        labels = list(per.keys())
        f1s = [per[l]["f1"] for l in labels]
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.bar(labels, f1s, color="#234E9B")
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("F1")
        ax.set_title("CUAD → DocIntel clause detection F1")
        ax.tick_params(axis="x", rotation=35, labelsize=8)
        fig.tight_layout()
        p = plots_dir / "clause_f1_per_label.png"
        fig.savefig(p, dpi=160)
        plt.close(fig)
        saved.append(str(p))

    ingest_ms = [r["ingest_ms"] for r in rows if r.get("ingest_ok") and r.get("ingest_ms") is not None]
    if ingest_ms:
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.hist(ingest_ms, bins=30, color="#1F6B4A", edgecolor="white")
        ax.set_xlabel("Ingest latency (ms)")
        ax.set_title("Ingest latency (DocumentPipeline.ingest_file)")
        fig.tight_layout()
        p = plots_dir / "ingest_latency_hist.png"
        fig.savefig(p, dpi=160)
        plt.close(fig)
        saved.append(str(p))

    qa = summary.get("qa") or {}
    metrics = {
        "Exact Match": qa.get("exact_match"),
        "Token F1": qa.get("token_f1"),
        "Contains gold": qa.get("contains_gold_rate"),
        "Abstain": qa.get("abstain_rate"),
    }
    labels = [k for k, v in metrics.items() if v is not None]
    vals = [metrics[k] for k in labels]
    if labels:
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.bar(labels, vals, color="#9B1C1C")
        ax.set_ylim(0, 1.05)
        ax.set_title(f"Q&A via DocumentPipeline.ask (n={qa.get('n', 0)})")
        fig.tight_layout()
        p = plots_dir / "qa_metrics.png"
        fig.savefig(p, dpi=160)
        plt.close(fig)
        saved.append(str(p))

    overall = {
        "Ingest success": summary.get("ingest_success_rate"),
        "Clause micro-F1": summary["clause_detection"]["micro_f1"],
        "Clause macro-F1": summary["clause_detection"]["macro_f1"],
        "QA token F1": qa.get("token_f1"),
    }
    labels = [k for k, v in overall.items() if v is not None]
    vals = [overall[k] for k in labels]
    if labels:
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.bar(labels, vals, color="#234E9B")
        ax.set_ylim(0, 1.05)
        ax.set_title("DocIntel on CUAD — headline scores")
        fig.tight_layout()
        p = plots_dir / "headline_scores.png"
        fig.savefig(p, dpi=160)
        plt.close(fig)
        saved.append(str(p))

    return saved


_THREAD_LOCAL = threading.local()


def _thread_pipeline(settings: Settings) -> DocumentPipeline:
    pipe = getattr(_THREAD_LOCAL, "pipeline", None)
    if pipe is None:
        pipe = DocumentPipeline(settings)
        # Isolate SQLite per worker thread (fast mode clears DATABASE_URL).
        if hasattr(pipe.repo, "db_path") and hasattr(pipe.repo, "_init_db"):
            tid = threading.get_ident()
            pipe.repo.db_path = ROOT / "data" / f"cuad_eval_w{tid}.sqlite3"
            pipe.repo.db_path.parent.mkdir(parents=True, exist_ok=True)
            pipe.repo._init_db()
        _THREAD_LOCAL.pipeline = pipe
    return pipe


def process_one(
    *,
    idx: int,
    total: int,
    doc: Dict[str, Any],
    pdf: Optional[Path],
    settings: Settings,
    skip_qa: bool,
    progress: Path,
) -> Dict[str, Any]:
    title = doc.get("title") or f"doc_{idx}"
    gt = gt_for_doc(doc)
    source = pdf  # path may be .txt or .pdf
    row: Dict[str, Any] = {
        "idx": idx,
        "title": title,
        "ts": datetime.now(timezone.utc).isoformat(),
        "pdf": str(source) if source else None,
        "ingest_ok": False,
    }
    if source is None:
        row["error"] = "source_not_found"
        append_row(progress, row)
        print(f"[{idx}/{total}] MISSING {title}", flush=True)
        return row

    pipeline = _thread_pipeline(settings)
    try:
        t0 = time.time()
        ingested = pipeline.ingest_file(
            source,
            document_type="contract",
            force_ocr=False,
            ocr_language="en-IN",
            original_name=source.name,
        )
        ingest_ms = round((time.time() - t0) * 1000)

        pred = {str(x).lower().strip() for x in (ingested.clauses_found or []) if str(x).strip()}
        for c in ingested.clauses or []:
            if c.clause_type:
                pred.add(c.clause_type.lower().strip())
        gt_labels = mapped_gt_labels(gt)
        cscore = score_set(pred, gt_labels)

        universe = set(CUAD_TO_DOCINTEL.values())
        per_label = {}
        for lab in sorted(universe):
            p_has, g_has = lab in pred, lab in gt_labels
            per_label[lab] = {
                "tp": int(p_has and g_has),
                "fp": int(p_has and not g_has),
                "fn": int((not p_has) and g_has),
            }

        row.update(
            {
                "ingest_ok": True,
                "ingest_ms": ingest_ms,
                "document_id": str(ingested.document.id),
                "pages_processed": ingested.pages_processed,
                "chunks_created": ingested.chunks_created,
                "pred_labels": sorted(pred),
                "gt_labels": sorted(gt_labels),
                "clause_scores": cscore,
                "per_label": per_label,
                "fact_count": len(ingested.facts or []),
                "extraction_methods": list(ingested.extraction_methods or []),
            }
        )

        if not skip_qa:
            picked = pick_qa(gt)
            if picked:
                cat, question, golds = picked
                t1 = time.time()
                try:
                    answer = pipeline.ask(
                        question,
                        document_id=ingested.document.id,
                        include_clause_report=False,
                    )
                    ask_ms = round((time.time() - t1) * 1000)
                    text = answer.answer or ""
                    row["qa"] = {
                        "category": cat,
                        "question": question,
                        "golds": golds,
                        "answer": text,
                        "abstained": bool(answer.abstained),
                        "em": squad_em(text, golds),
                        "f1": squad_token_f1(text, golds),
                        "contains_gold": contains_any_gold(text, golds),
                        "ask_ms": ask_ms,
                        "n_sources": len(answer.sources or []),
                    }
                except Exception as exc:
                    row["qa"] = {
                        "category": cat,
                        "question": question,
                        "golds": golds,
                        "error": str(exc),
                    }

        f1 = prf(cscore["tp"], cscore["fp"], cscore["fn"])["f1"]
        qa_f1 = (row.get("qa") or {}).get("f1")
        print(
            f"[{idx}/{total}] OK {source.name} "
            f"ingest={ingest_ms}ms clauseF1={f1:.2f} qaF1={qa_f1 if qa_f1 is not None else '-'}",
            flush=True,
        )
    except Exception as exc:
        row["error"] = str(exc)
        print(f"[{idx}/{total}] FAIL {source.name}: {exc}", flush=True)

    append_row(progress, row)
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CUAD through DocumentPipeline")
    parser.add_argument("--cuad-root", type=Path, default=CUAD_ROOT)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--skip-qa", action="store_true")
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--fast",
        dest="fast",
        action="store_true",
        default=True,
        help="Speed profile (default on)",
    )
    parser.add_argument("--no-fast", dest="fast", action="store_false")
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    progress = out_dir / "progress.jsonl"
    results = out_dir / "results.json"
    plots_dir = out_dir / "plots"
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.reset and progress.exists():
        progress.unlink()

    docs = load_cuad(args.cuad_root)
    if args.limit > 0:
        docs = docs[: args.limit]
    done = load_done(progress)
    file_index = build_file_index(args.cuad_root, prefer_txt=bool(args.fast))

    get_settings.cache_clear()
    settings = get_settings()
    speed_note = None
    if args.fast:
        speed_note = apply_fast_settings(settings)

    jobs = []
    for i, doc in enumerate(docs, start=1):
        title = doc.get("title") or f"doc_{i}"
        if title in done:
            continue
        jobs.append((i, doc, resolve_file(title, file_index)))

    print(
        f"pipeline=DocumentPipeline | total={len(docs)} todo={len(jobs)} done={len(done)} "
        f"workers={args.workers} fast={args.fast} embed={settings.embedding_provider} "
        f"input={'txt' if args.fast else 'pdf'}",
        flush=True,
    )
    if speed_note:
        print(f"fast_settings={json.dumps(speed_note['after'])}", flush=True)

    started = datetime.now(timezone.utc).isoformat()
    t_run = time.time()

    if args.workers <= 1:
        for i, doc, pdf in jobs:
            process_one(
                idx=i,
                total=len(docs),
                doc=doc,
                pdf=pdf,
                settings=settings,
                skip_qa=args.skip_qa,
                progress=progress,
            )
    else:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = [
                pool.submit(
                    process_one,
                    idx=i,
                    total=len(docs),
                    doc=doc,
                    pdf=pdf,
                    settings=settings,
                    skip_qa=args.skip_qa,
                    progress=progress,
                )
                for i, doc, pdf in jobs
            ]
            for fut in as_completed(futs):
                fut.result()

    all_rows = [
        json.loads(line)
        for line in progress.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # stable order
    all_rows.sort(key=lambda r: int(r.get("idx") or 0))
    summary = aggregate(all_rows)
    plot_paths = make_plots(summary, all_rows, plots_dir)

    report = {
        "dataset": {
            "name": "CUAD v1",
            "source": "https://zenodo.org/records/4595826",
            "cite": "NeurIPS 2021 · arXiv:2103.06268",
            "n_contracts": 510,
            "n_evaluated": len(all_rows),
        },
        "run": {
            "started_at": started,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_sec": round(time.time() - t_run, 1),
            "pipeline": "app.services.pipeline.DocumentPipeline.ingest_file + ask",
            "same_as_frontend": True,
            "fast_mode": args.fast,
            "fast_settings": speed_note,
            "workers": args.workers,
            "skip_qa": args.skip_qa,
            "llm_model": settings.llm_model,
            "embedding_provider": settings.embedding_provider,
            "embedding_model": settings.embedding_model,
        },
        "mapping": CUAD_TO_DOCINTEL,
        "summary": summary,
        "plots": plot_paths,
        "documents": all_rows,
    }
    results.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps(summary, indent=2), flush=True)
    print(f"\nWrote {results}", flush=True)
    print(f"Plots: {plot_paths}", flush=True)


if __name__ == "__main__":
    main()
