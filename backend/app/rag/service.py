"""Knowledge-base ingestion and hybrid retrieval services."""

import hashlib
import logging
import uuid
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.datastructures import UploadFile

from app.core.config import get_settings
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.models.enums import DocumentFileType, IngestionStatus, UserRole
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.models.user import User
from app.rag.embeddings import embed_texts
from app.rag.extractor import extract_document, safe_storage_path
from app.rag.retriever import hybrid_search
from app.rag.schemas import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentUploadResponse,
    SearchResponse,
    SearchResult,
)

logger = logging.getLogger("resolveai.rag.service")

MAX_FILE_SIZE = 100 * 1024 * 1024
ALLOWED_FILE_TYPES: list[str] = ["pdf", "docx", "txt", "csv"]
EXTENSION_MAP = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".csv": "csv"}


def detect_file_type(filename: str) -> str:
    """Map a filename extension to a supported document file type."""
    return EXTENSION_MAP.get(Path(filename).suffix.lower(), "")


def determine_category(filename: str) -> str:
    """Derive a logical knowledge-base category from a filename."""
    lower_name = filename.lower()
    normalized = lower_name.replace("_", " ").replace("-", " ")
    if "hr" in normalized or "employee" in normalized:
        return "hr"
    if "leave" in normalized:
        return "leave"
    if "ticket" in normalized or lower_name.endswith(".csv"):
        return "tickets"
    if "tech" in normalized or "troubleshoot" in normalized or "it support" in normalized:
        return "it_support"
    if "handbook" in normalized:
        return "company_policies"
    return "general"


def to_document_response(doc: KnowledgeDocument) -> DocumentUploadResponse:
    return DocumentUploadResponse(
        id=doc.id,
        title=doc.title,
        original_filename=doc.original_filename,
        file_type=doc.file_type.value,
        category=doc.category,
        status=doc.status.value,
        chunk_count=doc.chunk_count,
        content_hash=doc.content_hash,
        created_at=doc.created_at,
        size_bytes=doc.file_size_bytes,
    )


def to_document_detail(doc: KnowledgeDocument) -> DocumentDetailResponse:
    return DocumentDetailResponse(
        id=doc.id,
        title=doc.title,
        original_filename=doc.original_filename,
        file_type=doc.file_type.value,
        category=doc.category,
        source=doc.source,
        file_size_bytes=doc.file_size_bytes,
        status=doc.status.value,
        content_hash=doc.content_hash,
        chunk_count=doc.chunk_count,
        error_message=doc.error_message,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


async def save_upload(file: UploadFile, stored_name: str) -> Path:
    """Persist an upload using a server-generated, traversal-safe filename."""
    settings = get_settings()
    destination = safe_storage_path(settings.UPLOAD_DIR, stored_name)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "wb") as out_file:
        while chunk := await file.read(8192):
            out_file.write(chunk)
    return destination


async def remove_stored_file(stored_filename: str) -> None:
    settings = get_settings()
    try:
        file_path = safe_storage_path(settings.UPLOAD_DIR, stored_filename)
    except ValueError:
        logger.warning("Refusing to delete unsafe filename: %s", stored_filename)
        return
    if file_path.exists():
        file_path.unlink()


async def upload_document(
    db: AsyncSession,
    file: UploadFile,
    current_user: User,
) -> DocumentUploadResponse:
    """Validate, store, extract, embed and index an uploaded document.

    Files with a previously seen content hash are reused instead of
    re-embedded, avoiding unnecessary embedding computation.
    """
    settings = get_settings()
    filename = file.filename or "unknown"
    file_type = detect_file_type(filename)
    if not file_type:
        raise BadRequestException(
            f"Unsupported file type. Allowed types: {', '.join(ALLOWED_FILE_TYPES)}"
        )

    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise BadRequestException(f"File exceeds maximum size of {MAX_FILE_SIZE} bytes.")

    content_hash = hashlib.sha256(content).hexdigest()
    existing = await db.scalar(
        select(KnowledgeDocument).where(KnowledgeDocument.content_hash == content_hash)
    )
    if existing is not None:
        return to_document_response(existing)

    stored_name = f"{uuid.uuid4().hex}_{Path(filename).name}"
    try:
        await save_upload(file, stored_name)
    except Exception as exc:
        logger.exception("File storage failed")
        raise BadRequestException("Failed to store uploaded file.") from exc

    category = determine_category(filename)
    result = extract_document(
        content=content,
        filename=filename,
        file_type=file_type,
        chunk_size=settings.RAG_CHUNK_SIZE,
        overlap=settings.RAG_CHUNK_OVERLAP,
    )

    document = KnowledgeDocument(
        title=result.title,
        original_filename=result.original_filename,
        stored_filename=stored_name,
        file_type=DocumentFileType(file_type),
        category=category,
        source=filename,
        file_size_bytes=len(content),
        content_hash=content_hash,
        status=IngestionStatus.COMPLETED if result.is_success else IngestionStatus.FAILED,
        error_message=result.error_message,
        chunk_count=0,
        uploaded_by_id=current_user.id,
    )
    db.add(document)
    await db.flush()

    if result.is_success and result.chunks:
        embeddings = embed_texts(
            [chunk.content for chunk in result.chunks],
            batch_size=settings.EMBEDDING_BATCH_SIZE,
        )
        dimension = settings.EMBEDDING_DIMENSION
        fallback = [0.0] * dimension
        chunk_models = [
            DocumentChunk(
                document_id=document.id,
                chunk_index=chunk.chunk_index,
                category=category,
                content=chunk.content,
                content_hash=hashlib.md5(chunk.content.encode()).hexdigest(),
                token_count=chunk.token_count,
                page_number=chunk.metadata.page_number,
                row_number=chunk.metadata.row_number,
                section_title=chunk.metadata.section_title,
                is_table_row=chunk.metadata.is_table_row,
                source=filename,
                metadata_json=chunk.metadata.model_dump(exclude_none=True),
                embedding=embeddings[index] if index < len(embeddings) else fallback,
            )
            for index, chunk in enumerate(result.chunks)
        ]
        document.chunk_count = len(chunk_models)
        db.add_all(chunk_models)

    await db.commit()
    await db.refresh(document)
    return to_document_response(document)


