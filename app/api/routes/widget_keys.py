"""Widget key management endpoints."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import get_client_ip, get_owned_kb_or_404
from app.core.security import generate_widget_key, get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas import CreateWidgetKeyRequest, WidgetKeyCreatedResponse, WidgetKeyResponse

router = APIRouter(tags=["Widget Keys"])


@router.post(
    "/knowledge-bases/{kb_id}/widget-keys",
    response_model=WidgetKeyCreatedResponse,
    status_code=201,
)
async def create_widget_key_endpoint(
    kb_id: str,
    request: Request,
    body: CreateWidgetKeyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Create a new widget key for a KB.
    The raw key is returned ONCE — store it immediately; it cannot be recovered.
    """
    kb = get_owned_kb_or_404(kb_id, current_user, db)

    raw_key, key_prefix, hashed_key = generate_widget_key()
    wk = crud.create_widget_key(
        db,
        kb_id=kb.id,
        key_prefix=key_prefix,
        hashed_key=hashed_key,
        label=body.label,
        allowed_origins=body.allowed_origins,
    )

    crud.write_audit(
        db,
        "KEY_CREATE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"key_id": wk.id, "label": body.label},
    )

    return WidgetKeyCreatedResponse(
        id=wk.id,
        key_prefix=wk.key_prefix,
        raw_key=raw_key,
        label=wk.label,
        allowed_origins=wk.get_allowed_origins(),
        created_at=wk.created_at,
    )


@router.get(
    "/knowledge-bases/{kb_id}/widget-keys",
    response_model=List[WidgetKeyResponse],
)
async def list_widget_keys_endpoint(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all widget keys for an owned KB. Raw keys are never returned."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    keys = crud.list_widget_keys_for_kb(db, kb.id)
    return [
        WidgetKeyResponse(
            id=wk.id,
            kb_id=wk.kb_id,
            key_prefix=wk.key_prefix,
            label=wk.label,
            allowed_origins=wk.get_allowed_origins(),
            created_at=wk.created_at,
            revoked_at=wk.revoked_at,
        )
        for wk in keys
    ]


@router.post(
    "/knowledge-bases/{kb_id}/widget-keys/{key_id}/revoke",
    status_code=204,
)
async def revoke_widget_key_endpoint(
    kb_id: str,
    key_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke a widget key. Immediately stops all chat requests using that key."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    wk = crud.revoke_widget_key(db, key_id, kb.id)
    if not wk:
        raise HTTPException(status_code=404, detail="Widget key not found.")
    crud.write_audit(
        db,
        "KEY_REVOKE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"key_id": key_id},
    )
