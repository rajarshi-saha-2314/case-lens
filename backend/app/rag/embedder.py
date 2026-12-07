"""fastembed wrapper (BAAI/bge-small-en-v1.5, 384-d, ONNX on CPU: no torch, small memory footprint)."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from app.core.config import get_settings


@lru_cache
def _model():
    from fastembed import TextEmbedding  # imported lazily: loading the ONNX model takes a moment

    s = get_settings()
    return TextEmbedding(model_name=s.embedding_model, cache_dir=s.fastembed_cache_path, threads=1)


def embed_passages(texts: list[str]) -> list[list[float]]:
    return [np.asarray(v, dtype=float).tolist() for v in _model().passage_embed(texts)]


def embed_query(text: str) -> list[float]:
    return np.asarray(next(iter(_model().query_embed(text))), dtype=float).tolist()
