"""
Module 7: Platform Configuration endpoints.
Model catalog + deprecation migration, versioned pipeline templates (diff/canary/rollback),
provider credential references (never raw secrets), feature flags + history,
global rate limits, maintenance mode & announcements, and system settings.
"""

from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.database import get_admin_db
from admin.backend.dependencies import StaffContext, require_permission, require_step_up
from admin.backend.models import (
    Announcement,
    FeatureFlag,
    FeatureFlagHistory,
    MaintenanceWindow,
    ModelCatalogItem,
    PipelineTemplate,
    PipelineTemplateVersion,
    ProviderCredentialRef,
    RateLimitRule,
    SystemSetting,
    _now,
)
from admin.backend.routes.audit_governance import (
    create_approval_request,
    execute_critical_action_directly,
    requires_peer_approval,
)
from admin.backend.schemas import (
    AnnouncementCreateRequest,
    CredentialActionRequest,
    FeatureFlagUpdateRequest,
    MaintenanceUpdateRequest,
    ModelMigrateRequest,
    ModelUpsertRequest,
    PipelineTemplateVersionRequest,
    ReasonOnlyRequest,
)
from app.db.models import DocumentRecord, KnowledgeBase

router = APIRouter(tags=["Platform Configuration"])


# ---------------------------------------------------------------------------
# 10.1 Model Catalog
# ---------------------------------------------------------------------------


@router.get("/admin/models")
async def list_models(
    ctx: StaffContext = Depends(require_permission("config", "R")),
    db: Session = Depends(get_admin_db),
):
    models = db.query(ModelCatalogItem).order_by(ModelCatalogItem.model_type.asc(), ModelCatalogItem.model_id.asc()).all()
    kbs = db.query(KnowledgeBase).all()
    deprecated_ids = {m.model_id for m in models if m.status == "deprecated"}
    tenants_on_deprecated = len(
        {
            kb.owner_id
            for kb in kbs
            if kb.get_pipeline_settings().get("llm_model") in deprecated_ids
        }
    )
    return {
        "items": [
            {
                "model_id": m.model_id,
                "provider": m.provider,
                "model_name": m.model_name,
                "model_type": m.model_type,
                "status": m.status,
                "context_window": m.context_window,
                "max_output_tokens": m.max_output_tokens,
                "embedding_dimensions": m.embedding_dimensions,
                "input_price_per_1m": m.input_price_per_1m,
                "output_price_per_1m": m.output_price_per_1m,
                "hipaa_eligible": m.hipaa_eligible,
                "baa_covered": m.baa_covered,
                "zero_retention": m.zero_retention,
                "no_training_guarantee": m.no_training_guarantee,
                "regions_available": json.loads(m.regions_available),
                "replacement_model_id": m.replacement_model_id,
            }
            for m in models
        ],
        "tenants_on_deprecated_count": tenants_on_deprecated,
    }


@router.post("/admin/models", status_code=201)
async def upsert_model(
    body: ModelUpsertRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    item = db.query(ModelCatalogItem).filter(ModelCatalogItem.model_id == body.model_id).first()
    is_new = item is None
    if is_new:
        item = ModelCatalogItem(model_id=body.model_id)
        db.add(item)
    item.provider = body.provider
    item.model_name = body.model_name
    item.model_type = body.model_type
    item.status = body.status
    item.context_window = body.context_window
    item.max_output_tokens = body.max_output_tokens
    item.input_price_per_1m = body.input_price_per_1m
    item.output_price_per_1m = body.output_price_per_1m
    item.hipaa_eligible = body.hipaa_eligible
    item.baa_covered = body.baa_covered
    item.replacement_model_id = body.replacement_model_id
    db.commit()

    record_audit_event(
        db,
        action="config.model_create" if is_new else "config.model_update",
        resource_type="model_catalog",
        resource_id=item.model_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"status": item.status, "provider": item.provider},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"model_id": item.model_id, "status": item.status}


