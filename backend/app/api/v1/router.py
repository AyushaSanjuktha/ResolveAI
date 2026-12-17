from fastapi import APIRouter

from app.api.v1.approvals import router as approvals_router
from app.api.v1.auth import router as auth_router
from app.api.v1.chat import router as chat_router
from app.api.v1.health import router as health_router
from app.api.v1.sla import router as sla_router
from app.api.v1.tickets import router as tickets_router
from app.api.v1.users import router as users_router
from app.rag.api import router as knowledge_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(tickets_router)
api_v1_router.include_router(sla_router)
api_v1_router.include_router(knowledge_router)
api_v1_router.include_router(chat_router)
api_v1_router.include_router(approvals_router)