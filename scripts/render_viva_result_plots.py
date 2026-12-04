# -*- coding: utf-8 -*-
"""Viva-safe result plots: P/R/F1, confusion, baseline vs opt, ROC/PR, support."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    auc,
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    roc_auc_score,
    roc_curve,
)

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
    fig.savefig(path, dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path.name)
    return path


def pretty(lab: str) -> str:
    return lab.replace("_", " ").title()


def multilabel_matrix(docs, labels, gold_key="gold_labels", pred_key="pred_labels"):
    yt, yp = [], []
    for d in docs:
        if d.get("ok") is False:
            continue
        gold = set(d.get(gold_key) or [])
        pred = set(d.get(pred_key) or [])
        yt.append([1 if l in gold else 0 for l in labels])
        yp.append([1 if l in pred else 0 for l in labels])
    return np.asarray(yt, int), np.asarray(yp, int)


def main() -> None:
    base = json.loads((ROOT / "results" / "cuad_eval_results.json").read_text(encoding="utf-8"))
    opt = json.loads((ROOT / "results" / "cuad_optimized_eval.json").read_text(encoding="utf-8"))
    per = base["summary"]["per_label"]
    labels = list(per.keys())
    docs = base["documents"]
    y_true, y_pred = multilabel_matrix(docs, labels)

    # 1) Per-label P/R/F1 grouped bars
    x = np.arange(len(labels))
    w = 0.25
    fig, ax = plt.subplots(figsize=(8.5, 4.3))
    ax.bar(x - w, [per[k]["precision"] for k in labels], w, label="Precision", color="#4C78A8")
    ax.bar(x, [per[k]["recall"] for k in labels], w, label="Recall", color="#F58518")
    ax.bar(x + w, [per[k]["f1"] for k in labels], w, label="F1", color="#54A24B")
    ax.set_xticks(x)
    ax.set_xticklabels([pretty(k) for k in labels], rotation=25, ha="right")
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Score")
    ax.set_title("Baseline CUAD — Precision / Recall / F1 by label")
    ax.legend(frameon=False, ncol=3)
    # mark course-critical labels
    for lab in ("termination", "liability"):
        if lab in labels:
            i = labels.index(lab)
            ax.axvspan(i - 0.45, i + 0.45, color="#3D43F9", alpha=0.06)
    save(fig, "viva_baseline_prf_bars.png")

    # Course-focus trio note: confidentiality not in CUAD map — show termination/liability zoom
    focus = [l for l in ("termination", "liability", "governing_law") if l in labels]
    x = np.arange(len(focus))
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    ax.bar(x - w, [per[k]["precision"] for k in focus], w, label="Precision", color="#4C78A8")
    ax.bar(x, [per[k]["recall"] for k in focus], w, label="Recall", color="#F58518")
    ax.bar(x + w, [per[k]["f1"] for k in focus], w, label="F1", color="#54A24B")
    ax.set_xticks(x)
    ax.set_xticklabels([pretty(k) for k in focus])
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Score")
    ax.set_title("Course-critical labels — Termination & Liability (+ Governing Law)")
    ax.legend(frameon=False)
    save(fig, "viva_course_focus_prf_bars.png")

    # 2) Confusion matrices for termination & liability
    fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.6))
    for ax, lab in zip(axes, ("termination", "liability")):
        i = labels.index(lab)
        cm = confusion_matrix(y_true[:, i], y_pred[:, i], labels=[0, 1])
        disp = ConfusionMatrixDisplay(cm, display_labels=["Absent", "Present"])
        disp.plot(ax=ax, colorbar=False, cmap="Blues", values_format="d")
        ax.set_title(pretty(lab))
        ax.grid(False)
    fig.suptitle("Baseline binary confusion matrices (document-level)", y=1.02, fontsize=12)
    save(fig, "viva_confusion_termination_liability.png")

    # Also a multi-label TP/FP/FN style matrix using counts
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    rows = []
    for i, lab in enumerate(labels):
        yt, yp = y_true[:, i], y_pred[:, i]
        tp = int(((yt == 1) & (yp == 1)).sum())
        fp = int(((yt == 0) & (yp == 1)).sum())
        fn = int(((yt == 1) & (yp == 0)).sum())
        tn = int(((yt == 0) & (yp == 0)).sum())
        rows.append([tn, fp, fn, tp])
    data = np.array(rows, float)
    # normalize rows for heatmap readability + annotate raw
    im = ax.imshow(data, aspect="auto", cmap="Blues")
    ax.set_xticks(range(4))
    ax.set_xticklabels(["TN", "FP", "FN", "TP"])
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels([pretty(l) for l in labels])
    for i in range(len(labels)):
        for j in range(4):
            ax.text(j, i, int(data[i, j]), ha="center", va="center", color="black", fontsize=8)
    ax.set_title("Baseline confusion counts by label (TN / FP / FN / TP)")
    ax.grid(False)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    save(fig, "viva_confusion_counts_heatmap.png")

    # 3) Baseline vs optimised F1
    oof = opt["core"]["oof"]["per_label"]
    # full suite oof if available
    full_oof = opt.get("full", {}).get("oof", {}).get("per_label") or opt.get("secondary_full_suite", {})
    # secondary may not have per_label at top — check
    if "per_label" not in (full_oof if isinstance(full_oof, dict) else {}):
        full_oof = opt.get("full", {}).get("oof", {}).get("per_label", {})
    compare_labels = [l for l in labels if l in oof or l in full_oof]
    # prefer full oof values when present else core-only for overlapping
    opt_f1 = []
    base_f1 = []
    shown = []
    for l in labels:
        base_f1.append(per[l]["f1"])
        if l in oof:
            opt_f1.append(oof[l]["f1"])
            shown.append(l)
        elif l in full_oof:
            opt_f1.append(full_oof[l]["f1"])
            shown.append(l)
        else:
            opt_f1.append(np.nan)
            shown.append(l)

    # cleaner: all baseline labels, opt where available
    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    x = np.arange(len(labels))
    w = 0.35
    ax.bar(x - w / 2, [per[l]["f1"] for l in labels], w, label="Baseline F1", color="#9E9AC8")
    opt_vals = []
    for l in labels:
        if l in oof:
            opt_vals.append(oof[l]["f1"])
        elif isinstance(full_oof, dict) and l in full_oof:
            opt_vals.append(full_oof[l]["f1"])
        else:
            opt_vals.append(0.0)
    # mark missing opt with hatch? use full suite from secondary if nested
    # read full oof properly
    full_block = opt.get("full", {})
    if isinstance(full_block, dict) and "oof" in full_block:
        full_per = full_block["oof"].get("per_label", {})
    else:
        full_per = {}
    opt_vals = [full_per[l]["f1"] if l in full_per else (oof[l]["f1"] if l in oof else np.nan) for l in labels]
    ax.bar(x + w / 2, [0 if np.isnan(v) else v for v in opt_vals], w, label="Optimised OOF F1", color="#3D43F9")
    ax.set_xticks(x)
    ax.set_xticklabels([pretty(l) for l in labels], rotation=25, ha="right")
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("F1")
    ax.set_title("Baseline vs optimised clause F1")
    ax.legend(frameon=False)
    save(fig, "viva_baseline_vs_optimized_f1.png")

    # 4) ROC + PR for termination and liability
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.8))
    for ax, lab in zip(axes, ("termination", "liability")):
        i = labels.index(lab)
        yt, yp = y_true[:, i], y_pred[:, i]
        fpr, tpr, _ = roc_curve(yt, yp)
        roc_a = roc_auc_score(yt, yp)
        ax.plot(fpr, tpr, color="#3D43F9", lw=2.2, label=f"AUC = {roc_a:.3f}")
        ax.plot([0, 1], [0, 1], ls="--", color="#9E9AC8", lw=1)
        ax.set_xlabel("FPR")
        ax.set_ylabel("TPR")
        ax.set_title(f"ROC — {pretty(lab)}")
        ax.legend(frameon=False, loc="lower right")
        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(-0.02, 1.02)
    fig.suptitle("Baseline ROC curves (hard label scores)", y=1.02, fontsize=12)
    save(fig, "viva_roc_termination_liability.png")

    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.8))
    for ax, lab in zip(axes, ("termination", "liability")):
        i = labels.index(lab)
        yt, yp = y_true[:, i], y_pred[:, i]
        prec_c, rec_c, _ = precision_recall_curve(yt, yp)
        ap = average_precision_score(yt, yp)
        ax.plot(rec_c, prec_c, color="#C45C26", lw=2.2, label=f"AP = {ap:.3f}")
        ax.set_xlabel("Recall")
        ax.set_ylabel("Precision")
        ax.set_title(f"PR — {pretty(lab)}")
        ax.legend(frameon=False, loc="lower left")
        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(-0.02, 1.05)
    fig.suptitle("Baseline Precision–Recall curves (hard label scores)", y=1.02, fontsize=12)
    save(fig, "viva_pr_termination_liability.png")

    # 5) Support / class imbalance
    fig, ax = plt.subplots(figsize=(8.0, 3.8))
    supports = [per[l]["support"] for l in labels]
    colors = ["#3D43F9" if l in ("termination", "liability") else "#4C78A8" for l in labels]
    ax.bar([pretty(l) for l in labels], supports, color=colors)
    ax.set_ylabel("Positive contracts (support)")
    ax.set_title("CUAD label support / class imbalance")
    plt.setp(ax.get_xticklabels(), rotation=25, ha="right")
    for i, v in enumerate(supports):
        ax.text(i, v + 5, str(v), ha="center", fontsize=8)
    save(fig, "viva_label_support_bars.png")

    # print confidentiality note
    print("NOTE: CUAD mapped eval has no confidentiality label; course fixtures cover it separately.")


if __name__ == "__main__":
    main()