@router.post("/admin/models/migrate")
async def bulk_migrate_model(
    body: ModelMigrateRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    src = db.query(ModelCatalogItem).filter(ModelCatalogItem.model_id == body.from_model_id).first()
    dst = db.query(ModelCatalogItem).filter(ModelCatalogItem.model_id == body.to_model_id).first()
    if not src or not dst:
        raise HTTPException(status_code=404, detail="Source or target model not found.")

    kbs = db.query(KnowledgeBase).all()
    migrated = 0
    for kb in kbs:
        cfg = kb.get_pipeline_settings()
        if cfg.get("llm_model") == body.from_model_id or cfg.get("embedding_model") == body.from_model_id:
            if dst.model_type == "embedding":
                cfg["embedding_model"] = dst.model_id
            else:
                cfg["llm_model"] = dst.model_id
            kb.pipeline_settings = json.dumps(cfg)
            migrated += 1

    reindex_cost_est = 0.0
    if src.model_type == "embedding":
        total_chunks = sum(d.chunks_count or 0 for d in db.query(DocumentRecord).filter(DocumentRecord.stage == "indexed").all())
        reindex_cost_est = round((total_chunks * 250 / 1_000_000) * max(0.01, dst.input_price_per_1m), 4)

    db.commit()
    record_audit_event(
        db,
        action="config.model_bulk_migrate",
        resource_type="model_catalog",
        resource_id=body.to_model_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"from": body.from_model_id, "to": body.to_model_id, "kbs_migrated": migrated, "reindex_cost_est_usd": reindex_cost_est},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"migrated_kbs": migrated, "estimated_reindex_cost_usd": reindex_cost_est}


# ---------------------------------------------------------------------------
# 10.2 Pipeline Templates (Versioning, Diff, Canary, Publish, Rollback)
# ---------------------------------------------------------------------------


@router.get("/admin/pipeline-templates")
async def list_pipeline_templates(
    ctx: StaffContext = Depends(require_permission("config", "R")),
    db: Session = Depends(get_admin_db),
):
    templates = db.query(PipelineTemplate).all()
    out = []
    for t in templates:
        versions = (
            db.query(PipelineTemplateVersion)
            .filter(PipelineTemplateVersion.template_id == t.id)
            .order_by(PipelineTemplateVersion.version_number.desc())
            .all()
        )
        out.append(
            {
                "id": t.id,
                "name": t.name,
                "description": t.description,
                "active_version_id": t.active_version_id,
                "canary_version_id": t.canary_version_id,
                "canary_percent": t.canary_percent,
                "versions": [
                    {
                        "id": v.id,
                        "version_number": v.version_number,
                        "status": v.status,
                        "config": json.loads(v.config_json),
                        "changelog": v.changelog,
                        "created_at": v.created_at.isoformat(),
                        "published_at": v.published_at.isoformat() if v.published_at else None,
                    }
                    for v in versions
                ],
            }
        )
    return {"items": out}


@router.post("/admin/pipeline-templates", status_code=201)
async def create_pipeline_template_version(
    body: PipelineTemplateVersionRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    tpl = None
    if body.template_id:
        tpl = db.query(PipelineTemplate).filter(PipelineTemplate.id == body.template_id).first()
    if not tpl:
        tpl = PipelineTemplate(name=body.name or f"Template-{_now().strftime('%H%M%S')}", description=body.description)
        db.add(tpl)
        db.flush()

    max_v = (
        db.query(PipelineTemplateVersion)
        .filter(PipelineTemplateVersion.template_id == tpl.id)
        .order_by(PipelineTemplateVersion.version_number.desc())
        .first()
    )
    next_num = (max_v.version_number + 1) if max_v else 1
    ver = PipelineTemplateVersion(
        template_id=tpl.id,
        version_number=next_num,
        status="canary" if body.canary_percent > 0 else "draft",
        config_json=json.dumps(body.config, indent=2),
        changelog=body.changelog,
        created_by=ctx.staff.id,
    )
    db.add(ver)
    db.flush()
    if body.canary_percent > 0:
        tpl.canary_version_id = ver.id
        tpl.canary_percent = body.canary_percent
    db.commit()

    record_audit_event(
        db,
        action="config.pipeline_version_created",
        resource_type="pipeline_template_version",
        resource_id=ver.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"template_id": tpl.id, "version_number": next_num, "canary_percent": body.canary_percent},
        reason=body.changelog,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"template_id": tpl.id, "version_id": ver.id, "version_number": next_num, "status": ver.status}


