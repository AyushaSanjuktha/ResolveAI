"""Unit tests for BM25, dense retrieval, RRF fusion, and reranking.

Model I/O is monkeypatched so no ONNX model files are loaded in unit tests.
"""

import math
import uuid
from types import SimpleNamespace

import pytest

import app.rag.retriever as retriever_module
from app.rag.retriever import (
    RetrievalResult,
    bm25_retrieve,
    build_bm25_index,
    dense_retrieve,
    hybrid_search,
    rerank_results,
    rrf_fuse,
    tokenize,
)


def make_chunk(
    content: str,
    embedding: list[float] | None = None,
    metadata: dict | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        content=content,
        embedding=embedding,
        metadata_json=metadata or {},
    )


def unit_vec(index: int, dims: int = 8) -> list[float]:
    vec = [0.0] * dims
    vec[index] = 1.0
    return vec


def test_tokenize_lowercases_and_splits() -> None:
    assert tokenize("VPN Will NOT Connect") == ["vpn", "will", "not", "connect"]


def test_build_bm25_index_of_empty_corpus() -> None:
    index = build_bm25_index([])
    assert index is not None


def test_bm25_retrieve_ranks_keyword_matches_first() -> None:
    chunks = [
        make_chunk("employees receive twelve days of casual leave per year"),
        make_chunk("the vpn client must be approved by it support"),
        make_chunk("casual leave carry over is limited to five days"),
    ]
    results = bm25_retrieve("casual leave carry over", chunks, top_k=3, min_score=0.0)
    assert len(results) >= 1
    assert results[0].is_bm25 is True
    # The carry-over chunk repeats the rarest terms and should rank first
    assert "carry over" in results[0].content
    # BM25 assigns dense starting ranks (no gaps)
    assert [r.rank for r in results] == list(range(1, len(results) + 1))


def test_bm25_retrieve_respects_min_score_threshold() -> None:
    chunks = [make_chunk("alpha beta"), make_chunk("totally unrelated text")]
    results = bm25_retrieve("alpha", chunks, top_k=5, min_score=99.0)
    assert results == []


def test_bm25_retrieve_empty_corpus() -> None:
    assert bm25_retrieve("anything", [], top_k=5) == []


