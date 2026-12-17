"""Tests for the MCP read-only tools and their permission enforcement."""

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException
from app.mcp import tools
from app.models.enums import UserRole
from app.models.knowledge import DocumentChunk, KnowledgeDocument


async def ingest_document(
    db: AsyncSession,
    title: str,
    contents: list[str],
    category: str = "general",
) -> KnowledgeDocument:
    import hashlib

    doc = KnowledgeDocument(
        title=title,
        original_filename=f"{title}.txt",
        stored_filename=uuid.uuid4().hex,
        file_type="txt",
        category=category,
        source=f"{title}.txt",
        file_size_bytes=400,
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
                metadata_json={
                    "original_filename": f"{title}.txt",
                    "source": f"{title}.txt",
                    "chunk_index": index,
                },
                embedding=[0.1] * 384,
            )
        )
    await db.commit()
    await db.refresh(doc)
    return doc


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch):
    import app.rag.embeddings as embeddings_module

    def fake_embed(texts):
        for text in texts:
            seed = sum(ord(c) for c in text)
            yield [((seed + i) % 97) / 97.0 for i in range(384)]

    def fake_rerank(query, documents):
        for document in documents:
            yield float(len(document)) / 50.0

    monkeypatch.setattr(
        embeddings_module, "_EMBEDDING_MODEL", SimpleNamespace(embed=fake_embed)
    )
    monkeypatch.setattr(
        embeddings_module, "_RERANKER_MODEL", SimpleNamespace(rerank=fake_rerank)
    )


class TestToolRegistry:
    def test_four_read_only_tools_are_registered(self) -> None:
        names = {spec.name for spec in tools.TOOL_SPECS}
        assert names == {
            "search_knowledge_base",
            "get_document_details",
            "search_historical_tickets",
            "get_ticket_details",
        }

    def test_all_tools_are_read_only(self) -> None:
        assert all(spec.mutating is False for spec in tools.TOOL_SPECS)
        assert all(spec.requires_approval is False for spec in tools.TOOL_SPECS)

    def test_describe_tools_exposes_schemas(self) -> None:
        described = tools.describe_tools()
        assert len(described) == 4
        for entry in described:
            assert entry["read_only"] is True
            assert entry["input_schema"]["type"] == "object"
            assert entry["required_roles"]

    def test_unknown_tool_spec_is_none(self) -> None:
        assert tools.get_spec("nope") is None
        assert tools.get_spec("search_knowledge_base") is not None


