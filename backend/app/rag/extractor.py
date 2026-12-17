"""Document text extraction and structure-aware chunking for the RAG pipeline.

Handles PDF, DOCX, TXT and CSV inputs. Extracted content is treated as
untrusted data: it is stored, chunked and indexed, never executed.
"""

import csv
import hashlib
import io
import logging
import re
import uuid
from pathlib import Path
from typing import Any

from docx import Document as DocxReader
from pydantic import BaseModel, ConfigDict, Field
from pypdf import PdfReader

logger = logging.getLogger("resolveai.rag.extractor")

MAX_TEXT_LENGTH = 10_000_000  # Truncate extremely large extractions


class ChunkMetadata(BaseModel):
    """Structured provenance metadata attached to every chunk."""

    model_config = ConfigDict(extra="allow")

    chunk_index: int
    source: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    page_number: int | None = None
    row_number: int | None = None
    section_title: str | None = None
    is_table_row: bool = False


class DocumentChunk(BaseModel):
    """A single chunk of extracted document text plus its metadata."""

    model_config = ConfigDict(from_attributes=True)

    content: str
    chunk_index: int
    token_count: int
    metadata: ChunkMetadata


class ExtractionResult(BaseModel):
    document_id: str
    title: str
    original_filename: str
    file_type: str
    content_hash: str
    total_chunks: int
    chunks: list[DocumentChunk] = Field(default_factory=list)
    error_message: str | None = None
    is_success: bool = True


def hash_content(content: bytes) -> str:
    """Return a hex SHA-256 digest for raw file bytes."""
    return hashlib.sha256(content).hexdigest()


def renumber_chunks(chunks: list[DocumentChunk]) -> list[DocumentChunk]:
    """Assign contiguous, unique chunk indices across a whole document.

    Each page, section, or CSV row is chunked independently and therefore starts
    its own numbering at 0. Database constraints require
    (document_id, chunk_index) to be unique, so indices are renumbered once the
    document's full chunk list is assembled.
    """
    for index, chunk in enumerate(chunks):
        chunk.chunk_index = index
        chunk.metadata.chunk_index = index
    return chunks


def sanitize_text(text: str) -> str:
    """Strip NUL bytes and control characters from untrusted extracted text."""
    text = re.sub(r"\x00", "", text)
    text = re.sub(r"[\x0b\x0c\r]", " ", text)
    return text.strip()


def split_text_into_chunks(
    text: str,
    chunk_size: int,
    overlap: int,
    source_filename: str,
    file_type: str,
    file_size: int,
    original_title: str,
    original_filename: str,
    page_number: int | None = None,
    row_number: int | None = None,
    section_title: str | None = None,
    is_table_row: bool = False,
) -> list[DocumentChunk]:
    """Split text into overlapping word-window chunks with metadata."""
    text = sanitize_text(text)[:MAX_TEXT_LENGTH]
    if not text:
        return []

    tokens: list[str] = []
    chunks: list[DocumentChunk] = []

    def _flush(tokens: list[str]) -> None:
        if not tokens:
            return
        index = len(chunks)
        chunks.append(
            DocumentChunk(
                content=" ".join(tokens),
                chunk_index=index,
                token_count=len(tokens),
                metadata=ChunkMetadata(
                    chunk_index=index,
                    source=source_filename,
                    original_filename=original_filename,
                    file_type=file_type,
                    file_size_bytes=file_size,
                    page_number=page_number,
                    row_number=row_number,
                    section_title=section_title,
                    is_table_row=is_table_row,
                ),
            )
        )

    for word in text.split():
        tokens.append(word)
        if sum(len(t) for t in tokens) >= chunk_size:
            _flush(tokens)
            tokens = tokens[-overlap:] if overlap > 0 else []

    _flush(tokens)
    return chunks


def extract_pdf(
    content: bytes,
    filename: str,
    chunk_size: int,
    overlap: int,
) -> list[DocumentChunk]:
    """Extract and chunk text from a PDF, preserving page numbers."""
    chunks: list[DocumentChunk] = []
    reader = PdfReader(io.BytesIO(content))
    for page_num, page in enumerate(reader.pages, start=1):
        text = sanitize_text(page.extract_text() or "")
        if text:
            chunks.extend(
                split_text_into_chunks(
                    text=text,
                    chunk_size=chunk_size,
                    overlap=overlap,
                    source_filename=filename,
                    file_type="pdf",
                    file_size=len(content),
                    original_title=Path(filename).stem or "PDF_Document",
                    original_filename=filename,
                    page_number=page_num,
                )
            )
    return renumber_chunks(chunks)


