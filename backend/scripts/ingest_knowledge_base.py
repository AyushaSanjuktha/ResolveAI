"""Seed the knowledge base from the repository's knowledge_base/ directory.

Reads every supported file in knowledge_base/, extracts and chunks it, embeds
it with the configured local model, and inserts the documents and chunks into
the database configured by DATABASE_URL.

Usage:
    uv run python scripts/ingest_knowledge_base.py [--dry-run]

Existing documents with the same content hash are skipped, so re-running is safe.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import func, select

# Allow running as a plain script from the backend/ directory
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import create_engine_and_sessionmaker
from app.models.enums import DocumentFileType, IngestionStatus
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.rag.embeddings import embed_texts
from app.rag.extractor import extract_document
from app.rag.service import determine_category

SUPPORTED_SUFFIXES = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".csv": "csv"}


async def ingest(root: Path, dry_run: bool = False) -> dict[str, int]:
    settings = get_settings()
    engine, session_factory = create_engine_and_sessionmaker()
    stats = {"ingested": 0, "skipped": 0, "failed": 0, "chunks": 0}

    files = sorted(p for p in root.iterdir() if p.suffix.lower() in SUPPORTED_SUFFIXES)
    print(f"Found {len(files)} supported files in {root}")

    for path in files:
        file_type = SUPPORTED_SUFFIXES[path.suffix.lower()]
        content = path.read_bytes()
        result = extract_document(
            content=content,
            filename=path.name,
            file_type=file_type,
            chunk_size=settings.RAG_CHUNK_SIZE,
            overlap=settings.RAG_CHUNK_OVERLAP,
        )
        if not result.is_success or not result.chunks:
            print(f"  FAILED   {path.name}: {result.error_message}")
            stats["failed"] += 1
            continue

        print(
            f"  EXTRACT {path.name}: {result.total_chunks} chunks "
            f"({len(content)} bytes, type={file_type})"
        )
        if dry_run:
            stats["ingested"] += 1
            stats["chunks"] += result.total_chunks
            continue

        async with session_factory() as session:
            existing = await session.scalar(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.content_hash == result.content_hash
                )
            )
            if existing is not None:
                print(f"  SKIP    {path.name}: already ingested (id={existing.id})")
                stats["skipped"] += 1
                stats["chunks"] += existing.chunk_count
                continue

            category = determine_category(path.name)
            document = KnowledgeDocument(
                title=result.title,
                original_filename=path.name,
                stored_filename=result.content_hash,
                file_type=DocumentFileType(file_type),
                category=category,
                source=path.name,
                file_size_bytes=len(content),
                content_hash=result.content_hash,
                status=IngestionStatus.COMPLETED,
                chunk_count=len(result.chunks),
            )
            session.add(document)
            await session.flush()

            embeddings = embed_texts(
                [chunk.content for chunk in result.chunks],
                batch_size=settings.EMBEDDING_BATCH_SIZE,
            )
            session.add_all(
                [
                    DocumentChunk(
                        document_id=document.id,
                        chunk_index=chunk.chunk_index,
                        category=category,
                        content=chunk.content,
                        content_hash=f"{document.id}-{chunk.chunk_index}",
                        token_count=chunk.token_count,
                        page_number=chunk.metadata.page_number,
                        row_number=chunk.metadata.row_number,
                        section_title=chunk.metadata.section_title,
                        is_table_row=chunk.metadata.is_table_row,
                        source=path.name,
                        metadata_json=chunk.metadata.model_dump(exclude_none=True),
                        embedding=embeddings[index],
                    )
                    for index, chunk in enumerate(result.chunks)
                ]
            )
            await session.commit()
            print(f"  INGEST  {path.name}: {len(result.chunks)} chunks indexed")
            stats["ingested"] += 1
            stats["chunks"] += len(result.chunks)

    if not dry_run:
        async with session_factory() as session:
            total_chunks = await session.scalar(select(func.count()).select_from(DocumentChunk))
            print(f"\nTotal chunks in database: {total_chunks}")

    await engine.dispose()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest knowledge_base files")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Extract and chunk only; do not embed or write to the database",
    )
    parser.add_argument(
        "--dir",
        default=None,
        help="Override the knowledge base directory (defaults to KNOWLEDGE_BASE_DIR)",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    root = Path(args.dir) if args.dir else Path(settings.KNOWLEDGE_BASE_DIR)
    if not root.is_dir():
        raise SystemExit(f"Knowledge base directory not found: {root}")

    stats = asyncio.run(ingest(root, dry_run=args.dry_run))
    print(
        f"\nSummary: ingested={stats['ingested']} skipped={stats['skipped']} "
        f"failed={stats['failed']} chunks={stats['chunks']}"
    )


if __name__ == "__main__":
    main()