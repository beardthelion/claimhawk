from __future__ import annotations

import math
import re
from collections import Counter


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in re.findall(r"[A-Za-z0-9_-]{3,}", text)]


class ChunkedRagBaseline:
    """512-token (~2,048-char) Top-K cosine RAG baseline to contrast against 4M-token Savant."""

    def __init__(self, payload: str, chunk_chars: int = 2048) -> None:
        self.chunks: list[tuple[int, str, Counter[str], float]] = []
        lines = payload.splitlines()
        buf: list[str] = []
        size = 0
        for line in lines:
            buf.append(line)
            size += len(line) + 1
            if size >= chunk_chars:
                chunk_txt = "\n".join(buf)
                vec = Counter(_tokenize(chunk_txt))
                norm = math.sqrt(sum(v * v for v in vec.values()))
                self.chunks.append((len(self.chunks), chunk_txt, vec, norm))
                buf = []
                size = 0
        if buf:
            chunk_txt = "\n".join(buf)
            vec = Counter(_tokenize(chunk_txt))
            norm = math.sqrt(sum(v * v for v in vec.values()))
            self.chunks.append((len(self.chunks), chunk_txt, vec, norm))

    def search(self, query: str, k: int = 4) -> list[str]:
        q_vec = Counter(_tokenize(query))
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm == 0:
            return []

        scored: list[tuple[float, int, str]] = []
        for idx, txt, vec, norm in self.chunks:
            if norm == 0:
                continue
            dot = sum(q_w * vec.get(tok, 0) for tok, q_w in q_vec.items())
            scored.append((dot / (q_norm * norm), idx, txt))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            f"[Chunk #{idx} | cosine={score:.3f}]\n{txt[:450]}..."
            for score, idx, txt in scored[:k]
        ]
