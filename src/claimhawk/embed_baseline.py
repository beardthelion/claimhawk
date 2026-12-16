"""Optional dense-embedding retrieval baseline, so the TF-IDF comparison has a second opinion.

It chunks exactly like ``ChunkedRagBaseline`` (``chunk_text``), so the two retrievers see the
same text and only the ranking differs. The encoder is bge-small-en-v1.5, the quantized ONNX
build, run on CPU through fastembed; that is the ``[embed]`` extra and it downloads the model
once (about 67 MB).

Vectors are plain lists of floats, normalized once, so this module needs nothing beyond the
standard library. The encoder is injectable so the ranking can be tested without the model.
"""
from __future__ import annotations

import math
from typing import Iterable, Protocol, Sequence

MODEL = "BAAI/bge-small-en-v1.5"


class Encoder(Protocol):
    """The two calls we need from a text-embedding model."""

    def embed(self, documents: Iterable[str]) -> Iterable[Sequence[float]]: ...

    def query_embed(self, queries: Iterable[str]) -> Iterable[Sequence[float]]: ...


def default_encoder() -> Encoder:
    try:
        from fastembed import TextEmbedding
    except ImportError as exc:  # pragma: no cover - exercised by the CLI's error path
        raise ImportError(
            "the embedding baseline needs the [embed] extra: pip install -e '.[embed]'"
        ) from exc
    return TextEmbedding(model_name=MODEL)


def _normalize(vec: Sequence[float]) -> list[float]:
    values = [float(v) for v in vec]
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]


class EmbeddingRagBaseline:
    """Same chunks as the TF-IDF baseline, ranked by cosine over dense embeddings."""

    def __init__(self, payload: str, chunk_chars: int = 2048, encoder: Encoder | None = None) -> None:
        from claimhawk.rag_baseline import chunk_text

        self.chunks = chunk_text(payload, chunk_chars)
        self.encoder = encoder or default_encoder()
        self.vectors = [_normalize(v) for v in self.encoder.embed(self.chunks)]

    def search_chunks(self, query: str, k: int = 4) -> list[tuple[int, float, str]]:
        """Top-k (index, cosine, full chunk text), best first. Non-positive scores are dropped."""
        q = _normalize(next(iter(self.encoder.query_embed([query]))))
        scored: list[tuple[float, int]] = []
        for idx, vec in enumerate(self.vectors):
            dot = sum(a * b for a, b in zip(q, vec))
            if dot > 0:
                scored.append((dot, idx))
        scored.sort(reverse=True)
        return [(idx, score, self.chunks[idx]) for score, idx in scored[:k]]

    def search(self, query: str, k: int = 4) -> list[str]:
        return [f"[Chunk #{idx} | cosine={score:.3f}]\n{txt}" for idx, score, txt in self.search_chunks(query, k)]
