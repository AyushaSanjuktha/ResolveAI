"""Pydantic schemas for the AI chat, citation, and LangGraph response surfaces."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CitationRead(BaseModel):
    """A persisted or transient citation to a retrieved chunk."""

    model_config = ConfigDict(from_attributes=True)

    source_index: int
    document_id: UUID
    chunk_id: UUID
    document_title: str
    location: str
    relevance_score: float
    is_cited: bool = True


class ChatRequest(BaseModel):
    """Request body for a grounded chat turn."""

    question: str = Field(..., min_length=1, max_length=2000)
    conversation_id: UUID | None = None
    category: str | None = Field(default=None, max_length=64)
    top_k: int = Field(default=5, ge=1, le=10)
    use_reranker: bool = True

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question must not be empty.")
        return cleaned

    @field_validator("category")
    @classmethod
    def normalise_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower().replace(" ", "_")
        return cleaned or None


class ChatResponse(BaseModel):
    """Grounded answer with citations and grounding diagnostics."""

    model_config = ConfigDict(from_attributes=True)

    conversation_id: UUID
    message_id: UUID
    question: str
    answer: str
    outcome: str
    refusal_reason: str | None = None
    citations: list[CitationRead] = Field(default_factory=list)
    retrieved_count: int
    provider: str
    model: str
    faithfulness_score: float | None = None
    workflow: list[dict[str, Any]] = Field(default_factory=list)


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    status: str
    user_id: UUID
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationListResponse(BaseModel):
    total: int
    items: list[ConversationRead] = Field(default_factory=list)


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    role: str
    content: str
    outcome: str | None = None
    refusal_reason: str | None = None
    provider: str | None = None
    model: str | None = None
    retrieval_count: int = 0
    faithfulness_score: float | None = None
    workflow: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[CitationRead] = Field(default_factory=list)
    created_at: datetime


class ConversationDetailRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    status: str
    user_id: UUID
    created_at: datetime
    updated_at: datetime
    messages: list[MessageRead] = Field(default_factory=list)


class WorkflowStep(BaseModel):
    """One node execution in the LangGraph run."""

    node: str
    status: str
    detail: str | None = None
    duration_ms: float | None = None