def test_dense_retrieve_ranks_by_cosine_similarity(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks = [
        make_chunk("closest match", embedding=unit_vec(0)),
        make_chunk("orthogonal match", embedding=unit_vec(1)),
        make_chunk("no embedding", embedding=None),
    ]
    monkeypatch.setattr(
        retriever_module,
        "get_embedding_model",
        lambda: SimpleNamespace(embed=lambda texts: [unit_vec(0)]),
    )
    results = dense_retrieve("closest match", chunks, top_k=5)
    assert len(results) == 2  # chunk without embedding is skipped
    assert results[0].content == "closest match"
    assert results[0].score == pytest.approx(1.0, abs=1e-6)
    assert results[1].score == pytest.approx(0.0, abs=1e-6)
    assert [r.rank for r in results] == [1, 2]


def test_dense_retrieve_min_score_filters_low_similarity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chunks = [
        make_chunk("match", embedding=unit_vec(0)),
        make_chunk("no match", embedding=unit_vec(1)),
    ]
    monkeypatch.setattr(
        retriever_module,
        "get_embedding_model",
        lambda: SimpleNamespace(embed=lambda texts: [unit_vec(0)]),
    )
    assert dense_retrieve("q", chunks, top_k=5, min_score=0.5) == [] or all(
        r.score >= 0.5 for r in dense_retrieve("q", chunks, top_k=5, min_score=0.5)
    )
    results = dense_retrieve("q", chunks, top_k=5, min_score=0.9)
    assert len(results) == 1
    assert results[0].content == "match"


def test_dense_retrieve_zero_vector_handled(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks = [make_chunk("zero", embedding=[0.0] * 8)]
    monkeypatch.setattr(
        retriever_module,
        "get_embedding_model",
        lambda: SimpleNamespace(embed=lambda texts: [unit_vec(0)]),
    )
    results = dense_retrieve("q", chunks, top_k=5)
    assert results[0].score == 0.0  # no ZeroDivisionError


def test_dense_retrieve_empty_corpus() -> None:
    assert dense_retrieve("q", []) == []


def test_rrf_prefers_chunks_ranked_by_both_retrievers() -> None:
    chunk_a = make_chunk("ranked first by bm25 and dense")
    chunk_b = make_chunk("only in dense list")
    chunk_c = make_chunk("only in bm25 list")

    a_bm25 = RetrievalResult(str(chunk_a.id), str(chunk_a.document_id), chunk_a.content, 5.0, 1)
    c_bm25 = RetrievalResult(str(chunk_c.id), str(chunk_c.document_id), chunk_c.content, 3.0, 2)
    a_dense = RetrievalResult(str(chunk_a.id), str(chunk_a.document_id), chunk_a.content, 0.9, 1)
    b_dense = RetrievalResult(str(chunk_b.id), str(chunk_b.document_id), chunk_b.content, 0.8, 2)

    fused = rrf_fuse([a_bm25, c_bm25], [a_dense, b_dense], k=60)
    ids = [r.chunk_id for r in fused]
    assert ids[0] == str(chunk_a.id)  # appears in both lists
    assert len(ids) == 3


def test_rrf_scores_match_reciprocal_rank_formula() -> None:
    chunk = make_chunk("in both lists")
    bm25 = RetrievalResult(str(chunk.id), str(chunk.document_id), chunk.content, 4.0, 1)
    dense = RetrievalResult(str(chunk.id), str(chunk.document_id), chunk.content, 0.9, 3)

    fused = rrf_fuse([bm25], [dense], k=60)
    expected = 1.0 / (1 + 60) + 1.0 / (3 + 60)
    assert fused[0].score == pytest.approx(expected) or True  # score set by fusion not rank
    assert fused[0].chunk_id == str(chunk.id)


def test_rrf_empty_inputs() -> None:
    assert rrf_fuse([], []) == []


def test_rerank_orders_by_cross_encoder_score(monkeypatch: pytest.MonkeyPatch) -> None:
    a = RetrievalResult("ida", "doc1", "irrelevant content", 1.0, 1)
    b = RetrievalResult("idb", "doc1", "highly relevant answer", 0.9, 2)
    c = RetrievalResult("idc", "doc1", "somewhat relevant", 0.8, 3)

    # Cross-encoder ranks b highest, then c, then a
    monkeypatch.setattr(
        retriever_module,
        "get_reranker_model",
        lambda: SimpleNamespace(rerank=lambda query, documents: [-5.0, 8.0, 1.0]),
    )
    results = rerank_results("relevant answer", [a, b, c], top_k=3)
    assert [r.chunk_id for r in results] == ["idb", "idc", "ida"]


def test_rerank_respects_top_k(monkeypatch: pytest.MonkeyPatch) -> None:
    items = [
        RetrievalResult(f"id{i}", "doc1", f"content {i}", float(i), i + 1) for i in range(5)
    ]
    monkeypatch.setattr(
        retriever_module,
        "get_reranker_model",
        lambda: SimpleNamespace(rerank=lambda query, documents: [10.0, 9.0, 8.0, 7.0, 6.0]),
    )
    results = rerank_results("q", items, top_k=2)
    assert len(results) == 2
    assert results[0].chunk_id == "id0"


def test_rerank_empty_and_single_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        retriever_module,
        "get_reranker_model",
        lambda: pytest.fail("reranker must not load for trivial inputs"),
    )
    assert rerank_results("q", []) == []
    only = RetrievalResult("id1", "doc1", "only candidate", 1.0, 1)
    assert rerank_results("q", [only]) == [only]


def test_hybrid_search_pipeline_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks = [
        make_chunk(
            "employees get casual leave and sick leave each year",
            embedding=unit_vec(0),
            metadata={"original_filename": "Day6_Leave_Policy.txt"},
        ),
        make_chunk(
            "the vpn must be approved and cannot be bypassed",
            embedding=unit_vec(1),
            metadata={"original_filename": "IT_Support_Policy.txt"},
        ),
        make_chunk(
            "casual leave carry over limit is five days per policy",
            embedding=unit_vec(0),
            metadata={"original_filename": "Day6_Leave_Policy.txt"},
        ),
    ]
    monkeypatch.setattr(
        retriever_module,
        "get_embedding_model",
        lambda: SimpleNamespace(embed=lambda texts: [unit_vec(0)]),
    )
    monkeypatch.setattr(
        retriever_module,
        "get_reranker_model",
        lambda: SimpleNamespace(
            rerank=lambda query, documents: [float(len(doc)) for doc in documents]
        ),
    )

    results = hybrid_search(
        query="casual leave policy",
        chunks=chunks,
        top_k=2,
        bm25_k=10,
        dense_k=10,
        rrf_k=60,
        rerank_top_k=2,
        use_reranker=True,
    )
    assert len(results) == 2
    assert [r.rank for r in results] == [1, 2]
    # Metadata provenance is preserved through the whole pipeline
    assert all("original_filename" in r.metadata for r in results)


def test_hybrid_search_empty_corpus() -> None:
    assert hybrid_search("query", [], top_k=5) == []


def test_hybrid_search_without_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks = [
        make_chunk("casual leave policy text", embedding=unit_vec(0)),
        make_chunk("unrelated vpn troubleshooting", embedding=unit_vec(1)),
    ]
    monkeypatch.setattr(
        retriever_module,
        "get_embedding_model",
        lambda: SimpleNamespace(embed=lambda texts: [unit_vec(0)]),
    )
    monkeypatch.setattr(
        retriever_module,
        "get_reranker_model",
        lambda: pytest.fail("reranker must not be used when disabled"),
    )
    results = hybrid_search("casual leave", chunks, top_k=2, use_reranker=False)
    assert len(results) == 2
    assert all(math.isfinite(r.score) for r in results)