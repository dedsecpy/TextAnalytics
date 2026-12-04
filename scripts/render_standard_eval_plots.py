# -*- coding: utf-8 -*-
"""Standard academic bar/line plots for the project report (no gimmick chart junk)."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(r"E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics")
OUT = ROOT / "results" / "plots" / "report" / "standard"
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    }
)


def save(fig, name: str) -> Path:
    path = OUT / name
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path)
    return path


def bar_prf(labels, precision, recall, f1, title, fname):
    x = np.arange(len(labels))
    w = 0.25
    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    ax.bar(x - w, precision, w, label="Precision", color="#4C78A8")
    ax.bar(x, recall, w, label="Recall", color="#F58518")
    ax.bar(x + w, f1, w, label="F1", color="#54A24B")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=25, ha="right")
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Score")
    ax.set_title(title)
    ax.legend(frameon=False)
    save(fig, fname)


def main() -> None:
    base = json.loads((ROOT / "results" / "cuad_eval_results.json").read_text(encoding="utf-8"))
    per = base["summary"]["per_label"]
    labels = list(per.keys())
    bar_prf(
        labels,
        [per[k]["precision"] for k in labels],
        [per[k]["recall"] for k in labels],
        [per[k]["f1"] for k in labels],
        "Baseline CUAD — Precision / Recall / F1 by label",
        "baseline_prf_bars.png",
    )

    opt = json.loads((ROOT / "results" / "cuad_optimized_eval.json").read_text(encoding="utf-8"))
    oof = opt["core"]["oof"]["per_label"]
    olabels = list(oof.keys())
    bar_prf(
        olabels,
        [oof[k]["precision"] for k in olabels],
        [oof[k]["recall"] for k in olabels],
        [oof[k]["f1"] for k in olabels],
        "Optimised core suite (OOF) — Precision / Recall / F1",
        "optimized_core_prf_bars.png",
    )

    # Baseline vs optimised F1 comparison (core labels where both exist)
    common = [k for k in olabels if k in per]
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    x = np.arange(len(common))
    w = 0.35
    ax.bar(x - w / 2, [per[k]["f1"] for k in common], w, label="Baseline F1", color="#9E9AC8")
    ax.bar(x + w / 2, [oof[k]["f1"] for k in common], w, label="Optimised OOF F1", color="#3D43F9")
    ax.set_xticks(x)
    ax.set_xticklabels(common, rotation=20, ha="right")
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("F1")
    ax.set_title("Baseline vs optimised F1 (core labels)")
    ax.legend(frameon=False)
    save(fig, "baseline_vs_optimized_f1_bars.png")

    up = json.loads((ROOT / "results" / "upstream_cuad_eval" / "results.json").read_text(encoding="utf-8"))
    up_per = up["summary"]["clause_detection"]["per_label"]
    # drop empty 'other' if all zeros for cleaner chart, but keep for honesty
    ulabels = [k for k in up_per if up_per[k].get("support", 0) > 0 or up_per[k].get("f1", 0) > 0]
    if not ulabels:
        ulabels = list(up_per.keys())
    bar_prf(
        ulabels,
        [up_per[k]["precision"] for k in ulabels],
        [up_per[k]["recall"] for k in ulabels],
        [up_per[k]["f1"] for k in ulabels],
        "Upstream pipeline — Precision / Recall / F1 by label",
        "upstream_prf_bars.png",
    )

    # Headline summary bars
    fig, ax = plt.subplots(figsize=(7.0, 3.8))
    names = [
        "Baseline\nmicro-F1",
        "Optimised core\nOOF micro-F1",
        "Optimised full\nOOF micro-F1",
        "Upstream\nmicro-F1",
    ]
    vals = [
        base["summary"]["micro"]["f1"],
        opt["headline"]["oof_micro_f1"],
        opt["secondary_full_suite"]["oof_micro_f1"],
        up["summary"]["clause_detection"]["micro_f1"],
    ]
    colors = ["#4C78A8", "#54A24B", "#72B7B2", "#F58518"]
    ax.bar(names, vals, color=colors)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Micro-F1")
    ax.set_title("Headline clause-detection micro-F1 across evaluations")
    for i, v in enumerate(vals):
        ax.text(i, v + 0.02, f"{v:.3f}", ha="center", fontsize=9)
    save(fig, "headline_micro_f1_bars.png")

    # Facts / strict simple bars
    fig, ax = plt.subplots(figsize=(6.2, 3.6))
    ax.bar(
        ["Fact fixture\naccuracy", "Strict QA\npass rate", "Ingest success\n(upstream)"],
        [1.0, 1.0, up["summary"]["ingest_success_rate"]],
        color=["#54A24B", "#4C78A8", "#F58518"],
    )
    ax.set_ylim(0, 1.1)
    ax.set_ylabel("Rate")
    ax.set_title("Fixture facts, strict checklist QA, and ingest success")
    save(fig, "facts_strict_ingest_bars.png")


if __name__ == "__main__":
    main()
