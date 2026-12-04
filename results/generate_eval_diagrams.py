"""
Report-ready evaluation visuals with mixed chart styles
(lines, slopes, heatmaps, radars, scatters, dumbbells, matrices — not bars-only).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns
from matplotlib.lines import Line2D
from sklearn.metrics import average_precision_score, confusion_matrix, roc_auc_score

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "plots" / "report"
MANIFEST: list[dict] = []

# Report palette
BLUE = "#1F4E79"
TEAL = "#0D7377"
ORANGE = "#C65D07"
RUST = "#A23B72"
GREEN = "#2E7D32"
SLATE = "#455A64"
GOLD = "#B78103"
MUTED = "#90A4AE"
PAL = [BLUE, TEAL, ORANGE, RUST, GREEN, GOLD, "#5E35B1", "#00838F", "#6D4C41"]

plt.rcParams.update(
    {
        "savefig.dpi": 300,
        "figure.facecolor": "white",
        "axes.facecolor": "#FAFBFC",
        "axes.edgecolor": "#CFD8DC",
        "axes.labelcolor": "#263238",
        "axes.titleweight": "bold",
        "axes.titlesize": 13,
        "axes.labelsize": 11,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "font.family": "DejaVu Sans",
        "axes.grid": True,
        "grid.color": "#ECEFF1",
        "grid.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def pretty(lab: str) -> str:
    return lab.replace("_", " ").title()


def save(fig: plt.Figure, name: str, caption: str, style: str) -> None:
    try:
        fig.tight_layout()
    except Exception:
        pass
    fig.savefig(OUT / name, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    MANIFEST.append({"file": name, "caption": caption, "style": style})
    print(f"OK  {name}  [{style}]")


def multilabel(docs, labels, gold_key, pred_key):
    yt, yp = [], []
    for d in docs:
        if d.get("ok") is False or d.get("ingest_ok") is False:
            continue
        gold = set(d.get(gold_key) or [])
        pred = set(d.get(pred_key) or [])
        yt.append([1 if l in gold else 0 for l in labels])
        yp.append([1 if l in pred else 0 for l in labels])
    return np.asarray(yt, int), np.asarray(yp, int)


def scores(y_true, y_pred, labels):
    rows = []
    for i, lab in enumerate(labels):
        yt, yp = y_true[:, i], y_pred[:, i]
        tp = int(((yt == 1) & (yp == 1)).sum())
        fp = int(((yt == 0) & (yp == 1)).sum())
        fn = int(((yt == 1) & (yp == 0)).sum())
        tn = int(((yt == 0) & (yp == 0)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        try:
            auc = float(roc_auc_score(yt, yp))
        except ValueError:
            auc = float("nan")
        try:
            ap = float(average_precision_score(yt, yp))
        except ValueError:
            ap = float("nan")
        rows.append(
            dict(
                label=lab,
                precision=prec,
                recall=rec,
                f1=f1,
                auc=auc,
                ap=ap,
                tp=tp,
                fp=fp,
                fn=fn,
                tn=tn,
                tpr=rec,
                fpr=fp / (fp + tn) if fp + tn else 0.0,
                support=tp + fn,
            )
        )
    return rows


# -------------------- diverse chart builders --------------------


def line_prf_profile(per_label: dict, title: str, fname: str):
    """Line profile across labels for P/R/F1."""
    labels = list(per_label)
    x = np.arange(len(labels))
    fig, ax = plt.subplots(figsize=(11, 5))
    for key, color, marker, name in (
        ("precision", BLUE, "o", "Precision"),
        ("recall", ORANGE, "s", "Recall"),
        ("f1", TEAL, "D", "F1"),
    ):
        y = [per_label[l][key] for l in labels]
        ax.plot(x, y, color=color, marker=marker, lw=2.2, ms=7, label=name)
        for i, v in enumerate(y):
            ax.annotate(f"{v:.2f}", (i, v), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=7, color=color)
    ax.set_xticks(x)
    ax.set_xticklabels([pretty(l) for l in labels], rotation=20, ha="right")
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("Score")
    ax.set_title(title)
    ax.legend(frameon=False, ncol=3, loc="lower left")
    ax.axhline(0.8, color=MUTED, ls=":", lw=1)
    save(fig, fname, title, "multi-line profile")


def radar(metrics: dict[str, float], title: str, fname: str, color=TEAL):
    keys = list(metrics)
    vals = [float(metrics[k]) for k in keys]
    angles = np.linspace(0, 2 * np.pi, len(keys), endpoint=False).tolist()
    vals_c = vals + vals[:1]
    angles_c = angles + angles[:1]
    fig, ax = plt.subplots(figsize=(6.8, 6.8), subplot_kw=dict(polar=True))
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.plot(angles_c, vals_c, color=color, lw=2.4)
    ax.fill(angles_c, vals_c, color=color, alpha=0.22)
    ax.set_xticks(angles)
    ax.set_xticklabels(keys, fontsize=9)
    ax.set_ylim(0, 1)
    ax.set_yticks([0.25, 0.5, 0.75, 1.0])
    ax.set_yticklabels(["0.25", "0.50", "0.75", "1.0"], fontsize=7, color=SLATE)
    ax.set_title(title, pad=22, fontweight="bold")
    save(fig, fname, title, "radar")


def heatmap_metrics(per_label, title, fname, extra=None):
    labels = list(per_label)
    cols = ["precision", "recall", "f1"]
    data = np.array([[per_label[l][c] for c in cols] for l in labels], float)
    if extra:
        for name, mapping in extra.items():
            cols.append(name)
            data = np.column_stack([data, [mapping.get(l, np.nan) for l in labels]])
    fig, ax = plt.subplots(figsize=(1.6 * len(cols) + 3.2, 0.5 * len(labels) + 2.3))
    sns.heatmap(
        data,
        annot=True,
        fmt=".3f",
        cmap="mako",
        vmin=0,
        vmax=1,
        xticklabels=[c.upper() if c in ("auc", "ap", "f1") else c.title() for c in cols],
        yticklabels=[pretty(l) for l in labels],
        ax=ax,
        linewidths=1.0,
        linecolor="white",
        cbar_kws={"shrink": 0.75, "label": "Score"},
    )
    ax.set_title(title)
    save(fig, fname, title, "heatmap")


def lollipop(items, title, fname, xlabel, color=BLUE, xref=None):
    items = sorted([(k, v) for k, v in items if v == v], key=lambda t: t[1])
    fig, ax = plt.subplots(figsize=(9.5, max(4.0, 0.48 * len(items) + 1.6)))
    y = np.arange(len(items))
    vals = [v for _, v in items]
    labs = [pretty(k) for k, _ in items]
    ax.hlines(y, 0, vals, color=MUTED, lw=1.6)
    ax.scatter(vals, y, s=70, color=color, zorder=3, edgecolors="white", linewidths=0.8)
    for yi, v in zip(y, vals):
        ax.text(v + 0.02, yi, f"{v:.3f}", va="center", fontsize=8)
    if xref is not None:
        ax.axvline(xref, color=ORANGE, ls="--", lw=1.1, label=f"{xref:.2f} ref")
        ax.legend(frameon=False, loc="lower right")
    ax.set_yticks(y)
    ax.set_yticklabels(labs)
    ax.set_xlim(0, 1.12)
    ax.set_xlabel(xlabel)
    ax.set_title(title)
    save(fig, fname, title, "lollipop")


def scatter_pr(rows, title, fname):
    fig, ax = plt.subplots(figsize=(7.6, 7.2))
    supports = np.array([max(r["support"], 1) for r in rows], float)
    sizes = 90 + 380 * (supports / supports.max())
    for i, r in enumerate(rows):
        ax.scatter(
            r["recall"],
            r["precision"],
            s=sizes[i],
            color=PAL[i % len(PAL)],
            alpha=0.85,
            edgecolors="white",
            linewidths=0.8,
            zorder=3,
        )
        ax.annotate(pretty(r["label"]), (r["recall"], r["precision"]), textcoords="offset points", xytext=(7, 5), fontsize=8)
    ax.axhline(0.8, color=MUTED, ls=":", lw=1)
    ax.axvline(0.8, color=MUTED, ls=":", lw=1)
    ax.set_xlim(-0.02, 1.05)
    ax.set_ylim(-0.02, 1.05)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title(title)
    ax.text(0.02, 0.02, "marker size ∝ support", transform=ax.transAxes, fontsize=8, color=SLATE)
    save(fig, fname, title, "bubble scatter")


def roc_operating_points(rows, title, fname):
    fig, ax = plt.subplots(figsize=(7.4, 7.0))
    ax.plot([0, 1], [0, 1], ls=":", color=MUTED, label="Chance")
    for i, r in enumerate(rows):
        ax.scatter(r["fpr"], r["tpr"], s=110, color=PAL[i % len(PAL)], zorder=3, edgecolors="white")
        ax.annotate(f"{pretty(r['label'])}\nAUC={r['auc']:.2f}", (r["fpr"], r["tpr"]), textcoords="offset points", xytext=(8, 4), fontsize=7.5)
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.05)
    ax.set_xlabel("False Positive Rate")
    ax.set_ylabel("True Positive Rate")
    ax.set_title(title)
    ax.legend(frameon=False, loc="lower right")
    save(fig, fname, title, "ROC operating-point scatter")


def confusion_grid(y_true, y_pred, labels, title, fname):
    n = len(labels)
    cols = min(4, n)
    rows_n = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows_n, cols, figsize=(3.35 * cols, 3.05 * rows_n))
    axes = np.array(axes).reshape(-1)
    for i, lab in enumerate(labels):
        cm = confusion_matrix(y_true[:, i], y_pred[:, i], labels=[0, 1])
        sns.heatmap(
            cm,
            annot=True,
            fmt="d",
            cmap="Blues",
            cbar=False,
            xticklabels=["Pred−", "Pred+"],
            yticklabels=["Actual−", "Actual+"],
            ax=axes[i],
            linewidths=0.6,
            linecolor="white",
        )
        axes[i].set_title(pretty(lab), fontsize=10)
    for j in range(i + 1, len(axes)):
        axes[j].axis("off")
    fig.suptitle(title, fontsize=13, fontweight="bold", y=1.01)
    save(fig, fname, title, "confusion heatmap grid")


def stacked_area_errors(per_label, title, fname):
    labels = list(per_label)
    tp, fp, fn = [], [], []
    for lab in labels:
        m = per_label[lab]
        if "tp" in m:
            t, fpp, fnn = m["tp"], m["fp"], m["fn"]
        else:
            s = m["support"]
            t = int(round(m["recall"] * s))
            fnn = max(0, int(round(s - t)))
            fpp = int(round(t * (1 - m["precision"]) / m["precision"])) if m["precision"] > 0 else 0
        tot = max(t + fpp + fnn, 1)
        tp.append(t / tot)
        fp.append(fpp / tot)
        fn.append(fnn / tot)
    x = np.arange(len(labels))
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.stackplot(x, tp, fp, fn, labels=["TP share", "FP share", "FN share"], colors=[TEAL, ORANGE, RUST], alpha=0.9)
    ax.set_xticks(x)
    ax.set_xticklabels([pretty(l) for l in labels], rotation=20, ha="right")
    ax.set_ylim(0, 1)
    ax.set_ylabel("Share of decisions")
    ax.set_title(title)
    ax.legend(frameon=False, ncol=3, loc="upper right")
    save(fig, fname, title, "stacked area")


def dumbbell(labels, before, after, title, fname, name_a="Baseline", name_b="Optimized"):
    """Slope/dumbbell chart for before→after."""
    order = np.argsort(np.array(after) - np.array(before))
    labels = [labels[i] for i in order]
    before = [before[i] for i in order]
    after = [after[i] for i in order]
    y = np.arange(len(labels))
    fig, ax = plt.subplots(figsize=(9.8, max(4.2, 0.5 * len(labels) + 1.6)))
    for yi, b, a in zip(y, before, after):
        ax.plot([b, a], [yi, yi], color=MUTED, lw=1.8, zorder=1)
        ax.scatter([b], [yi], s=70, color=SLATE, zorder=3, label=name_a if yi == y[0] else "")
        ax.scatter([a], [yi], s=70, color=TEAL, zorder=3, label=name_b if yi == y[0] else "")
        ax.text(max(a, b) + 0.02, yi, f"{a - b:+.2f}", va="center", fontsize=8, color=GREEN if a >= b else ORANGE)
    ax.set_yticks(y)
    ax.set_yticklabels([pretty(l) for l in labels])
    ax.set_xlim(0, 1.15)
    ax.set_xlabel("F1")
    ax.set_title(title)
    ax.legend(frameon=False, loc="lower right")
    save(fig, fname, title, "dumbbell / slope")


def slope_chart_multi(labels, series: dict[str, list[float]], title, fname):
    """Parallel-coordinates style slope across metric families."""
    fig, ax = plt.subplots(figsize=(10.5, 6))
    x = np.arange(len(series))
    keys = list(series)
    for i, lab in enumerate(labels):
        ys = [series[k][i] for k in keys]
        ax.plot(x, ys, marker="o", lw=1.8, ms=6, color=PAL[i % len(PAL)], label=pretty(lab), alpha=0.9)
    ax.set_xticks(x)
    ax.set_xticklabels(keys)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Score")
    ax.set_title(title)
    ax.legend(frameon=False, ncol=2, fontsize=8, loc="lower left")
    save(fig, fname, title, "slope / parallel lines")


def cv_line_bands(core_folds, full_folds, fname):
    fig, ax = plt.subplots(figsize=(9.2, 5))
    x = np.arange(1, 6)
    for folds, color, name in (
        (core_folds, BLUE, "Core micro-F1"),
        (full_folds, TEAL, "Full micro-F1"),
    ):
        ax.plot(x, folds, marker="o", lw=2.4, ms=8, color=color, label=name)
        mean = float(np.mean(folds))
        std = float(np.std(folds))
        ax.axhline(mean, color=color, ls="--", lw=1, alpha=0.7)
        ax.fill_between(x, mean - std, mean + std, color=color, alpha=0.12)
        for i, v in enumerate(folds):
            ax.annotate(f"{v:.3f}", (x[i], v), textcoords="offset points", xytext=(0, 9), ha="center", fontsize=8, color=color)
    ax.set_xticks(x)
    ax.set_xlabel("Cross-validation fold")
    ax.set_ylabel("Micro-F1")
    ax.set_ylim(0.7, 1.0)
    ax.set_title("Optimized models — 5-fold micro-F1 trajectories")
    ax.legend(frameon=False)
    save(fig, fname, "CV fold micro-F1 line chart", "line + band")


def threshold_stem(th, fname):
    items = sorted(th.items(), key=lambda t: t[1])
    fig, ax = plt.subplots(figsize=(9.5, max(4.0, 0.48 * len(items) + 1.5)))
    y = np.arange(len(items))
    vals = [v for _, v in items]
    ax.hlines(y, 0, vals, color=MUTED, lw=1.5)
    markerline, stemlines, baseline = ax.stem(vals, orientation="horizontal", linefmt=" ", markerfmt="o", basefmt=" ")
    # redraw cleanly
    ax.cla()
    ax.hlines(y, 0, vals, color=ORANGE, lw=1.8, alpha=0.7)
    ax.plot(vals, y, "o", color=ORANGE, ms=9)
    for yi, v in zip(y, vals):
        ax.text(v + 0.02, yi, f"{v:.2f}", va="center", fontsize=8)
    ax.set_yticks(y)
    ax.set_yticklabels([pretty(k) for k, _ in items])
    ax.set_xlim(0, 1)
    ax.set_xlabel("Decision threshold")
    ax.set_title("Optimized full — learned decision thresholds")
    save(fig, fname, "Decision thresholds", "stem / lollipop")


def soft_match_dot(asm, fname):
    by = asm["by_field"]
    fields = list(by)
    acc = np.array([by[f]["accuracy"] for f in fields])
    order = np.argsort(acc)
    labels = [fields[i].replace("-Answer", "") for i in order]
    acc = acc[order]
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    y = np.arange(len(labels))
    ax.hlines(y, 0, acc, color=MUTED, lw=1.5)
    ax.scatter(acc, y, s=80, color=BLUE, zorder=3)
    ax.axvline(asm["overall"], color=ORANGE, ls="--", lw=1.4, label=f"Overall {asm['overall']:.3f}")
    for yi, v in zip(y, acc):
        ax.text(v + 0.02, yi, f"{v:.3f}", va="center", fontsize=8)
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.set_xlim(0, 1.12)
    ax.set_xlabel("Soft-match accuracy")
    ax.set_title("CUAD answer soft-match by field")
    ax.legend(frameon=False, loc="lower right")
    save(fig, fname, "Answer soft-match", "dot plot")


def qa_latency_combo(qa, latency, ingest_ok, fname):
    fig = plt.figure(figsize=(12, 5.2))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.0, 1.15], wspace=0.32)
    ax0 = fig.add_subplot(gs[0], polar=True)
    ax1 = fig.add_subplot(gs[1])

    keys = ["exact_match", "token_f1", "contains_gold_rate", "abstain_rate"]
    vals = [qa[k] for k in keys]
    angles = np.linspace(0, 2 * np.pi, len(keys), endpoint=False).tolist()
    vals_c = vals + vals[:1]
    angles_c = angles + angles[:1]
    ax0.set_theta_offset(np.pi / 2)
    ax0.set_theta_direction(-1)
    ax0.plot(angles_c, vals_c, color=RUST, lw=2.2)
    ax0.fill(angles_c, vals_c, color=RUST, alpha=0.2)
    ax0.set_xticks(angles)
    ax0.set_xticklabels([k.replace("_", "\n") for k in keys], fontsize=8)
    ax0.set_ylim(0, 1)
    ax0.set_title(f"QA radar (n={qa['n']})\ningest OK={ingest_ok:.3f}", pad=18, fontsize=11)

    stages = ["ingest", "ask"]
    for m, color, marker in (("mean", BLUE, "o"), ("p50", TEAL, "s"), ("p95", ORANGE, "^")):
        ys = [latency[f"{s}_{m}"] / 1000.0 for s in stages]
        ax1.plot(stages, ys, marker=marker, lw=2.2, ms=8, color=color, label=m)
        for s, v in zip(stages, ys):
            ax1.annotate(f"{v:.1f}s", (s, v), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8, color=color)
    ax1.set_ylabel("Seconds")
    ax1.set_title("Ingest / ask latency (line)")
    ax1.legend(frameon=False)
    ax1.set_ylim(bottom=0)
    save(fig, fname, "QA radar + latency lines", "radar + line")


def facts_strict_panel(facts, strict, fname):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    docs = facts.get("docs") or {}
    if docs:
        names, scores = [], []
        for name, fields in docs.items():
            ok = sum(1 for f in fields if f.get("ok"))
            names.append(name.split()[0][:18])
            scores.append(ok / max(len(fields), 1))
        y = np.arange(len(names))
        axes[0].hlines(y, 0, scores, color=MUTED, lw=1.5)
        axes[0].scatter(scores, y, s=70, color=GREEN, zorder=3)
        axes[0].set_yticks(y)
        axes[0].set_yticklabels(names)
        axes[0].set_xlim(0, 1.08)
        axes[0].invert_yaxis()
        axes[0].set_xlabel("Field accuracy")
        axes[0].set_title(f"Fact extraction (overall {facts['accuracy']:.2f})")
    qa_pass = strict["checklist"]["qa_pass_count"] / strict["checklist"]["qa_total"]
    clause_ok = sum(1 for c in strict["clause_checks"] if c["passed"]) / max(len(strict["clause_checks"]), 1)
    # gauge-like annular wedges
    axes[1].axis("equal")
    for center, val, color, label in (
        ((0.0, 0.0), qa_pass, BLUE, f"QA {qa_pass:.0%}"),
        ((1.35, 0.0), clause_ok, TEAL, f"Clauses {clause_ok:.0%}"),
    ):
        wedges, _ = axes[1].pie(
            [val, 1 - val],
            colors=[color, "#ECEFF1"],
            startangle=90,
            counterclock=False,
            wedgeprops=dict(width=0.35, edgecolor="white"),
            center=center,
            radius=0.55,
        )
        axes[1].text(center[0], center[1], label, ha="center", va="center", fontsize=10, fontweight="bold")
    axes[1].set_xlim(-0.8, 2.1)
    axes[1].set_ylim(-0.8, 0.8)
    axes[1].axis("off")
    axes[1].set_title(f"Strict 50-page eval — {strict['overall']}")
    save(fig, fname, "Facts + strict donut gauges", "dot plot + donut")


def headline_radar_compare(baseline_m, core_m, full_m, fname):
    keys = list(baseline_m)
    angles = np.linspace(0, 2 * np.pi, len(keys), endpoint=False).tolist()
    angles_c = angles + angles[:1]
    fig, ax = plt.subplots(figsize=(7.2, 7.2), subplot_kw=dict(polar=True))
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    for mapping, color, name in (
        (baseline_m, SLATE, "Baseline"),
        (core_m, BLUE, "Opt core"),
        (full_m, TEAL, "Opt full"),
    ):
        vals = [mapping[k] for k in keys] + [mapping[keys[0]]]
        ax.plot(angles_c, vals, color=color, lw=2.1, label=name)
        ax.fill(angles_c, vals, color=color, alpha=0.08)
    ax.set_xticks(angles)
    ax.set_xticklabels(keys, fontsize=9)
    ax.set_ylim(0, 1)
    ax.set_title("Headline metrics — radar comparison", pad=22, fontweight="bold")
    ax.legend(loc="upper right", bbox_to_anchor=(1.25, 1.1), frameon=False)
    save(fig, fname, "Headline radar comparison", "multi-radar overlay")


def support_donut(per_label, title, fname):
    labels = list(per_label)
    sizes = [per_label[l].get("support", per_label[l].get("tp", 0) + per_label[l].get("fn", 0)) for l in labels]
    fig, ax = plt.subplots(figsize=(7.4, 7.0))
    wedges, texts, autotexts = ax.pie(
        sizes,
        labels=[pretty(l) for l in labels],
        autopct=lambda p: f"{p:.0f}%" if p > 4 else "",
        startangle=90,
        colors=PAL[: len(labels)],
        pctdistance=0.75,
        wedgeprops=dict(width=0.42, edgecolor="white", linewidth=1.2),
    )
    for t in texts:
        t.set_fontsize(8)
    for t in autotexts:
        t.set_fontsize(8)
        t.set_color("white")
        t.set_fontweight("bold")
    ax.set_title(title)
    centre = ax.text(0, 0, f"n={sum(sizes)}", ha="center", va="center", fontsize=12, fontweight="bold", color=SLATE)
    save(fig, fname, title, "donut")


def micro_macro_line(blocks: list[tuple[str, dict]], fname):
    """Line chart of micro/macro P/R/F1 across suites."""
    suites = [b[0] for b in blocks]
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    x = np.arange(len(suites))
    series = [
        ("Micro-P", [b[1]["micro"]["precision"] for b in blocks], BLUE, "o"),
        ("Micro-R", [b[1]["micro"]["recall"] for b in blocks], ORANGE, "s"),
        ("Micro-F1", [b[1]["micro"]["f1"] for b in blocks], TEAL, "D"),
        ("Macro-F1", [b[1]["macro"]["f1"] for b in blocks], RUST, "^"),
    ]
    for name, vals, color, marker in series:
        ax.plot(x, vals, marker=marker, lw=2.2, ms=8, color=color, label=name)
    ax.set_xticks(x)
    ax.set_xticklabels(suites)
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Score")
    ax.set_title("Micro / Macro metrics across evaluation suites")
    ax.legend(frameon=False, ncol=2)
    save(fig, fname, "Suite micro/macro line comparison", "multi-line")


def cross_eval_heatmap(board_dict: dict[str, float], fname):
    # reshape into a tidy 1-row visual? better as annotated strip / matrix of metric groups
    items = list(board_dict.items())
    # split into a 3-col grid of cells
    n = len(items)
    cols = 3
    rows = int(np.ceil(n / cols))
    data = np.full((rows, cols), np.nan)
    annot = np.empty((rows, cols), dtype=object)
    annot[:] = ""
    for i, (name, val) in enumerate(items):
        r, c = divmod(i, cols)
        data[r, c] = val
        annot[r, c] = f"{name}\n{val:.3f}"
    fig, ax = plt.subplots(figsize=(11, 0.95 * rows + 1.8))
    sns.heatmap(
        data,
        annot=annot,
        fmt="",
        cmap="YlGnBu",
        vmin=0,
        vmax=1,
        cbar_kws={"shrink": 0.7, "label": "Score"},
        linewidths=2,
        linecolor="white",
        ax=ax,
    )
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("Cross-evaluation headline scorecard")
    save(fig, fname, "Cross-eval scorecard heatmap", "scorecard heatmap")


def cleanup():
    loose = ROOT / "plots"
    for name in (
        "answer_soft_match.png",
        "label_support.png",
        "optimized_core_prf.png",
        "optimized_full_prf.png",
        "optimized_test_prf.png",
        "per_label_prf.png",
        "tp_fp_fn.png",
    ):
        p = loose / name
        if p.exists():
            p.unlink()
    gen = loose / "generated"
    if gen.exists():
        shutil.rmtree(gen)


def main():
    cleanup()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    baseline = load("cuad_eval_results.json")
    optimized = load("cuad_optimized_eval.json")
    upstream = load("upstream_cuad_eval/results.json")
    facts = load("eval_facts_result.json")
    strict = load("strict_eval_50_result.json")

    bsum = baseline["summary"]
    blabels = bsum["labels_evaluated"]
    y_b, p_b = multilabel(baseline["documents"], blabels, "gold_labels", "pred_labels")
    brows = scores(y_b, p_b, blabels)
    bauc = {r["label"]: r["auc"] for r in brows}
    bap = {r["label"]: r["ap"] for r in brows}

    o_full = optimized["full"]["oof"]["per_label"]
    o_core = optimized["core"]["oof"]["per_label"]

    usum = upstream["summary"]
    up_cd = usum["clause_detection"]
    up_labels = list(up_cd["per_label"])
    y_u, p_u = multilabel(upstream["documents"], up_labels, "gt_labels", "pred_labels")
    urows = scores(y_u, p_u, up_labels)

    # ---- Baseline: mixed styles ----
    line_prf_profile(bsum["per_label"], "Baseline CUAD — Precision / Recall / F1 profile", "01_baseline_prf_lines.png")
    radar(
        {
            "Micro-F1": bsum["micro"]["f1"],
            "Macro-F1": bsum["macro"]["f1"],
            "Hamming": bsum["hamming_accuracy"],
            "Micro-P": bsum["micro"]["precision"],
            "Micro-R": bsum["micro"]["recall"],
            "Ans soft": bsum["answer_soft_match"]["overall"],
        },
        "Baseline CUAD — headline radar",
        "02_baseline_headline_radar.png",
        color=BLUE,
    )
    heatmap_metrics(
        bsum["per_label"],
        "Baseline CUAD — metric heatmap",
        "03_baseline_metric_heatmap.png",
        extra={"AUC": bauc, "AP": bap},
    )
    lollipop([(r["label"], r["auc"]) for r in brows], "Baseline CUAD — ROC-AUC", "04_baseline_roc_auc_lollipop.png", "ROC-AUC", BLUE, xref=0.5)
    lollipop([(r["label"], r["ap"]) for r in brows], "Baseline CUAD — Average Precision", "05_baseline_ap_lollipop.png", "Average Precision", ORANGE)
    scatter_pr(brows, "Baseline CUAD — Precision vs Recall (size ∝ support)", "06_baseline_pr_bubbles.png")
    roc_operating_points(brows, "Baseline CUAD — ROC operating points", "07_baseline_roc_points.png")
    confusion_grid(y_b, p_b, blabels, "Baseline CUAD — confusion matrices", "08_baseline_confusion.png")
    stacked_area_errors(bsum["per_label"], "Baseline CUAD — TP / FP / FN composition", "09_baseline_error_area.png")
    support_donut(bsum["per_label"], "Baseline CUAD — label support share", "10_baseline_support_donut.png")
    soft_match_dot(bsum["answer_soft_match"], "11_baseline_answer_soft_match.png")

    # ---- Optimized ----
    line_prf_profile(o_full, "Optimized full OOF — Precision / Recall / F1 profile", "12_optimized_full_prf_lines.png")
    line_prf_profile(o_core, "Optimized core OOF — Precision / Recall / F1 profile", "13_optimized_core_prf_lines.png")
    cv_line_bands(optimized["core"]["fold_micro_f1"], optimized["full"]["fold_micro_f1"], "14_optimized_cv_folds_lines.png")
    threshold_stem(optimized["full"]["thresholds"], "15_optimized_thresholds_stem.png")
    dumbbell(
        blabels,
        [bsum["per_label"][l]["f1"] for l in blabels],
        [o_full[l]["f1"] for l in blabels],
        "F1 change: baseline → optimized (dumbbell)",
        "16_compare_f1_dumbbell.png",
    )
    slope_chart_multi(
        blabels,
        {
            "Base P": [bsum["per_label"][l]["precision"] for l in blabels],
            "Opt P": [o_full[l]["precision"] for l in blabels],
            "Base R": [bsum["per_label"][l]["recall"] for l in blabels],
            "Opt R": [o_full[l]["recall"] for l in blabels],
            "Base F1": [bsum["per_label"][l]["f1"] for l in blabels],
            "Opt F1": [o_full[l]["f1"] for l in blabels],
        },
        "Baseline vs Optimized — slope chart (P / R / F1)",
        "17_compare_prf_slopes.png",
    )
    fig, ax = plt.subplots(figsize=(9.2, 0.5 * len(blabels) + 2.4))
    data = np.array(
        [
            [
                bsum["per_label"][l]["precision"],
                o_full[l]["precision"],
                bsum["per_label"][l]["recall"],
                o_full[l]["recall"],
                bsum["per_label"][l]["f1"],
                o_full[l]["f1"],
            ]
            for l in blabels
        ],
        float,
    )
    sns.heatmap(
        data,
        annot=True,
        fmt=".3f",
        cmap="mako",
        vmin=0,
        vmax=1,
        xticklabels=["Base P", "Opt P", "Base R", "Opt R", "Base F1", "Opt F1"],
        yticklabels=[pretty(l) for l in blabels],
        ax=ax,
        linewidths=1.0,
        linecolor="white",
        cbar_kws={"shrink": 0.75, "label": "Score"},
    )
    ax.set_title("Baseline vs Optimized — P / R / F1 heatmap")
    save(fig, "18_compare_prf_heatmap.png", "Baseline vs optimized heatmap", "heatmap")

    # ---- Upstream ----
    line_prf_profile(up_cd["per_label"], "Upstream pipeline — Precision / Recall / F1 profile", "19_upstream_prf_lines.png")
    heatmap_metrics(
        up_cd["per_label"],
        "Upstream pipeline — metric heatmap",
        "20_upstream_metric_heatmap.png",
        extra={"AUC": {r["label"]: r["auc"] for r in urows}, "AP": {r["label"]: r["ap"] for r in urows}},
    )
    scatter_pr(urows, "Upstream — Precision vs Recall", "21_upstream_pr_bubbles.png")
    stacked_area_errors(up_cd["per_label"], "Upstream — TP / FP / FN composition", "22_upstream_error_area.png")
    qa_latency_combo(usum["qa"], usum["latency_ms"], usum["ingest_success_rate"], "23_upstream_qa_latency.png")

    # ---- Facts / strict / headlines ----
    facts_strict_panel(facts, strict, "24_facts_and_strict.png")
    micro_macro_line(
        [
            ("Baseline", bsum),
            ("Opt core", optimized["core"]["oof"]),
            ("Opt full", optimized["full"]["oof"]),
            (
                "Upstream",
                {
                    "micro": {
                        "precision": up_cd["micro_precision"],
                        "recall": up_cd["micro_recall"],
                        "f1": up_cd["micro_f1"],
                    },
                    "macro": {"f1": up_cd["macro_f1"], "precision": up_cd["precision"], "recall": up_cd["recall"]},
                },
            ),
        ],
        "25_suites_micro_macro_lines.png",
    )
    headline_radar_compare(
        {
            "Micro-F1": bsum["micro"]["f1"],
            "Macro-F1": bsum["macro"]["f1"],
            "Hamming": bsum["hamming_accuracy"],
            "Micro-P": bsum["micro"]["precision"],
            "Micro-R": bsum["micro"]["recall"],
        },
        {
            "Micro-F1": optimized["core"]["oof"]["micro"]["f1"],
            "Macro-F1": optimized["core"]["oof"]["macro"]["f1"],
            "Hamming": optimized["core"]["oof"]["hamming_accuracy"],
            "Micro-P": optimized["core"]["oof"]["micro"]["precision"],
            "Micro-R": optimized["core"]["oof"]["micro"]["recall"],
        },
        {
            "Micro-F1": optimized["full"]["oof"]["micro"]["f1"],
            "Macro-F1": optimized["full"]["oof"]["macro"]["f1"],
            "Hamming": optimized["full"]["oof"]["hamming_accuracy"],
            "Micro-P": optimized["full"]["oof"]["micro"]["precision"],
            "Micro-R": optimized["full"]["oof"]["micro"]["recall"],
        },
        "26_headline_radar_compare.png",
    )
    micro_auc_b = float(roc_auc_score(y_b.ravel(), p_b.ravel()))
    micro_auc_u = float(roc_auc_score(y_u.ravel(), p_u.ravel()))
    cross_eval_heatmap(
        {
            "Base μ-F1": bsum["micro"]["f1"],
            "Base μ-AUC": micro_auc_b,
            "Base Hamming": bsum["hamming_accuracy"],
            "Opt core μ-F1": optimized["core"]["oof"]["micro"]["f1"],
            "Opt core exact": optimized["core"]["oof"]["exact_match_ratio"],
            "Opt full μ-F1": optimized["full"]["oof"]["micro"]["f1"],
            "Upstream F1": up_cd["f1"],
            "Upstream μ-AUC": micro_auc_u,
            "QA token-F1": usum["qa"]["token_f1"],
            "Ingest OK": usum["ingest_success_rate"],
            "Facts acc": facts["accuracy"],
            "Strict QA": strict["checklist"]["qa_pass_count"] / strict["checklist"]["qa_total"],
        },
        "27_cross_eval_scorecard.png",
    )

    metrics = {
        "n_figures": len(MANIFEST),
        "figures": MANIFEST,
        "styles_used": sorted({m["style"] for m in MANIFEST}),
        "headline": {
            "baseline_micro_f1": bsum["micro"]["f1"],
            "baseline_micro_auc": micro_auc_b,
            "optimized_core_micro_f1": optimized["core"]["oof"]["micro"]["f1"],
            "optimized_full_micro_f1": optimized["full"]["oof"]["micro"]["f1"],
            "upstream_clause_f1": up_cd["f1"],
            "facts_accuracy": facts["accuracy"],
            "strict_overall": strict["overall"],
        },
    }
    (OUT / "metrics_summary.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    lines = [
        "# Report figures (mixed visual styles)",
        "",
        f"**{len(MANIFEST)} figures** for report inclusion.",
        "",
        "| # | File | Style | Caption |",
        "|---|------|-------|---------|",
    ]
    for i, m in enumerate(MANIFEST, 1):
        lines.append(f"| {i} | `{m['file']}` | {m['style']} | {m['caption']} |")
    (OUT / "FIGURE_INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{len(MANIFEST)} figures -> {OUT}")
    print("Styles:", ", ".join(sorted({m['style'] for m in MANIFEST})))


if __name__ == "__main__":
    main()
