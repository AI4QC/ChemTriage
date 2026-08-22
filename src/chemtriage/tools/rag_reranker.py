"""RAG Enhancement: Cross-Encoder Reranker (P3-C).

Provides a reranking layer that scores query-document pairs using a
cross-encoder model, enabling accurate relevance ranking across
multiple ChromaDB collections with different embedding spaces.

Usage::

    reranker = CrossEncoderReranker()
    ranked = reranker.rerank("aspirin toxicity", documents, top_k=5)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class RankedDocument:
    """A document with its reranking score."""
    text: str
    score: float
    original_rank: int
    collection_source: str = ""
    metadata: dict[str, Any] | None = None


class CrossEncoderReranker:
    """Reranks documents using a cross-encoder model.

    Uses ``sentence-transformers`` ``CrossEncoder`` for scoring.
    Falls back to identity ranking if the model is unavailable.
    """

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.model_name = model_name
        self._model: Any = None
        self._available: bool | None = None

    def _ensure_model(self) -> bool:
        if self._available is not None:
            return self._available
        try:
            from sentence_transformers import CrossEncoder
            self._model = CrossEncoder(self.model_name)
            self._available = True
        except ImportError:
            logger.warning("sentence-transformers not installed; reranking disabled.")
            self._available = False
        except Exception as exc:
            logger.warning("Failed to load cross-encoder '%s': %s", self.model_name, exc)
            self._available = False
        return self._available

    def rerank(
        self,
        query: str,
        documents: list[str],
        top_k: int = 5,
        collection_sources: list[str] | None = None,
        metadata_list: list[dict[str, Any]] | None = None,
    ) -> list[RankedDocument]:
        """Rerank documents by relevance to the query.

        Args:
            query: The search query.
            documents: List of document texts to rerank.
            top_k: Number of top results to return.
            collection_sources: Optional list of source collection names.
            metadata_list: Optional per-document metadata.

        Returns:
            Top-K documents sorted by descending relevance score.
        """
        if not documents:
            return []

        sources = collection_sources or [""] * len(documents)
        metas = metadata_list or [None] * len(documents)

        if not self._ensure_model():
            # Fallback: return documents in original order
            return [
                RankedDocument(
                    text=doc,
                    score=1.0 - (i / max(len(documents), 1)),
                    original_rank=i,
                    collection_source=sources[i],
                    metadata=metas[i],
                )
                for i, doc in enumerate(documents[:top_k])
            ]

        # Score all query-document pairs
        pairs = [(query, doc) for doc in documents]
        scores = self._model.predict(pairs)

        ranked = [
            RankedDocument(
                text=doc,
                score=float(score),
                original_rank=i,
                collection_source=sources[i],
                metadata=metas[i],
            )
            for i, (doc, score) in enumerate(zip(documents, scores))
        ]

        ranked.sort(key=lambda r: r.score, reverse=True)
        return ranked[:top_k]
