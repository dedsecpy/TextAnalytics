# -*- coding: utf-8 -*-
"""Narrow portrait high-level architecture diagram for DocIntel report."""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(r"E:\AIDS\Sem 5\23AID472_Text_Analytics\TextAnalytics")
OUT = ROOT / "results" / "plots" / "report" / "01_system_overview_clean.png"
OUT_MM = ROOT / "results" / "plots" / "report" / "mermaid" / "01_system_overview.png"
ASSETS = Path(
    r"C:\Users\Work\.cursor\projects\e-AIDS-Sem-5-23AID472-Text-Analytics-TextAnalytics"
    r"\assets\docintel-architecture-square-clean.png"
)

INK = "#0A0D21"
MUTED = "#5C6673"
LINE = "#C5CAD3"
ACCENT = "#3D43F9"
SURFACE = "#FFFFFF"
SOFT = "#EEF1F7"
SOFT2 = "#E4E8F2"
CLOUD = "#F3F0FF"
DATA = "#EAF4EF"


def main() -> None:
    # Portrait / phone-friendly: taller than wide
    fig, ax = plt.subplots(figsize=(6.2, 9.2), dpi=180)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    def rbox(x, y, w, h, fc=SURFACE, ec=LINE, lw=1.2, radius=1.1, z=2):
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle=f"round,pad=0.2,rounding_size={radius}",
                facecolor=fc,
                edgecolor=ec,
                linewidth=lw,
                zorder=z,
            )
        )

    def txt(x, y, s, size=9, weight="regular", color=INK, ha="center", va="center"):
        ax.text(
            x,
            y,
            s,
            fontsize=size,
            fontweight=weight,
            color=color,
            ha=ha,
            va=va,
            family="DejaVu Sans",
            zorder=5,
        )

    def arrow(x1, y1, x2, y2, color=MUTED):
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle="-|>",
                color=color,
                lw=1.25,
                mutation_scale=11,
                shrinkA=0,
                shrinkB=0,
            ),
            zorder=4,
        )

    # Title
    txt(50, 97.8, "DocIntel — System Architecture", size=12, weight="bold")
    txt(50, 95.6, "Legal Document Clause Extractor and Summarizer", size=7.8, color=MUTED)

    # 1 CLIENT
    rbox(10, 89.8, 80, 4.8, fc=SOFT, ec=ACCENT, lw=1.4)
    txt(14, 93.2, "1  CLIENT", size=7, weight="bold", color=ACCENT, ha="left")
    txt(50, 91.2, "frontend/  ·  HTML · CSS · JS · assets", size=8.5)
    arrow(50, 89.8, 50, 88.4)

    # 2 PROCESS
    rbox(10, 74.5, 80, 13.8, fc=SOFT, ec=LINE, lw=1.0)
    txt(14, 86.8, "2  PROCESS  ·  uvicorn · app.main:app", size=7, weight="bold", color=ACCENT, ha="left")

    rbox(14, 80.2, 72, 4.8, fc=SURFACE, ec=LINE)
    txt(50, 82.6, "FastAPI routers   /health · /documents · /ask · /api", size=7.6)
    rbox(14, 75.5, 34, 4.0, fc=SURFACE, ec=LINE)
    txt(31, 77.5, "StaticFiles  / · /css · /js", size=7.2)
    rbox(50, 75.5, 36, 4.0, fc="#E8EBFF", ec=ACCENT, lw=1.5)
    txt(68, 77.5, "DocumentPipeline", size=7.6, weight="bold", color=ACCENT)
    arrow(50, 74.5, 50, 73.1)

    # 3 CORE — stacked vertically (not 2x2 wide)
    rbox(10, 39.5, 80, 33.5, fc=SOFT2, ec=LINE, lw=1.0)
    txt(14, 71.5, "3  CORE  ·  app/core/*", size=7, weight="bold", color=ACCENT, ha="left")

    bands = [
        (66.2, "INGEST", "extraction · chunking · embeddings", "#DDE7FF"),
        (59.4, "INTELLIGENCE", "classification · facts · summarization", "#E6F2E9"),
        (52.6, "QUERY", "retrieval · qa", "#F3EADF"),
        (45.8, "PERSIST & EXPORT", "storage · reporting", "#EFE8F5"),
    ]
    for y, title, body, fc in bands:
        rbox(14, y, 72, 5.8, fc=fc, ec=LINE, lw=1.0)
        txt(50, y + 3.7, title, size=7.6, weight="bold", color=ACCENT)
        txt(50, y + 1.7, body, size=7.4, color=INK)

    # small arrows between bands
    for y in (66.2, 59.4, 52.6):
        arrow(50, y, 50, y - 0.9)

    arrow(50, 39.5, 50, 38.1)

    # 4 DATA — full width stack
    rbox(10, 23.8, 80, 14.2, fc=DATA, ec=LINE, lw=1.0)
    txt(14, 36.5, "4  DATA", size=7, weight="bold", color="#1F6B4A", ha="left")
    rbox(14, 30.4, 72, 4.4, fc=SURFACE, ec=LINE)
    txt(50, 32.6, "Postgres + pgvector   or   SQLite fallback", size=7.8)
    rbox(14, 25.2, 72, 4.4, fc=SURFACE, ec=LINE)
    txt(50, 27.4, "uploads/   ·   files + PDF export", size=7.8)
    arrow(50, 23.8, 50, 22.4)

    # 5 CLOUD — full width stack under data (true portrait)
    rbox(10, 5.5, 80, 16.8, fc=CLOUD, ec=LINE, lw=1.0)
    txt(14, 20.8, "5  CLOUD / EXTERNAL", size=7, weight="bold", color="#5B3FA8", ha="left")
    rbox(14, 16.0, 72, 3.6, fc=SURFACE, ec=LINE)
    txt(50, 17.8, "LLM  ·  OpenAI gpt-5.4-mini", size=7.6)
    rbox(14, 11.8, 72, 3.6, fc=SURFACE, ec=LINE)
    txt(50, 13.6, "Embeddings  ·  Titan V2 / hash", size=7.6)
    rbox(14, 7.6, 72, 3.6, fc=SURFACE, ec=LINE)
    txt(50, 9.4, "OCR  ·  Sarvam · Tesseract", size=7.6)

    txt(
        50,
        3.2,
        "One process serves UI + API. Pipeline orchestrates ingest, ask, clauses, PDF.",
        size=6.6,
        color=MUTED,
    )
    txt(
        50,
        1.4,
        "Degrades gracefully when LLM, OCR, or Postgres are unavailable.",
        size=6.4,
        color=MUTED,
    )

    fig.tight_layout(pad=0.25)
    for path in (OUT, OUT_MM, ASSETS):
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white", edgecolor="none")
        print("wrote", path)
    plt.close(fig)


if __name__ == "__main__":
    main()
