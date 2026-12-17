"""API-level tests for knowledge upload, listing, search, deletion, and RBAC.

Uploads use monkeypatched embedding/reranking models so no ONNX files load;
ingested chunks are inserted with deterministic synthetic vectors.
"""

import io
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.enums import UserRole
from app.models.knowledge import DocumentChunk, KnowledgeDocument

KB_UPLOAD_PREFIX = "/api/v1/knowledge"
KB_SEARCH_PREFIX = "/api/v1/knowledge"

TXT_BODY = (
    b"ResolveAI leave policy sample. Employees receive twelve days of casual "
    b"leave per calendar year and eight days of sick leave. Casual leave must "
    b"be applied for at least two working days in advance and may be carried "
    b"over up to five days."
)


def upload_file(name: str, content: bytes, mime: str) -> dict:
    return {"file": (name, io.BytesIO(content), mime)}


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch):
    """Replace the local ONNX models with deterministic fakes."""
    import app.rag.embeddings as embeddings_module

    class FakeEmbedding:
        def embed(self, texts, batch_size=64):
            # Deterministic hash-based vector so identical text -> identical vector
            for text in texts:
                seed = sum(ord(c) for c in text)
                yield [((seed + i) % 100) / 100.0 for i in range(384)]

    class FakeReranker:
        def rerank(self, query, documents):
            for doc in documents:
                yield float(len(doc)) / 100.0

    monkeypatch.setattr(embeddings_module, "_EMBEDDING_MODEL", FakeEmbedding())
    monkeypatch.setattr(embeddings_module, "_RERANKER_MODEL", FakeReranker())
    return {"embedding": FakeEmbedding(), "reranker": FakeReranker()}


async def ingest_chunks(
    db: AsyncSession,
    contents: list[str],
    category: str = "general",
    title: str = "Doc",
) -> KnowledgeDocument:
    import hashlib

    doc = KnowledgeDocument(
        title=title,
        original_filename=f"{title}.txt",
        stored_filename=uuid.uuid4().hex,
        file_type="txt",
        category=category,
        source=f"{title}.txt",
        file_size_bytes=100,
        content_hash=hashlib.md5(title.encode()).hexdigest(),
        status="completed",
        chunk_count=len(contents),
    )
    db.add(doc)
    await db.flush()
    for index, content in enumerate(contents):
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_index=index,
                category=category,
                content=content,
                content_hash=hashlib.md5(content.encode()).hexdigest(),
                token_count=len(content.split()),
                source=f"{title}.txt",
                metadata_json={"original_filename": f"{title}.txt", "source": f"{title}.txt"},
                embedding=[0.1] * 384,
            )
        )
    await db.commit()
    await db.refresh(doc)
    return doc


# ---------------------------------------------------------------------------
# Upload and RBAC
# ---------------------------------------------------------------------------


async def test_upload_requires_authentication(client: AsyncClient) -> None:
    response = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("note.txt", TXT_BODY, "text/plain"),
    )
    assert response.status_code == 401


async def test_upload_forbidden_for_employee(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    employee = await create_user(role=UserRole.EMPLOYEE)
    response = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("note.txt", TXT_BODY, "text/plain"),
        headers=auth_headers(employee),
    )
    assert response.status_code == 403


async def test_upload_rejected_for_unsupported_type(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    response = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("malware.exe", b"MZ binary payload", "application/octet-stream"),
        headers=auth_headers(agent),
    )
    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["error"]["message"]


async def test_upload_txt_document_succeeds_and_chunks(
    client: AsyncClient,
    create_user,
    auth_headers,
    fake_models,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))

    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    response = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("Day6_Leave_Policy.txt", TXT_BODY, "text/plain"),
        headers=auth_headers(agent),
    )
    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "completed"
    assert data["chunk_count"] >= 1
    assert data["file_type"] == "txt"
    assert data["category"] == "leave"  # derived from filename
    assert len(data["content_hash"]) == 64
    # Stored file must exist on disk under the upload directory
    assert (tmp_path / "uploads" / data["original_filename"]).exists() or any(
        (tmp_path / "uploads").iterdir()
    )


async def test_upload_deduplication_reuses_existing_document(
    client: AsyncClient,
    create_user,
    auth_headers,
    fake_models,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))

    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    first = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("policy.txt", TXT_BODY, "text/plain"),
        headers=auth_headers(agent),
    )
    assert first.status_code == 201
    first_id = first.json()["id"]

    second = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("policy.txt", TXT_BODY, "text/plain"),
        headers=auth_headers(agent),
    )
    assert second.status_code == 201
    assert second.json()["id"] == first_id  # deduplicated, not re-embedded

    # Only one document row exists (the shared client session shares the DB)
    from sqlalchemy import func, select

    count = await db_session.scalar(select(func.count()).select_from(KnowledgeDocument))
    assert count == 1


