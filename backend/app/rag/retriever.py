"""Retrieval modules: BM25, dense vector search, RRF fusion and cross-encoder reranking.

Each stage is independently importable and testable. Dense retrieval uses the
locally-cached embedding model; reranking uses a local cross-encoder.
"""

import logging
from collections import defaultdict
from typing import Any

from rank_bm25 import BM25Okapi

from app.rag.embeddings import get_embedding_model, get_reranker_model

logger = logging.getLogger("resolveai.rag.retriever")


class RetrievalResult:
    """A retrieved chunk with a score, rank, and provenance metadata."""

    def __init__(
        self,
        chunk_id: str,
        document_id: str,
        content: str,
        score: float,
        rank: int = 0,
        metadata: dict | None = None,
        is_bm25: bool = False,
    ) -> None:
        self.chunk_id = chunk_id
        self.document_id = document_id
        self.content = content
        self.score = score
        self.rank = rank
        self.metadata = metadata if metadata is not None else {}
        self.is_bm25 = is_bm25

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "content": self.content,
            "score": self.score,
            "rank": self.rank,
            "metadata": self.metadata,
            "is_bm25_only": self.is_bm25,
        }


def tokenize(text: str) -> list[str]:
    """Simple whitespace tokenizer used for BM25."""
    return text.lower().split()


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    norm_left = sum(a * a for a in left) ** 0.5
    norm_right = sum(b * b for b in right) ** 0.5
    if norm_left == 0 or norm_right == 0:
        return 0.0
    return dot / (norm_left * norm_right)


def build_bm25_index(chunks: list[Any]) -> BM25Okapi:
    """Build a BM25 index over chunk texts. An empty corpus is allowed (no IDF)."""
    if not chunks:
        # rank_bm25 divides by corpus size during initialisation.
        return BM25Okapi([["__empty__"]])
    return BM25Okapi([tokenize(getattr(chunk, "content", "")) for chunk in chunks])


def dense_retrieve(
    query: str,
    chunks: list[Any],
    top_k: int = 20,
    min_score: float = 0.0,
) -> list[RetrievalResult]:
    """Rank chunks by cosine similarity to the query embedding."""
    if not chunks:
        return []

    model = get_embedding_model()
    query_vec = list(model.embed([query]))[0]

    results: list[RetrievalResult] = []
    for chunk in chunks:
        embedding = getattr(chunk, "embedding", None)
        if embedding is None:
            continue
        chunk_vec = embedding if isinstance(embedding, list) else list(embedding)
        score = _cosine(query_vec, chunk_vec)
        if score >= min_score:
            meta = dict(getattr(chunk, "metadata_json", {}) or {})
            meta.setdefault("chunk_index", getattr(chunk, "chunk_index", 0))
            if hasattr(chunk, "document") and chunk.document:
                meta.setdefault("original_filename", chunk.document.original_filename)
                meta.setdefault("document_title", chunk.document.title)
            results.append(
                RetrievalResult(
                    chunk_id=str(chunk.id),
                    document_id=str(chunk.document_id),
                    content=chunk.content,
                    score=score,
                    metadata=meta,
                    is_bm25=False,
                )
            )

    results.sort(key=lambda r: r.score, reverse=True)
    for index, result in enumerate(results[:top_k]):
        result.rank = index + 1
    return results[:top_k]


def bm25_retrieve(
    query: str,
    chunks: list[Any],
    top_k: int = 20,
    min_score: float = 0.0,
) -> list[RetrievalResult]:
    """Rank chunks by BM25 keyword relevance."""
    if not chunks:
        return []

    scores = build_bm25_index(chunks).get_scores(tokenize(query))
    ranked = [
        (chunk, float(score))
        for chunk, score in zip(chunks, scores, strict=False)
        if score >= min_score
    ]
    ranked.sort(key=lambda item: item[1], reverse=True)

    results_list = []
    for index, (chunk, score) in enumerate(ranked[:top_k]):
        meta = dict(getattr(chunk, "metadata_json", {}) or {})
        meta.setdefault("chunk_index", getattr(chunk, "chunk_index", 0))
        if hasattr(chunk, "document") and chunk.document:
            meta.setdefault("original_filename", chunk.document.original_filename)
            meta.setdefault("document_title", chunk.document.title)
        results_list.append(
            RetrievalResult(
                chunk_id=str(chunk.id),
                document_id=str(chunk.document_id),
                content=chunk.content,
                score=score,
                rank=index + 1,
                metadata=meta,
                is_bm25=True,
            )
        )
    return results_list


def rrf_fuse(
    bm25_results: list[RetrievalResult],
    dense_results: list[RetrievalResult],
    k: int = 60,
) -> list[RetrievalResult]:
    """Merge BM25 and dense rankings using Reciprocal Rank Fusion."""
    fused_scores: dict[str, float] = defaultdict(float)
    chunk_info: dict[str, RetrievalResult] = {}

    for result in bm25_results:
        fused_scores[result.chunk_id] += 1.0 / (result.rank + k)
        chunk_info.setdefault(result.chunk_id, result)
    for result in dense_results:
        fused_scores[result.chunk_id] += 1.0 / (result.rank + k)
        chunk_info.setdefault(result.chunk_id, result)

    ordered = sorted(fused_scores.items(), key=lambda item: item[1], reverse=True)
    return [chunk_info[chunk_id] for chunk_id, _ in ordered]


def rerank_results(
    query: str,
    results: list[RetrievalResult],
    top_k: int = 5,
) -> list[RetrievalResult]:
    """Re-score candidates with a local cross-encoder, best first."""
    if not results:
        return []
    if len(results) == 1:
        results[0].score = 1.0
        return results

    model = get_reranker_model()
    # fastembed cross-encoder API: rerank(query, documents)
    raw_scores = list(model.rerank(query, [result.content for result in results]))
    valid_scores = [float(s) for s in raw_scores if s is not None]
    if not valid_scores:
        return []

    min_s = min(valid_scores)
    max_s = max(valid_scores)
    span = max_s - min_s if max_s != min_s else 1.0

    scored: list[tuple[RetrievalResult, float]] = []
    for result, score in zip(results, raw_scores, strict=False):
        if score is None:
            continue
        # Min-max normalize cross-encoder scores to [0.0, 1.0] range
        norm_score = (float(score) - min_s) / span
        result.score = norm_score
        scored.append((result, norm_score))
    scored.sort(key=lambda item: item[1], reverse=True)
    return [result for result, _ in scored[:top_k]]


def hybrid_search(
    query: str,
    chunks: list[Any],
    top_k: int = 5,
    bm25_k: int = 20,
    dense_k: int = 20,
    rrf_k: int = 60,
    rerank_top_k: int = 5,
    min_dense_score: float = 0.0,
    min_bm25_score: float = 0.0,
    use_reranker: bool = True,
) -> list[RetrievalResult]:
    """Run the full hybrid pipeline: BM25 + dense -> RRF -> cross-encoder rerank."""
    if not chunks:
        return []

    bm25_res = bm25_retrieve(query, chunks, top_k=bm25_k, min_score=min_bm25_score)
    dense_res = dense_retrieve(query, chunks, top_k=dense_k, min_score=min_dense_score)
    fused = rrf_fuse(bm25_res, dense_res, k=rrf_k)

    if use_reranker:
        ranked = rerank_results(query, fused, top_k=top_k or rerank_top_k)
    else:
        ranked = fused[:top_k]

    for index, result in enumerate(ranked):
        result.rank = index + 1
    return ranked