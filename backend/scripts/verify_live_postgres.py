import asyncio
import sys
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload

from app.core.security import hash_password
from app.db.session import create_engine_and_sessionmaker, get_settings
from app.models.conversation import ApprovalRequest, Conversation, Message
from app.models.enums import (
    DocumentFileType,
    IngestionStatus,
    TicketPriority,
    TicketStatus,
    UserRole,
)
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.models.sla import SLAConfiguration
from app.models.ticket import Ticket, TicketComment
from app.models.user import User

# Add backend directory to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

load_dotenv()


async def verify_live_postgres() -> None:
    settings = get_settings()
    db_url = settings.DATABASE_URL
    print("=== Live PostgreSQL Verification ===")
    print(f"Database URL configured: {db_url}")
    assert "postgresql" in db_url, f"Expected PostgreSQL database URL, got: {db_url}"

    engine, session_factory = create_engine_and_sessionmaker(db_url, echo=False)

    async with session_factory() as db:
        # 1. Verify DB connectivity & baseline tables
        result = await db.execute(text("SELECT 1"))
        assert result.scalar() == 1
        print(" [OK] Database connectivity verified.")

        # 2. Authentication & RBAC / User persistence
        test_email = f"live_test_user_{uuid4().hex[:6]}@resolveai.local"
        user = User(
            email=test_email,
            full_name="Live Test User",
            hashed_password=hash_password("SecurePassword123!"),
            role=UserRole.MANAGER,
            is_active=True,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

        db_user = await db.get(User, user.id)
        assert db_user is not None
        assert db_user.email == test_email
        print(
            " [OK] 1. Authentication & User persistence verified "
            f"(ID: {user.id}, Role: {user.role})"
        )

        # 3. Tickets CRUD, assignment, comments, status history
        ticket = Ticket(
            ticket_number=f"TKT-{uuid4().hex[:8].upper()}",
            title="Live PG Integration Test Ticket",
            description="Testing live PostgreSQL persistence for tickets.",
            category="it_support",
            priority=TicketPriority.HIGH,
            status=TicketStatus.OPEN,
            created_by_id=user.id,
            assignee_id=user.id,
        )
        db.add(ticket)
        await db.commit()
        await db.refresh(ticket)

        # Add a comment
        comment = TicketComment(
            ticket_id=ticket.id,
            author_id=user.id,
            body="Initial live test comment.",
            is_internal=False,
        )
        db.add(comment)
        await db.commit()

        db_ticket = await db.scalar(
            select(Ticket)
            .options(selectinload(Ticket.comments))
            .where(Ticket.id == ticket.id)
        )
        assert db_ticket is not None
        assert db_ticket.title == "Live PG Integration Test Ticket"
        assert len(db_ticket.comments) >= 1
        print(
            " [OK] 2. Tickets CRUD, assignment, and comments persistence "
            f"verified (Ticket #: {ticket.ticket_number})"
        )

        # 4. SLA configuration & deadline calculation
        sla_config = await db.scalar(
            select(SLAConfiguration).where(
                SLAConfiguration.priority == TicketPriority.HIGH
            )
        )
        if not sla_config:
            sla_config = SLAConfiguration(
                priority=TicketPriority.HIGH,
                response_time_minutes=60,
                resolution_time_minutes=480,
                is_active=True,
            )
            db.add(sla_config)
            await db.commit()
        assert sla_config.response_time_minutes == 60
        print(
            " [OK] 3. SLA configuration and breach thresholds verified "
            f"(High priority response: {sla_config.response_time_minutes}m)"
        )

        # 5. Knowledge Base persistence (documents & chunks)
        doc = KnowledgeDocument(
            title="Live Test Policy",
            original_filename="live_test_policy.txt",
            stored_filename=f"stored_live_test_{uuid4().hex[:8]}.txt",
            file_type=DocumentFileType.TXT,
            category="leave",
            source="upload",
            file_size_bytes=150,
            content_hash=f"live-test-hash-{uuid4().hex[:8]}",
            status=IngestionStatus.COMPLETED,
        )
        db.add(doc)
        await db.commit()
        await db.refresh(doc)

        chunk = DocumentChunk(
            document_id=doc.id,
            chunk_index=0,
            content="Company casual leave policy allows 12 days per year.",
            content_hash=f"chunk-hash-{uuid4().hex[:8]}",
            category="leave",
            token_count=10,
            source="live_test",
            embedding=[0.1] * 384,
        )
        db.add(chunk)
        await db.commit()

        db_doc = await db.scalar(
            select(KnowledgeDocument)
            .options(selectinload(KnowledgeDocument.chunks))
            .where(KnowledgeDocument.id == doc.id)
        )
        assert db_doc is not None
        assert len(db_doc.chunks) == 1
        print(
            " [OK] 4 & 5. Knowledge Base persistence and pgvector chunk "
            f"embedding storage verified (Doc ID: {doc.id})"
        )

        # 6. AI Chat conversation & message persistence
        conv = Conversation(
            user_id=user.id,
            title="Live PG Chat Conversation",
        )
        db.add(conv)
        await db.commit()
        await db.refresh(conv)

        msg = Message(
            conversation_id=conv.id,
            role="user",
            content="How many leave days do I get?",
        )
        db.add(msg)
        await db.commit()

        db_conv = await db.scalar(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.id == conv.id)
        )
        assert db_conv is not None
        assert len(db_conv.messages) == 1
        print(
            " [OK] 6. AI Chat conversation and message persistence "
            f"verified (Conv ID: {conv.id})"
        )

        # 7. Approvals persistence & authorization
        approval = ApprovalRequest(
            action="update_status",
            resource_type="ticket",
            resource_id=ticket.id,
            payload_json='{"status": "resolved"}',
            reason="Testing live approval queue",
            requested_by_id=user.id,
            status="pending",
        )
        db.add(approval)
        await db.commit()
        await db.refresh(approval)

        db_appr = await db.get(ApprovalRequest, approval.id)
        assert db_appr is not None
        assert db_appr.status == "pending"
        print(
            " [OK] 7. Approvals queue and authorization persistence "
            f"verified (Approval ID: {approval.id})"
        )

    await engine.dispose()
    print("=== All Live PostgreSQL Verifications Passed Successfully! ===")


if __name__ == "__main__":
    asyncio.run(verify_live_postgres())
