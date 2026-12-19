"""
Dense Text & Question Embedder.
Generates 384-dimensional normalized vector embeddings formatted as:
`Company | Role | Round | Topic: text`.
Uses sentence-transformers if available, with a fast deterministic SHA-256 projection fallback.
"""

import hashlib
import logging
import os
from typing import Any
import numpy as np

logger = logging.getLogger("uvicorn")


class TextEmbedder:
    """Embeds questions, debriefs, and search queries for vector retrieval."""

    EMBEDDING_DIM = 384
    _model: Any = None
    _tried_load: bool = False

    @classmethod
    def _get_model(cls):
        if not cls._tried_load:
            cls._tried_load = True
            try:
                os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
                from sentence_transformers import SentenceTransformer
                cls._model = SentenceTransformer("BAAI/bge-small-en-v1.5")
                logger.info("Loaded sentence-transformers BAAI/bge-small-en-v1.5 model.")
            except Exception as e:
                logger.info(f"sentence-transformers not available ({e}). Using deterministic projection.")
                cls._model = None
        return cls._model

    @classmethod
    def embed_text(cls, text: str | Any, prefix: str | None = None) -> list[float]:
        """Generates a 384-dimensional unit-norm embedding vector for the given text."""
        if text is None:
            text = ""
        elif not isinstance(text, str):
            text = str(text)

        full_text = f"{prefix}: {text}" if prefix else text

        model = cls._get_model()
        if model is not None:
            try:
                emb = model.encode(full_text, normalize_embeddings=True)
                if hasattr(emb, "tolist"):
                    return [round(float(x), 6) for x in emb.tolist()]
                return [round(float(x), 6) for x in emb]
            except Exception as e:
                logger.warning(f"Embedding error with model: {e}. Falling back to projection.")

        # Deterministic projection fallback (384-dim normalized pseudo-embedding)
        return cls._deterministic_hash_embedding(full_text)

    @classmethod
    def embed_batch(cls, texts: list[Any], prefixes: list[str] | None = None) -> list[list[float]]:
        """Batch encodes multiple texts."""
        if not texts:
            return []

        prefixed_texts = []
        for i, t in enumerate(texts):
            t_str = "" if t is None else (str(t) if not isinstance(t, str) else t)
            p = prefixes[i] if (prefixes and i < len(prefixes)) else None
            prefixed_texts.append(f"{p}: {t_str}" if p else t_str)

        model = cls._get_model()
        if model is not None:
            try:
                embs = model.encode(prefixed_texts, normalize_embeddings=True, batch_size=32)
                if hasattr(embs, "tolist"):
                    return [[round(float(x), 6) for x in row] for row in embs.tolist()]
                return [[round(float(x), 6) for x in row] for row in embs]
            except Exception as e:
                logger.warning(f"Batch embedding error: {e}. Falling back to projection.")

        return [cls._deterministic_hash_embedding(t) for t in prefixed_texts]

    @classmethod
    def cosine_similarity(cls, vec1: list[float] | np.ndarray, vec2: list[float] | np.ndarray) -> float:
        """Calculates cosine similarity between two embedding vectors."""
        v1 = np.asarray(vec1, dtype=np.float32)
        v2 = np.asarray(vec2, dtype=np.float32)
        norm1 = float(np.linalg.norm(v1))
        norm2 = float(np.linalg.norm(v2))
        if norm1 < 1e-9 or norm2 < 1e-9:
            return 0.0
        return float(np.dot(v1, v2) / (norm1 * norm2))

    @classmethod
    def _deterministic_hash_embedding(cls, text: str | Any) -> list[float]:
        """
        Fast, reproducible 384-dimensional unit-normalized pseudo-embedding.
        Maps text tokens into 384 dimensions using seeded SHA-256 projections.
        """
        if text is None:
            text = ""
        elif not isinstance(text, str):
            text = str(text)

        tokens = text.lower().split()
        vec = np.zeros(cls.EMBEDDING_DIM, dtype=np.float32)

        if not tokens:
            vec[0] = 1.0
            return [round(float(x), 6) for x in vec.tolist()]

        for word in tokens:
            h = int(hashlib.sha256(word.encode("utf-8", errors="ignore")).hexdigest()[:8], 16)
            idx = h % cls.EMBEDDING_DIM
            sign = 1.0 if (h % 2 == 0) else -1.0
            vec[idx] += sign

        # L2 normalize
        norm = float(np.linalg.norm(vec))
        if norm > 1e-9:
            vec = vec / norm
        else:
            vec[0] = 1.0

        return [round(float(x), 6) for x in vec.tolist()]

