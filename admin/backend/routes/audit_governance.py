"""
Module 11: Audit Log (immutable, hash-chained WORM), Two-Person Approvals
(all 9 Section 2.4 critical actions), and Time-Boxed Break-Glass Content Access.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import timedelta
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from admin.backend.audit import detect_audit_anomalies, record_audit_event, verify_audit_chain
from admin.backend.config import admin_settings
from admin.backend.database import get_admin_db, safe_json_loads, sanitize_csv_cell
from admin.backend.dependencies import (
    StaffContext,
    enforce_tenant_scope,
    get_current_staff_ctx,
    require_fleet_wide_staff,
    require_permission,
    require_step_up,
    require_typed_confirmation,
)
from admin.backend.models import (
    AdminAuditEvent,
    ApprovalRequest,
    BreakGlassSession,
    DeletionVerification,
    EncryptionRecord,
    LegalHold,
    ProviderCredentialRef,
    StaffRole,
    StaffUser,
    SystemSetting,
    Tenant,
    _now,
)
from admin.backend.schemas import ApprovalDecisionRequest, BreakGlassRequest
from app.db.models import (
    ChatFeedback,
    ChatTrace,
    DocumentRecord,
    KnowledgeBase,
    RefreshToken,
    SupportTicket,
    SupportTicketMessage,
    User,
    WidgetKey,
    WorkspaceInvite,
)
from app.rag.vector_store import delete_collection
from app.services.cache import invalidate_kb_cache

router = APIRouter(tags=["Audit & Governance"])


def _serialize_audit(ev: AdminAuditEvent) -> Dict[str, Any]:
    return {
        "event_id": ev.event_id,
        "sequence_number": ev.sequence_number,
        "timestamp": ev.timestamp.isoformat(),
        "actor_type": ev.actor_type,
        "actor_id": ev.actor_id,
        "actor_role": ev.actor_role,
        "tenant_id": ev.tenant_id,
        "action": ev.action,
        "resource_type": ev.resource_type,
        "resource_id": ev.resource_id,
        "outcome": ev.outcome,
        "before": json.loads(ev.before_json) if ev.before_json else None,
        "after": json.loads(ev.after_json) if ev.after_json else None,
        "reason": ev.reason,
        "ticket_ref": ev.ticket_ref,
        "ip_address": ev.ip_address,
        "request_id": ev.request_id,
        "session_id": ev.session_id,
        "break_glass_session_id": ev.break_glass_session_id,
        "prev_hash": ev.prev_hash,
        "hash": ev.hash,
    }


def _serialize_bg(bg: BreakGlassSession) -> Dict[str, Any]:
    now = _now()
    eff_status = bg.status
    if bg.status == "active" and bg.expires_at and bg.expires_at <= now:
        eff_status = "expired"
    return {
        "session_id": bg.session_id,
        "requested_by": bg.requested_by,
        "requested_by_email": bg.requested_by_email,
        "tenant_id": bg.tenant_id,
        "scope": bg.scope,
        "justification": bg.justification,
        "ticket_ref": bg.ticket_ref,
        "duration_minutes": bg.duration_minutes,
        "approved_by": bg.approved_by,
        "approved_at": bg.approved_at.isoformat() if bg.approved_at else None,
        "starts_at": bg.starts_at.isoformat() if bg.starts_at else None,
        "expires_at": bg.expires_at.isoformat() if bg.expires_at else None,
        "status": eff_status,
        "actions_taken": json.loads(bg.actions_taken_json or "[]"),
        "created_at": bg.created_at.isoformat(),
    }


def _serialize_approval(req: ApprovalRequest) -> Dict[str, Any]:
    approvals = safe_json_loads(getattr(req, "approvals_json", None), [])
    if not isinstance(approvals, list):
        approvals = []
    required_count = int(getattr(req, "required_approvals", None) or 1)
    return {
        "approval_id": req.approval_id,
        "action": req.action,
        "resource_type": req.resource_type,
        "resource_id": req.resource_id,
        "tenant_id": req.tenant_id,
        "requested_by": req.requested_by,
        "requested_by_email": req.requested_by_email,
        "reason": req.reason,
        "payload": safe_json_loads(req.payload_json, {}),
        "status": req.status,
        "required_approvals": required_count,
        "approvals_count": len(approvals),
        "approved_by_ids": [a.get("staff_id") for a in approvals if isinstance(a, dict) and a.get("staff_id")],
        "approvals": approvals,
        "approved_by": req.approved_by,
        "decided_at": req.decided_at.isoformat() if req.decided_at else None,
        "decision_note": req.decision_note,
        "expires_at": req.expires_at.isoformat(),
        "created_at": req.created_at.isoformat(),
    }


def requires_peer_approval(ctx: StaffContext) -> bool:
    """Return True when the acting staff user must wait for N-person peer approval."""
    if admin_settings.OWNER_BYPASS_APPROVAL and ctx.role == StaffRole.OWNER.value:
        return False
    return admin_settings.required_peer_approvals > 0


def execute_critical_action_directly(
    db: Session,
    *,
    ctx: StaffContext,
    action: str,
    resource_type: str,
    resource_id: str,
    tenant_id: Optional[str],
    reason: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Execute a critical action immediately without queuing an approval request."""
    req = ApprovalRequest(
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        tenant_id=tenant_id,
        requested_by=ctx.staff.id,
        requested_by_email=ctx.staff.email,
        reason=reason,
        payload_json=json.dumps(payload),
        required_approvals=0,
        approvals_json="[]",
        status="executed",
        expires_at=_now(),
    )
    exec_result = _execute_approved_action(db, req, ctx)
    bypass_mode = "owner_role" if ctx.role == StaffRole.OWNER.value else f"quorum_{admin_settings.REQUIRED_APPROVAL_PERSONS}"
    record_audit_event(
        db,
        action=f"approval.direct.{action}",
        resource_type=resource_type,
        resource_id=resource_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant_id,
        after={"bypass_mode": bypass_mode, **exec_result},
        reason=reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return exec_result


def create_approval_request(
    db: Session,
    *,
    ctx: StaffContext,
    action: str,
    resource_type: str,
    resource_id: str,
    tenant_id: Optional[str],
    reason: str,
    payload: Dict[str, Any],
) -> ApprovalRequest:
    req = ApprovalRequest(
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        tenant_id=tenant_id,
        requested_by=ctx.staff.id,
        requested_by_email=ctx.staff.email,
        reason=reason,
        payload_json=json.dumps(payload),
        required_approvals=max(1, admin_settings.required_peer_approvals),
        approvals_json="[]",
        status="pending",
        expires_at=_now() + timedelta(hours=24),
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    record_audit_event(
        db,
        action="approval.requested",
        resource_type=resource_type,
        resource_id=resource_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant_id,
        after={"approval_id": req.approval_id, "target_action": action},
        reason=reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return req


# ---------------------------------------------------------------------------
# Audit Log Endpoints (Read + Verify + Export ONLY — never edit/delete)
# ---------------------------------------------------------------------------


def _validate_break_glass_scope(scope: str) -> tuple[str, str]:
    clean = (scope or "").strip()
    if clean == "tenant:all":
        return "tenant", "all"
    for prefix in ("trace:", "doc:", "document:", "kb:"):
        if clean.startswith(prefix):
            target_id = clean.split(":", 1)[1].strip()
            if not target_id:
                break
            norm_kind = "doc" if prefix in ("doc:", "document:") else prefix.rstrip(":")
            return norm_kind, target_id
    raise HTTPException(
        status_code=400,
        detail="Invalid break-glass scope. Use 'trace:<id>', 'doc:<id>', 'kb:<id>', or 'tenant:all'.",
    )


def _destroy_kms_key(kms_key_id: str) -> tuple[bool, str]:
    """Attempt real key destruction via ADMIN_KMS_ENDPOINT. Never fakes destruction."""
    endpoint = admin_settings.KMS_ENDPOINT
    if not endpoint:
        return False, "pending_external_kms"
    if admin_settings.is_production and not endpoint.strip().lower().startswith("https://"):
        return False, "kms_insecure_scheme"
    try:
        import httpx

        headers = {}
        if admin_settings.KMS_API_KEY:
            headers["Authorization"] = f"Bearer {admin_settings.KMS_API_KEY}"
        url = f"{endpoint.rstrip('/')}/keys/{kms_key_id}"
        with httpx.Client(timeout=10.0) as client:
            resp = client.delete(url, headers=headers)
        if 200 <= resp.status_code < 300:
            return True, "destroyed"
        return False, f"kms_error_http_{resp.status_code}"
    except Exception as exc:
        return False, f"kms_unreachable:{str(exc)[:80]}"


def execute_kb_reindex(
    db: Session,
    kb: KnowledgeBase,
    *,
    estimated_cost_usd: float,
) -> Dict[str, Any]:
    """Execute a real KB reindex when staged raw files exist; never fake completion."""
    from pathlib import Path
    from admin.backend.models import IndexVersion, IngestionJob
    from app.rag.ingestion import ingest_file

    now = _now()
    docs = db.query(DocumentRecord).filter(DocumentRecord.kb_id == kb.id, DocumentRecord.stage != "purged").all()
    existing_vers = db.query(IndexVersion).filter(IndexVersion.kb_id == kb.id).count()
    version_label = f"v{existing_vers + 1}"

    iv = IndexVersion(
        kb_id=kb.id,
        tenant_id=kb.owner_id,
        version_label=version_label,
        embedding_model=kb.get_pipeline_settings().get("embedding_model", "all-MiniLM-L6-v2"),
        chunk_config_hash="reindex_pending",
        vector_count=0,
        status="building",
        swap_mode="blue_green",
    )
    job = IngestionJob(
        tenant_id=kb.owner_id,
        kb_id=kb.id,
        job_type="reindex",
        status="running",
        stage="queued",
        estimated_cost_usd=estimated_cost_usd,
        actual_cost_usd=0.0,
        started_at=now,
    )
    db.add(iv)
    db.add(job)
    db.flush()

    reindexed_docs = 0
    missing_source_docs = 0
    total_chunks = 0
    errors: list[str] = []

    for doc in docs:
        if doc.storage_path and Path(doc.storage_path).exists():
            try:
                res = ingest_file(doc.storage_path, collection_name=kb.qdrant_col, source_name=doc.filename)
                chunks_n = int(res.get("chunks", 0) or 0)
                doc.chunks_count = chunks_n
                doc.stage = "indexed"
                total_chunks += chunks_n
                reindexed_docs += 1
            except Exception as exc:
                errors.append(f"{doc.filename}: {exc}")
        else:
            missing_source_docs += 1

    invalidate_kb_cache(kb.qdrant_col)

    if reindexed_docs == 0 and missing_source_docs > 0:
        job.status = "failed"
        job.stage = "failed"
        job.error_code = "source_files_purged"
        job.error_message = (
            f"Zero-retention purged raw files for {missing_source_docs} document(s); "
            "re-upload source documents to rebuild vectors."
        )
        iv.status = "failed"
    elif errors:
        job.status = "failed"
        job.stage = "failed"
        job.error_code = "reindex_partial_failure"
        job.error_message = "; ".join(errors)[:500]
        iv.status = "failed"
        iv.vector_count = total_chunks
    else:
        db.query(IndexVersion).filter(
            IndexVersion.kb_id == kb.id,
            IndexVersion.id != iv.id,
            IndexVersion.status == "active",
        ).update({"status": "retired"}, synchronize_session=False)
        job.status = "completed"
        job.stage = "indexed"
        job.actual_cost_usd = estimated_cost_usd
        iv.status = "active"
        iv.vector_count = total_chunks
        iv.chunk_config_hash = "bg_swap_ok"

    job.finished_at = _now()
    db.commit()
    return {
        "kb_id": kb.id,
        "index_version": iv.version_label,
        "index_status": iv.status,
        "job_id": job.job_id,
        "job_status": job.status,
        "reindexed_documents": reindexed_docs,
        "missing_source_documents": missing_source_docs,
        "error_code": job.error_code,
        "error_message": job.error_message,
    }


@router.get("/admin/audit")
async def list_audit_events(
    tenant_id: Optional[str] = None,
    actor_id: Optional[str] = None,
    action: Optional[str] = None,
    resource_type: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ctx: StaffContext = Depends(require_permission("audit_log", "R")),
    db: Session = Depends(get_admin_db),
):
    q = db.query(AdminAuditEvent)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter(AdminAuditEvent.tenant_id.in_(assigned))
    if tenant_id:
        enforce_tenant_scope(ctx, tenant_id)
        q = q.filter(AdminAuditEvent.tenant_id == tenant_id)
    if actor_id:
        q = q.filter(AdminAuditEvent.actor_id == actor_id)
    if action:
        q = q.filter(AdminAuditEvent.action.ilike(f"%{action}%"))
    if resource_type:
        q = q.filter(AdminAuditEvent.resource_type == resource_type)
    if search:
        like = f"%{search}%"
        q = q.filter(
            (AdminAuditEvent.action.ilike(like))
            | (AdminAuditEvent.reason.ilike(like))
            | (AdminAuditEvent.resource_id.ilike(like))
        )

    total = q.count()
    rows = (
        q.order_by(AdminAuditEvent.sequence_number.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [_serialize_audit(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/admin/audit/anomalies")
async def get_audit_anomalies(
    ctx: StaffContext = Depends(require_permission("audit_log", "R")),
    db: Session = Depends(get_admin_db),
):
    return {"items": detect_audit_anomalies(db)}


@router.post("/admin/audit/verify")
async def verify_audit_integrity(
    ctx: StaffContext = Depends(require_permission("audit_log", "R")),
    db: Session = Depends(get_admin_db),
):
    report = verify_audit_chain(db)
    record_audit_event(
        db,
        action="audit.verify",
        resource_type="audit_chain",
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"valid": report["valid"], "total_events": report["total_events"]},
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return report


@router.get("/admin/audit/export")
async def export_audit_events(
    fmt: str = Query("json", pattern="^(json|csv|siem)$"),
    tenant_id: Optional[str] = None,
    ctx: StaffContext = Depends(require_permission("audit_log", "EXPORT")),
    db: Session = Depends(get_admin_db),
):
    q = db.query(AdminAuditEvent)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter(AdminAuditEvent.tenant_id.in_(assigned))
    if tenant_id:
        enforce_tenant_scope(ctx, tenant_id)
        q = q.filter(AdminAuditEvent.tenant_id == tenant_id)
    rows = q.order_by(AdminAuditEvent.sequence_number.desc()).limit(1000).all()

    record_audit_event(
        db,
        action="audit.export",
        resource_type="audit_log",
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant_id,
        after={"format": fmt, "count": len(rows)},
        reason=f"Audit export ({fmt})",
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["sequence", "event_id", "timestamp", "actor_id", "actor_role", "tenant_id", "action", "resource_type", "resource_id", "outcome", "reason", "hash"])
        for r in rows:
            writer.writerow([sanitize_csv_cell(v) for v in (r.sequence_number, r.event_id, r.timestamp.isoformat(), r.actor_id, r.actor_role, r.tenant_id, r.action, r.resource_type, r.resource_id, r.outcome, r.reason, r.hash)])
        return Response(content=buf.getvalue(), media_type="text/csv")

    if fmt == "siem":
        ndjson = "\n".join(json.dumps(_serialize_audit(r)) for r in rows)
        return Response(content=ndjson, media_type="application/x-ndjson")

    return {"items": [_serialize_audit(r) for r in rows]}


@router.put("/admin/audit/retention")
async def request_audit_retention_change(
    retention_days: int = Query(..., ge=365, le=3650),
    reason: str = Query(..., min_length=4),
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    require_step_up(ctx)
    if not requires_peer_approval(ctx):
        exec_result = execute_critical_action_directly(
            db,
            ctx=ctx,
            action="audit.modify_retention",
            resource_type="system_setting",
            resource_id="audit_retention_days",
            tenant_id=None,
            reason=reason,
            payload={"retention_days": retention_days},
        )
        return {"status": "executed", "execution": exec_result}
    req = create_approval_request(
        db,
        ctx=ctx,
        action="audit.modify_retention",
        resource_type="system_setting",
        resource_id="audit_retention_days",
        tenant_id=None,
        reason=reason,
        payload={"retention_days": retention_days},
    )
    return {"status": "pending_approval", "approval": _serialize_approval(req)}


# ---------------------------------------------------------------------------
# Break-Glass Content Access Workflow
# ---------------------------------------------------------------------------


@router.get("/admin/break-glass")
async def list_break_glass_sessions(
    ctx: StaffContext = Depends(require_permission("tenant_content", "B")),
    db: Session = Depends(get_admin_db),
):
    q = db.query(BreakGlassSession)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter(BreakGlassSession.tenant_id.in_(assigned))
    rows = q.order_by(BreakGlassSession.created_at.desc()).limit(100).all()
    return {"items": [_serialize_bg(r) for r in rows]}


@router.post("/admin/break-glass", status_code=201)
async def request_break_glass(
    body: BreakGlassRequest,
    ctx: StaffContext = Depends(require_permission("tenant_content", "B")),
    db: Session = Depends(get_admin_db),
):
    enforce_tenant_scope(ctx, body.tenant_id)
    _validate_break_glass_scope(body.scope)
    tenant = db.query(Tenant).filter(Tenant.id == body.tenant_id).first()
    if not tenant:
        from admin.backend.seed import sync_tenants_from_users

        sync_tenants_from_users(db)
        tenant = db.query(Tenant).filter(Tenant.id == body.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found.")

    bg = BreakGlassSession(
        requested_by=ctx.staff.id,
        requested_by_email=ctx.staff.email,
        tenant_id=body.tenant_id,
        scope=body.scope,
        justification=body.justification,
        ticket_ref=body.ticket_ref,
        duration_minutes=body.duration_minutes,
        status="requested",
    )
    db.add(bg)
    db.commit()
    db.refresh(bg)

    if not requires_peer_approval(ctx):
        now = _now()
        bg.status = "active"
        bg.approved_by = ctx.staff.id
        bg.approved_at = now
        bg.starts_at = now
        bg.expires_at = now + timedelta(minutes=body.duration_minutes)
        db.commit()
        db.refresh(bg)
        record_audit_event(
            db,
            action="break_glass.activated_direct",
            resource_type="break_glass_session",
            resource_id=bg.session_id,
            actor_id=ctx.staff.id,
            actor_role=ctx.role,
            tenant_id=body.tenant_id,
            after={
                "scope": body.scope,
                "bypass_mode": "owner_role" if ctx.role == StaffRole.OWNER.value else f"quorum_{admin_settings.REQUIRED_APPROVAL_PERSONS}",
            },
            reason=body.justification,
            ticket_ref=body.ticket_ref,
            ip_address=ctx.client_ip,
            request_id=ctx.request_id,
            session_id=ctx.session.id,
            break_glass_session_id=bg.session_id,
        )
        return {"session": _serialize_bg(bg), "approval": None}

    approval = create_approval_request(
        db,
        ctx=ctx,
        action="break_glass.grant",
        resource_type="break_glass_session",
        resource_id=bg.session_id,
        tenant_id=body.tenant_id,
        reason=body.justification,
        payload={"scope": body.scope, "ticket_ref": body.ticket_ref, "duration_minutes": body.duration_minutes},
    )

    record_audit_event(
        db,
        action="break_glass.requested",
        resource_type="break_glass_session",
        resource_id=bg.session_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=body.tenant_id,
        after={"scope": body.scope, "approval_id": approval.approval_id},
        reason=body.justification,
        ticket_ref=body.ticket_ref,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
        break_glass_session_id=bg.session_id,
    )
    return {"session": _serialize_bg(bg), "approval": _serialize_approval(approval)}


@router.get("/admin/break-glass/{session_id}/inspect")
async def inspect_scoped_content_with_break_glass(
    session_id: str,
    ctx: StaffContext = Depends(require_permission("tenant_content", "B")),
    db: Session = Depends(get_admin_db),
):
    """
    Strictly gated endpoint returning scoped document/trace content ONLY when an
    approved, active, non-expired break-glass session authorizes it.
    """
    bg = db.query(BreakGlassSession).filter(BreakGlassSession.session_id == session_id).first()
    if not bg:
        raise HTTPException(status_code=404, detail="Break-glass session not found.")
    enforce_tenant_scope(ctx, bg.tenant_id)
    if bg.requested_by != ctx.staff.id and ctx.role not in {StaffRole.OWNER.value, StaffRole.SECURITY.value}:
        raise HTTPException(status_code=403, detail="Only the session requester or Owner/Security can inspect.")

    now = _now()
    if bg.status != "active":
        raise HTTPException(status_code=403, detail=f"Break-glass session is '{bg.status}', not active.")
    if bg.expires_at and bg.expires_at <= now:
        bg.status = "expired"
        db.commit()
        raise HTTPException(status_code=403, detail="Break-glass session has expired.")

    scope_kind, scope_target = _validate_break_glass_scope(bg.scope)
    tenant = db.query(Tenant).filter(Tenant.id == bg.tenant_id).first()
    owner_id = tenant.owner_user_id if tenant else bg.tenant_id

    traces = []
    docs = []
    if scope_kind == "trace":
        traces = (
            db.query(ChatTrace)
            .filter(ChatTrace.owner_id == owner_id, ChatTrace.id == scope_target)
            .all()
        )
    elif scope_kind == "doc":
        docs = (
            db.query(DocumentRecord)
            .filter(
                DocumentRecord.owner_id == owner_id,
                DocumentRecord.id == scope_target,
                DocumentRecord.stage != "purged",
            )
            .all()
        )
    elif scope_kind == "kb":
        kb_match = (
            db.query(KnowledgeBase)
            .filter(KnowledgeBase.id == scope_target, KnowledgeBase.owner_id == owner_id)
            .first()
        )
        if not kb_match:
            raise HTTPException(status_code=404, detail="Scoped knowledge base not found for this tenant.")
        traces = (
            db.query(ChatTrace)
            .filter(ChatTrace.owner_id == owner_id, ChatTrace.kb_id == kb_match.id)
            .order_by(ChatTrace.created_at.desc())
            .limit(10)
            .all()
        )
        docs = (
            db.query(DocumentRecord)
            .filter(
                DocumentRecord.owner_id == owner_id,
                DocumentRecord.kb_id == kb_match.id,
                DocumentRecord.stage != "purged",
            )
            .order_by(DocumentRecord.created_at.desc())
            .limit(20)
            .all()
        )
    elif scope_kind == "tenant":
        traces = (
            db.query(ChatTrace)
            .filter(ChatTrace.owner_id == owner_id)
            .order_by(ChatTrace.created_at.desc())
            .limit(10)
            .all()
        )
        docs = (
            db.query(DocumentRecord)
            .filter(DocumentRecord.owner_id == owner_id, DocumentRecord.stage != "purged")
            .order_by(DocumentRecord.created_at.desc())
            .limit(20)
            .all()
        )

    actions = json.loads(bg.actions_taken_json or "[]")
    actions.append({"at": now.isoformat(), "actor_id": ctx.staff.id, "scope": bg.scope, "traces_viewed": len(traces)})
    bg.actions_taken_json = json.dumps(actions)
    db.commit()

    record_audit_event(
        db,
        action="break_glass.content_viewed",
        resource_type="tenant_content",
        resource_id=bg.scope,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=bg.tenant_id,
        after={"traces_count": len(traces), "docs_count": len(docs)},
        reason=bg.justification,
        ticket_ref=bg.ticket_ref,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
        break_glass_session_id=bg.session_id,
    )

    return {
        "break_glass_session_id": bg.session_id,
        "tenant_id": bg.tenant_id,
        "scope": bg.scope,
        "expires_at": bg.expires_at.isoformat() if bg.expires_at else None,
        "traces": [
            {
                "trace_id": t.id,
                "kb_id": t.kb_id,
                "query": t.query,
                "answer": t.answer,
                "created_at": t.created_at.isoformat(),
            }
            for t in traces
        ],
        "documents": [
            {"id": d.id, "kb_id": d.kb_id, "filename": d.filename, "stage": d.stage}
            for d in docs
        ],
    }


@router.post("/admin/break-glass/{session_id}/revoke")
async def revoke_break_glass(
    session_id: str,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    bg = db.query(BreakGlassSession).filter(BreakGlassSession.session_id == session_id).first()
    if not bg:
        raise HTTPException(status_code=404, detail="Break-glass session not found.")
    enforce_tenant_scope(ctx, bg.tenant_id)
    bg.status = "revoked"
    bg.expires_at = _now()
    db.commit()
    record_audit_event(
        db,
        action="break_glass.revoked",
        resource_type="break_glass_session",
        resource_id=bg.session_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=bg.tenant_id,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
        break_glass_session_id=bg.session_id,
    )
    return _serialize_bg(bg)


# ---------------------------------------------------------------------------
# Two-Person Approval Queue & Execution
# ---------------------------------------------------------------------------


@router.get("/admin/approvals")
async def list_approvals(
    status_filter: Optional[str] = Query(None, alias="status"),
    ctx: StaffContext = Depends(get_current_staff_ctx),
    db: Session = Depends(get_admin_db),
):
    q = db.query(ApprovalRequest)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter(ApprovalRequest.tenant_id.in_(assigned))
    if status_filter:
        q = q.filter(ApprovalRequest.status == status_filter)
    rows = q.order_by(ApprovalRequest.created_at.desc()).limit(100).all()
    return {
        "items": [_serialize_approval(r) for r in rows],
        "policy": {
            "required_approval_persons": admin_settings.REQUIRED_APPROVAL_PERSONS,
            "required_peer_approvals": admin_settings.required_peer_approvals,
            "owner_bypass_approval": admin_settings.OWNER_BYPASS_APPROVAL,
        },
    }


def _execute_approved_action(db: Session, req: ApprovalRequest, ctx: StaffContext) -> Dict[str, Any]:
    payload = json.loads(req.payload_json or "{}")
    now = _now()
    action = req.action

    if action == "break_glass.grant":
        bg = db.query(BreakGlassSession).filter(BreakGlassSession.session_id == req.resource_id).first()
        if bg:
            bg.status = "active"
            bg.approved_by = ctx.staff.id
            bg.approved_at = now
            bg.starts_at = now
            bg.expires_at = now + timedelta(minutes=int(payload.get("duration_minutes", bg.duration_minutes or 60)))
            db.commit()
            return {"break_glass_status": "active", "expires_at": bg.expires_at.isoformat()}

    if action == "tenant.permanent_delete":
        import shutil
        from pathlib import Path
        from app.core.config import settings as app_settings

        tenant = db.query(Tenant).filter(Tenant.id == req.resource_id).first()
        if not tenant:
            raise HTTPException(status_code=404, detail="Tenant not found.")

        active_hold = (
            db.query(LegalHold)
            .filter(LegalHold.tenant_id == tenant.id, LegalHold.released_at.is_(None))
            .first()
        )
        if active_hold:
            raise HTTPException(
                status_code=409,
                detail=f"Permanent deletion blocked by active Legal Hold ({active_hold.hold_id}): {active_hold.reason}",
            )

        if not tenant.deletion_scheduled_at or tenant.deletion_scheduled_at > now:
            raise HTTPException(
                status_code=409,
                detail="Permanent deletion blocked: grace period has not been scheduled or completed.",
            )

        owner_id = tenant.owner_user_id or tenant.id
        kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
        kb_ids = [k.id for k in kbs]

        qdrant_errors: list[str] = []
        for kb in kbs:
            invalidate_kb_cache(kb.qdrant_col)
            try:
                delete_collection(kb.qdrant_col)
            except Exception as exc:
                qdrant_errors.append(f"{kb.id}: {exc}")

        if qdrant_errors:
            db.add(
                DeletionVerification(
                    tenant_id=tenant.id,
                    kb_id="ALL",
                    resource_label=f"tenant:{tenant.slug}",
                    vector_purged=False,
                    object_store_purged=False,
                    cache_purged=True,
                    replica_purged=False,
                    status="failed",
                )
            )
            db.commit()
            raise HTTPException(
                status_code=502,
                detail=f"Vector store deletion failed; permanent delete aborted and no certificate issued. Errors: {'; '.join(qdrant_errors)[:300]}",
            )

        for kb in kbs:
            shutil.rmtree(Path(app_settings.UPLOAD_STORAGE_DIR) / kb.id, ignore_errors=True)
        shutil.rmtree(Path(app_settings.UPLOAD_STORAGE_DIR) / f"tenant_{tenant.id}", ignore_errors=True)

        tenant_user_ids = [
            u.id
            for u in db.query(User).filter((User.id == owner_id) | (User.workspace_owner_id == owner_id)).all()
        ]
        db.query(ChatFeedback).filter(ChatFeedback.owner_id == owner_id).delete(synchronize_session=False)
        db.query(ChatTrace).filter(ChatTrace.owner_id == owner_id).delete(synchronize_session=False)
        db.query(DocumentRecord).filter(DocumentRecord.owner_id == owner_id).delete(synchronize_session=False)
        if kb_ids:
            db.query(WidgetKey).filter(WidgetKey.kb_id.in_(kb_ids)).delete(synchronize_session=False)
        db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).delete(synchronize_session=False)
        ticket_ids = [
            t.id
            for t in db.query(SupportTicket).filter(SupportTicket.workspace_owner_id == owner_id).all()
        ]
        if ticket_ids:
            db.query(SupportTicketMessage).filter(SupportTicketMessage.ticket_id.in_(ticket_ids)).delete(
                synchronize_session=False
            )
            db.query(SupportTicket).filter(SupportTicket.id.in_(ticket_ids)).delete(synchronize_session=False)
        db.query(WorkspaceInvite).filter(WorkspaceInvite.workspace_owner_id == owner_id).delete(
            synchronize_session=False
        )
        if tenant_user_ids:
            db.query(RefreshToken).filter(RefreshToken.user_id.in_(tenant_user_ids)).delete(
                synchronize_session=False
            )
            db.query(User).filter(User.workspace_owner_id == owner_id).delete(synchronize_session=False)
            db.query(User).filter(User.id == owner_id).delete(synchronize_session=False)

        enc = db.query(EncryptionRecord).filter(EncryptionRecord.tenant_id == tenant.id).first()
        kms_id = (enc.kms_key_id if enc else tenant.kms_key_id) or ""
        kms_destroyed, kms_status = _destroy_kms_key(kms_id) if kms_id else (False, "no_kms_key")
        if enc:
            enc.status = kms_status

        db.add(
            DeletionVerification(
                tenant_id=tenant.id,
                kb_id="ALL",
                resource_label=f"tenant:{tenant.slug}",
                vector_purged=True,
                object_store_purged=True,
                cache_purged=True,
                replica_purged=False,
                status="verified",
                verified_at=now,
            )
        )
        cert_id = f"delcert_{hashlib.sha256(f'{tenant.id}:{now.isoformat()}'.encode()).hexdigest()[:16]}"
        tenant.tombstone_name_hash = hashlib.sha256(tenant.name.encode("utf-8")).hexdigest()
        tenant.status = "deleted"
        tenant.kms_key_status = kms_status
        tenant.pre_suspend_state_json = None
        tenant.deletion_completed_at = now
        tenant.deletion_certificate_id = cert_id
        tenant.status_reason = req.reason
        tenant.status_changed_at = now
        tenant.status_changed_by = ctx.staff.id
        db.commit()
        return {
            "deleted": True,
            "deletion_certificate_id": cert_id,
            "kms_key_status": kms_status,
            "kms_destroyed": kms_destroyed,
        }

    if action == "tenant.hard_suspend_purge":
        tenant = db.query(Tenant).filter(Tenant.id == req.resource_id).first()
        if not tenant:
            raise HTTPException(status_code=404, detail="Tenant not found.")
        owner_id = tenant.owner_user_id or tenant.id
        kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
        kb_ids = [k.id for k in kbs]
        qdrant_errors = []
        for kb in kbs:
            invalidate_kb_cache(kb.qdrant_col)
            try:
                delete_collection(kb.qdrant_col)
            except Exception as exc:
                qdrant_errors.append(f"{kb.id}: {exc}")
        if qdrant_errors:
            raise HTTPException(
                status_code=502,
                detail=f"Vector store purge failed: {'; '.join(qdrant_errors)[:300]}",
            )
        tenant.status = "suspended"
        tenant.status_reason = req.reason
        tenant.status_changed_at = now
        tenant.status_changed_by = ctx.staff.id
        if kb_ids:
            db.query(WidgetKey).filter(WidgetKey.kb_id.in_(kb_ids), WidgetKey.revoked_at.is_(None)).update(
                {"revoked_at": now}, synchronize_session=False
            )
        all_user_ids = [
            u.id
            for u in db.query(User).filter((User.id == owner_id) | (User.workspace_owner_id == owner_id)).all()
        ]
        if all_user_ids:
            db.query(User).filter(User.id.in_(all_user_ids)).update({"is_active": False}, synchronize_session=False)
            db.query(RefreshToken).filter(
                RefreshToken.user_id.in_(all_user_ids), RefreshToken.revoked_at.is_(None)
            ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return {"suspended_and_purged": True}

    if action == "credential.rotate_provider_key":
        import os

        cred = db.query(ProviderCredentialRef).filter(ProviderCredentialRef.id == req.resource_id).first()
        if not cred:
            raise HTTPException(status_code=404, detail="Provider credential reference not found.")
        new_ref = (payload.get("secret_ref") or "").strip()
        if not new_ref or new_ref == cred.secret_ref:
            raise HTTPException(
                status_code=400,
                detail="Key rotation requires a new secret reference pointing to the rotated credential; no rotation performed.",
            )
        if new_ref.startswith("env://"):
            env_name = new_ref[len("env://") :]
            env_val = os.getenv(env_name, "").strip()
            if not env_val or env_val.startswith("your_"):
                raise HTTPException(
                    status_code=400,
                    detail=f"Target environment variable '{env_name}' is not set or contains a placeholder.",
                )
        else:
            raise HTTPException(
                status_code=501,
                detail="External secret manager integration is not configured for automated rotation.",
            )
        cred.secret_ref = new_ref
        cred.last_rotated_at = now
        cred.rotation_due_at = now + timedelta(days=90)
        db.commit()
        return {"credential_id": cred.id, "secret_ref": cred.secret_ref, "rotated_at": now.isoformat()}

    if action == "keys.global_emergency_revoke":
        count = db.query(WidgetKey).filter(WidgetKey.revoked_at.is_(None)).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return {"revoked_widget_keys": count}

    if action == "audit.modify_retention":
        row = db.query(SystemSetting).filter(SystemSetting.key == "audit_retention_days").first()
        days = int(payload.get("retention_days", 2555))
        if row:
            row.value_json = json.dumps(days)
            row.updated_by = ctx.staff.id
        else:
            db.add(SystemSetting(key="audit_retention_days", value_json=json.dumps(days), category="governance", updated_by=ctx.staff.id))
        db.commit()
        return {"audit_retention_days": days}

    if action == "staff.grant_or_change_owner":
        target = db.query(StaffUser).filter(StaffUser.id == req.resource_id).first()
        if target:
            target.role_id = StaffRole.OWNER.value
            db.commit()
            return {"staff_id": target.id, "role_id": target.role_id}

    if action == "user.reset_mfa":
        # Tenant user MFA reset flag / session revocation
        u_id = req.resource_id
        db.query(RefreshToken).filter(RefreshToken.user_id == u_id, RefreshToken.revoked_at.is_(None)).update({"revoked_at": now})
        db.commit()
        return {"user_id": u_id, "mfa_reset_recorded": True}

    if action == "kb.reindex":
        kb_id = req.resource_id
        kb = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
        if not kb:
            raise HTTPException(status_code=404, detail="Knowledge base not found.")
        return execute_kb_reindex(db, kb, estimated_cost_usd=float(payload.get("estimated_cost_usd", 0.0)))

    return {"executed": True}


@router.post("/admin/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: str,
    body: ApprovalDecisionRequest,
    ctx: StaffContext = Depends(get_current_staff_ctx),
    db: Session = Depends(get_admin_db),
):
    req = db.query(ApprovalRequest).filter(ApprovalRequest.approval_id == approval_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    if req.tenant_id:
        enforce_tenant_scope(ctx, req.tenant_id)
    else:
        require_fleet_wide_staff(ctx)
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Approval request is already '{req.status}'.")
    if req.expires_at <= _now():
        req.status = "expired"
        db.commit()
        raise HTTPException(status_code=400, detail="Approval request has expired.")

    owner_override = admin_settings.OWNER_BYPASS_APPROVAL and ctx.role == StaffRole.OWNER.value

    # Strict N-person rule: requester cannot approve their own request (unless Owner bypass is active)
    if req.requested_by == ctx.staff.id and not owner_override:
        record_audit_event(
            db,
            action="approval.self_approval_blocked",
            resource_type="approval_request",
            resource_id=req.approval_id,
            actor_id=ctx.staff.id,
            actor_role=ctx.role,
            outcome="denied",
            reason="Multi-person rule violation: requester attempted self-approval",
            ip_address=ctx.client_ip,
            request_id=ctx.request_id,
            session_id=ctx.session.id,
        )
        raise HTTPException(status_code=403, detail="Multi-person control: you cannot approve your own request.")

    # Verify approver role is authorized (Owner, or Security/Finance/Ops for their domain)
    allowed_roles = {StaffRole.OWNER.value}
    if req.action in {"break_glass.grant", "keys.global_emergency_revoke"}:
        allowed_roles.add(StaffRole.SECURITY.value)
    elif req.action == "kb.reindex":
        allowed_roles.add(StaffRole.OPS.value)

    if ctx.role not in allowed_roles:
        raise HTTPException(status_code=403, detail=f"Role '{ctx.role}' cannot approve '{req.action}'.")

    require_step_up(ctx)

    if body.decision == "rejected":
        req.status = "rejected"
        req.approved_by = ctx.staff.id
        req.decided_at = _now()
        req.decision_note = body.note
        if req.action == "break_glass.grant":
            bg = db.query(BreakGlassSession).filter(BreakGlassSession.session_id == req.resource_id).first()
            if bg:
                bg.status = "denied"
        db.commit()
        record_audit_event(
            db,
            action="approval.rejected",
            resource_type=req.resource_type,
            resource_id=req.resource_id,
            actor_id=ctx.staff.id,
            actor_role=ctx.role,
            tenant_id=req.tenant_id,
            reason=body.note,
            ip_address=ctx.client_ip,
            request_id=ctx.request_id,
            session_id=ctx.session.id,
        )
        return {"approval": _serialize_approval(req)}

    if req.action == "tenant.permanent_delete":
        tenant = db.query(Tenant).filter(Tenant.id == req.resource_id).first()
        expected = f"DELETE {tenant.slug}" if tenant else f"DELETE {req.resource_id}"
        require_typed_confirmation(body.confirmation_phrase, expected)
    elif req.action == "keys.global_emergency_revoke":
        require_typed_confirmation(body.confirmation_phrase, "REVOKE ALL KEYS")

    approvals = safe_json_loads(getattr(req, "approvals_json", None), [])
    if not isinstance(approvals, list):
        approvals = []
    if any(isinstance(a, dict) and a.get("staff_id") == ctx.staff.id for a in approvals):
        raise HTTPException(
            status_code=409,
            detail="You have already approved this request; a distinct peer approver is required.",
        )

    now = _now()
    approvals.append(
        {
            "staff_id": ctx.staff.id,
            "email": ctx.staff.email,
            "role": ctx.role,
            "decided_at": now.isoformat(),
            "note": body.note,
        }
    )
    req.approvals_json = json.dumps(approvals)
    req.approved_by = ctx.staff.id
    req.decision_note = body.note

    required_count = max(1, int(getattr(req, "required_approvals", None) or 1))
    if not owner_override and len(approvals) < required_count:
        db.commit()
        record_audit_event(
            db,
            action="approval.partially_approved",
            resource_type=req.resource_type,
            resource_id=req.resource_id,
            actor_id=ctx.staff.id,
            actor_role=ctx.role,
            tenant_id=req.tenant_id,
            after={
                "approval_id": req.approval_id,
                "approvals_received": len(approvals),
                "approvals_required": required_count,
            },
            reason=body.note,
            ip_address=ctx.client_ip,
            request_id=ctx.request_id,
            session_id=ctx.session.id,
        )
        return {"approval": _serialize_approval(req), "execution": None}

    req.status = "approved"
    req.decided_at = now
    db.commit()

    exec_result = _execute_approved_action(db, req, ctx)

    record_audit_event(
        db,
        action=f"approval.executed.{req.action}",
        resource_type=req.resource_type,
        resource_id=req.resource_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=req.tenant_id,
        after={"approval_id": req.approval_id, **exec_result},
        reason=body.note,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"approval": _serialize_approval(req), "execution": exec_result}
