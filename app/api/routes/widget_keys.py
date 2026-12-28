"""Widget key management and public widget configuration endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import (
    get_client_ip,
    get_owned_kb_or_404,
    get_workspace_owner_id,
    require_workspace_role,
)
from app.core.config import settings
from app.core.security import (
    generate_widget_key,
    get_current_user,
    resolve_widget_key,
)
from app.db.models import KnowledgeBase, User, WidgetKey, _now
from app.db.session import get_db
from app.schemas import (
    CreateWidgetKeyRequest,
    RotateWidgetKeyRequest,
    UpdateWidgetKeyRequest,
    WidgetConfigResponse,
    WidgetKeyCreatedResponse,
    WidgetKeyResponse,
)
from app.services.admin_controls import check_maintenance_mode, check_tenant_access

router = APIRouter(tags=["Widget Keys"])


def _key_status(wk: WidgetKey) -> str:
    now = _now()
    if wk.revoked_at is not None:
        return "revoked"
    if wk.expires_at is not None and wk.expires_at <= now:
        return "expired"
    if wk.grace_expires_at is not None:
        if wk.grace_expires_at <= now:
            return "expired"
        return "rotating"
    return "active"


def _to_key_response(wk: WidgetKey, kb_name: Optional[str] = None) -> WidgetKeyResponse:
    return WidgetKeyResponse(
        id=wk.id,
        kb_id=wk.kb_id,
        kb_name=kb_name or (wk.kb.display_name if wk.kb else None),
        environment="live" if wk.environment == "live" else "test",
        key_prefix=wk.key_prefix,
        label=wk.label,
        scopes=wk.get_scopes(),
        allowed_origins=wk.get_allowed_origins(),
        rate_limit=wk.rate_limit or 60,
        monthly_query_cap=wk.monthly_query_cap,
        monthly_queries_used=wk.monthly_queries_used or 0,
        expires_at=wk.expires_at,
        last_used_at=wk.last_used_at,
        grace_expires_at=wk.grace_expires_at,
        created_at=wk.created_at,
        revoked_at=wk.revoked_at,
        status=_key_status(wk),
    )


def _get_owned_key_or_404(key_id: str, user: User, db: Session) -> WidgetKey:
    wk = crud.get_owned_widget_key(db, key_id, get_workspace_owner_id(user))
    if not wk:
        raise HTTPException(status_code=404, detail="Widget key not found.")
    return wk


@router.get("/widget-keys", response_model=List[WidgetKeyResponse])
async def list_all_user_widget_keys(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all widget keys across all KBs owned by the current user's workspace."""
    kbs = crud.list_kbs_for_user(db, get_workspace_owner_id(current_user))
    kb_map = {k.id: k.display_name for k in kbs}
    if not kb_map:
        return []
    keys = (
        db.query(WidgetKey)
        .filter(WidgetKey.kb_id.in_(list(kb_map.keys())))
        .order_by(WidgetKey.created_at.desc())
        .all()
    )
    return [_to_key_response(wk, kb_name=kb_map.get(wk.kb_id)) for wk in keys]


