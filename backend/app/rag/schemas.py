from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    original_filename: str
    file_type: str
    category: str
    status: str
    chunk_count: int
    content_hash: str
    created_at: datetime
    size_bytes: int


class DocumentListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int
    items: list[Any] = Field(default_factory=list)


class DocumentDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    original_filename: str
    file_type: str
    category: str
    source: str
    file_size_bytes: int
    status: str
    content_hash: str
    chunk_count: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    chunk_index: int
    content: str
    token_count: int
    page_number: int | None
    row_number: int | None
    section_title: str | None
    is_table_row: bool
    source: str
    created_at: datetime


class SearchResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_id: UUID
    document_id: UUID
    document_title: str
    content: str
    score: float
    rank: int
    metadata: dict[str, Any]


class SearchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total_hits: int
    query: str
    results: list[SearchResult] = Field(default_factory=list)
    used_reranker: bool
    retrieval_mode: str