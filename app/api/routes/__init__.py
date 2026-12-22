"""Top-level API router aggregating all endpoint modules."""

from fastapi import APIRouter

from app.api.routes import auth, chat, knowledge_bases, system, widget_keys, workspace

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(workspace.router)
api_router.include_router(knowledge_bases.router)
api_router.include_router(chat.router)
api_router.include_router(widget_keys.router)
api_router.include_router(system.router)
