import logging
from typing import TYPE_CHECKING

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.core.config import get_settings

if TYPE_CHECKING:
    from app.rag.extractor import DocumentChunk

logger = logging.getLogger("resolveai.rag.embeddings")

_EMBEDDING_MODEL: TextEmbedding | None = None
_RERANKER_MODEL: TextCrossEncoder | None = None


def get_embedding_model() -> TextEmbedding:
    global _EMBEDDING_MODEL
    if _EMBEDDING_MODEL is None:
        settings = get_settings()
        model_name = settings.EMBEDDING_MODEL
        logger.info("Loading embedding model: %s", model_name)
        _EMBEDDING_MODEL = TextEmbedding(model_name=model_name)
    return _EMBEDDING_MODEL


def get_reranker_model() -> TextCrossEncoder:
    global _RERANKER_MODEL
    if _RERANKER_MODEL is None:
        settings = get_settings()
        model_name = settings.RERANKER_MODEL
        logger.info("Loading reranker model: %s", model_name)
        _RERANKER_MODEL = TextCrossEncoder(model_name=model_name)
    return _RERANKER_MODEL


def embed_chunks(
    chunks: list["DocumentChunk"],
    batch_size: int = 64,
) -> list[list[float]]:
    """Embed every chunk's text, returning vectors in the same order as input."""
    return embed_texts([chunk.content for chunk in chunks], batch_size=batch_size)


def embed_texts(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    """Embed a list of texts with a locally-cached open-source model.

    Values are coerced to plain Python floats: fastembed yields numpy.float32
    scalars, which are not JSON-serialisable on SQLite and are not accepted by
    every database driver.
    """
    if not texts:
        return []
    model = get_embedding_model()
    vectors = model.embed(texts, batch_size=batch_size)
    return [[float(value) for value in vector] for vector in vectors]


def rerank(query: str, documents: list[str], top_k: int = 5) -> list[tuple[int, float, str]]:
    """Score documents against a query with the local cross-encoder, best first."""
    if not documents:
        return []
    model = get_reranker_model()
    # fastembed cross-encoder API: rerank(query, documents)
    scores = model.rerank(query, documents)
    results: list[tuple[int, float, str]] = [
        (index, float(score), documents[index])
        for index, score in enumerate(scores)
        if score is not None
    ]
    results.sort(key=lambda item: item[1], reverse=True)
    return results[:top_k]