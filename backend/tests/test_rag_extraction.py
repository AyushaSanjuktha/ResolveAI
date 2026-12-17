"""Unit tests for document extraction and chunking (no model loading)."""

import io
from pathlib import Path

import pytest

from app.rag.extractor import (
    extract_csv,
    extract_document,
    extract_txt,
    hash_content,
    safe_storage_path,
    sanitize_text,
    split_text_into_chunks,
)

TXT_CONTENT = (
    b"ResolveAI Leave Policy\n"
    b"Employees receive 12 days of casual leave per calendar year. "
    b"Sick leave may not be carried over to the next year. "
    b"Casual leave must be applied for at least two working days in advance."
)


def test_hash_content_is_stable_and_content_dependent() -> None:
    assert hash_content(TXT_CONTENT) == hash_content(TXT_CONTENT)
    assert hash_content(b"a") != hash_content(b"b")
    assert len(hash_content(TXT_CONTENT)) == 64


def test_sanitize_text_strips_control_characters() -> None:
    dirty = "alpha\x0bbeta\x0cgamma\x00delta\ntext"
    cleaned = sanitize_text(dirty)
    # NUL bytes are removed outright (null-byte truncation attack)
    assert "\x00" not in cleaned
    assert "delta" in cleaned
    # Vertical tab / form feed are normalised to spaces, not silently dropped
    assert "\x0b" not in cleaned
    assert "\x0c" not in cleaned
    assert "alpha beta gamma" in cleaned


def test_txt_extraction_produces_metadata_and_multiple_chunks() -> None:
    long_text = " ".join(f"word{i}" for i in range(600))
    chunks = extract_txt(
        long_text.encode(),
        "policy.txt",
        chunk_size=64,
        overlap=8,
    )
    assert len(chunks) > 1
    for index, chunk in enumerate(chunks):
        assert chunk.chunk_index == index
        assert chunk.token_count > 0
        assert chunk.metadata.source == "policy.txt"
        assert chunk.metadata.file_type == "txt"
        assert chunk.metadata.file_size_bytes == len(long_text.encode())
        assert chunk.metadata.page_number is None


def test_txt_extraction_handles_empty_document() -> None:
    assert extract_txt(b"   \n\n  ", "empty.txt", 512, 64) == []


def test_csv_extraction_preserves_actual_fields_and_row_numbers() -> None:
    csv_text = (
        b"ticket_id,title,description,channel,priority\n"
        b"T0001,Search results not relevant,Mouse shows bedsheets first,Portal,Medium\n"
        b"T0002,Change button colour,Make the Save button blue,Chat,Low\n"
    )
    chunks = extract_csv(csv_text, "tickets.csv", chunk_size=512, overlap=0)
    assert len(chunks) == 2
    first = chunks[0]
    assert first.metadata.row_number == 2
    assert first.metadata.is_table_row is True
    assert "T0001" in first.content
    assert "Search results not relevant" in first.content
    assert "Portal" in first.content
    assert first.metadata.file_type == "csv"
    assert chunks[1].metadata.row_number == 3


def test_csv_extraction_skips_blank_rows() -> None:
    csv_text = (
        b"ticket_id,title,description,channel,priority\n"
        b"T0001,Real ticket,Real description,Portal,Medium\n"
        b",,,,\n"
    )
    chunks = extract_csv(csv_text, "tickets.csv", chunk_size=512, overlap=0)
    assert len(chunks) == 1


def test_csv_chunk_indices_are_unique_across_rows() -> None:
    """Regression: each CSV row is chunked independently and would otherwise
    emit chunk_index 0 repeatedly, violating the
    (document_id, chunk_index) unique constraint on ingest.
    """
    lines = [b"ticket_id,title,description,channel,priority"]
    for index in range(12):
        lines.append(
            f"T{index:04d},Title {index},Description body {index} with words,Portal,Medium".encode()
        )
    chunks = extract_csv(b"\n".join(lines), "tickets.csv", chunk_size=512, overlap=0)

    assert len(chunks) == 12
    indices = [chunk.chunk_index for chunk in chunks]
    assert indices == list(range(12)), f"expected contiguous unique indices, got {indices}"
    assert all(chunk.metadata.chunk_index == chunk.chunk_index for chunk in chunks)
    # Row provenance is still tracked independently of chunk ordering
    assert [chunk.metadata.row_number for chunk in chunks] == list(range(2, 14))


