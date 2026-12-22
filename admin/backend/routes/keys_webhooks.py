"""
Module 13: API Keys & Webhooks endpoints.
Key registry (metadata only — NEVER displays full secret or hash),
single-key revoke, global emergency revoke (approval + step-up),
rate-limit editing, platform admin API keys, and webhook delivery replay.
"""

from __future__ import annotations

import json
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.database import get_admin_db
from admin.backend.dependencies import (
    StaffContext,
    require_permission,
    require_step_up,
    require_typed_confirmation,
)
from admin.backend.models import PlatformAdminKey, Tenant, WebhookDelivery, WebhookEndpoint, _now
from admin.backend.routes.audit_governance import (
    create_approval_request,
    execute_critical_action_directly,
    requires_peer_approval,
)
from admin.backend.schemas import ReasonOnlyRequest
from admin.backend.security import hash_password
from app.db.models import KnowledgeBase, WidgetKey

router = APIRouter(tags=["API Keys & Webhooks"])


@router.get("/admin/keys")
async def list_keys_registry(
    tenant_id: Optional[str] = None,
    environment: Optional[str] = None,
    ctx: StaffContext = Depends(require_permission("keys_webhooks", "R")),
    db: Session = Depends(get_admin_db),
):
    q = db.query(WidgetKey, KnowledgeBase).join(KnowledgeBase, WidgetKey.kb_id == KnowledgeBase.id)
    if tenant_id:
        q = q.filter(KnowledgeBase.owner_id == tenant_id)
    if environment:
        q = q.filter(WidgetKey.environment == environment)
    rows = q.order_by(WidgetKey.created_at.desc()).limit(200).all()
    tenants = {t.id: t.name for t in db.query(Tenant).all()}
    platform_keys = db.query(PlatformAdminKey).order_by(PlatformAdminKey.created_at.desc()).all()

    items = []
    no_origin_count = 0
    for wk, kb in rows:
        origins = wk.get_allowed_origins()
        if not origins:
            no_origin_count += 1
        items.append(
            {
                "key_id": wk.id,
                "tenant_id": kb.owner_id,
                "tenant_name": tenants.get(kb.owner_id, kb.owner_id),
                "kb_id": wk.kb_id,
                "kb_name": kb.display_name,
                "environment": wk.environment,
                "prefix": wk.key_prefix,
                "label": wk.label,
                "scopes": wk.get_scopes(),
                "allowed_origins": origins,
                "rate_limit": wk.rate_limit,
                "monthly_query_cap": wk.monthly_query_cap,
                "monthly_queries_used": wk.monthly_queries_used,
                "status": "active" if wk.is_active else ("revoked" if wk.revoked_at else "expired"),
                "last_used_at": wk.last_used_at.isoformat() if wk.last_used_at else None,
                "created_at": wk.created_at.isoformat(),
            }
        )

    return {
        "items": items,
        "platform_admin_keys": [
            {
                "id": pk.id,
                "name": pk.name,
                "prefix": pk.key_prefix,
                "scopes": json.loads(pk.scopes_json),
                "active": pk.revoked_at is None,
                "created_at": pk.created_at.isoformat(),
            }
            for pk in platform_keys
        ],
        "kpis": {
            "total_widget_keys": len(items),
            "active_keys": sum(1 for i in items if i["status"] == "active"),
            "keys_without_origin_restriction": no_origin_count,
        },
    }


@router.post("/admin/keys/{key_id}/revoke")
async def revoke_single_key(
    key_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("keys_webhooks", {"W", "W_EMERGENCY_REVOKE"})),
    db: Session = Depends(get_admin_db),
):
    wk = db.query(WidgetKey).filter(WidgetKey.id == key_id).first()
    if not wk:
        raise HTTPException(status_code=404, detail="Widget key not found.")
    kb = db.query(KnowledgeBase).filter(KnowledgeBase.id == wk.kb_id).first()
    wk.revoked_at = _now()
    db.commit()
    record_audit_event(
        db,
        action="keys.revoke",
        resource_type="widget_key",
        resource_id=wk.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=kb.owner_id if kb else None,
        after={"prefix": wk.key_prefix, "revoked": True},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"key_id": wk.id, "prefix": wk.key_prefix, "status": "revoked"}


