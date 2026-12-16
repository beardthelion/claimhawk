"""The embedding baseline, tested with a stand-in encoder: no model download, no network."""
from claimhawk.embed_baseline import EmbeddingRagBaseline
from claimhawk.rag_baseline import ChunkedRagBaseline, chunk_text

WORDS = ("alpha", "beta", "gamma", "delta")


class FakeEncoder:
    """A bag-of-four-words vector: enough to check ranking, deterministic and instant."""

    def _vec(self, text: str) -> list[float]:
        return [float(text.lower().count(w)) for w in WORDS]

    def embed(self, documents):
        return [self._vec(d) for d in documents]

    def query_embed(self, queries):
        return [self._vec(q) for q in queries]


PAYLOAD = "\n".join(
    [
        "filler line about nothing in particular " * 40,
        "the alpha incident is here",
        "more filler " * 200,
        "the beta incident is here",
    ]
)


def test_chunks_are_the_same_as_the_tfidf_baseline():
    a = EmbeddingRagBaseline(PAYLOAD, encoder=FakeEncoder()).chunks
    b = ChunkedRagBaseline(PAYLOAD).chunks
    assert a == chunk_text(PAYLOAD)
    assert [t for _, t, _, _ in b] == a


def test_search_ranks_the_chunk_with_the_query_word_first():
    rag = EmbeddingRagBaseline(PAYLOAD, encoder=FakeEncoder())
    hits = rag.search_chunks("where is the beta incident", k=2)
    assert hits, "expected at least one chunk"
    assert "beta incident" in hits[0][2]
    assert hits[0][1] == 1.0  # exact direction match


def test_unrelated_query_returns_nothing():
    rag = EmbeddingRagBaseline("nothing but filler", encoder=FakeEncoder())
    assert rag.search_chunks("alpha", k=4) == []


def test_search_formats_chunks_for_display():
    rag = EmbeddingRagBaseline(PAYLOAD, encoder=FakeEncoder())
    out = rag.search("alpha", k=1)
    assert out and out[0].startswith("[Chunk #") and "cosine=" in out[0]
