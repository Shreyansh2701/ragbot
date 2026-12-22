"""Shared FastAPI route dependencies and request helpers."""

import logging
from typing import AbstractSet

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.db.models import KnowledgeBase, User, UserRole

logger = logging.getLogger(__name__)


def get_client_ip(request: Request) -> str:
    """Extract the client IP address, honoring X-Forwarded-For only when behind a proxy."""
    xff = request.headers.get("x-forwarded-for")
    if xff and request.client and request.client.host in {"127.0.0.1", "::1"}:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def get_workspace_owner_id(user: User) -> str:
    """Return the effective workspace owner user ID for *user*."""
    return user.get_workspace_owner_id()


def get_user_role_str(user: User) -> str:
    return (user.role.value if isinstance(user.role, UserRole) else (user.role or "owner")).lower()


def require_workspace_role(user: User, allowed_roles: AbstractSet[str]) -> str:
    """Ensure the authenticated user holds one of *allowed_roles* inside their workspace."""
    role_val = get_user_role_str(user)
    if role_val not in allowed_roles:
        logger.warning(
            "RBAC denied: user_id=%s role=%s required=%s",
            user.id,
            role_val,
            sorted(allowed_roles),
        )
        raise HTTPException(
            status_code=403,
            detail=f"Your workspace role ('{role_val}') does not permit this action.",
        )
    return role_val


def get_owned_kb_or_404(kb_id: str, user: User, db: Session) -> KnowledgeBase:
    """
    Return the KB only if it belongs to *user*'s workspace.
    Always raises 404 (never 403) to prevent ownership inference.
    """
    kb = crud.get_owned_kb(db, kb_id, get_workspace_owner_id(user))
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    return kb
