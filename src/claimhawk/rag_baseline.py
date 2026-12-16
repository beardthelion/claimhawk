from __future__ import annotations

import math
import re
from collections import Counter
from typing import Protocol


class Retriever(Protocol):
    """What scoring needs from a retrieval baseline: ranked chunks for a question."""

    def search_chunks(self, query: str, k: int = 4) -> list[tuple[int, float, str]]: ...


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in re.findall(r"[A-Za-z0-9_-]{3,}", text)]


def chunk_text(payload: str, chunk_chars: int = 2048) -> list[str]:
    """Split the bundle into ~512-token chunks on line boundaries, keeping every line whole."""
    texts: list[str] = []
    buf: list[str] = []
    size = 0
    for line in payload.splitlines():
        buf.append(line)
        size += len(line) + 1
        if size >= chunk_chars:
            texts.append("\n".join(buf))
            buf = []
            size = 0
    if buf:
        texts.append("\n".join(buf))
    return texts


class ChunkedRagBaseline:
    """512-token (~2,048-char) Top-K TF-IDF cosine baseline to contrast against full-context Savant.

    Plain term-frequency cosine lets words like "the" and "plan" dominate every chunk, which
    makes the baseline weaker than any real retriever, so terms are weighted by inverse
    document frequency across chunks.
    """

    def __init__(self, payload: str, chunk_chars: int = 2048) -> None:
        texts = chunk_text(payload, chunk_chars)

        counts = [Counter(_tokenize(t)) for t in texts]
        df: Counter[str] = Counter()
        for c in counts:
            df.update(c.keys())
        n = len(texts)
        self.idf = {tok: math.log((n + 1) / (d + 1)) + 1.0 for tok, d in df.items()}
        self.chunks: list[tuple[int, str, dict[str, float], float]] = []
        for idx, (txt, c) in enumerate(zip(texts, counts)):
            vec = {tok: tf * self.idf[tok] for tok, tf in c.items()}
            norm = math.sqrt(sum(v * v for v in vec.values()))
            self.chunks.append((idx, txt, vec, norm))

    def search_chunks(self, query: str, k: int = 4) -> list[tuple[int, float, str]]:
        """Top-k (index, cosine, full chunk text), best first. Chunks with no overlap are dropped."""
        q_vec = {t: tf * self.idf[t] for t, tf in Counter(_tokenize(query)).items() if t in self.idf}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm == 0:
            return []

        scored: list[tuple[float, int, str]] = []
        for idx, txt, vec, norm in self.chunks:
            if norm == 0:
                continue
            dot = sum(w * vec.get(tok, 0.0) for tok, w in q_vec.items())
            if dot > 0:
                scored.append((dot / (q_norm * norm), idx, txt))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [(idx, score, txt) for score, idx, txt in scored[:k]]

    def search(self, query: str, k: int = 4) -> list[str]:
        """Top-k chunks formatted for display, in full so the reader sees what was retrieved."""
        return [f"[Chunk #{idx} | cosine={score:.3f}]\n{txt}" for idx, score, txt in self.search_chunks(query, k)]
