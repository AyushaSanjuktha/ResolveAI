from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.rag.schemas import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentUploadResponse,
    SearchResponse,
)
from app.rag.service import (
    delete_document,
    get_document,
    list_documents,
    search_knowledge,
    upload_document,
)

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])

STAFF_ROLES = (UserRole.ADMIN, UserRole.MANAGER, UserRole.SUPPORT_AGENT)


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document for ingestion (Admin, Manager, or Support Agent)",
)
async def upload(
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles(*STAFF_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> DocumentUploadResponse:
    return await upload_document(db, file, current_user)


@router.get(
    "/documents",
    response_model=DocumentListResponse,
    summary="List ingested knowledge documents (Staff only)",
)
async def list_all(
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    current_user: User = Depends(require_roles(*STAFF_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> DocumentListResponse:
    return await list_documents(db, current_user, category=category, status=status)


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get document details and chunk count",
)
async def get_doc(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentDetailResponse:
    return await get_document(db, document_id, current_user)


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a knowledge document (Admin or Manager only)",
)
async def delete_doc(
    document_id: UUID,
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.MANAGER)),
    db: AsyncSession = Depends(get_db),
) -> None:
    await delete_document(db, document_id, current_user)


@router.get(
    "/search",
    response_model=SearchResponse,
    summary="Hybrid search over the knowledge base",
)
async def search(
    query: str = Query(..., min_length=1, max_length=500),
    top_k: int = Query(default=5, ge=1, le=50),
    use_reranker: bool = Query(default=True),
    category: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchResponse:
    return await search_knowledge(
        db=db,
        query=query,
        current_user=current_user,
        top_k=top_k,
        use_reranker=use_reranker,
        category=category,
    )