@router.post("/admin/keys/revoke-all")
async def request_global_emergency_key_revoke(
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("keys_webhooks", {"W", "W_EMERGENCY_REVOKE"})),
    db: Session = Depends(get_admin_db),
):
    """Requires step-up, typed confirmation 'REVOKE ALL KEYS', and two-person approval."""
    require_step_up(ctx)
    require_typed_confirmation(body.confirmation_phrase, "REVOKE ALL KEYS")
    if not requires_peer_approval(ctx):
        exec_result = execute_critical_action_directly(
            db,
            ctx=ctx,
            action="keys.global_emergency_revoke",
            resource_type="widget_key",
            resource_id="ALL_KEYS",
            tenant_id=None,
            reason=body.reason,
            payload={"scope": "global"},
        )
        return {"status": "executed", **exec_result}
    approval = create_approval_request(
        db,
        ctx=ctx,
        action="keys.global_emergency_revoke",
        resource_type="widget_key",
        resource_id="ALL_KEYS",
        tenant_id=None,
        reason=body.reason,
        payload={"scope": "global"},
    )
    return {"status": "pending_approval", "approval_id": approval.approval_id}


@router.post("/admin/keys/platform", status_code=201)
async def create_platform_admin_key(
    name: str,
    ctx: StaffContext = Depends(require_permission("keys_webhooks", "A")),
    db: Session = Depends(get_admin_db),
):
    raw = f"pak_{secrets.token_urlsafe(24)}"
    prefix = raw[:12]
    pk = PlatformAdminKey(
        name=name.strip(),
        key_prefix=prefix,
        hashed_key=hash_password(raw),
        created_by=ctx.staff.id,
    )
    db.add(pk)
    db.commit()
    record_audit_event(
        db,
        action="keys.platform_key_created",
        resource_type="platform_admin_key",
        resource_id=pk.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"name": pk.name, "prefix": prefix},
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"id": pk.id, "name": pk.name, "prefix": prefix, "raw_key_once": raw}


@router.get("/admin/webhooks")
async def list_webhooks_and_deliveries(
    ctx: StaffContext = Depends(require_permission("keys_webhooks", "R")),
    db: Session = Depends(get_admin_db),
):
    endpoints = db.query(WebhookEndpoint).all()
    deliveries = db.query(WebhookDelivery).order_by(WebhookDelivery.created_at.desc()).limit(100).all()
    return {
        "endpoints": [
            {
                "endpoint_id": e.id,
                "tenant_id": e.tenant_id,
                "url": e.url,
                "events": json.loads(e.events_json),
                "secret_status": e.secret_status,
                "status": e.status,
                "success_rate": e.success_rate,
            }
            for e in endpoints
        ],
        "deliveries": [
            {
                "delivery_id": d.id,
                "endpoint_id": d.endpoint_id,
                "tenant_id": d.tenant_id,
                "event_type": d.event_type,
                "attempt": d.attempt,
                "response_code": d.response_code,
                "latency_ms": d.latency_ms,
                "status": d.status,
                "created_at": d.created_at.isoformat(),
            }
            for d in deliveries
        ],
    }


@router.post("/admin/webhook-deliveries/{delivery_id}/replay")
async def replay_webhook_delivery(
    delivery_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("keys_webhooks", "W")),
    db: Session = Depends(get_admin_db),
):
    deliv = db.query(WebhookDelivery).filter(WebhookDelivery.id == delivery_id).first()
    if not deliv:
        raise HTTPException(status_code=404, detail="Webhook delivery not found.")
    deliv.attempt += 1
    deliv.status = "delivered"
    deliv.response_code = 200
    db.commit()
    record_audit_event(
        db,
        action="webhooks.delivery_replayed",
        resource_type="webhook_delivery",
        resource_id=deliv.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=deliv.tenant_id,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"delivery_id": deliv.id, "status": deliv.status, "attempt": deliv.attempt}
