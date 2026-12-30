"""
Module 2: Tenant Management endpoints.
Supports server-side pagination/filtering, 7-tab tenant detail, provisioning tracker
with step retries, soft/hard suspend, reactivate, grace-period deletion &
two-person crypto-shredding, emergency kill switch, export, and config cloning.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import secrets
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.config import admin_settings
from admin.backend.database import get_admin_db, iso_or_none, safe_json_loads, sanitize_csv_cell
from admin.backend.dependencies import (
    StaffContext,
    enforce_tenant_scope,
    require_permission,
    require_reason,
    require_step_up,
    require_typed_confirmation,
)
from admin.backend.models import (
    AdminAuditEvent,
    AdminJob,
    ComplianceFlag,
    CostEvent,
    EncryptionRecord,
    IsolationTestRun,
    LegalHold,
    PiiPolicy,
    Tenant,
    TenantBudget,
    TenantNote,
    TenantPipelineConfig,
    TenantProvisioningStep,
    TenantStatusHistory,
    UsageRollup,
    _now,
)
from admin.backend.routes.audit_governance import (
    create_approval_request,
    execute_critical_action_directly,
    requires_peer_approval,
)
from admin.backend.schemas import (
    CreateTenantRequest,
    ReasonOnlyRequest,
    TenantCloneConfigRequest,
    TenantNoteRequest,
    TenantStatusActionRequest,
    TenantUpdateMetaRequest,
)
from admin.backend.security import has_permission, hash_password
from admin.backend.seed import _PROVISIONING_TEMPLATE_STEPS, _slugify, sync_tenants_from_users
from app.db.models import (
    ChatTrace,
    DocumentRecord,
    KnowledgeBase,
    RefreshToken,
    User,
    UserRole,
    WidgetKey,
)

router = APIRouter(prefix="/admin/tenants", tags=["Tenants"])


def _get_tenant_or_404(db: Session, tenant_id: str, ctx: StaffContext) -> Tenant:
    sync_tenants_from_users(db)
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found.")
    enforce_tenant_scope(ctx, tenant.id)
    return tenant


def _tenant_metrics(db: Session, tenant: Tenant, include_cogs: bool) -> Dict[str, Any]:
    owner_id = tenant.owner_user_id or tenant.id
    month_start = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    since_30d = _now() - timedelta(days=30)

    kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
    docs_count = (
        db.query(DocumentRecord)
        .filter(DocumentRecord.owner_id == owner_id, DocumentRecord.stage != "purged")
        .count()
    )
    queries_30d = (
        db.query(ChatTrace)
        .filter(ChatTrace.owner_id == owner_id, ChatTrace.created_at >= since_30d)
        .count()
    )
    owner_user = db.query(User).filter(User.id == owner_id).first()
    cost_rows = db.query(CostEvent).filter(CostEvent.tenant_id == tenant.id, CostEvent.occurred_at >= month_start).all()
    cogs_cents = int(round(sum((c.total_cost_usd or 0.0) for c in cost_rows) * 100))

    return {
        "tenant_id": tenant.id,
        "owner_user_id": owner_id,
        "name": tenant.name,
        "slug": tenant.slug,
        "legal_name": tenant.legal_name,
        "status": tenant.status,
        "status_reason": tenant.status_reason,
        "region": tenant.region,
        "data_residency": tenant.data_residency,
        "isolation_tier": tenant.isolation_tier,
        "owner_email": owner_user.email if owner_user else None,
        "kb_count": len(kbs),
        "document_count": docs_count,
        "queries_30d": queries_30d,
        "health_score": tenant.health_score,
        "cogs_30d_cents": cogs_cents if include_cogs else None,
        "csm_owner_id": tenant.csm_owner_id,
        "tags": tenant.get_tags(),
        "compliance_flags": tenant.get_compliance_flags(),
        "ingestion_paused": tenant.ingestion_paused,
        "kms_key_id": tenant.kms_key_id,
        "kms_key_status": tenant.kms_key_status,
        "byok_enabled": tenant.byok_enabled,
        "deletion_scheduled_at": iso_or_none(tenant.deletion_scheduled_at),
        "deletion_certificate_id": tenant.deletion_certificate_id,
        "created_at": iso_or_none(tenant.created_at),
        "last_active_at": iso_or_none(tenant.last_active_at),
    }


@router.get("")
async def list_tenants(
    search: Optional[str] = None,
    status: Optional[str] = None,
    region: Optional[str] = None,
    isolation_tier: Optional[str] = None,
    compliance_flag: Optional[str] = None,
    tag: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    ctx: StaffContext = Depends(require_permission("tenants", "R")),
    db: Session = Depends(get_admin_db),
):
    sync_tenants_from_users(db)
    include_cogs = has_permission(ctx.role, "usage_cogs", "R")

    q = db.query(Tenant)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter(Tenant.id.in_(assigned))
    if status:
        q = q.filter(Tenant.status == status)
    if region:
        q = q.filter(Tenant.region == region)
    if isolation_tier:
        q = q.filter(Tenant.isolation_tier == isolation_tier)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(
            (Tenant.name.ilike(like))
            | (Tenant.slug.ilike(like))
            | (Tenant.id.ilike(like))
        )

    rows = q.order_by(Tenant.created_at.desc()).all()
    items = []
    for t in rows:
        item = _tenant_metrics(db, t, include_cogs=include_cogs)
        if compliance_flag and compliance_flag.upper() not in [f.upper() for f in item["compliance_flags"]]:
            continue
        if tag and tag not in item["tags"]:
            continue
        items.append(item)

    total = len(items)
    start = (page - 1) * page_size
    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/export")
async def export_tenants_csv(
    status: Optional[str] = None,
    ctx: StaffContext = Depends(require_permission("tenants", "R")),
    db: Session = Depends(get_admin_db),
):
    sync_tenants_from_users(db)
    q = db.query(Tenant)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter(Tenant.id.in_(assigned))
    if status:
        q = q.filter(Tenant.status == status)
    rows = q.order_by(Tenant.created_at.desc()).limit(1000).all()
    include_cogs = has_permission(ctx.role, "usage_cogs", "R")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["tenant_id", "name", "slug", "status", "region", "isolation_tier", "queries_30d", "created_at"])
    for t in rows:
        m = _tenant_metrics(db, t, include_cogs=include_cogs)
        writer.writerow([sanitize_csv_cell(v) for v in (m["tenant_id"], m["name"], m["slug"], m["status"], m["region"], m["isolation_tier"], m["queries_30d"], m["created_at"])])

    record_audit_event(
        db,
        action="tenants.export",
        resource_type="tenant",
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"count": len(rows), "status_filter": status},
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return Response(content=buf.getvalue(), media_type="text/csv")


@router.post("", status_code=201)
async def create_tenant_manual(
    body: CreateTenantRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    """Sales/enterprise manual tenant provisioning (creates customer workspace + provisioning steps)."""
    owner_email = body.owner_email.lower().strip()
    if db.query(User).filter(User.email == owner_email).first():
        raise HTTPException(status_code=409, detail="A customer user with this owner email already exists.")

    temp_pw = secrets.token_urlsafe(24)
    owner_user = User(
        email=owner_email,
        hashed_pw=hash_password(temp_pw),
        is_active=True,
        workspace_name=body.name.strip(),
        role=UserRole.OWNER,
    )
    db.add(owner_user)
    db.flush()

    tenant = Tenant(
        id=owner_user.id,
        owner_user_id=owner_user.id,
        name=body.name.strip(),
        slug=_slugify(body.name, owner_user.id),
        legal_name=body.legal_name or body.name.strip(),
        status="active",
        status_reason=body.reason,
        status_changed_by=ctx.staff.id,
        region=body.region,
        data_residency=body.region,
        isolation_tier=body.isolation_tier,
        kms_key_id=f"kms_gcb_{owner_user.id[:12]}",
        industry=body.industry,
        company_size=body.company_size,
        country=body.country,
        tags=json.dumps(body.tags),
        compliance_flags=json.dumps(body.compliance_flags),
        created_via="sales",
        last_active_at=_now(),
    )
    db.add(tenant)
    db.flush()

    db.add(EncryptionRecord(tenant_id=tenant.id, kms_key_id=tenant.kms_key_id, next_rotation_due=_now() + timedelta(days=90)))
    db.add(PiiPolicy(tenant_id=tenant.id))
    for regime in body.compliance_flags:
        db.add(ComplianceFlag(tenant_id=tenant.id, regime=regime.upper(), status="enabled"))
    for idx, (s_key, s_label) in enumerate(_PROVISIONING_TEMPLATE_STEPS, start=1):
        db.add(
            TenantProvisioningStep(
                tenant_id=tenant.id,
                step_order=idx,
                step_key=s_key,
                step_label=s_label,
                status="completed",
                finished_at=_now(),
            )
        )
    db.add(
        TenantStatusHistory(
            tenant_id=tenant.id,
            from_status=None,
            to_status=tenant.status,
            reason=body.reason,
            changed_by=ctx.staff.id,
        )
    )
    db.commit()

    record_audit_event(
        db,
        action="tenant.create",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        after={"name": tenant.name, "isolation_tier": tenant.isolation_tier},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _tenant_metrics(db, tenant, include_cogs=has_permission(ctx.role, "usage_cogs", "R"))


@router.get("/{tenant_id}")
async def get_tenant_detail(
    tenant_id: str,
    ctx: StaffContext = Depends(require_permission("tenants", "R")),
    db: Session = Depends(get_admin_db),
):
    """Return full 8-tab tenant context (metadata-only: zero document text or raw queries)."""
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    include_cogs = has_permission(ctx.role, "usage_cogs", "R")
    owner_id = tenant.owner_user_id or tenant.id
    summary = _tenant_metrics(db, tenant, include_cogs=include_cogs)

    # Tab 1: Overview & lifecycle timeline
    history = (
        db.query(TenantStatusHistory)
        .filter(TenantStatusHistory.tenant_id == tenant.id)
        .order_by(TenantStatusHistory.created_at.desc())
        .limit(30)
        .all()
    )
    notes = (
        db.query(TenantNote)
        .filter(TenantNote.tenant_id == tenant.id)
        .order_by(TenantNote.created_at.desc())
        .limit(30)
        .all()
    )

    # Tab 2: Config
    pipe_cfg = db.query(TenantPipelineConfig).filter(TenantPipelineConfig.tenant_id == tenant.id).first()

    # Tab 3: Users (no passwords/secrets)
    users = (
        db.query(User)
        .filter((User.id == owner_id) | (User.workspace_owner_id == owner_id))
        .order_by(User.created_at.asc())
        .all()
    )

    # Tab 4: KBs & documents (metadata-only, qdrant_col NEVER returned)
    kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
    kb_ids = [kb.id for kb in kbs]
    quota_counts_by_kb: Dict[str, int] = {}
    if kb_ids:
        from sqlalchemy import func

        count_rows = (
            db.query(DocumentRecord.kb_id, func.count(DocumentRecord.id))
            .filter(
                DocumentRecord.kb_id.in_(kb_ids),
                DocumentRecord.is_sample.is_(False),
                DocumentRecord.stage.notin_(("purged", "deleting")),
            )
            .group_by(DocumentRecord.kb_id)
            .all()
        )
        quota_counts_by_kb = {kid: int(cnt) for kid, cnt in count_rows}
    docs = (
        db.query(DocumentRecord)
        .filter(DocumentRecord.owner_id == owner_id, DocumentRecord.stage != "purged")
        .order_by(DocumentRecord.created_at.desc())
        .limit(50)
        .all()
    )

    # Tab 5: Usage
    rollups = (
        db.query(UsageRollup)
        .filter(UsageRollup.tenant_id == tenant.id)
        .order_by(UsageRollup.period_key.desc())
        .limit(30)
        .all()
    )
    budget = db.query(TenantBudget).filter(TenantBudget.tenant_id == tenant.id).first()

    # Tab 6: Security
    enc = db.query(EncryptionRecord).filter(EncryptionRecord.tenant_id == tenant.id).first()
    pii = db.query(PiiPolicy).filter(PiiPolicy.tenant_id == tenant.id).first()
    comp_flags = db.query(ComplianceFlag).filter(ComplianceFlag.tenant_id == tenant.id).all()
    last_iso = (
        db.query(IsolationTestRun)
        .filter((IsolationTestRun.tenant_a == tenant.id) | (IsolationTestRun.tenant_b == tenant.id))
        .order_by(IsolationTestRun.started_at.desc())
        .first()
    )

    # Tab 8: Audit
    audit_rows = (
        db.query(AdminAuditEvent)
        .filter(AdminAuditEvent.tenant_id == tenant.id)
        .order_by(AdminAuditEvent.sequence_number.desc())
        .limit(50)
        .all()
    )

    prov_steps = (
        db.query(TenantProvisioningStep)
        .filter(TenantProvisioningStep.tenant_id == tenant.id)
        .order_by(TenantProvisioningStep.step_order.asc())
        .all()
    )

    return {
        "summary": summary,
        "overview": {
            "internal_notes": tenant.internal_notes,
            "data_classification": tenant.data_classification,
            "created_via": tenant.created_via,
            "lifecycle_timeline": [
                {
                    "id": h.id,
                    "from_status": h.from_status,
                    "to_status": h.to_status,
                    "reason": h.reason,
                    "changed_by": h.changed_by,
                    "created_at": iso_or_none(h.created_at),
                }
                for h in history
            ],
            "notes": [
                {"id": n.id, "author_email": n.author_email, "body": n.body, "created_at": iso_or_none(n.created_at)}
                for n in notes
            ],
            "provisioning_steps": [
                {
                    "step_order": s.step_order,
                    "step_key": s.step_key,
                    "step_label": s.step_label,
                    "status": s.status,
                    "error_message": s.error_message,
                    "attempts": s.attempts,
                }
                for s in prov_steps
            ],
        },
        "config": {
            "pipeline_template_id": pipe_cfg.template_id if pipe_cfg else None,
            "pipeline_version_id": pipe_cfg.template_version_id if pipe_cfg else None,
            "pipeline_overrides": safe_json_loads(pipe_cfg.overrides_json, {}) if pipe_cfg else {},
        },
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "role": u.role.value if hasattr(u.role, "value") else str(u.role),
                "is_active": u.is_active,
                "auth_method": "password",
                "mfa_enabled": False,
                "created_at": iso_or_none(u.created_at),
            }
            for u in users
        ],
        "kbs": {
            "knowledge_bases": [
                {
                    "id": kb.id,
                    "display_name": kb.display_name,
                    "environment": kb.environment,
                    "max_documents": kb.get_max_documents(),
                    "quota_doc_count": quota_counts_by_kb.get(kb.id, 0),
                    "pipeline_settings": kb.get_pipeline_settings(),
                    "created_at": iso_or_none(kb.created_at),
                    "updated_at": iso_or_none(kb.updated_at, kb.created_at),
                }
                for kb in kbs
            ],
            "documents": [
                {
                    "id": d.id,
                    "kb_id": d.kb_id,
                    "filename": d.filename,
                    "size_bytes": d.size_bytes,
                    "stage": d.stage,
                    "chunks_count": d.chunks_count,
                    "error_code": d.error_code,
                    "error_message": d.error_message,
                    "created_at": iso_or_none(d.created_at),
                }
                for d in docs
            ],
        },
        "usage": {
            "rollups": [
                {
                    "period_key": r.period_key,
                    "queries_count": r.queries_count,
                    "llm_input_tokens": r.llm_input_tokens,
                    "llm_output_tokens": r.llm_output_tokens,
                    "storage_gb": r.storage_gb,
                    "cogs_cents": r.cogs_cents if include_cogs else None,
                }
                for r in rollups
            ],
            "budget": (
                {
                    "monthly_cap_usd": budget.monthly_cap_usd,
                    "soft_threshold_pct": budget.soft_threshold_pct,
                    "hard_threshold_pct": budget.hard_threshold_pct,
                    "enforcement_policy": budget.enforcement_policy,
                }
                if budget
                else None
            ),
        },
        "security": {
            "isolation_tier": tenant.isolation_tier,
            "data_residency": tenant.data_residency,
            "encryption": (
                {
                    "kms_key_id": enc.kms_key_id,
                    "key_version": enc.key_version,
                    "byok": enc.byok,
                    "status": enc.status,
                    "last_rotated_at": iso_or_none(enc.last_rotated_at),
                }
                if enc
                else None
            ),
            "pii_policy": (
                {
                    "entity_types": safe_json_loads(pii.entity_types_json, ["EMAIL", "PHONE", "SSN", "CREDIT_CARD"]),
                    "confidence_threshold": pii.confidence_threshold,
                    "action_ingest": pii.action_ingest,
                    "action_query": pii.action_query,
                    "action_response": pii.action_response,
                }
                if pii
                else None
            ),
            "compliance_flags": [
                {"regime": cf.regime, "status": cf.status} for cf in comp_flags
            ],
            "last_isolation_test": (
                {"run_id": last_iso.run_id, "result": last_iso.result, "finished_at": iso_or_none(last_iso.finished_at, last_iso.started_at)}
                if last_iso
                else None
            ),
        },
        "audit": [
            {
                "event_id": a.event_id,
                "sequence_number": a.sequence_number,
                "timestamp": iso_or_none(a.timestamp),
                "actor_id": a.actor_id,
                "actor_role": a.actor_role,
                "action": a.action,
                "outcome": a.outcome,
                "reason": a.reason,
            }
            for a in audit_rows
        ],
    }


@router.patch("/{tenant_id}/metadata")
async def update_tenant_metadata(
    tenant_id: str,
    body: TenantUpdateMetaRequest,
    ctx: StaffContext = Depends(require_permission("tenants", {"W", "W_LIMITED"})),
    db: Session = Depends(get_admin_db),
):
    """Update tags, CSM owner, internal notes (CS limited write allowed), or residency/isolation (Ops/Owner)."""
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    if (body.region or body.data_residency or body.isolation_tier) and not has_permission(ctx.role, "tenants", "W"):
        raise HTTPException(status_code=403, detail="Only Owner or Platform Ops may alter region or isolation tier.")

    before = {"tags": tenant.get_tags(), "csm_owner_id": tenant.csm_owner_id, "region": tenant.region, "isolation_tier": tenant.isolation_tier}
    if body.tags is not None:
        tenant.tags = json.dumps(body.tags)
    if body.csm_owner_id is not None:
        tenant.csm_owner_id = body.csm_owner_id or None
    if body.internal_notes is not None:
        tenant.internal_notes = body.internal_notes
    if body.region:
        tenant.region = body.region
    if body.data_residency:
        tenant.data_residency = body.data_residency
    if body.isolation_tier:
        tenant.isolation_tier = body.isolation_tier
    db.commit()

    record_audit_event(
        db,
        action="tenant.update_metadata",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        before=before,
        after={"tags": tenant.get_tags(), "csm_owner_id": tenant.csm_owner_id, "region": tenant.region, "isolation_tier": tenant.isolation_tier},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _tenant_metrics(db, tenant, include_cogs=has_permission(ctx.role, "usage_cogs", "R"))


@router.post("/{tenant_id}/notes", status_code=201)
async def add_tenant_note(
    tenant_id: str,
    body: TenantNoteRequest,
    ctx: StaffContext = Depends(require_permission("tenants", {"W", "W_LIMITED"})),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    note = TenantNote(tenant_id=tenant.id, author_id=ctx.staff.id, author_email=ctx.staff.email, body=body.body.strip())
    db.add(note)
    db.commit()
    db.refresh(note)
    record_audit_event(
        db,
        action="tenant.note_added",
        resource_type="tenant_note",
        resource_id=note.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        after={"note_id": note.id},
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"id": note.id, "author_email": note.author_email, "body": note.body, "created_at": note.created_at.isoformat()}


@router.get("/{tenant_id}/provisioning")
async def get_provisioning_status(
    tenant_id: str,
    ctx: StaffContext = Depends(require_permission("tenants", "R")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    steps = (
        db.query(TenantProvisioningStep)
        .filter(TenantProvisioningStep.tenant_id == tenant.id)
        .order_by(TenantProvisioningStep.step_order.asc())
        .all()
    )
    return {
        "tenant_id": tenant.id,
        "status": tenant.status,
        "steps": [
            {
                "step_order": s.step_order,
                "step_key": s.step_key,
                "step_label": s.step_label,
                "status": s.status,
                "attempts": s.attempts,
                "error_message": s.error_message,
            }
            for s in steps
        ],
    }


@router.post("/{tenant_id}/provisioning/{step_key}/retry")
async def retry_provisioning_step(
    tenant_id: str,
    step_key: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    step = (
        db.query(TenantProvisioningStep)
        .filter(TenantProvisioningStep.tenant_id == tenant.id, TenantProvisioningStep.step_key == step_key)
        .first()
    )
    if not step:
        raise HTTPException(status_code=404, detail="Provisioning step not found.")
    step.attempts += 1
    owner_id = tenant.owner_user_id or tenant.id
    step_error: Optional[str] = None
    step_status = "completed"
    try:
        if step_key == "create_tenant":
            # Tenant row already resolved above
            pass
        elif step_key == "create_db_rls":
            owner_user = db.query(User).filter(User.id == owner_id).first()
            if not owner_user:
                raise RuntimeError("Owner user record is missing in database.")
        elif step_key == "create_vector_ns":
            from app.rag.vector_store import ensure_collection

            kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
            for kb in kbs:
                ensure_collection(kb.qdrant_col)
        elif step_key == "create_storage_prefix":
            from app.core.config import settings as app_settings

            prefix_dir = Path(app_settings.UPLOAD_STORAGE_DIR) / f"tenant_{tenant.id}"
            prefix_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(prefix_dir, 0o700)
        elif step_key == "create_kms_key":
            enc = db.query(EncryptionRecord).filter(EncryptionRecord.tenant_id == tenant.id).first()
            if not enc:
                kms_id = tenant.kms_key_id or f"kms_gcb_{tenant.id[:12]}"
                enc_status = "active" if admin_settings.KMS_ENDPOINT else "pending_external_kms"
                db.add(
                    EncryptionRecord(
                        tenant_id=tenant.id,
                        kms_key_id=kms_id,
                        status=enc_status,
                        next_rotation_due=_now() + timedelta(days=90),
                    )
                )
                tenant.kms_key_id = kms_id
                tenant.kms_key_status = enc_status
            elif not admin_settings.KMS_ENDPOINT and enc.status == "active":
                step_status = "completed"
        elif step_key == "configure_sso":
            step_status = "skipped"
        elif step_key == "seed_roles_pipeline":
            if not db.query(PiiPolicy).filter(PiiPolicy.tenant_id == tenant.id).first():
                db.add(PiiPolicy(tenant_id=tenant.id))
        elif step_key == "send_owner_invite":
            owner_user = db.query(User).filter(User.id == owner_id).first()
            if not owner_user:
                raise RuntimeError("Owner user record missing; cannot verify invite target.")
            if not admin_settings.SMTP_USERNAME or not admin_settings.SMTP_PASSWORD:
                step_status = "skipped"
                step_error = "SMTP is not configured; invite email was not sent."
    except Exception as exc:
        step_status = "failed"
        step_error = str(exc)[:500]

    step.status = step_status
    step.error_message = step_error
    step.finished_at = _now()
    if step_status == "failed":
        tenant.status = "provisioning_failed"
        tenant.status_reason = f"Provisioning step '{step_key}' failed: {step_error}"
        db.commit()
        record_audit_event(
            db,
            action="tenant.provisioning_retry",
            resource_type="tenant_provisioning_step",
            resource_id=step.id,
            actor_id=ctx.staff.id,
            actor_role=ctx.role,
            tenant_id=tenant.id,
            outcome="failed",
            after={"step_key": step_key, "attempts": step.attempts, "status": step.status, "error": step_error},
            reason=body.reason,
            ip_address=ctx.client_ip,
            request_id=ctx.request_id,
            session_id=ctx.session.id,
        )
        raise HTTPException(status_code=502, detail=f"Provisioning step '{step_key}' failed: {step_error}")

    if tenant.status == "provisioning_failed":
        remaining_failed = (
            db.query(TenantProvisioningStep)
            .filter(
                TenantProvisioningStep.tenant_id == tenant.id,
                TenantProvisioningStep.status.in_(["failed", "pending", "running"]),
            )
            .count()
        )
        if remaining_failed == 0:
            tenant.status = "active"
            tenant.status_reason = f"Provisioning step '{step_key}' retried and recovered"
    db.commit()

    record_audit_event(
        db,
        action="tenant.provisioning_retry",
        resource_type="tenant_provisioning_step",
        resource_id=step.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        after={"step_key": step_key, "attempts": step.attempts, "status": step.status},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {
        "tenant_id": tenant.id,
        "step_key": step_key,
        "status": step.status,
        "attempts": step.attempts,
        "detail": step_error,
    }


@router.post("/{tenant_id}/suspend")
async def suspend_tenant(
    tenant_id: str,
    mode: str = Query("soft", pattern="^(soft|hard|hard_purge)$"),
    body: TenantStatusActionRequest = ...,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    require_step_up(ctx)
    reason = require_reason(body.reason)
    owner_id = tenant.owner_user_id or tenant.id
    prev_status = tenant.status

    if mode == "hard_purge":
        require_typed_confirmation(body.confirmation_phrase, f"PURGE {tenant.slug}")
        if not requires_peer_approval(ctx):
            exec_result = execute_critical_action_directly(
                db,
                ctx=ctx,
                action="tenant.hard_suspend_purge",
                resource_type="tenant",
                resource_id=tenant.id,
                tenant_id=tenant.id,
                reason=reason,
                payload={"mode": "hard_purge"},
            )
            return {"status": "executed", **exec_result}
        approval = create_approval_request(
            db,
            ctx=ctx,
            action="tenant.hard_suspend_purge",
            resource_type="tenant",
            resource_id=tenant.id,
            tenant_id=tenant.id,
            reason=reason,
            payload={"mode": "hard_purge"},
        )
        return {"status": "pending_approval", "approval_id": approval.approval_id}

    now = _now()
    revoked_keys = 0
    if mode == "soft":
        tenant.status = "soft_suspended"
    else:
        require_typed_confirmation(body.confirmation_phrase, tenant.slug)
        if not tenant.pre_suspend_state_json:
            active_user_ids = [
                u.id
                for u in db.query(User)
                .filter((User.id == owner_id) | (User.workspace_owner_id == owner_id), User.is_active.is_(True))
                .all()
            ]
            tenant.pre_suspend_state_json = json.dumps(
                {
                    "disabled_user_ids": active_user_ids,
                    "was_ingestion_paused": bool(tenant.ingestion_paused),
                    "previous_status": prev_status,
                    "trigger": "hard_suspend",
                }
            )
        tenant.status = "suspended"
        all_users = db.query(User).filter((User.id == owner_id) | (User.workspace_owner_id == owner_id)).all()
        user_ids = [u.id for u in all_users]
        if user_ids:
            db.query(User).filter(User.id.in_(user_ids), User.is_active.is_(True)).update(
                {"is_active": False}, synchronize_session=False
            )
            db.query(RefreshToken).filter(RefreshToken.user_id.in_(user_ids), RefreshToken.revoked_at.is_(None)).update(
                {"revoked_at": now}, synchronize_session=False
            )
        kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
        kb_ids = [k.id for k in kbs]
        if kb_ids:
            revoked_keys = (
                db.query(WidgetKey)
                .filter(WidgetKey.kb_id.in_(kb_ids), WidgetKey.revoked_at.is_(None))
                .update({"revoked_at": now}, synchronize_session=False)
            )

    tenant.status_reason = reason
    tenant.status_changed_at = now
    tenant.status_changed_by = ctx.staff.id
    db.add(TenantStatusHistory(tenant_id=tenant.id, from_status=prev_status, to_status=tenant.status, reason=reason, changed_by=ctx.staff.id))
    db.commit()

    record_audit_event(
        db,
        action=f"tenant.{mode}_suspend",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        before={"status": prev_status},
        after={"status": tenant.status, "revoked_widget_keys": revoked_keys},
        reason=reason,
        ticket_ref=body.ticket_ref,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _tenant_metrics(db, tenant, include_cogs=has_permission(ctx.role, "usage_cogs", "R"))


@router.post("/{tenant_id}/reactivate")
async def reactivate_tenant(
    tenant_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    if tenant.status == "deleted":
        raise HTTPException(status_code=400, detail="Tombstoned/deleted tenants cannot be reactivated.")
    prev = tenant.status
    prev_ingestion_paused = bool(tenant.ingestion_paused)
    pre_state = safe_json_loads(getattr(tenant, "pre_suspend_state_json", None), None)
    re_enabled_users = 0
    if isinstance(pre_state, dict):
        disabled_ids = [str(uid) for uid in (pre_state.get("disabled_user_ids") or [])]
        if disabled_ids:
            re_enabled_users = (
                db.query(User)
                .filter(User.id.in_(disabled_ids))
                .update({"is_active": True}, synchronize_session=False)
            )
        tenant.ingestion_paused = bool(pre_state.get("was_ingestion_paused", False))
        tenant.pre_suspend_state_json = None
    tenant.status = "active"
    tenant.status_reason = body.reason
    tenant.status_changed_at = _now()
    tenant.status_changed_by = ctx.staff.id
    db.add(TenantStatusHistory(tenant_id=tenant.id, from_status=prev, to_status="active", reason=body.reason, changed_by=ctx.staff.id))
    db.commit()

    record_audit_event(
        db,
        action="tenant.reactivate",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        before={"status": prev, "ingestion_paused": prev_ingestion_paused},
        after={
            "status": "active",
            "ingestion_paused": tenant.ingestion_paused,
            "re_enabled_user_count": re_enabled_users,
        },
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _tenant_metrics(db, tenant, include_cogs=has_permission(ctx.role, "usage_cogs", "R"))


@router.post("/{tenant_id}/kill-switch")
async def emergency_kill_switch(
    tenant_id: str,
    body: TenantStatusActionRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    """Instantly disable all queries, customer logins, and widget keys for a tenant."""
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    require_step_up(ctx)
    require_typed_confirmation(body.confirmation_phrase, f"KILL {tenant.slug}")

    now = _now()
    prev = tenant.status
    owner_id = tenant.owner_user_id or tenant.id
    if not tenant.pre_suspend_state_json:
        active_user_ids = [
            u.id
            for u in db.query(User)
            .filter((User.id == owner_id) | (User.workspace_owner_id == owner_id), User.is_active.is_(True))
            .all()
        ]
        tenant.pre_suspend_state_json = json.dumps(
            {
                "disabled_user_ids": active_user_ids,
                "was_ingestion_paused": bool(tenant.ingestion_paused),
                "previous_status": prev,
                "trigger": "kill_switch",
            }
        )
    kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
    kb_ids = [k.id for k in kbs]
    revoked_keys = 0
    if kb_ids:
        revoked_keys = db.query(WidgetKey).filter(WidgetKey.kb_id.in_(kb_ids), WidgetKey.revoked_at.is_(None)).update(
            {"revoked_at": now}, synchronize_session=False
        )
    all_user_ids = [u.id for u in db.query(User).filter((User.id == owner_id) | (User.workspace_owner_id == owner_id)).all()]
    if all_user_ids:
        db.query(User).filter(User.id.in_(all_user_ids), User.is_active.is_(True)).update(
            {"is_active": False}, synchronize_session=False
        )
        db.query(RefreshToken).filter(RefreshToken.user_id.in_(all_user_ids), RefreshToken.revoked_at.is_(None)).update(
            {"revoked_at": now}, synchronize_session=False
        )
    tenant.status = "suspended"
    tenant.ingestion_paused = True
    tenant.status_reason = f"EMERGENCY KILL SWITCH: {body.reason}"
    tenant.status_changed_at = now
    tenant.status_changed_by = ctx.staff.id
    db.add(TenantStatusHistory(tenant_id=tenant.id, from_status=prev, to_status="suspended", reason=tenant.status_reason, changed_by=ctx.staff.id))
    db.commit()

    record_audit_event(
        db,
        action="tenant.kill_switch",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        before={"status": prev},
        after={"status": "suspended", "revoked_widget_keys": revoked_keys},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"tenant_id": tenant.id, "status": "suspended", "revoked_widget_keys": revoked_keys}


@router.post("/{tenant_id}/schedule-deletion")
async def schedule_tenant_deletion(
    tenant_id: str,
    body: TenantStatusActionRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    require_step_up(ctx)
    require_typed_confirmation(body.confirmation_phrase, tenant.slug)

    now = _now()
    prev = tenant.status
    tenant.status = "pending_deletion"
    tenant.deletion_scheduled_at = now + timedelta(days=body.grace_days)
    tenant.status_reason = body.reason
    tenant.status_changed_at = now
    tenant.status_changed_by = ctx.staff.id
    db.add(TenantStatusHistory(tenant_id=tenant.id, from_status=prev, to_status="pending_deletion", reason=body.reason, changed_by=ctx.staff.id))
    db.commit()

    record_audit_event(
        db,
        action="tenant.schedule_deletion",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        before={"status": prev},
        after={"status": "pending_deletion", "deletion_scheduled_at": tenant.deletion_scheduled_at.isoformat()},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _tenant_metrics(db, tenant, include_cogs=has_permission(ctx.role, "usage_cogs", "R"))


@router.post("/{tenant_id}/cancel-deletion")
async def cancel_tenant_deletion(
    tenant_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    if tenant.status != "pending_deletion":
        raise HTTPException(status_code=400, detail="Tenant is not pending deletion.")
    tenant.status = "active"
    tenant.deletion_scheduled_at = None
    tenant.status_reason = body.reason
    tenant.status_changed_at = _now()
    tenant.status_changed_by = ctx.staff.id
    db.add(TenantStatusHistory(tenant_id=tenant.id, from_status="pending_deletion", to_status="active", reason=body.reason, changed_by=ctx.staff.id))
    db.commit()

    record_audit_event(
        db,
        action="tenant.cancel_deletion",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _tenant_metrics(db, tenant, include_cogs=has_permission(ctx.role, "usage_cogs", "R"))


@router.post("/{tenant_id}/permanent-delete")
async def request_permanent_deletion(
    tenant_id: str,
    body: TenantStatusActionRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    """Requires step-up, typed confirmation, and N-person approval (unless Owner bypass is enabled)."""
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    require_step_up(ctx)
    require_typed_confirmation(body.confirmation_phrase, f"DELETE {tenant.slug}")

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

    now = _now()
    if not tenant.deletion_scheduled_at:
        raise HTTPException(
            status_code=409,
            detail="Permanent deletion requires scheduling deletion first and completing the grace period.",
        )
    if tenant.deletion_scheduled_at > now:
        raise HTTPException(
            status_code=409,
            detail=f"Grace period has not elapsed. Scheduled deletion date: {tenant.deletion_scheduled_at.isoformat()}.",
        )

    if not requires_peer_approval(ctx):
        exec_result = execute_critical_action_directly(
            db,
            ctx=ctx,
            action="tenant.permanent_delete",
            resource_type="tenant",
            resource_id=tenant.id,
            tenant_id=tenant.id,
            reason=body.reason,
            payload={"slug": tenant.slug, "grace_scheduled": bool(tenant.deletion_scheduled_at)},
        )
        return {"status": "executed", "execution": exec_result, **exec_result}

    approval = create_approval_request(
        db,
        ctx=ctx,
        action="tenant.permanent_delete",
        resource_type="tenant",
        resource_id=tenant.id,
        tenant_id=tenant.id,
        reason=body.reason,
        payload={"slug": tenant.slug, "grace_scheduled": bool(tenant.deletion_scheduled_at)},
    )
    return {"status": "pending_approval", "approval_id": approval.approval_id}


@router.post("/{tenant_id}/export", status_code=202)
async def trigger_tenant_export_job(
    tenant_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    owner_id = tenant.owner_user_id or tenant.id
    artifact_id = f"exp_{uuid.uuid4().hex[:10]}"
    now = _now()

    job = AdminJob(
        job_type="tenant_export",
        tenant_id=tenant.id,
        status="running",
        progress=10,
        payload_json=json.dumps({"metadata_only": True}),
        requested_by=ctx.staff.id,
    )
    db.add(job)
    db.flush()

    try:
        kbs = db.query(KnowledgeBase).filter(KnowledgeBase.owner_id == owner_id).all()
        docs = db.query(DocumentRecord).filter(DocumentRecord.owner_id == owner_id).all()
        users = db.query(User).filter((User.id == owner_id) | (User.workspace_owner_id == owner_id)).all()
        history = db.query(TenantStatusHistory).filter(TenantStatusHistory.tenant_id == tenant.id).all()
        rollups = db.query(UsageRollup).filter(UsageRollup.tenant_id == tenant.id).all()
        audit_rows = (
            db.query(AdminAuditEvent)
            .filter(AdminAuditEvent.tenant_id == tenant.id)
            .order_by(AdminAuditEvent.sequence_number.desc())
            .limit(500)
            .all()
        )
        export_bundle = {
            "artifact_id": artifact_id,
            "generated_at": now.isoformat(),
            "metadata_only": True,
            "tenant": {
                "id": tenant.id,
                "name": tenant.name,
                "slug": tenant.slug,
                "status": tenant.status,
                "region": tenant.region,
                "isolation_tier": tenant.isolation_tier,
                "created_at": iso_or_none(tenant.created_at),
            },
            "users": [
                {
                    "id": u.id,
                    "email": u.email,
                    "role": u.role.value if hasattr(u.role, "value") else str(u.role),
                    "is_active": u.is_active,
                    "created_at": iso_or_none(u.created_at),
                }
                for u in users
            ],
            "knowledge_bases": [
                {"id": k.id, "display_name": k.display_name, "environment": k.environment, "created_at": iso_or_none(k.created_at)}
                for k in kbs
            ],
            "documents": [
                {"id": d.id, "kb_id": d.kb_id, "filename": d.filename, "stage": d.stage, "size_bytes": d.size_bytes, "chunks_count": d.chunks_count}
                for d in docs
            ],
            "status_history": [
                {"from_status": h.from_status, "to_status": h.to_status, "reason": h.reason, "created_at": iso_or_none(h.created_at)}
                for h in history
            ],
            "usage_rollups": [
                {"period_type": r.period_type, "period_key": r.period_key, "queries_count": r.queries_count, "llm_input_tokens": r.llm_input_tokens, "llm_output_tokens": r.llm_output_tokens}
                for r in rollups
            ],
            "audit_events": [
                {"sequence_number": a.sequence_number, "action": a.action, "outcome": a.outcome, "timestamp": iso_or_none(a.timestamp)}
                for a in audit_rows
            ],
        }
        export_dir = Path(admin_settings.EXPORT_DIR)
        export_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(export_dir, 0o700)
        except OSError:
            pass
        raw_bytes = json.dumps(export_bundle, indent=2).encode("utf-8")
        file_path = export_dir / f"{artifact_id}.json"
        file_path.write_bytes(raw_bytes)
        try:
            os.chmod(file_path, 0o600)
        except OSError:
            pass
        result_meta = {
            "artifact_id": artifact_id,
            "format": "json_metadata",
            "size_bytes": len(raw_bytes),
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "download_url": f"/admin/tenants/{tenant.id}/exports/{job.id}/download",
        }
        job.status = "completed"
        job.progress = 100
        job.result_json = json.dumps(result_meta)
        job.finished_at = _now()
    except Exception as exc:
        job.status = "failed"
        job.progress = 0
        job.error_message = str(exc)[:500]
        job.finished_at = _now()
        db.commit()
        raise HTTPException(status_code=500, detail=f"Tenant export failed: {job.error_message}")

    db.commit()
    db.refresh(job)
    record_audit_event(
        db,
        action="tenant.export_job",
        resource_type="admin_job",
        resource_id=job.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        after={"artifact_id": artifact_id, "size_bytes": result_meta["size_bytes"]},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"job_id": job.id, "status": job.status, "result": result_meta}


@router.get("/{tenant_id}/exports/{job_id}/download")
async def download_tenant_export(
    tenant_id: str,
    job_id: str,
    ctx: StaffContext = Depends(require_permission("tenants", "R")),
    db: Session = Depends(get_admin_db),
):
    tenant = _get_tenant_or_404(db, tenant_id, ctx)
    job = (
        db.query(AdminJob)
        .filter(AdminJob.id == job_id, AdminJob.tenant_id == tenant.id, AdminJob.job_type == "tenant_export")
        .first()
    )
    if not job or job.status != "completed":
        raise HTTPException(status_code=404, detail="Completed export job not found.")
    meta = safe_json_loads(job.result_json, {})
    artifact_id = str(meta.get("artifact_id") or "")
    if not artifact_id or "/" in artifact_id or ".." in artifact_id:
        raise HTTPException(status_code=404, detail="Export artifact unavailable.")
    file_path = Path(admin_settings.EXPORT_DIR) / f"{artifact_id}.json"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Export artifact file missing from storage.")
    record_audit_event(
        db,
        action="tenant.export_downloaded",
        resource_type="admin_job",
        resource_id=job.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return FileResponse(path=str(file_path), media_type="application/json", filename=f"tenant_{tenant.slug}_{artifact_id}.json")


@router.post("/{tenant_id}/clone-config")
async def clone_tenant_config(
    tenant_id: str,
    body: TenantCloneConfigRequest,
    ctx: StaffContext = Depends(require_permission("tenants", "W")),
    db: Session = Depends(get_admin_db),
):
    target = _get_tenant_or_404(db, tenant_id, ctx)
    source = _get_tenant_or_404(db, body.source_tenant_id, ctx)
    src_cfg = db.query(TenantPipelineConfig).filter(TenantPipelineConfig.tenant_id == source.id).first()
    if src_cfg:
        dst_cfg = db.query(TenantPipelineConfig).filter(TenantPipelineConfig.tenant_id == target.id).first()
        if dst_cfg:
            dst_cfg.template_id = src_cfg.template_id
            dst_cfg.template_version_id = src_cfg.template_version_id
            dst_cfg.overrides_json = src_cfg.overrides_json
        else:
            db.add(
                TenantPipelineConfig(
                    tenant_id=target.id,
                    template_id=src_cfg.template_id,
                    template_version_id=src_cfg.template_version_id,
                    overrides_json=src_cfg.overrides_json,
                )
            )
    target.region = source.region
    target.isolation_tier = source.isolation_tier
    db.commit()
    record_audit_event(
        db,
        action="tenant.clone_config",
        resource_type="tenant",
        resource_id=target.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=target.id,
        after={"source_tenant_id": source.id},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"cloned_from": source.id, "target_tenant_id": target.id}