class TestSearchKnowledgeBase:
    async def test_returns_ranked_results_with_metadata(
        self,
        db_session: AsyncSession,
        create_user,
        fake_models,
    ) -> None:
        await ingest_document(
            db_session,
            "Day6_Leave_Policy",
            ["Every employee gets 12 days of casual leave per calendar year."],
            category="leave",
        )
        employee = await create_user(role=UserRole.EMPLOYEE)

        result = await tools.search_knowledge_base(
            db=db_session,
            actor=employee,
            query="How many casual leave days?",
            top_k=3,
        )
        assert result["total_hits"] == 1
        first = result["results"][0]
        assert first["document_title"] == "Day6_Leave_Policy.txt"
        assert first["metadata"]["original_filename"] == "Day6_Leave_Policy.txt"
        assert first["score"] > 0

    async def test_empty_query_is_rejected(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        with pytest.raises(ValueError, match="must not be empty"):
            await tools.search_knowledge_base(
                db=db_session, actor=employee, query="   ", top_k=3
            )

    async def test_out_of_range_top_k_is_rejected(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        with pytest.raises(ValueError, match="between 1 and 10"):
            await tools.search_knowledge_base(
                db=db_session, actor=employee, query="leave", top_k=99
            )


class TestDocumentDetails:
    async def test_returns_document_metadata(
        self, db_session: AsyncSession, create_user
    ) -> None:
        doc = await ingest_document(db_session, "Policy", ["some content"], category="hr")
        employee = await create_user(role=UserRole.EMPLOYEE)

        result = await tools.get_document_details(
            db=db_session, actor=employee, document_id=str(doc.id)
        )
        assert result["chunk_count"] == 1
        assert result["category"] == "hr"
        assert result["original_filename"] == "Policy.txt"

    async def test_invalid_uuid_is_rejected(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        with pytest.raises(ValueError, match="not a valid UUID"):
            await tools.get_document_details(
                db=db_session, actor=employee, document_id="not-a-uuid"
            )

    async def test_missing_document_raises_not_found(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        from app.core.exceptions import NotFoundException

        with pytest.raises(NotFoundException):
            await tools.get_document_details(
                db=db_session, actor=employee, document_id=str(uuid.uuid4())
            )


class TestHistoricalTickets:
    async def test_returns_only_stored_ticket_fields(
        self,
        db_session: AsyncSession,
        create_user,
        auth_headers,
        client,
    ) -> None:
        from app.schemas.ticket import TicketCreate
        from app.services.ticket_service import create_ticket

        employee = await create_user(role=UserRole.EMPLOYEE, full_name="Requester")
        created = await create_ticket(
            db_session,
            TicketCreate(
                title="Cannot reset password",
                description="Reset email never arrives for several users.",
                category="it_support",
                priority="high",
            ),
            employee,
        )

        result = await tools.search_historical_tickets(
            db=db_session, actor=employee, query="reset password", top_k=5
        )
        assert result["total_matches"] == 1
        ticket = result["tickets"][0]

        # Exactly the stored fields: no invented resolution or status detail.
        assert ticket["ticket_number"] == created.ticket_number
        assert ticket["title"] == "Cannot reset password"
        assert ticket["priority"] == "high"
        assert ticket["status"] == "open"
        assert "resolution" not in ticket
        assert "assignee_name" not in ticket

    async def test_employee_only_sees_own_tickets(
        self, db_session: AsyncSession, create_user
    ) -> None:
        from app.schemas.ticket import TicketCreate
        from app.services.ticket_service import create_ticket

        owner = await create_user(role=UserRole.EMPLOYEE, full_name="Owner")
        other = await create_user(role=UserRole.EMPLOYEE, full_name="Other")
        await create_ticket(
            db_session,
            TicketCreate(
                title="Other user private ticket",
                description="Should not be visible to others.",
                category="it_support",
                priority="low",
            ),
            other,
        )

        result = await tools.search_historical_tickets(
            db=db_session, actor=owner, query="private ticket", top_k=5
        )
        assert result["total_matches"] == 0

    async def test_invalid_query_is_rejected(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        with pytest.raises(ValueError, match="must not be empty"):
            await tools.search_historical_tickets(
                db=db_session, actor=employee, query=""
            )


class TestTicketDetails:
    async def test_returns_ticket_with_history_and_comments(
        self, db_session: AsyncSession, create_user
    ) -> None:
        from app.schemas.ticket import TicketCreate
        from app.services.ticket_service import create_ticket

        employee = await create_user(role=UserRole.EMPLOYEE, full_name="Requester")
        ticket = await create_ticket(
            db_session,
            TicketCreate(
                title="VPN keeps dropping",
                description="VPN disconnects every ten minutes.",
                category="it_support",
                priority="medium",
            ),
            employee,
        )

        result = await tools.get_ticket_details(
            db=db_session, actor=employee, ticket_id=str(ticket.id)
        )
        assert result["title"] == "VPN keeps dropping"
        assert "comments" in result
        assert "status_history" in result
        assert result["status_history"][0]["to_status"] == "open"
        # Absent data is reported as absent, never inferred.
        assert "No stored resolution" in result["resolution_note"]

    async def test_employee_cannot_read_another_users_ticket(
        self, db_session: AsyncSession, create_user
    ) -> None:
        from app.schemas.ticket import TicketCreate
        from app.services.ticket_service import create_ticket

        owner = await create_user(role=UserRole.EMPLOYEE, full_name="Owner")
        other = await create_user(role=UserRole.EMPLOYEE, full_name="Other")
        ticket = await create_ticket(
            db_session,
            TicketCreate(
                title="Private issue",
                description="Visible only to its owner.",
                category="general",
                priority="low",
            ),
            owner,
        )


        with pytest.raises(ForbiddenException):
            await tools.get_ticket_details(
                db=db_session, actor=other, ticket_id=str(ticket.id)
            )

    async def test_invalid_ticket_uuid_is_rejected(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        with pytest.raises(ValueError, match="not a valid UUID"):
            await tools.get_ticket_details(
                db=db_session, actor=employee, ticket_id="nope"
            )


class TestExecuteTool:
    async def test_unknown_tool_is_rejected(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        with pytest.raises(KeyError, match="Unknown tool"):
            await tools.execute_tool(
                "no_such_tool", {}, db=db_session, actor=employee
            )

    async def test_arguments_must_be_an_object(
        self, db_session: AsyncSession, create_user
    ) -> None:
        employee = await create_user(role=UserRole.EMPLOYEE)
        with pytest.raises(ValueError, match="JSON object"):
            await tools.execute_tool(
                "search_knowledge_base", "not-a-dict", db=db_session, actor=employee
            )

    async def test_registered_tool_executes_successfully(
        self, db_session: AsyncSession, create_user, fake_models
    ) -> None:
        await ingest_document(
            db_session,
            "Policy",
            ["Employees receive twelve days of casual leave per calendar year."],
            category="leave",
        )
        employee = await create_user(role=UserRole.EMPLOYEE)

        result = await tools.execute_tool(
            "search_knowledge_base",
            {"query": "casual leave days"},
            db=db_session,
            actor=employee,
        )
        assert result["total_hits"] == 1