"""
Module 10: Security, Isolation & Compliance endpoints.
- Cross-tenant canary isolation verification runner (real DB & Qdrant boundary checks)
- Encryption / KMS / BYOK rotation
- PII policy configuration
- Data residency map & HIPAA BAA / GDPR DPA flags
- DSAR queue with Legal Hold blocking
- SOC 2 / GDPR / HIPAA compliance control evidence & reports
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.config import admin_settings
from admin.backend.database import get_admin_db
from admin.backend.dependencies import (
    StaffContext,
    enforce_tenant_scope,
    require_fleet_wide_staff,
    require_permission,
    require_step_up,
)
from admin.backend.models import (
    ControlEvidence,
    DsarRequest,
    EncryptionRecord,
    IsolationTestRun,
    LegalHold,
    PiiPolicy,
    SubProcessor,
    Tenant,
    _now,
)
from admin.backend.schemas import (
    DsarCreateRequest,
    LegalHoldRequest,
    PiiPolicyUpdateRequest,
    ReasonOnlyRequest,
)
from app.db.crud import get_owned_kb, list_kbs_for_user
from app.db.models import KnowledgeBase

router = APIRouter(tags=["Security & Compliance"])


@router.get("/admin/security/overview")
async def get_security_and_compliance_overview(
    ctx: StaffContext = Depends(require_permission("security_compliance", "R")),
    db: Session = Depends(get_admin_db),
):
    assigned = ctx.staff.get_assigned_tenants()
    t_q = db.query(Tenant)
    enc_q = db.query(EncryptionRecord)
    iso_q = db.query(IsolationTestRun)
    pii_q = db.query(PiiPolicy)
    holds_q = db.query(LegalHold)
    dsars_q = db.query(DsarRequest)
    if assigned is not None:
        t_q = t_q.filter(Tenant.id.in_(assigned))
        enc_q = enc_q.filter(EncryptionRecord.tenant_id.in_(assigned))
        iso_q = iso_q.filter((IsolationTestRun.tenant_a.in_(assigned)) | (IsolationTestRun.tenant_b.in_(assigned)))
        pii_q = pii_q.filter(PiiPolicy.tenant_id.in_(assigned))
        holds_q = holds_q.filter(LegalHold.tenant_id.in_(assigned))
        dsars_q = dsars_q.filter(DsarRequest.tenant_id.in_(assigned))

    tenants = t_q.all()
    encs = {e.tenant_id: e for e in enc_q.all()}
    iso_runs = iso_q.order_by(IsolationTestRun.started_at.desc()).limit(30).all()
    pii_rows = pii_q.all()
    controls = db.query(ControlEvidence).all() if assigned is None else []
    subprocs = db.query(SubProcessor).all()
    holds = holds_q.order_by(LegalHold.placed_at.desc()).all()
    dsars = dsars_q.order_by(DsarRequest.received_at.desc()).all()

    pass_cnt = sum(1 for r in iso_runs if r.result == "pass")
    pass_rate = round((pass_cnt / max(1, len(iso_runs))) * 100.0, 1) if iso_runs else 100.0

    return {
        "kpis": {
            "isolation_pass_rate_pct": pass_rate,
            "tenants_with_kms_pct": round((len(encs) / max(1, len(tenants))) * 100.0, 1),
            "controls_passing_pct": round((sum(1 for c in controls if c.status == "passing") / max(1, len(controls))) * 100.0, 1),
            "open_findings_count": 0,
            "active_legal_holds": sum(1 for h in holds if h.released_at is None),
            "open_dsars": sum(1 for d in dsars if d.status in {"open", "in_progress"}),
        },
        "isolation_posture": [
            {
                "tenant_id": t.id,
                "tenant_name": t.name,
                "isolation_tier": t.isolation_tier,
                "data_residency": t.data_residency,
                "kms_key_id": encs[t.id].kms_key_id if t.id in encs else t.kms_key_id,
                "key_version": encs[t.id].key_version if t.id in encs else 1,
                "byok": encs[t.id].byok if t.id in encs else False,
                "encryption_status": encs[t.id].status if t.id in encs else "active",
            }
            for t in tenants
        ],
        "isolation_runs": [
            {
                "run_id": r.run_id,
                "scenario": r.scenario,
                "tenant_a": r.tenant_a,
                "tenant_b": r.tenant_b,
                "result": r.result,
                "leaked_records_count": r.leaked_records_count,
                "trace_id": r.trace_id,
                "finished_at": r.finished_at.isoformat(),
            }
            for r in iso_runs
        ],
        "pii_policies": [
            {
                "id": p.id,
                "tenant_id": p.tenant_id,
                "entity_types": json.loads(p.entity_types_json),
                "confidence_threshold": p.confidence_threshold,
                "action_ingest": p.action_ingest,
                "action_query": p.action_query,
                "action_response": p.action_response,
                "detections_30d": p.detections_30d,
            }
            for p in pii_rows
        ],
        "controls": [
            {
                "control_id": c.control_id,
                "framework": c.framework,
                "title": c.title,
                "status": c.status,
                "owner": c.owner,
                "last_verified_at": c.last_verified_at.isoformat(),
            }
            for c in controls
        ],
        "sub_processors": [
            {
                "name": s.name,
                "purpose": s.purpose,
                "data_types": s.data_types,
                "region": s.region,
                "dpa_url": s.dpa_url,
            }
            for s in subprocs
        ],
        "findings": [],
    }


@router.get("/admin/isolation-tests")
async def list_isolation_tests(
    ctx: StaffContext = Depends(require_permission("security_compliance", "R")),
    db: Session = Depends(get_admin_db),
):
    q = db.query(IsolationTestRun)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter((IsolationTestRun.tenant_a.in_(assigned)) | (IsolationTestRun.tenant_b.in_(assigned)))
    runs = q.order_by(IsolationTestRun.started_at.desc()).limit(50).all()
    return {
        "items": [
            {
                "run_id": r.run_id,
                "scenario": r.scenario,
                "tenant_a": r.tenant_a,
                "tenant_b": r.tenant_b,
                "result": r.result,
                "leaked_records_count": r.leaked_records_count,
                "trace_id": r.trace_id,
                "finished_at": r.finished_at.isoformat(),
            }
            for r in runs
        ]
    }


@router.post("/admin/isolation-tests/run", status_code=201)
async def run_isolation_verification(
    tenant_a: Optional[str] = None,
    tenant_b: Optional[str] = None,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    """
    Execute real cross-tenant isolation verification probes against the DB ownership layer
    and Qdrant collection naming invariants.
    """
    if tenant_a:
        enforce_tenant_scope(ctx, tenant_a)
    if tenant_b:
        enforce_tenant_scope(ctx, tenant_b)
    if not tenant_a and not tenant_b:
        require_fleet_wide_staff(ctx)
    kbs = db.query(KnowledgeBase).all()
    leaked = 0
    details = []

    # 1. Verify Qdrant collection names are globally unique per KB and never shared across owners
    col_owners: dict[str, set[str]] = {}
    for kb in kbs:
        col_owners.setdefault(kb.qdrant_col, set()).add(kb.owner_id)
    shared_cols = [col for col, owners in col_owners.items() if len(owners) > 1]
    if shared_cols:
        leaked += len(shared_cols)
        details.append(f"Shared collection detected: {shared_cols}")

    # 2. Cross-tenant get_owned_kb probe between two distinct owners
    owners = sorted({kb.owner_id for kb in kbs})
    t_a = tenant_a or (owners[0] if len(owners) >= 1 else None)
    t_b = tenant_b or (owners[1] if len(owners) >= 2 else None)
    if t_a and t_b and t_a != t_b:
        a_kbs = list_kbs_for_user(db, t_a)
        for kb in a_kbs:
            if get_owned_kb(db, kb.id, t_b) is not None:
                leaked += 1
                details.append(f"Cross-tenant KB access leak: {kb.id} accessible to {t_b}")

    run = IsolationTestRun(
        scenario="cross_tenant_db_and_collection_probe",
        tenant_a=t_a,
        tenant_b=t_b,
        result="pass" if leaked == 0 else "fail",
        leaked_records_count=leaked,
        details_json=json.dumps({"checks_run": 2, "kbs_inspected": len(kbs), "findings": details}),
        trace_id=f"iso_{uuid.uuid4().hex[:12]}",
        triggered_by=ctx.staff.id,
        finished_at=_now(),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    record_audit_event(
        db,
        action="security.isolation_test_run",
        resource_type="isolation_test_run",
        resource_id=run.run_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"result": run.result, "leaked_records_count": leaked},
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {
        "run_id": run.run_id,
        "result": run.result,
        "leaked_records_count": run.leaked_records_count,
        "trace_id": run.trace_id,
    }


@router.post("/admin/encryption/{tenant_id}/rotate")
async def rotate_tenant_kms_key(
    tenant_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    enforce_tenant_scope(ctx, tenant_id)
    require_step_up(ctx)
    enc = db.query(EncryptionRecord).filter(EncryptionRecord.tenant_id == tenant_id).first()
    if not enc:
        raise HTTPException(status_code=404, detail="Encryption record not found.")

    if not admin_settings.KMS_ENDPOINT:
        record_audit_event(
            db,
            action="security.kms_key_rotate_unavailable",
            resource_type="encryption_record",
            resource_id=enc.id,
            actor_id=ctx.staff.id,
            actor_role=ctx.role,
            tenant_id=tenant_id,
            outcome="failed",
            reason=body.reason,
            ip_address=ctx.client_ip,
            request_id=ctx.request_id,
            session_id=ctx.session.id,
        )
        raise HTTPException(
            status_code=501,
            detail="No external KMS service is configured (ADMIN_KMS_ENDPOINT). Key rotation was not performed.",
        )

    import httpx

    endpoint = admin_settings.KMS_ENDPOINT.rstrip("/")
    if admin_settings.is_production and not endpoint.startswith("https://"):
        raise HTTPException(
            status_code=500,
            detail="ADMIN_KMS_ENDPOINT must use https:// in production.",
        )

    headers = {}
    if admin_settings.KMS_API_KEY:
        headers["Authorization"] = f"Bearer {admin_settings.KMS_API_KEY}"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                f"{endpoint}/keys/{enc.kms_key_id}/rotate",
                headers=headers,
                json={"tenant_id": tenant_id, "reason": body.reason},
            )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"KMS rotation request failed: {exc}")
    if resp.status_code < 200 or resp.status_code >= 300:
        raise HTTPException(status_code=502, detail=f"KMS rejected rotation with HTTP {resp.status_code}.")

    enc.key_version += 1
    enc.last_rotated_at = _now()
    enc.next_rotation_due = _now() + timedelta(days=90)
    db.commit()
    record_audit_event(
        db,
        action="security.kms_key_rotated",
        resource_type="encryption_record",
        resource_id=enc.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant_id,
        after={"key_version": enc.key_version},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"tenant_id": tenant_id, "kms_key_id": enc.kms_key_id, "key_version": enc.key_version}


@router.put("/admin/pii-policy")
async def update_pii_policy(
    body: PiiPolicyUpdateRequest,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    if body.tenant_id:
        enforce_tenant_scope(ctx, body.tenant_id)
    else:
        require_fleet_wide_staff(ctx)
    policy = db.query(PiiPolicy).filter(PiiPolicy.tenant_id == body.tenant_id).first()
    if not policy:
        policy = PiiPolicy(tenant_id=body.tenant_id)
        db.add(policy)
    policy.entity_types_json = json.dumps(body.entity_types)
    policy.confidence_threshold = body.confidence_threshold
    policy.action_ingest = body.action_ingest
    policy.action_query = body.action_query
    policy.action_response = body.action_response
    db.commit()
    record_audit_event(
        db,
        action="security.pii_policy_updated",
        resource_type="pii_policy",
        resource_id=policy.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=body.tenant_id,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"id": policy.id, "tenant_id": policy.tenant_id, "action_ingest": policy.action_ingest}


@router.get("/admin/dsar")
async def list_dsar_requests(
    ctx: StaffContext = Depends(require_permission("security_compliance", "R")),
    db: Session = Depends(get_admin_db),
):
    dsar_q = db.query(DsarRequest)
    hold_q = db.query(LegalHold)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        dsar_q = dsar_q.filter(DsarRequest.tenant_id.in_(assigned))
        hold_q = hold_q.filter(LegalHold.tenant_id.in_(assigned))
    rows = dsar_q.order_by(DsarRequest.received_at.desc()).all()
    holds = hold_q.order_by(LegalHold.placed_at.desc()).all()
    return {
        "dsar_requests": [
            {
                "dsar_id": d.dsar_id,
                "tenant_id": d.tenant_id,
                "type": d.request_type,
                "subject_ref": d.subject_ref,
                "status": d.status,
                "received_at": d.received_at.isoformat(),
                "due_at": d.due_at.isoformat(),
                "completed_at": d.completed_at.isoformat() if d.completed_at else None,
            }
            for d in rows
        ],
        "legal_holds": [
            {
                "hold_id": h.hold_id,
                "tenant_id": h.tenant_id,
                "scope": h.scope,
                "reason": h.reason,
                "placed_by": h.placed_by,
                "placed_at": h.placed_at.isoformat(),
                "released_at": h.released_at.isoformat() if h.released_at else None,
            }
            for h in holds
        ],
    }


@router.post("/admin/dsar", status_code=201)
async def create_dsar_request(
    body: DsarCreateRequest,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    enforce_tenant_scope(ctx, body.tenant_id)
    req = DsarRequest(
        tenant_id=body.tenant_id,
        request_type=body.request_type,
        subject_ref=body.subject_ref,
        due_at=_now() + timedelta(days=30),
    )
    db.add(req)
    db.commit()
    record_audit_event(
        db,
        action="security.dsar_created",
        resource_type="dsar_request",
        resource_id=req.dsar_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=body.tenant_id,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"dsar_id": req.dsar_id, "status": req.status, "due_at": req.due_at.isoformat()}


@router.post("/admin/dsar/{dsar_id}/complete")
async def complete_dsar_request(
    dsar_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    dsar = db.query(DsarRequest).filter(DsarRequest.dsar_id == dsar_id).first()
    if not dsar:
        raise HTTPException(status_code=404, detail="DSAR request not found.")
    enforce_tenant_scope(ctx, dsar.tenant_id)
    if dsar.request_type == "erasure":
        hold = (
            db.query(LegalHold)
            .filter(LegalHold.tenant_id == dsar.tenant_id, LegalHold.released_at.is_(None))
            .first()
        )
        if hold:
            dsar.status = "blocked_legal_hold"
            db.commit()
            raise HTTPException(status_code=409, detail="DSAR erasure blocked by active Legal Hold.")
    dsar.status = "completed"
    dsar.completed_at = _now()
    dsar.processed_by = ctx.staff.id
    db.commit()
    record_audit_event(
        db,
        action="security.dsar_completed",
        resource_type="dsar_request",
        resource_id=dsar.dsar_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=dsar.tenant_id,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"dsar_id": dsar.dsar_id, "status": dsar.status}


@router.post("/admin/legal-holds", status_code=201)
async def place_legal_hold(
    body: LegalHoldRequest,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    enforce_tenant_scope(ctx, body.tenant_id)
    hold = LegalHold(
        tenant_id=body.tenant_id,
        scope=body.scope,
        reason=body.reason,
        placed_by=ctx.staff.id,
    )
    db.add(hold)
    db.commit()
    record_audit_event(
        db,
        action="security.legal_hold_placed",
        resource_type="legal_hold",
        resource_id=hold.hold_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=body.tenant_id,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"hold_id": hold.hold_id, "tenant_id": hold.tenant_id}


@router.post("/admin/legal-holds/{hold_id}/release")
async def release_legal_hold(
    hold_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("security_compliance", "W")),
    db: Session = Depends(get_admin_db),
):
    hold = db.query(LegalHold).filter(LegalHold.hold_id == hold_id).first()
    if not hold:
        raise HTTPException(status_code=404, detail="Legal hold not found.")
    enforce_tenant_scope(ctx, hold.tenant_id)
    hold.released_at = _now()
    hold.released_by = ctx.staff.id
    db.commit()
    record_audit_event(
        db,
        action="security.legal_hold_released",
        resource_type="legal_hold",
        resource_id=hold.hold_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=hold.tenant_id,
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"hold_id": hold.hold_id, "released_at": hold.released_at.isoformat()}


@router.get("/admin/compliance/reports")
async def generate_compliance_report(
    framework: str = "SOC2",
    ctx: StaffContext = Depends(require_permission("security_compliance", "R")),
    db: Session = Depends(get_admin_db),
):
    require_fleet_wide_staff(ctx)
    controls = db.query(ControlEvidence).filter(ControlEvidence.framework == framework.upper()).all()
    return {
        "framework": framework.upper(),
        "generated_at": _now().isoformat(),
        "total_controls": len(controls),
        "passing": sum(1 for c in controls if c.status == "passing"),
        "controls": [
            {"control_id": c.control_id, "title": c.title, "status": c.status, "last_verified_at": c.last_verified_at.isoformat()}
            for c in controls
        ],
    }
