"""Embedding providers: Bedrock Titan V2, OpenAI-compatible, local BGE, hash fallback."""

from __future__ import annotations

import json
import logging
from typing import List, Optional, Sequence
from urllib.parse import quote

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class Embedder:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self._local_model = None
        self._openai = None

    @property
    def dimension(self) -> int:
        return self.settings.embedding_dimension

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        cleaned = [t if t and t.strip() else " " for t in texts]
        if not cleaned:
            return []
        provider = self.settings.embedding_provider
        if provider in {"bedrock", "titan", "amazon"}:
            return self._embed_bedrock_titan(cleaned)
        if provider == "openai":
            return self._embed_openai(cleaned)
        if provider in {"local", "bge", "sentence-transformers"}:
            try:
                return self._embed_local(cleaned)
            except Exception:
                logger.exception(
                    "Local embedding model unavailable; falling back to hashing vectors."
                )
                return self._embed_hash(cleaned)
        if provider == "hash":
            return self._embed_hash(cleaned)
        raise ValueError(f"Unknown EMBEDDING_PROVIDER: {provider}")

    def embed_query(self, query: str) -> List[float]:
        q = query.strip()
        if self.settings.embedding_provider == "local" and "e5" in self.settings.embedding_model.lower():
            q = f"query: {q}"
        return self.embed_texts([q])[0]

    def _embed_bedrock_titan(self, texts: Sequence[str]) -> List[List[float]]:
        """
        Amazon Titan Text Embeddings V2 via Bedrock Runtime InvokeModel.

        Note: this is NOT the Mantle Chat Completions URL. Titan embeddings use:
        POST https://bedrock-runtime.{region}.amazonaws.com/model/{modelId}/invoke
        Auth: Bearer <Bedrock API key> (same key family as your Mantle key often works,
        or set AWS_BEARER_TOKEN_BEDROCK / EMBEDDING_API_KEY).
        """
        api_key = (
            self.settings.embedding_api_key
            or self.settings.llm_api_key
        )
        if not api_key or api_key.startswith("your_"):
            raise RuntimeError(
                "Bedrock embedding key missing. Set EMBEDDING_API_KEY or LLM_API_KEY."
            )

        region = self.settings.embedding_region or "us-east-1"
        model_id = self.settings.embedding_model or "amazon.titan-embed-text-v2:0"
        url = (
            f"https://bedrock-runtime.{region}.amazonaws.com/model/"
            f"{quote(model_id, safe='')}/invoke"
        )
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        dim = self.settings.embedding_dimension

        vectors: List[List[float]] = []
        with httpx.Client(timeout=60.0) as client:
            for text in texts:
                # Titan V2 max is ~8k tokens; keep a safe char budget.
                payload = {
                    "inputText": text[:25000],
                    "dimensions": dim,
                    "normalize": True,
                }
                resp = client.post(url, headers=headers, content=json.dumps(payload))
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"Titan embed failed ({resp.status_code}): {resp.text[:500]}"
                    )
                body = resp.json()
                embedding = body.get("embedding")
                if not embedding:
                    raise RuntimeError(f"Titan embed response missing embedding: {body}")
                vectors.append([float(x) for x in embedding])
        return vectors

    def _embed_local(self, texts: Sequence[str]) -> List[List[float]]:
        model = self._get_local_model()
        vectors = model.encode(
            list(texts),
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vectors]

    def _get_local_model(self):
        if self._local_model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise RuntimeError(
                    "sentence-transformers is required for local embeddings."
                ) from exc
            logger.info("Loading embedding model %s", self.settings.embedding_model)
            self._local_model = SentenceTransformer(self.settings.embedding_model)
        return self._local_model

    def _embed_openai(self, texts: Sequence[str]) -> List[List[float]]:
        from openai import OpenAI

        if self._openai is None:
            api_key = self.settings.embedding_api_key or self.settings.llm_api_key
            base_url = self.settings.embedding_base_url or self.settings.llm_base_url
            if not api_key or api_key.startswith("your_"):
                raise RuntimeError("Embedding API key missing.")
            self._openai = OpenAI(api_key=api_key, base_url=base_url)

        response = self._openai.embeddings.create(
            model=self.settings.embedding_model,
            input=list(texts),
        )
        data = sorted(response.data, key=lambda item: item.index)
        return [item.embedding for item in data]

    def _embed_hash(self, texts: Sequence[str]) -> List[List[float]]:
        from sklearn.feature_extraction.text import HashingVectorizer

        dim = self.settings.embedding_dimension
        vectorizer = HashingVectorizer(
            n_features=dim,
            alternate_sign=False,
            norm="l2",
            ngram_range=(1, 2),
        )
        matrix = vectorizer.transform(list(texts))
        return [row.toarray().ravel().astype(float).tolist() for row in matrix]