@router.post("/admin/pipeline-templates/versions/{version_id}/publish")
async def publish_pipeline_version(
    version_id: str,
    canary_percent: int = Query(100, ge=1, le=100),
    body: ReasonOnlyRequest = ...,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    ver = db.query(PipelineTemplateVersion).filter(PipelineTemplateVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="Pipeline template version not found.")
    tpl = db.query(PipelineTemplate).filter(PipelineTemplate.id == ver.template_id).first()
    if not tpl:
        raise HTTPException(status_code=404, detail="Pipeline template not found.")

    prev_active = tpl.active_version_id
    if canary_percent < 100:
        ver.status = "canary"
        tpl.canary_version_id = ver.id
        tpl.canary_percent = canary_percent
    else:
        if prev_active and prev_active != ver.id:
            old = db.query(PipelineTemplateVersion).filter(PipelineTemplateVersion.id == prev_active).first()
            if old:
                old.status = "retired"
        ver.status = "published"
        ver.published_at = _now()
        tpl.active_version_id = ver.id
        tpl.canary_version_id = None
        tpl.canary_percent = 0
    db.commit()

    record_audit_event(
        db,
        action="config.pipeline_publish",
        resource_type="pipeline_template",
        resource_id=tpl.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before={"active_version_id": prev_active},
        after={"active_version_id": tpl.active_version_id, "canary_percent": tpl.canary_percent},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"template_id": tpl.id, "active_version_id": tpl.active_version_id, "canary_percent": tpl.canary_percent}


@router.post("/admin/pipeline-templates/{template_id}/rollback")
async def rollback_pipeline_template(
    template_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    tpl = db.query(PipelineTemplate).filter(PipelineTemplate.id == template_id).first()
    if not tpl:
        raise HTTPException(status_code=404, detail="Pipeline template not found.")
    versions = (
        db.query(PipelineTemplateVersion)
        .filter(PipelineTemplateVersion.template_id == tpl.id)
        .order_by(PipelineTemplateVersion.version_number.desc())
        .all()
    )
    target = next((v for v in versions if v.id != tpl.active_version_id and v.status in {"retired", "published"}), None)
    if not target:
        raise HTTPException(status_code=400, detail="No previous published version available for rollback.")

    prev = tpl.active_version_id
    if prev:
        cur = db.query(PipelineTemplateVersion).filter(PipelineTemplateVersion.id == prev).first()
        if cur:
            cur.status = "retired"
    target.status = "published"
    tpl.active_version_id = target.id
    tpl.canary_version_id = None
    tpl.canary_percent = 0
    db.commit()

    record_audit_event(
        db,
        action="config.pipeline_rollback",
        resource_type="pipeline_template",
        resource_id=tpl.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before={"active_version_id": prev},
        after={"active_version_id": target.id},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"template_id": tpl.id, "rolled_back_to_version": target.version_number}


# ---------------------------------------------------------------------------
# 10.3 Provider Credentials (Pointer References Only)
# ---------------------------------------------------------------------------


@router.get("/admin/credentials")
async def list_provider_credentials(
    ctx: StaffContext = Depends(require_permission("config", "R")),
    db: Session = Depends(get_admin_db),
):
    creds = db.query(ProviderCredentialRef).order_by(ProviderCredentialRef.priority.asc()).all()
    return {
        "items": [
            {
                "credential_id": c.id,
                "provider": c.provider,
                "purpose": c.purpose,
                "secret_ref": c.secret_ref,
                "priority": c.priority,
                "rate_limit_tier": c.rate_limit_tier,
                "monthly_budget_usd": c.monthly_budget_usd,
                "status": c.status,
                "last_rotated_at": c.last_rotated_at.isoformat(),
                "rotation_due_at": c.rotation_due_at.isoformat() if c.rotation_due_at else None,
                "last_health_status": c.last_health_status,
            }
            for c in creds
        ]
    }


@router.post("/admin/credentials/{cred_id}/rotate")
async def request_credential_rotation(
    cred_id: str,
    body: CredentialActionRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    cred = db.query(ProviderCredentialRef).filter(ProviderCredentialRef.id == cred_id).first()
    if not cred:
        raise HTTPException(status_code=404, detail="Provider credential reference not found.")
    require_step_up(ctx)
    if not requires_peer_approval(ctx):
        exec_result = execute_critical_action_directly(
            db,
            ctx=ctx,
            action="credential.rotate_provider_key",
            resource_type="provider_credential",
            resource_id=cred.id,
            tenant_id=None,
            reason=body.reason,
            payload={"provider": cred.provider, "secret_ref": body.secret_ref or cred.secret_ref},
        )
        return {"status": "executed", **exec_result}
    approval = create_approval_request(
        db,
        ctx=ctx,
        action="credential.rotate_provider_key",
        resource_type="provider_credential",
        resource_id=cred.id,
        tenant_id=None,
        reason=body.reason,
        payload={"provider": cred.provider, "secret_ref": body.secret_ref or cred.secret_ref},
    )
    return {"status": "pending_approval", "approval_id": approval.approval_id}


@router.post("/admin/credentials/{cred_id}/test")
async def test_provider_credential(
    cred_id: str,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    cred = db.query(ProviderCredentialRef).filter(ProviderCredentialRef.id == cred_id).first()
    if not cred:
        raise HTTPException(status_code=404, detail="Credential reference not found.")
    configured = True
    if cred.secret_ref.startswith("env://"):
        env_var = cred.secret_ref[len("env://") :]
        val = os.getenv(env_var, "").strip()
        configured = bool(val) and not val.startswith("your_")
    cred.last_health_check_at = _now()
    cred.last_health_status = "healthy" if configured else "unconfigured"
    db.commit()
    return {"credential_id": cred.id, "provider": cred.provider, "status": cred.last_health_status}


# ---------------------------------------------------------------------------
# 10.4 Feature Flags, Rate Limits, Maintenance & System Settings
# ---------------------------------------------------------------------------


@router.get("/admin/feature-flags")
async def list_feature_flags(
    ctx: StaffContext = Depends(require_permission("config", "R")),
    db: Session = Depends(get_admin_db),
):
    flags = db.query(FeatureFlag).order_by(FeatureFlag.key.asc()).all()
    history = db.query(FeatureFlagHistory).order_by(FeatureFlagHistory.created_at.desc()).limit(50).all()
    return {
        "items": [
            {
                "key": f.key,
                "description": f.description,
                "default_state": f.default_state,
                "is_kill_switch": f.is_kill_switch,
                "targeting_mode": f.targeting_mode,
                "targeting": json.loads(f.targeting_json or "{}"),
                "owner": f.owner,
                "updated_at": f.updated_at.isoformat(),
            }
            for f in flags
        ],
        "history": [
            {
                "id": h.id,
                "flag_key": h.flag_key,
                "changed_by": h.changed_by,
                "before": json.loads(h.before_json) if h.before_json else None,
                "after": json.loads(h.after_json) if h.after_json else None,
                "reason": h.reason,
                "created_at": h.created_at.isoformat(),
            }
            for h in history
        ],
    }


@router.put("/admin/feature-flags")
async def upsert_feature_flag(
    body: FeatureFlagUpdateRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    flag = db.query(FeatureFlag).filter(FeatureFlag.key == body.key).first()
    before = (
        {"default_state": flag.default_state, "targeting_mode": flag.targeting_mode}
        if flag
        else None
    )
    if not flag:
        flag = FeatureFlag(
            key=body.key,
            description=body.description or body.key,
            owner=ctx.staff.email,
        )
        db.add(flag)
    if body.description is not None:
        flag.description = body.description
    flag.default_state = body.default_state
    flag.is_kill_switch = body.is_kill_switch
    flag.targeting_mode = body.targeting_mode
    flag.targeting_json = json.dumps(body.targeting)

    after = {"default_state": flag.default_state, "targeting_mode": flag.targeting_mode, "is_kill_switch": flag.is_kill_switch}
    db.add(
        FeatureFlagHistory(
            flag_key=flag.key,
            changed_by=ctx.staff.id,
            before_json=json.dumps(before) if before else None,
            after_json=json.dumps(after),
            reason=body.reason,
        )
    )
    db.commit()

    record_audit_event(
        db,
        action="config.feature_flag_updated",
        resource_type="feature_flag",
        resource_id=flag.key,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before=before,
        after=after,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"key": flag.key, **after}


@router.get("/admin/maintenance")
async def get_maintenance_and_settings(
    ctx: StaffContext = Depends(require_permission("config", "R")),
    db: Session = Depends(get_admin_db),
):
    windows = db.query(MaintenanceWindow).all()
    anns = db.query(Announcement).order_by(Announcement.created_at.desc()).limit(25).all()
    rules = db.query(RateLimitRule).all()
    sys_settings = db.query(SystemSetting).all()
    return {
        "maintenance_windows": [
            {"id": w.id, "scope": w.scope, "mode": w.mode, "enabled": w.enabled, "message": w.message}
            for w in windows
        ],
        "announcements": [
            {
                "id": a.id,
                "title": a.title,
                "body": a.body,
                "severity": a.severity,
                "target_scope": a.target_scope,
                "active": a.active,
                "starts_at": a.starts_at.isoformat(),
            }
            for a in anns
        ],
        "rate_limits": [
            {
                "id": r.id,
                "scope": r.scope,
                "endpoint_pattern": r.endpoint_pattern,
                "rps": r.rps,
                "burst": r.burst,
                "concurrency": r.concurrency,
                "tokens_per_min": r.tokens_per_min,
                "fair_share_weight": r.fair_share_weight,
            }
            for r in rules
        ],
        "system_settings": {s.key: json.loads(s.value_json) for s in sys_settings},
    }


@router.put("/admin/maintenance")
async def update_maintenance_mode(
    body: MaintenanceUpdateRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    win = db.query(MaintenanceWindow).filter(MaintenanceWindow.scope == body.scope).first()
    before = {"enabled": win.enabled, "mode": win.mode} if win else None
    if not win:
        win = MaintenanceWindow(scope=body.scope, mode=body.mode, enabled=body.enabled, message=body.message, updated_by=ctx.staff.id)
        db.add(win)
    else:
        win.mode = body.mode
        win.enabled = body.enabled
        win.message = body.message
        win.updated_by = ctx.staff.id
    db.commit()

    record_audit_event(
        db,
        action="config.maintenance_updated",
        resource_type="maintenance_window",
        resource_id=win.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before=before,
        after={"scope": win.scope, "enabled": win.enabled, "mode": win.mode},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"id": win.id, "scope": win.scope, "enabled": win.enabled, "mode": win.mode, "message": win.message}


@router.post("/admin/announcements", status_code=201)
async def create_announcement(
    body: AnnouncementCreateRequest,
    ctx: StaffContext = Depends(require_permission("config", "W")),
    db: Session = Depends(get_admin_db),
):
    ann = Announcement(
        title=body.title,
        body=body.body,
        severity=body.severity,
        target_scope=body.target_scope,
        created_by=ctx.staff.id,
    )
    db.add(ann)
    db.commit()
    record_audit_event(
        db,
        action="config.announcement_created",
        resource_type="announcement",
        resource_id=ann.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"title": ann.title, "severity": ann.severity},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"id": ann.id, "title": ann.title, "severity": ann.severity}
