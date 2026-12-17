"""Tests for the FastMCP server surface: tool registration and error handling."""

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.mcp import server as mcp_server
from app.mcp.server import _error_result, _resolve_actor, _text_result, build_server
from app.models.enums import UserRole
from app.models.knowledge import DocumentChunk, KnowledgeDocument


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch):
    import app.rag.embeddings as embeddings_module

    def fake_embed(texts):
        for text in texts:
            seed = sum(ord(c) for c in text)
            yield [((seed + i) % 97) / 97.0 for i in range(384)]

    monkeypatch.setattr(
        embeddings_module, "_EMBEDDING_MODEL", SimpleNamespace(embed=fake_embed)
    )


async def ingest_document(db: AsyncSession, title: str, contents: list[str]) -> KnowledgeDocument:
    import hashlib

    doc = KnowledgeDocument(
        title=title,
        original_filename=f"{title}.txt",
        stored_filename=uuid.uuid4().hex,
        file_type="txt",
        category="general",
        source=f"{title}.txt",
        file_size_bytes=300,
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
                category="general",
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


class TestServerConstruction:
    def test_server_can_be_built(self) -> None:
        server = build_server()
        assert server is not None
        assert server.name == "resolveai-knowledge"

    def test_server_registers_four_knowledge_tools_plus_listing(self) -> None:
        import asyncio

        server = build_server()
        tools = asyncio.run(server.list_tools())
        names = {tool.name for tool in tools}
        assert {
            "search_knowledge_base",
            "get_document_details",
            "search_historical_tickets",
            "get_ticket_details",
            "list_tools",
        } <= names

    def test_only_read_only_tools_are_registered(self) -> None:
        from app.mcp.tools import TOOL_SPECS

        assert all(spec.mutating is False for spec in TOOL_SPECS)
        assert all(spec.requires_approval is False for spec in TOOL_SPECS)


class TestHelperFunctions:
    def test_text_result_wraps_payload(self) -> None:
        result = _text_result({"a": 1})
        assert result["structuredContent"] == {"a": 1}
        assert result["content"][0]["type"] == "text"
        assert '"a": 1' in result["content"][0]["text"]

    def test_error_result_shape(self) -> None:
        result = _error_result("bad input", "invalid_arguments")
        assert result["isError"] is True
        assert result["structuredContent"]["error"]["code"] == "invalid_arguments"
        assert "bad input" in result["content"][0]["text"]

    async def test_resolve_actor_requires_valid_uuid(self) -> None:
        from uuid import UUID  # noqa: F401 - documents the expected id type

        with pytest.raises(ValueError, match="not a valid UUID"):
            await _resolve_actor("not-a-uuid")

    async def test_resolve_actor_rejects_unknown_user(self, db_session: AsyncSession) -> None:
        from app.core.exceptions import ForbiddenException

        mcp_server.get_session_factory = lambda: _FakeSessionFactory(db_session)
        with pytest.raises(ForbiddenException, match="Unknown actor_id"):
            await _resolve_actor(str(uuid.uuid4()))

    async def test_resolve_actor_rejects_inactive_user(
        self, db_session: AsyncSession, create_user
    ) -> None:
        from app.core.exceptions import ForbiddenException

        user = await create_user(is_active=False)
        mcp_server.get_session_factory = lambda: _FakeSessionFactory(db_session)
        with pytest.raises(ForbiddenException, match="inactive"):
            await _resolve_actor(str(user.id))

    async def test_resolve_actor_returns_active_user(
        self, db_session: AsyncSession, create_user
    ) -> None:
        user = await create_user(role=UserRole.EMPLOYEE)
        mcp_server.get_session_factory = lambda: _FakeSessionFactory(db_session)
        actor, session = await _resolve_actor(str(user.id))
        assert actor.id == user.id


class _FakeSessionFactory:
    """Callable standing in for async_sessionmaker, returning a live session."""

    def __init__(self, session):
        self._session = session

    def __call__(self, *args, **kwargs):
        return self._session


class TestToolInvocationThroughHandlers:
    async def test_tool_requires_actor_id(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        server = build_server()
        handler = _find_handler(server, "search_knowledge_base")
        result = await handler(query="leave")
        assert result["isError"] is True
        assert result["structuredContent"]["error"]["code"] == "unauthorized"

    async def test_tool_rejects_unknown_actor(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            mcp_server,
            "_resolve_actor",
            _raise_forbidden("Unknown actor_id."),
        )
        server = build_server()
        handler = _find_handler(server, "search_knowledge_base")
        result = await handler(actor_id=str(uuid.uuid4()), query="leave")
        assert result["isError"] is True
        assert result["structuredContent"]["error"]["code"] == "forbidden"

    async def test_tool_reports_validation_errors(
        self,
        db_session: AsyncSession,
        create_user,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        user = await create_user(role=UserRole.EMPLOYEE)
        monkeypatch.setattr(
            mcp_server,
            "_resolve_actor",
            _return_actor(user, db_session),
        )
        server = build_server()
        handler = _find_handler(server, "search_knowledge_base")
        result = await handler(actor_id=str(user.id), query="   ")
        assert result["isError"] is True
        assert result["structuredContent"]["error"]["code"] == "invalid_arguments"

    async def test_tool_executes_successfully(
        self,
        db_session: AsyncSession,
        create_user,
        monkeypatch: pytest.MonkeyPatch,
        fake_models,
    ) -> None:
        await ingest_document(
            db_session,
            "Day6_Leave_Policy",
            ["Every employee gets 12 days of casual leave per calendar year."],
        )
        user = await create_user(role=UserRole.EMPLOYEE)
        monkeypatch.setattr(
            mcp_server,
            "_resolve_actor",
            _return_actor(user, db_session),
        )
        monkeypatch.setenv("LLM_PROVIDER", "extractive")
        get_settings.cache_clear()

        server = build_server()
        handler = _find_handler(server, "search_knowledge_base")
        result = await handler(actor_id=str(user.id), query="casual leave days", top_k=3)

        assert "isError" not in result
        assert result["structuredContent"]["total_hits"] == 1
        assert (
            result["structuredContent"]["results"][0]["document_title"]
            == "Day6_Leave_Policy.txt"
        )

    async def test_list_tools_handler_returns_metadata(self) -> None:
        server = build_server()
        handler = _find_handler(server, "list_tools")
        result = await handler()
        payload = result["structuredContent"]
        assert len(payload["tools"]) == 4
        assert all(tool["read_only"] for tool in payload["tools"])


def _find_handler(server, tool_name: str):
    """Locate a registered tool's underlying handler for direct invocation."""
    manager = server._tool_manager
    for tool in manager.list_tools():
        if tool.name == tool_name:
            return tool.fn
    raise AssertionError(f"tool {tool_name} not registered")


def _raise_forbidden(message: str):
    from app.core.exceptions import ForbiddenException

    async def _resolver(actor_id: str):
        raise ForbiddenException(message)

    return _resolver


def _return_actor(user, session):
    async def _resolver(actor_id: str):
        return user, session

    return _resolver