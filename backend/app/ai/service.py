"""Grounded answer service: orchestration, persistence, and history.

Combines the existing hybrid retrieval pipeline, the configurable provider,
the guardrails, and the LangGraph workflow, then persists the conversation,
message, and citations.
"""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai import grounding, guardrails
from app.ai.langgraph_workflow import GraphState, build_workflow
from app.ai.providers import get_provider
from app.ai.schemas import (
    ChatRequest,
    ChatResponse,
    CitationRead,
    ConversationCreate,
    ConversationDetailRead,
    ConversationListResponse,
    ConversationRead,
    MessageRead,
)
from app.core.config import get_settings
from app.core.exceptions import ForbiddenException, NotFoundException
from app.models.conversation import Conversation, Message, MessageCitation
from app.models.enums import AnswerOutcome, ConversationStatus, MessageRole
from app.models.user import User
from app.rag.retriever import hybrid_search

logger = logging.getLogger("resolveai.ai.service")

MAX_TITLE_LENGTH = 255


def _derive_title(question: str) -> str:
    """Create a short conversation title from the first question."""
    cleaned = " ".join(question.split())
    if len(cleaned) <= 60:
        return cleaned or "New conversation"
    return cleaned[:57].rstrip() + "..."


def _retrieve(
    *,
    db: AsyncSession,
    question: str,
    top_k: int,
    use_reranker: bool,
    category: str | None,
    min_score: float,
) -> Any:
    """Return an async retrieval node bound to this request's parameters.

    LangGraph supports coroutine node functions when the graph is invoked with
    ``ainvoke``, so database access stays fully async.
    """

    async def _node(question: str, state: GraphState) -> list[grounding.Evidence]:
        from app.models.knowledge import DocumentChunk

        statement = select(DocumentChunk).options(selectinload(DocumentChunk.document))
        if category:
            statement = statement.where(DocumentChunk.category == category.lower())
        chunks = (await db.scalars(statement)).all()

        settings = get_settings()
        results = hybrid_search(
            query=question,
            chunks=chunks,
            top_k=top_k,
            bm25_k=settings.RAG_TOP_K_BM25,
            dense_k=settings.RAG_TOP_K_DENSE,
            rrf_k=settings.RAG_RRF_K,
            rerank_top_k=top_k,
            use_reranker=use_reranker and settings.RERANKER_ENABLED,
            min_dense_score=max(min_score, settings.RAG_MIN_DENSE_SCORE),
            min_bm25_score=settings.RAG_MIN_BM25_SCORE,
        )
        # Cap by configured relevance so weakly matching chunks never become evidence.
        evidence = grounding.evidence_from_search(results)
        return [item for item in evidence if item.score >= min_score]

    return _node


async def create_conversation(
    db: AsyncSession,
    user: User,
    payload: ConversationCreate,
) -> Conversation:
    """Create a conversation owned by ``user``."""
    conversation = Conversation(
        title=(payload.title or "New conversation")[:MAX_TITLE_LENGTH],
        status=ConversationStatus.ACTIVE,
        user_id=user.id,
    )
    db.add(conversation)
    await db.commit()
    # Load the messages collection eagerly so later attribute access never
    # triggers a lazy load outside of an awaited query.
    await db.refresh(conversation, ["messages"])
    return conversation


async def get_conversation(
    db: AsyncSession,
    conversation_id: UUID,
    user: User,
) -> Conversation:
    """Fetch a conversation the user owns, else raise 404 (not 403)."""
    conversation = await db.scalar(
        select(Conversation)
        .options(
            selectinload(Conversation.messages).selectinload(Message.citations),
        )
        .where(Conversation.id == conversation_id)
    )
    if conversation is None:
        raise NotFoundException("Conversation not found.")
    if conversation.user_id != user.id and user.role.value != "admin":
        raise ForbiddenException("You do not have access to this conversation.")
    return conversation


