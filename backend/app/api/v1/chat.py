"""Chat, conversation history, and streaming endpoints for the AI copilot."""

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationCreate,
    ConversationDetailRead,
    ConversationListResponse,
    ConversationRead,
)
from app.ai.service import (
    answer_question,
    create_conversation,
    get_chat_history,
    get_conversation_detail,
    list_conversations,
)
from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User

logger = logging.getLogger("resolveai.api.chat")

router = APIRouter(prefix="/chat", tags=["AI Chat"])


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


@router.post(
    "",
    response_model=ChatResponse,
    summary="Ask a grounded question and receive a cited answer",
)
async def chat(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    """Answer a question strictly from the knowledge base, with citations."""
    return await answer_question(db, current_user, payload)


@router.post(
    "/stream",
    summary="Stream workflow progress and the final grounded answer as SSE",
)
async def chat_stream(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Server-sent events: workflow progress, then the complete answer.

    The answer is emitted in a single final event rather than token-by-token,
    so a client never renders citations before they have been validated.
    """

    async def event_source() -> AsyncGenerator[str, None]:
        try:
            response = await answer_question(db, current_user, payload)
        except Exception as exc:  # noqa: BLE001 - the stream must end cleanly
            logger.exception("Streaming chat failed")
            yield _sse({"type": "error", "detail": str(exc)})
            return

        yield _sse(
            {
                "type": "start",
                "conversation_id": str(response.conversation_id),
                "question": response.question,
                "provider": response.provider,
                "model": response.model,
            }
        )
        for step in response.workflow:
            yield _sse({"type": "step", "data": step})
        yield _sse({"type": "answer", "data": response.model_dump(mode="json")})

    return StreamingResponse(event_source(), media_type="text/event-stream")


@router.post(
    "/conversations",
    response_model=ConversationRead,
    status_code=201,
    summary="Create a new empty conversation",
)
async def new_conversation(
    payload: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationRead:
    """Create a conversation owned by the current user."""
    conversation = await create_conversation(db, current_user, payload)
    conversation.message_count = 0
    return ConversationRead.model_validate(conversation)


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
    summary="List the current user's conversations",
)
async def my_conversations(
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationListResponse:
    """List conversations owned by the authenticated user."""
    return await list_conversations(db, current_user, page=page, page_size=page_size)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailRead,
    summary="Get a conversation with its full message and citation history",
)
async def conversation_detail(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationDetailRead:
    """Return a conversation and its persisted messages/citations."""
    return await get_conversation_detail(db, conversation_id, current_user)


@router.get(
    "/conversations/{conversation_id}/history",
    response_model=list,
    summary="Get the message history of a conversation",
)
async def conversation_history(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return the ordered message history for an owned conversation."""
    messages = await get_chat_history(db, conversation_id, current_user)
    return [message.model_dump(mode="json") for message in messages]