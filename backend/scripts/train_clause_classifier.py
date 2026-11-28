"""Train and compare clause classifiers (NB / LR / SVM) on seed + optional extra data."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.classification.clause_classifier import ClauseClassifier


def load_jsonl(path: Path):
    texts, labels = [], []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            texts.append(row["text"])
            labels.append(row["label"])
    return texts, labels


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data",
        type=Path,
        default=ROOT / "data" / "training" / "clause_seed.jsonl",
    )
    args = parser.parse_args()

    texts, labels = load_jsonl(args.data)
    clf = ClauseClassifier()
    reports = clf.train(texts, labels)
    print("Best model:", reports.get("best_model"))
    print("Best macro-F1:", reports.get("best_macro_f1"))
    for name, report in reports.items():
        if name in {"best_model", "best_macro_f1"}:
            continue
        print("\n===", name, "===")
        print(report)


if __name__ == "__main__":
    main()
