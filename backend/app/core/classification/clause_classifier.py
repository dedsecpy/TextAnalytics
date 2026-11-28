"""
Clause classification with a keyword multi-label router + optional TF-IDF model.

Professor brief requires termination / liability / confidentiality.
Portfolio path expands the taxonomy and allows multiple labels per chunk.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from app.config import ROOT_DIR, Settings, get_settings
from app.models.schemas import ChunkRecord

logger = logging.getLogger(__name__)

KEYWORD_MAP: Dict[str, List[str]] = {
    "termination": [
        r"(?<!after )\bterminat(?:e|ion|ed|ing)\b",
        r"\bmay terminate\b",
        r"\bterminate for\b",
        r"\bwithout cause\b",
        r"\bwith cause\b",
        r"\bcancel(?:lation)?\b",
        r"\bfails to cure\b",
        r"\bcure within\b",
    ],
    "confidentiality": [
        r"\bconfidential(?:ity)?\b",
        r"\bnon[- ]disclosure\b",
        r"\bproprietary information\b",
        r"\btrade secret\b",
        r"\bdisclose\b",
    ],
    "liability": [
        r"\bliabilit(?:y|ies)\b",
        r"\blimitation of liability\b",
        r"\bconsequential\b",
        r"\bindirect\b.{0,40}\bloss\b",
        r"\baggregate\b.{0,40}\bcap(?:ped)?\b",
        r"\bdamages\b",
    ],
    "indemnification": [
        r"\bindemnif(?:y|ication|ies|ied)\b",
        r"\bhold harmless\b",
        r"\bthird[- ]party claims?\b",
    ],
    "payment": [
        r"\bpayment\b",
        r"\binvoice\b",
        r"\btotal fee\b",
        r"\bpayable\b",
        r"\bmilestone\b",
        r"\boverdue\b",
        r"\binstallment\b",
        r"(?:INR|USD|Rs\.?|₹|\$)\s?\d",
    ],
    "intellectual_property": [
        r"\bintellectual property\b",
        r"\bcopyright\b",
        r"\blicen[cs]e\b",
        r"\bownership\b",
        r"\bwork product\b",
        r"\bowns?\b.{0,80}\bdeliverables?\b",
        r"\bdeliverables?\b.{0,80}\bowns?\b",
        r"\bpre[- ]existing IP\b",
    ],
    "data_protection": [
        r"\bpersonal data\b",
        r"\bdata protection\b",
        r"\bprivacy\b",
        r"\bClient data\b",
        r"\breturned or deleted\b",
        r"\bGDPR\b",
    ],
    "security": [
        r"\bsecur(?:e|ity)\b",
        r"\bencrypt(?:ion|ed)?\b",
        r"\baccess control\b",
        r"\bsecurity incident\b",
        r"\bbreach notification\b",
    ],
    "warranty": [
        r"\bwarrant(?:y|ies|s)\b",
        r"\bguarantee\b",
        r"\bdefects?\b",
        r"\bconform(?:ity|s)?\b",
    ],
    "acceptance": [
        r"\baccept(?:ance|ed)?\b",
        r"\brejection\b",
        r"\bdeemed accepted\b",
        r"\breview period\b",
    ],
    "support": [
        r"\bsupport\b",
        r"\bmaintenance\b",
        r"\bdefect correction\b",
        r"\bservice levels?\b",
    ],
    "renewal": [
        r"\brenew(?:al|s|ed)?\b",
        r"\bextend(?:s|ed|ing)?\b",
        r"\bauto[- ]?renew\b",
    ],
    "suspension": [
        r"\bsuspend(?:s|ed|ing)?\b",
        r"\bsuspension\b",
    ],
    "dispute_resolution": [
        r"\bdispute\b",
        r"\barbitration\b",
        r"\bmediation\b",
        r"\bconciliat",
    ],
    "governing_law": [
        r"\bgovern(?:ed|ing)\b.{0,40}\blaw\b",
        r"\bjurisdiction\b",
        r"\bexclusive jurisdiction\b",
        r"\bapplicable law\b",
    ],
    "force_majeure": [
        r"\bforce majeure\b",
        r"\bbeyond (?:its |their )?reasonable control\b",
        r"\bact of god\b",
    ],
    "notices": [
        r"\bnotices?\b",
        r"\bwritten notice\b",
        r"\bnotice address\b",
        r"\bemail notice\b",
    ],
    "obligations": [
        r"\bobligations?\b",
        r"\bresponsib(?:le|ility|ilities)\b",
        r"\bdut(?:y|ies)\b",
    ],
}

# Primary labels for professor brief keep higher weight.
WEIGHTS: Dict[str, float] = {
    "termination": 1.45,
    "confidentiality": 1.45,
    "liability": 1.35,
    "indemnification": 1.35,
    "payment": 1.3,
    "intellectual_property": 1.25,
    "data_protection": 1.25,
    "security": 1.2,
    "warranty": 1.2,
    "acceptance": 1.15,
    "support": 1.15,
    "renewal": 1.1,
    "suspension": 1.1,
    "dispute_resolution": 1.2,
    "governing_law": 1.2,
    "force_majeure": 1.15,
    "notices": 1.05,
    "obligations": 0.5,
}

MULTI_LABEL_MIN_HITS = 1.0


class ClauseClassifier:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.model_dir = ROOT_DIR / "models" / "clause_classifier"
        self.model_path = self.model_dir / "best_pipeline.joblib"
        self.pipeline: Optional[Pipeline] = None
        self._load_if_available()

    def _load_if_available(self) -> None:
        if self.model_path.exists():
            self.pipeline = joblib.load(self.model_path)
            logger.info("Loaded clause classifier from %s", self.model_path)

    def label_chunks(self, chunks: Sequence[ChunkRecord]) -> List[ChunkRecord]:
        labeled: List[ChunkRecord] = []
        for chunk in chunks:
            if chunk.chunk_type != "child":
                labeled.append(chunk)
                continue
            multi = self.predict_multi(chunk.chunk_text)
            if not multi:
                label, conf = "other", 0.35
                labels_meta: List[Dict[str, float | str]] = []
            else:
                label, conf = multi[0]
                labels_meta = [{"label": lab, "score": round(score, 4)} for lab, score in multi]
            meta = dict(chunk.metadata or {})
            meta["clause_labels"] = labels_meta
            updated = chunk.model_copy(
                update={
                    "clause_label": label,
                    "clause_confidence": conf,
                    "metadata": meta,
                }
            )
            labeled.append(updated)
        return labeled

    def predict(self, text: str) -> Tuple[str, float]:
        multi = self.predict_multi(text)
        if multi:
            return multi[0]
        return "other", 0.35

    def predict_multi(self, text: str) -> List[Tuple[str, float]]:
        """Return ranked (label, score) pairs — multi-label via keywords (+ optional model boost)."""
        scores = self._keyword_scores(text)
        # Optional TF-IDF model may only know the old 5-class taxonomy.
        # Boost a model label only when keywords already support it.
        if self.pipeline is not None and scores:
            try:
                pred = str(self.pipeline.predict([text])[0]).lower()
                if pred in scores and pred in self.settings.clause_category_list:
                    model_conf = 0.4
                    if hasattr(self.pipeline, "predict_proba"):
                        probs = self.pipeline.predict_proba([text])[0]
                        model_conf = float(np.max(probs)) * 0.5
                    scores[pred] = scores.get(pred, 0.0) + model_conf
            except Exception:
                logger.exception("Trained classifier predict failed; using keywords only")

        ranked = [
            (lab, sc)
            for lab, sc in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
            if sc >= MULTI_LABEL_MIN_HITS and lab != "other"
        ]
        if not ranked:
            return []
        # Normalize display scores into 0-1 relative to top.
        top = ranked[0][1] or 1.0
        return [(lab, float(min(0.99, sc / top))) for lab, sc in ranked]

    def _keyword_scores(self, text: str) -> Dict[str, float]:
        scores: Dict[str, float] = {}
        lower = text.lower()
        allowed = set(self.settings.clause_category_list)
        for label, patterns in KEYWORD_MAP.items():
            if label not in allowed:
                continue
            hits = 0.0
            for p in patterns:
                if re.search(p, lower, flags=re.IGNORECASE):
                    if label == "obligations" and p in {r"\bshall\b", r"\bmust\b"}:
                        hits += 0.35
                    else:
                        hits += 1.0
            if hits > 0:
                scores[label] = hits * WEIGHTS.get(label, 1.0)
        return scores

    def train(
        self,
        texts: List[str],
        labels: List[str],
        *,
        test_size: float = 0.2,
        random_state: int = 42,
    ) -> Dict[str, str]:
        """Train and persist NB / LR / SVM; keep the best by macro-F1."""
        if len(texts) < 10:
            raise ValueError("Need at least 10 labeled examples to train.")

        n_classes = len(set(labels))
        can_stratify = (
            len(set(labels)) > 1
            and min(labels.count(l) for l in set(labels)) >= 2
            and int(len(texts) * test_size) >= n_classes
        )
        effective_test_size = test_size
        if can_stratify and int(len(texts) * test_size) < n_classes:
            effective_test_size = max(test_size, n_classes / len(texts))

        x_train, x_test, y_train, y_test = train_test_split(
            texts,
            labels,
            test_size=effective_test_size,
            random_state=random_state,
            stratify=labels if can_stratify else None,
        )

        candidates = {
            "naive_bayes": Pipeline(
                [
                    ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_df=0.95)),
                    ("clf", MultinomialNB()),
                ]
            ),
            "logistic_regression": Pipeline(
                [
                    ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_df=0.95)),
                    (
                        "clf",
                        LogisticRegression(max_iter=2000, class_weight="balanced"),
                    ),
                ]
            ),
            "linear_svm": Pipeline(
                [
                    ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_df=0.95)),
                    ("clf", LinearSVC(class_weight="balanced")),
                ]
            ),
        }

        reports: Dict[str, str] = {}
        best_name = None
        best_f1 = -1.0
        best_model = None

        for name, pipe in candidates.items():
            pipe.fit(x_train, y_train)
            preds = pipe.predict(x_test)
            report = classification_report(y_test, preds, zero_division=0)
            reports[name] = report
            from sklearn.metrics import f1_score

            f1 = f1_score(y_test, preds, average="macro", zero_division=0)
            logger.info("Model %s macro-F1=%.4f", name, f1)
            if f1 > best_f1:
                best_f1 = f1
                best_name = name
                best_model = pipe

        assert best_model is not None
        self.model_dir.mkdir(parents=True, exist_ok=True)
        best_model.fit(texts, labels)
        joblib.dump(best_model, self.model_path)
        self.pipeline = best_model
        reports["best_model"] = str(best_name)
        reports["best_macro_f1"] = f"{best_f1:.4f}"
        return reports
