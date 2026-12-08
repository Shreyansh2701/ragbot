"""Shared FastAPI route dependencies and request helpers."""

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.db.models import KnowledgeBase, User


def get_client_ip(request: Request) -> str:
    """Extract the client IP address, honoring X-Forwarded-For if present."""
    xff = request.headers.get("x-forwarded-for")
    return xff.split(",")[0].strip() if xff else (request.client.host if request.client else "unknown")


def get_owned_kb_or_404(kb_id: str, user: User, db: Session) -> KnowledgeBase:
    """
    Return the KB only if it belongs to *user*.
    Always raises 404 (never 403) to prevent ownership inference.
    """
    kb = crud.get_owned_kb(db, kb_id, user.id)
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    return kb