async def test_upload_corrupt_document_is_tracked_as_failed(
    client: AsyncClient,
    create_user,
    auth_headers,
    fake_models,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))

    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    response = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("broken.pdf", b"%PDF-this is not a real pdf", "application/pdf"),
        headers=auth_headers(agent),
    )
    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "failed"
    assert data["chunk_count"] == 0

    detail = await client.get(
        f"{KB_UPLOAD_PREFIX}/documents/{data['id']}",
        headers=auth_headers(agent),
    )
    assert detail.status_code == 200
    assert detail.json()["error_message"]


# ---------------------------------------------------------------------------
# Listing, detail, deletion
# ---------------------------------------------------------------------------


async def test_list_documents_requires_staff_role(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    employee = await create_user(role=UserRole.EMPLOYEE)
    response = await client.get(
        f"{KB_UPLOAD_PREFIX}/documents",
        headers=auth_headers(employee),
    )
    assert response.status_code == 403

    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    allowed = await client.get(f"{KB_UPLOAD_PREFIX}/documents", headers=auth_headers(agent))
    assert allowed.status_code == 200


async def test_get_document_detail_not_found(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    response = await client.get(
        f"{KB_UPLOAD_PREFIX}/documents/{uuid.uuid4()}",
        headers=auth_headers(agent),
    )
    assert response.status_code == 404


async def test_delete_document_admin_and_manager_only(
    client: AsyncClient,
    create_user,
    auth_headers,
    db_session: AsyncSession,
) -> None:
    doc = await ingest_chunks(db_session, ["some policy text"], title="Deletable")
    admin = await create_user(role=UserRole.ADMIN)
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    employee = await create_user(role=UserRole.EMPLOYEE)

    denied = await client.delete(
        f"{KB_UPLOAD_PREFIX}/documents/{doc.id}",
        headers=auth_headers(employee),
    )
    assert denied.status_code == 403

    agent_denied = await client.delete(
        f"{KB_UPLOAD_PREFIX}/documents/{doc.id}",
        headers=auth_headers(agent),
    )
    assert agent_denied.status_code == 403

    deleted = await client.delete(
        f"{KB_UPLOAD_PREFIX}/documents/{doc.id}",
        headers=auth_headers(admin),
    )
    assert deleted.status_code == 204

    from sqlalchemy import func, select

    remaining = await db_session.scalar(select(func.count()).select_from(KnowledgeDocument))
    assert remaining == 0


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


async def test_search_requires_authentication(
    client: AsyncClient,
    create_user,
) -> None:
    response = await client.get(f"{KB_SEARCH_PREFIX}/search", params={"query": "casual leave"})
    assert response.status_code == 401


async def test_search_returns_ranked_chunks_with_metadata(
    client: AsyncClient,
    create_user,
    auth_headers,
    db_session: AsyncSession,
    fake_models,
) -> None:
    await ingest_chunks(
        db_session,
        [
            "employees get casual leave and sick leave every calendar year",
            "the approved vpn client must not be bypassed",
            "casual leave carry over limit is five days",
        ],
        category="leave",
        title="Day6_Leave_Policy",
    )
    employee = await create_user(role=UserRole.EMPLOYEE)

    response = await client.get(
        f"{KB_SEARCH_PREFIX}/search",
        params={"query": "casual leave policy", "top_k": 3},
        headers=auth_headers(employee),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total_hits"] >= 1
    assert body["retrieval_mode"] == "hybrid"
    first = body["results"][0]
    assert "content" in first
    assert "score" in first
    assert "rank" in first
    assert first["rank"] == 1
    # Source metadata is surfaced, never invented
    assert first["metadata"]["original_filename"] == "Day6_Leave_Policy.txt"
    assert first["document_title"] == "Day6_Leave_Policy.txt"


async def test_search_category_filter_restricts_results(
    client: AsyncClient,
    create_user,
    auth_headers,
    db_session: AsyncSession,
    fake_models,
) -> None:
    await ingest_chunks(
        db_session,
        ["casual leave policy details for employees"],
        category="leave",
        title="LeavePolicy",
    )
    await ingest_chunks(
        db_session,
        ["vpn troubleshooting steps for employees"],
        category="it_support",
        title="TechGuide",
    )
    agent = await create_user(role=UserRole.SUPPORT_AGENT)

    unrestricted = await client.get(
        f"{KB_SEARCH_PREFIX}/search",
        params={"query": "employees", "top_k": 10},
        headers=auth_headers(agent),
    )
    assert unrestricted.status_code == 200
    assert unrestricted.json()["total_hits"] == 2

    filtered = await client.get(
        f"{KB_SEARCH_PREFIX}/search",
        params={"query": "employees", "top_k": 10, "category": "it_support"},
        headers=auth_headers(agent),
    )
    assert filtered.status_code == 200
    assert filtered.json()["total_hits"] == 1
    assert filtered.json()["results"][0]["metadata"]["original_filename"] == "TechGuide.txt"


async def test_search_empty_knowledge_base_returns_no_hits(
    client: AsyncClient,
    create_user,
    auth_headers,
    fake_models,
) -> None:
    employee = await create_user(role=UserRole.EMPLOYEE)
    response = await client.get(
        f"{KB_SEARCH_PREFIX}/search",
        params={"query": "anything at all", "top_k": 5},
        headers=auth_headers(employee),
    )
    assert response.status_code == 200
    assert response.json()["total_hits"] == 0
    assert response.json()["results"] == []


async def test_search_rejects_empty_query(
    client: AsyncClient,
    create_user,
    auth_headers,
) -> None:
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    response = await client.get(
        f"{KB_SEARCH_PREFIX}/search",
        params={"query": ""},
        headers=auth_headers(agent),
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Category derivation and document listing filters
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "expected_category"),
    [
        ("Day6_Leave_Policy.txt", "leave"),
        ("Employee_Handbook.txt", "hr"),
        ("IT_Support_Policy.txt", "it_support"),
        ("Technical_Troubleshooting_Guide.txt", "it_support"),
        ("tickets_labelled.csv", "tickets"),
        ("random_notes.txt", "general"),
    ],
)
def test_category_derivation_from_filename(filename: str, expected_category: str) -> None:
    from app.rag.service import determine_category

    assert determine_category(filename) == expected_category


def test_file_type_detection() -> None:
    from app.rag.service import detect_file_type

    assert detect_file_type("a.pdf") == "pdf"
    assert detect_file_type("a.DOCX") == "docx"
    assert detect_file_type("a.txt") == "txt"
    assert detect_file_type("a.csv") == "csv"
    assert detect_file_type("a.exe") == ""
    assert detect_file_type("noext") == ""


async def test_list_documents_filters_by_category_and_status(
    client: AsyncClient,
    create_user,
    auth_headers,
    db_session: AsyncSession,
) -> None:
    await ingest_chunks(db_session, ["leave text"], category="leave", title="Leave")
    await ingest_chunks(db_session, ["hr text"], category="hr", title="Handbook")
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    headers = auth_headers(agent)

    all_docs = await client.get(f"{KB_UPLOAD_PREFIX}/documents", headers=headers)
    assert all_docs.status_code == 200
    assert all_docs.json()["total"] == 2

    by_category = await client.get(
        f"{KB_UPLOAD_PREFIX}/documents", params={"category": "leave"}, headers=headers
    )
    assert by_category.status_code == 200
    assert by_category.json()["total"] == 1
    assert by_category.json()["items"][0]["category"] == "leave"

    by_status = await client.get(
        f"{KB_UPLOAD_PREFIX}/documents", params={"status": "completed"}, headers=headers
    )
    assert by_status.status_code == 200
    assert by_status.json()["total"] == 2


async def test_upload_rejected_when_file_exceeds_size_limit(
    client: AsyncClient,
    create_user,
    auth_headers,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import app.rag.service as rag_service

    settings = get_settings()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    # Shrink the limit far below the real payload without allocating a huge buffer
    monkeypatch.setattr(rag_service, "MAX_FILE_SIZE", 10)

    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    response = await client.post(
        f"{KB_UPLOAD_PREFIX}/upload",
        files=upload_file("big.txt", TXT_BODY, "text/plain"),
        headers=auth_headers(agent),
    )
    assert response.status_code == 400
    assert "maximum size" in response.json()["error"]["message"]


async def test_remove_stored_file_blocks_path_traversal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.rag.service as rag_service

    settings = get_settings()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))

    # A traversal filename must be refused rather than deleted
    await rag_service.remove_stored_file("../../outside.txt")
    assert not (tmp_path.parent / "outside.txt").exists()


async def test_get_document_returns_full_detail(
    client: AsyncClient,
    create_user,
    auth_headers,
    db_session: AsyncSession,
) -> None:
    doc = await ingest_chunks(
        db_session, ["policy detail"], category="hr", title="Employee_Handbook"
    )
    agent = await create_user(role=UserRole.SUPPORT_AGENT)
    response = await client.get(
        f"{KB_UPLOAD_PREFIX}/documents/{doc.id}",
        headers=auth_headers(agent),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["chunk_count"] == 1
    assert body["category"] == "hr"
    assert body["source"] == "Employee_Handbook.txt"
    assert body["error_message"] is None