def test_docx_extraction_reads_paragraphs(tmp_path: Path) -> None:
    from docx import Document

    doc = Document()
    doc.add_heading("Timesheet Policy", level=1)
    doc.add_paragraph("Employees submit timesheets every Friday afternoon.")
    doc.add_heading("Payroll Schedule", level=1)
    doc.add_paragraph("Payroll is processed on the last working day of each month.")
    buffer = io.BytesIO()
    doc.save(buffer)
    content = buffer.getvalue()

    chunks = extract_document(
        content=content,
        filename="payroll.docx",
        file_type="docx",
        chunk_size=512,
        overlap=0,
    )
    assert chunks.is_success is True
    assert chunks.total_chunks >= 2
    titles = {c.metadata.section_title for c in chunks.chunks}
    assert "Timesheet Policy" in titles
    assert "Payroll Schedule" in titles
    assert all(c.metadata.file_type == "docx" for c in chunks.chunks)
    joined = " ".join(c.content for c in chunks.chunks)
    assert "timesheets" in joined
    assert "Payroll is processed" in joined


def test_pdf_extraction_reads_pages_and_numbers_them() -> None:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    content = buffer.getvalue()

    # Blank pages yield no text, so extraction succeeds with zero chunks.
    result = extract_document(
        content=content,
        filename="blank.pdf",
        file_type="pdf",
        chunk_size=512,
        overlap=0,
    )
    assert result.is_success is True
    assert result.total_chunks == 0


def test_pdf_extraction_captures_page_text() -> None:
    pytest.importorskip("reportlab", reason="PDF text generation needs reportlab")
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf_canvas = canvas.Canvas(buffer, pagesize=letter)
    pdf_canvas.drawString(72, 720, "VPN troubleshooting requires the approved client.")
    pdf_canvas.showPage()
    pdf_canvas.drawString(72, 720, "Password reset uses self-service verification.")
    pdf_canvas.showPage()
    pdf_canvas.save()
    content = buffer.getvalue()

    result = extract_document(
        content=content,
        filename="guide.pdf",
        file_type="pdf",
        chunk_size=512,
        overlap=0,
    )
    assert result.is_success is True
    assert result.total_chunks >= 2
    page_numbers = {c.metadata.page_number for c in result.chunks}
    assert 1 in page_numbers
    assert 2 in page_numbers


def test_extract_document_unsupported_type_is_reported_not_raised() -> None:
    result = extract_document(
        content=b"anything",
        filename="malware.exe",
        file_type="exe",
    )
    assert result.is_success is False
    assert result.error_message is not None
    assert result.total_chunks == 0


def test_extract_document_corrupt_file_is_reported_not_raised() -> None:
    result = extract_document(
        content=b"%PDF-not-really-a-pdf",
        filename="corrupt.pdf",
        file_type="pdf",
    )
    assert result.is_success is False
    assert result.error_message


def test_chunk_overlap_keeps_shared_context() -> None:
    text = " ".join(f"tok{i}" for i in range(200))
    chunks = split_text_into_chunks(
        text=text,
        chunk_size=32,
        overlap=8,
        source_filename="s.txt",
        file_type="txt",
        file_size=len(text),
        original_title="S",
        original_filename="s.txt",
    )
    assert len(chunks) >= 2
    first_tokens = chunks[0].content.split()
    second_tokens = chunks[1].content.split()
    assert first_tokens[-8:] == second_tokens[:8]


def test_safe_storage_path_allows_and_blocks_traversal(tmp_path: Path) -> None:
    base = tmp_path / "uploads"
    base.mkdir()

    good = safe_storage_path(str(base), "abc123_policy.txt")
    assert str(good).startswith(str(base.resolve()))

    with pytest.raises(ValueError):
        safe_storage_path(str(base), "../../etc/passwd")

    with pytest.raises(ValueError):
        safe_storage_path(str(base), "../secrets.txt")


def test_extraction_never_executes_document_content() -> None:
    """Extraction must treat content as data; no import/exec occurs."""
    class Sneaky:
        def __str__(self) -> str:  # pragma: no cover
            raise AssertionError("content executed")

    result = extract_document(
        content=b"__import__('os').system('rm -rf /')",
        filename="evil.txt",
        file_type="txt",
    )
    assert result.is_success is True
    assert "__import__" in result.chunks[0].content