async def list_documents(
    db: AsyncSession,
    current_user: User,
    category: str | None = None,
    status: str | None = None,
) -> DocumentListResponse:
    """List ingested documents with optional category and status filters."""
    query = select(KnowledgeDocument)
    count_query = select(func.count()).select_from(KnowledgeDocument)

    if category:
        query = query.where(KnowledgeDocument.category == category.lower())
        count_query = count_query.where(KnowledgeDocument.category == category.lower())
    if status:
        query = query.where(KnowledgeDocument.status == status)
        count_query = count_query.where(KnowledgeDocument.status == status)

    total = await db.scalar(count_query) or 0
    docs = (await db.scalars(query.order_by(KnowledgeDocument.created_at.desc()))).all()
    return DocumentListResponse(
        total=total,
        items=[to_document_response(doc) for doc in docs],
    )


async def get_document(
    db: AsyncSession,
    document_id: UUID,
    current_user: User,
) -> DocumentDetailResponse:
    doc = await db.get(KnowledgeDocument, document_id)
    if doc is None:
        raise NotFoundException("Document not found.")
    return to_document_detail(doc)


async def delete_document(
    db: AsyncSession,
    document_id: UUID,
    current_user: User,
) -> None:
    """Delete a document, its chunks, and its stored file (Admin or Manager)."""
    if current_user.role not in {UserRole.ADMIN, UserRole.MANAGER}:
        raise ForbiddenException("Only Admins and Managers can delete documents.")

    doc = await db.get(KnowledgeDocument, document_id)
    if doc is None:
        raise NotFoundException("Document not found.")

    try:
        await remove_stored_file(doc.stored_filename)
    except Exception as exc:  # noqa: BLE001 - file cleanup must not block DB delete
        logger.warning("Failed to delete stored file %s: %s", doc.stored_filename, exc)

    await db.delete(doc)
    await db.commit()


async def search_knowledge(
    db: AsyncSession,
    query: str,
    current_user: User,
    top_k: int = 5,
    use_reranker: bool = True,
    category: str | None = None,
) -> SearchResponse:
    """Hybrid (BM25 + dense + RRF + rerank) search over indexed chunks."""
    settings = get_settings()
    statement = select(DocumentChunk).options(selectinload(DocumentChunk.document))
    if category:
        statement = statement.where(DocumentChunk.category == category.lower())

    chunks = (await db.scalars(statement)).all()
    results = hybrid_search(
        query=query,
        chunks=chunks,
        top_k=top_k,
        bm25_k=settings.RAG_TOP_K_BM25,
        dense_k=settings.RAG_TOP_K_DENSE,
        rrf_k=settings.RAG_RRF_K,
        rerank_top_k=settings.RAG_TOP_K_RERANK,
        use_reranker=use_reranker and settings.RERANKER_ENABLED,
        min_dense_score=settings.RAG_MIN_DENSE_SCORE,
        min_bm25_score=settings.RAG_MIN_BM25_SCORE,
    )

    search_results = [
        SearchResult(
            chunk_id=result.chunk_id,
            document_id=result.document_id,
            document_title=(
                result.metadata.get("original_filename")
                or result.metadata.get("document_title")
                or "Unknown document"
            ),
            content=result.content,
            score=result.score,
            rank=result.rank,
            metadata=result.metadata,
        )
        for result in results
    ]
    return SearchResponse(
        total_hits=len(search_results),
        query=query,
        results=search_results,
        used_reranker=use_reranker and settings.RERANKER_ENABLED,
        retrieval_mode="hybrid",
    )