def extract_docx(
    content: bytes, filename: str, chunk_size: int, overlap: int
) -> list[DocumentChunk]:
    """Extract and chunk text from a DOCX, grouping by headings."""
    chunks: list[DocumentChunk] = []
    doc = DocxReader(io.BytesIO(content))
    paragraphs: list[str] = []
    section_title: str | None = None

    def _flush_section() -> None:
        if not paragraphs:
            return
        chunks.extend(
            split_text_into_chunks(
                text=" ".join(paragraphs),
                chunk_size=chunk_size,
                overlap=overlap,
                source_filename=filename,
                file_type="docx",
                file_size=len(content),
                original_title=Path(filename).stem or "DOCX_Document",
                original_filename=filename,
                section_title=section_title,
            )
        )

    for para in doc.paragraphs:
        text = sanitize_text(para.text)
        if not text:
            continue
        if para.style and para.style.name.startswith("Heading"):
            _flush_section()
            paragraphs = []
            section_title = text
        else:
            paragraphs.append(text)

    _flush_section()
    return renumber_chunks(chunks)


def extract_txt(
    content: bytes,
    filename: str,
    chunk_size: int,
    overlap: int,
) -> list[DocumentChunk]:
    """Extract and chunk plain text."""
    text = sanitize_text(content.decode("utf-8", errors="replace"))
    if not text:
        return []
    return split_text_into_chunks(
        text=text,
        chunk_size=chunk_size,
        overlap=overlap,
        source_filename=filename,
        file_type="txt",
        file_size=len(content),
        original_title=Path(filename).stem or "TXT_Document",
        original_filename=filename,
    )


def extract_csv(
    content: bytes, filename: str, chunk_size: int, overlap: int
) -> list[DocumentChunk]:
    """Extract and chunk a CSV one row at a time, keeping actual field values."""
    text = content.decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []

    chunks: list[DocumentChunk] = []
    for row_num, row in enumerate(reader, start=2):
        parts = [f"{col}: {val}" for col, val in row.items() if val is not None and val != ""]
        if not parts:
            continue
        row_text = " | ".join(parts)
        chunks.extend(
            split_text_into_chunks(
                text=row_text,
                chunk_size=chunk_size,
                overlap=overlap,
                source_filename=filename,
                file_type="csv",
                file_size=len(content),
                original_title=Path(filename).stem or "CSV_Document",
                original_filename=filename,
                row_number=row_num,
                is_table_row=True,
            )
        )
    return renumber_chunks(chunks)


EXTRACTORS = {
    "pdf": extract_pdf,
    "docx": extract_docx,
    "txt": extract_txt,
    "csv": extract_csv,
}


def extract_document(
    content: bytes,
    filename: str,
    file_type: str,
    chunk_size: int = 512,
    overlap: int = 64,
) -> ExtractionResult:
    """Dispatch to the extractor for `file_type` and chunk the result."""
    title = Path(filename).stem or "Untitled"
    content_hash = hash_content(content)

    extractor = EXTRACTORS.get(file_type)
    if extractor is None:
        # Callers validate the extension first; this is a defensive fallback.
        return ExtractionResult(
            document_id=str(uuid.uuid4()),
            title=title,
            original_filename=filename,
            file_type=file_type,
            content_hash=content_hash,
            total_chunks=0,
            error_message=f"Unsupported file type: {file_type}",
            is_success=False,
        )

    try:
        chunks = extractor(content, filename, chunk_size, overlap)
    except Exception as exc:  # noqa: BLE001 - extraction failures are per-document
        logger.exception("Extraction failed for %s", filename)
        return ExtractionResult(
            document_id=str(uuid.uuid4()),
            title=title,
            original_filename=filename,
            file_type=file_type,
            content_hash=content_hash,
            total_chunks=0,
            error_message=str(exc),
            is_success=False,
        )

    return ExtractionResult(
        document_id=str(uuid.uuid4()),
        title=title,
        original_filename=filename,
        file_type=file_type,
        content_hash=content_hash,
        total_chunks=len(chunks),
        chunks=chunks,
        is_success=True,
    )


def safe_storage_path(upload_dir: str, stored_name: str) -> Any:
    """Resolve a stored filename inside upload_dir, blocking path traversal."""
    base = Path(upload_dir).resolve()
    target = (base / stored_name).resolve()
    if not str(target).startswith(str(base)):
        raise ValueError("Unsafe storage path detected.")
    return target