async def list_conversations(
    db: AsyncSession,
    user: User,
    page: int = 1,
    page_size: int = 20,
) -> ConversationListResponse:
    """List the current user's conversations, newest first."""
    count_stmt = select(func.count()).select_from(Conversation).where(
        Conversation.user_id == user.id
    )
    total = await db.scalar(count_stmt) or 0

    conversations = list(
        (
            await db.scalars(
                select(Conversation)
                .options(selectinload(Conversation.messages))
                .where(Conversation.user_id == user.id)
                .order_by(Conversation.updated_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )

    items: list[ConversationRead] = []
    for conversation in conversations:
        item = ConversationRead.model_validate(conversation)
        item.message_count = len(conversation.messages)
        items.append(item)

    return ConversationListResponse(total=total, items=items)


def _to_conversation_detail(conversation: Conversation) -> ConversationDetailRead:
    messages = [
        MessageRead(
            id=message.id,
            role=message.role.value,
            content=message.content,
            outcome=message.outcome.value if message.outcome else None,
            refusal_reason=message.refusal_reason,
            provider=message.provider,
            model=message.model,
            retrieval_count=message.retrieval_count,
            faithfulness_score=message.faithfulness_score,
            workflow=list(message.workflow_trace or []),
            citations=[
                CitationRead(
                    source_index=citation.source_index,
                    document_id=citation.document_id,
                    chunk_id=citation.chunk_id,
                    document_title=citation.document_title,
                    location=citation.location,
                    relevance_score=citation.relevance_score,
                    is_cited=citation.is_cited,
                )
                for citation in message.citations
            ],
            created_at=message.created_at,
        )
        for message in conversation.messages
    ]
    return ConversationDetailRead(
        id=conversation.id,
        title=conversation.title,
        status=conversation.status.value,
        user_id=conversation.user_id,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=messages,
    )


def _history_from_conversation(conversation: Conversation, limit: int) -> list[dict[str, str]]:
    """Build recent turns for the prompt, oldest first.

    History is passed as data only. The system prompt states that retrieved
    evidence always overrides conversation history.
    """
    recent = conversation.messages[-limit:] if limit else []
    return [
        {
            "role": message.role.value,
            "content": guardrails.neutralise_for_logging(message.content, 1500),
        }
        for message in recent
    ]


async def answer_question(
    db: AsyncSession,
    user: User,
    payload: ChatRequest,
) -> ChatResponse:
    """Run the grounded-answer workflow and persist the exchange."""
    settings = get_settings()

    conversation: Conversation | None = None
    if payload.conversation_id is not None:
        conversation = await get_conversation(db, payload.conversation_id, user)
    else:
        conversation = await create_conversation(
            db, user, ConversationCreate(title=_derive_title(payload.question))
        )

    history = _history_from_conversation(conversation, settings.AI_MAX_HISTORY_MESSAGES)

    _persist_message(
        db,
        conversation=conversation,
        role=MessageRole.USER,
        content=payload.question,
        outcome=None,
    )
    await db.flush()

    graph = build_workflow(
        _retrieve(
            db=db,
            question=payload.question,
            top_k=payload.top_k,
            use_reranker=payload.use_reranker,
            category=payload.category,
            min_score=settings.AI_MIN_EVIDENCE_SCORE,
        )
    )

    initial: GraphState = {
        "question": payload.question,
        "normalised_question": payload.question,
        "conversation_history": history,
        "evidence": [],
        "context_block": "",
        "trace": [],
    }

    final_state: GraphState = await graph.ainvoke(initial)

    outcome = final_state.get("outcome") or AnswerOutcome.ERROR
    answer = final_state.get("answer") or ""
    citations = final_state.get("citations") or []
    trace = final_state.get("trace") or []

    message = _persist_message(
        db,
        conversation=conversation,
        role=MessageRole.ASSISTANT,
        content=answer,
        outcome=outcome,
        refusal_reason=final_state.get("refusal_reason"),
        provider=final_state.get("provider") or get_provider().name,
        model=final_state.get("model") or "n/a",
        retrieval_count=len(final_state.get("evidence") or []),
        faithfulness=final_state.get("faithfulness"),
        trace=trace,
    )
    await db.flush()

    citation_reads: list[CitationRead] = []
    for citation in citations:
        record = MessageCitation(
            message_id=message.id,
            document_id=UUID(str(citation["document_id"])),
            chunk_id=UUID(str(citation["chunk_id"])),
            source_index=int(citation["source_index"]),
            document_title=str(citation["document_title"]),
            location=str(citation["location"]),
            relevance_score=float(citation["relevance_score"]),
            is_cited=bool(citation.get("is_cited", True)),
        )
        db.add(record)
        citation_reads.append(
            CitationRead(
                source_index=record.source_index,
                document_id=record.document_id,
                chunk_id=record.chunk_id,
                document_title=record.document_title,
                location=record.location,
                relevance_score=record.relevance_score,
                is_cited=record.is_cited,
            )
        )

    conversation.updated_at = datetime.now(UTC)
    await db.commit()

    logger.info(
        "Answered conversation=%s outcome=%s citations=%d faithfulness=%s",
        conversation.id,
        outcome.value,
        len(citation_reads),
        final_state.get("faithfulness"),
    )

    return ChatResponse(
        conversation_id=conversation.id,
        message_id=message.id,
        question=payload.question,
        answer=answer,
        outcome=outcome.value,
        refusal_reason=final_state.get("refusal_reason"),
        citations=citation_reads,
        retrieved_count=len(final_state.get("evidence") or []),
        provider=final_state.get("provider") or get_provider().name,
        model=final_state.get("model") or "n/a",
        faithfulness_score=final_state.get("faithfulness"),
        workflow=trace,
    )


def _persist_message(
    db: AsyncSession,
    *,
    conversation: Conversation,
    role: MessageRole,
    content: str,
    outcome: AnswerOutcome | None,
    refusal_reason: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    retrieval_count: int = 0,
    faithfulness: float | None = None,
    trace: list[dict[str, Any]] | None = None,
) -> Message:
    """Add a message row to the session (caller commits)."""
    message = Message(
        id=uuid4(),
        conversation_id=conversation.id,
        role=role,
        content=content,
        outcome=outcome,
        refusal_reason=refusal_reason,
        provider=provider,
        model=model,
        retrieval_count=retrieval_count,
        faithfulness_score=faithfulness,
        workflow_trace=trace or [],
    )
    db.add(message)
    return message


async def get_conversation_detail(
    db: AsyncSession,
    conversation_id: UUID,
    user: User,
) -> ConversationDetailRead:
    conversation = await get_conversation(db, conversation_id, user)
    return _to_conversation_detail(conversation)


async def get_chat_history(
    db: AsyncSession,
    conversation_id: UUID,
    user: User,
) -> list[MessageRead]:
    """Return the message history for an owned conversation."""
    conversation = await get_conversation(db, conversation_id, user)
    return list(_to_conversation_detail(conversation).messages)