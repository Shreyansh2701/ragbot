"""Shared FastAPI route dependencies and request helpers."""

import ipaddress
import logging
import os
from typing import AbstractSet

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.db.models import KnowledgeBase, User, UserRole

logger = logging.getLogger(__name__)


def _ip_in_trusted(ip_str: str, trusted: list[str]) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for entry in trusted:
        try:
            if "/" in entry:
                if ip_obj in ipaddress.ip_network(entry, strict=False):
                    return True
            elif ip_obj == ipaddress.ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def get_client_ip(request: Request) -> str:
    """Extract client IP safely, honoring X-Forwarded-For only from TRUSTED_PROXIES."""
    peer_ip = request.client.host if request.client else "unknown"
    raw_trusted = os.getenv("TRUSTED_PROXIES", "")
    trusted = [x.strip() for x in raw_trusted.split(",") if x.strip()]
    xff = request.headers.get("x-forwarded-for")
    if xff and trusted and _ip_in_trusted(peer_ip, trusted):
        hops = [h.strip() for h in xff.split(",") if h.strip()]
        for hop in reversed(hops):
            if not _ip_in_trusted(hop, trusted):
                try:
                    ipaddress.ip_address(hop)
                    return hop
                except ValueError:
                    continue
    return peer_ip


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