@router.post(
    "/knowledge-bases/{kb_id}/widget-keys",
    response_model=WidgetKeyCreatedResponse,
    status_code=201,
)
@router.post(
    "/kbs/{kb_id}/widget-keys",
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
    Create a new widget key bound to a single KB and environment.
    The raw key is returned ONCE — store it immediately; it cannot be recovered.
    """
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    env = "live" if kb.environment == "live" else "test"

    raw_key, key_prefix, hashed_key = generate_widget_key(environment=env)
    wk = crud.create_widget_key(
        db,
        kb_id=kb.id,
        key_prefix=key_prefix,
        hashed_key=hashed_key,
        environment=env,
        label=body.label,
        allowed_origins=body.allowed_origins,
        scopes=body.scopes or ["query:read"],
        rate_limit=body.rate_limit,
        monthly_query_cap=body.monthly_query_cap,
        expires_at=body.expires_at,
    )

    crud.mark_onboarding_step(db, get_workspace_owner_id(current_user), "widget_embedded", True)
    crud.write_audit(
        db,
        "KEY_CREATE",
        user_id=current_user.id,
        kb_id=kb.id,
        widget_key_id=wk.id,
        ip_addr=get_client_ip(request),
        extra={"key_id": wk.id, "label": body.label, "environment": env},
    )

    return WidgetKeyCreatedResponse(
        id=wk.id,
        kb_id=wk.kb_id,
        environment=env,
        key_prefix=wk.key_prefix,
        raw_key=raw_key,
        label=wk.label,
        scopes=wk.get_scopes(),
        allowed_origins=wk.get_allowed_origins(),
        rate_limit=wk.rate_limit,
        monthly_query_cap=wk.monthly_query_cap,
        expires_at=wk.expires_at,
        created_at=wk.created_at,
    )


@router.get(
    "/knowledge-bases/{kb_id}/widget-keys",
    response_model=List[WidgetKeyResponse],
)
@router.get(
    "/kbs/{kb_id}/widget-keys",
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
    return [_to_key_response(wk, kb_name=kb.display_name) for wk in keys]


@router.patch("/widget-keys/{key_id}", response_model=WidgetKeyResponse)
async def update_widget_key_endpoint(
    key_id: str,
    request: Request,
    body: UpdateWidgetKeyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update label, allowed origins, rate limit, monthly cap, or expiry on an owned widget key."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    wk = _get_owned_key_or_404(key_id, current_user, db)
    fields_set = body.model_fields_set
    update_cap = "monthly_query_cap" in fields_set
    effective_cap = body.monthly_query_cap if "monthly_query_cap" in fields_set else wk.monthly_query_cap
    wk = crud.update_widget_key(
        db,
        wk,
        label=body.label,
        allowed_origins=body.allowed_origins,
        update_origins="allowed_origins" in fields_set,
        rate_limit=body.rate_limit,
        monthly_query_cap=effective_cap,
        update_monthly_cap=update_cap,
        expires_at=body.expires_at,
        update_expiry="expires_at" in fields_set,
    )
    crud.write_audit(
        db,
        "KEY_UPDATE",
        user_id=current_user.id,
        kb_id=wk.kb_id,
        widget_key_id=wk.id,
        ip_addr=get_client_ip(request),
        extra={"key_id": wk.id},
    )
    return _to_key_response(wk)


@router.post("/widget-keys/{key_id}/rotate", response_model=WidgetKeyCreatedResponse, status_code=201)
async def rotate_widget_key_endpoint(
    key_id: str,
    request: Request,
    body: RotateWidgetKeyRequest = RotateWidgetKeyRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Rotate a widget key: issues a new raw key with the same KB, environment, and settings,
    while keeping the old key valid for the configured grace period.
    """
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    old_wk = _get_owned_key_or_404(key_id, current_user, db)
    env = "live" if old_wk.environment == "live" else "test"
    raw_key, key_prefix, hashed_key = generate_widget_key(environment=env)
    _, new_wk = crud.rotate_widget_key(
        db, old_wk, key_prefix, hashed_key, grace_hours=body.grace_hours
    )

    crud.write_audit(
        db,
        "KEY_ROTATE",
        user_id=current_user.id,
        kb_id=new_wk.kb_id,
        widget_key_id=new_wk.id,
        ip_addr=get_client_ip(request),
        extra={"old_key_id": old_wk.id, "new_key_id": new_wk.id, "grace_hours": body.grace_hours},
    )

    return WidgetKeyCreatedResponse(
        id=new_wk.id,
        kb_id=new_wk.kb_id,
        environment=env,
        key_prefix=new_wk.key_prefix,
        raw_key=raw_key,
        label=new_wk.label,
        scopes=new_wk.get_scopes(),
        allowed_origins=new_wk.get_allowed_origins(),
        rate_limit=new_wk.rate_limit,
        monthly_query_cap=new_wk.monthly_query_cap,
        expires_at=new_wk.expires_at,
        created_at=new_wk.created_at,
    )


@router.post(
    "/knowledge-bases/{kb_id}/widget-keys/{key_id}/revoke",
    status_code=204,
)
@router.post(
    "/kbs/{kb_id}/widget-keys/{key_id}/revoke",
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
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    wk = crud.revoke_widget_key(db, key_id, kb.id)
    if not wk:
        raise HTTPException(status_code=404, detail="Widget key not found.")
    crud.write_audit(
        db,
        "KEY_REVOKE",
        user_id=current_user.id,
        kb_id=kb.id,
        widget_key_id=key_id,
        ip_addr=get_client_ip(request),
        extra={"key_id": key_id},
    )


@router.post("/widget-keys/{key_id}/revoke", status_code=204)
async def revoke_widget_key_direct(
    key_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke an owned widget key by key_id."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    wk = _get_owned_key_or_404(key_id, current_user, db)
    crud.revoke_widget_key(db, wk.id, wk.kb_id)
    crud.write_audit(
        db,
        "KEY_REVOKE",
        user_id=current_user.id,
        kb_id=wk.kb_id,
        widget_key_id=wk.id,
        ip_addr=get_client_ip(request),
        extra={"key_id": wk.id},
    )


@router.delete("/widget-keys/{key_id}", status_code=204)
async def delete_widget_key_endpoint(
    key_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Permanently delete an owned widget key."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    wk = _get_owned_key_or_404(key_id, current_user, db)
    kb_id = wk.kb_id
    crud.delete_widget_key(db, wk)
    crud.write_audit(
        db,
        "KEY_DELETE",
        user_id=current_user.id,
        kb_id=kb_id,
        widget_key_id=key_id,
        ip_addr=get_client_ip(request),
        extra={"key_id": key_id},
    )


@router.get("/widget/config", response_model=WidgetConfigResponse)
async def get_widget_config(
    request: Request,
    x_widget_key: Optional[str] = Header(None, alias="X-Widget-Key"),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    kb_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Public widget configuration endpoint.
    Validates widget key and Origin against allowed_origins, enforces KB/environment binding,
    and returns readiness + environment-driven URLs.
    """
    raw_key = x_widget_key or x_api_key
    if not raw_key:
        raise HTTPException(status_code=401, detail="Provide 'X-Widget-Key: <key>'.")

    wk = resolve_widget_key(raw_key, request, db, enforce_rate_limit=False)
    if kb_id and kb_id != wk.kb_id:
        raise HTTPException(status_code=403, detail="Widget key is not valid for this knowledge base.")

    kb: Optional[KnowledgeBase] = crud.get_kb_by_id(db, wk.kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")

    if (wk.environment or "test") != (kb.environment or "test"):
        raise HTTPException(status_code=403, detail="Widget key environment mismatch.")

    metrics = crud.compute_kb_metrics(db, kb)
    origin = str(request.base_url).rstrip("/")
    bot_title = (str(kb.get_pipeline_settings().get("bot_title") or "")).strip() or None
    return WidgetConfigResponse(
        kb_id=kb.id,
        kb_name=kb.display_name,
        bot_title=bot_title,
        environment="live" if kb.environment == "live" else "test",
        state=metrics["state"],
        ready=metrics["indexed_document_count"] > 0,
        api_url=settings.resolve_public_api_url(origin),
        widget_cdn_url=settings.resolve_widget_cdn_url(origin),
    )
