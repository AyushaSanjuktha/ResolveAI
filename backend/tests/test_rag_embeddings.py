"""Tests for local embedding and reranker helpers (model constructors mocked)."""

from types import SimpleNamespace

import pytest

import app.rag.embeddings as embeddings_module
from app.rag.embeddings import (
    embed_chunks,
    embed_texts,
    get_embedding_model,
    get_reranker_model,
    rerank,
)


@pytest.fixture(autouse=True)
def reset_model_cache():
    """Ensure each test exercises the lazy-loading path."""
    embeddings_module._EMBEDDING_MODEL = None
    embeddings_module._RERANKER_MODEL = None
    yield
    embeddings_module._EMBEDDING_MODEL = None
    embeddings_module._RERANKER_MODEL = None


def test_embedding_model_is_cached_after_first_load(monkeypatch: pytest.MonkeyPatch) -> None:
    created = []

    class FakeTextEmbedding:
        def __init__(self, model_name: str) -> None:
            self.model_name = model_name
            created.append(model_name)

    monkeypatch.setattr(embeddings_module, "TextEmbedding", FakeTextEmbedding)

    first = get_embedding_model()
    second = get_embedding_model()

    assert first is second  # cached, not re-instantiated
    assert len(created) == 1
    assert first.model_name == "BAAI/bge-small-en-v1.5"


def test_reranker_model_is_cached_after_first_load(monkeypatch: pytest.MonkeyPatch) -> None:
    created = []

    class FakeCrossEncoder:
        def __init__(self, model_name: str) -> None:
            self.model_name = model_name
            created.append(model_name)

    monkeypatch.setattr(embeddings_module, "TextCrossEncoder", FakeCrossEncoder)

    first = get_reranker_model()
    second = get_reranker_model()

    assert first is second
    assert len(created) == 1
    assert first.model_name == "Xenova/ms-marco-MiniLM-L-6-v2"


def test_embed_texts_returns_vectors_in_input_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "TextEmbedding",
        lambda model_name: SimpleNamespace(
            embed=lambda texts, batch_size=64: ([float(len(t))] for t in texts)
        ),
    )
    vectors = embed_texts(["a", "abc", "abcdef"], batch_size=2)
    assert vectors == [[1.0], [3.0], [6.0]]


def test_embed_texts_empty_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "TextEmbedding",
        lambda model_name: pytest.fail("no model should load for empty input"),
    )
    assert embed_texts([]) == []


def test_embed_chunks_maps_chunk_texts_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "TextEmbedding",
        lambda model_name: SimpleNamespace(
            embed=lambda texts, batch_size=64: ([float(len(t))] for t in texts)
        ),
    )
    chunks = [SimpleNamespace(content="aa"), SimpleNamespace(content="bbbb")]
    assert embed_chunks(chunks) == [[2.0], [4.0]]
    assert embed_chunks([]) == []


def test_embed_texts_coerces_numpy_floats_to_python_floats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: fastembed yields numpy.float32, which JSON serialisers reject."""
    np = pytest.importorskip("numpy")
    raw = np.array([0.5, 0.25], dtype="float32")
    monkeypatch.setattr(
        embeddings_module,
        "TextEmbedding",
        lambda model_name: SimpleNamespace(embed=lambda texts, batch_size=64: (raw for _ in texts)),
    )
    vectors = embed_texts(["one", "two"])
    assert vectors[0] == [0.5, 0.25]
    assert all(type(value) is float for value in vectors[0])
    # Must survive a strict JSON round-trip (the SQLite pgvector variant path)
    import json

    assert json.loads(json.dumps(vectors)) == [[0.5, 0.25], [0.5, 0.25]]


def test_rerank_orders_by_score_descending(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "TextCrossEncoder",
        lambda model_name: SimpleNamespace(rerank=lambda query, documents: [1.0, 5.0, 2.0]),
    )
    results = rerank("query", ["low", "best", "middle"], top_k=3)
    assert [doc for _, _, doc in results] == ["best", "middle", "low"]
    assert results[0][1] == 5.0


def test_rerank_top_k_limits_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "TextCrossEncoder",
        lambda model_name: SimpleNamespace(rerank=lambda query, documents: [1.0, 9.0, 5.0]),
    )
    results = rerank("q", ["a", "b", "c"], top_k=1)
    assert len(results) == 1
    assert results[0][2] == "b"


def test_rerank_empty_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "TextCrossEncoder",
        lambda model_name: pytest.fail("no reranker should load for empty input"),
    )
    assert rerank("q", []) == []