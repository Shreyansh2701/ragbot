"""
Module 14: Abuse & Fraud endpoints.
Signup risk queue, usage abuse feed, content policy metadata flags (no text),
and email/domain/IP/origin blocklists.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.database import get_admin_db
from admin.backend.dependencies import StaffContext, require_permission
from admin.backend.models import AbuseFlag, BlocklistEntry, _now
from admin.backend.schemas import AbuseResolveRequest, BlocklistCreateRequest

router = APIRouter(prefix="/admin/abuse", tags=["Abuse & Fraud"])


@router.get("")
async def get_abuse_overview(
    ctx: StaffContext = Depends(require_permission("abuse_fraud", "R")),
    db: Session = Depends(get_admin_db),
):
    flags = db.query(AbuseFlag).order_by(AbuseFlag.risk_score.desc(), AbuseFlag.created_at.desc()).limit(100).all()
    blocklist = db.query(BlocklistEntry).order_by(BlocklistEntry.created_at.desc()).all()
    return {
        "flags": [
            {
                "abuse_flag_id": f.id,
                "tenant_id": f.tenant_id,
                "type": f.flag_type,
                "risk_score": f.risk_score,
                "signals": json.loads(f.signals_json),
                "category": f.category,
                "status": f.status,
                "resolution": f.resolution,
                "created_at": f.created_at.isoformat(),
            }
            for f in flags
        ],
        "blocklist": [
            {
                "id": b.id,
                "type": b.entry_type,
                "value": b.value,
                "reason": b.reason,
                "created_at": b.created_at.isoformat(),
            }
            for b in blocklist
        ],
    }


@router.post("/flags/{flag_id}/resolve")
async def resolve_abuse_flag(
    flag_id: str,
    body: AbuseResolveRequest,
    ctx: StaffContext = Depends(require_permission("abuse_fraud", "W")),
    db: Session = Depends(get_admin_db),
):
    flag = db.query(AbuseFlag).filter(AbuseFlag.id == flag_id).first()
    if not flag:
        raise HTTPException(status_code=404, detail="Abuse flag not found.")
    flag.status = body.status
    flag.resolution = body.resolution
    flag.reviewer_id = ctx.staff.id
    if body.status in {"cleared", "actioned"}:
        flag.resolved_at = _now()
    db.commit()
    record_audit_event(
        db,
        action="abuse.flag_resolved",
        resource_type="abuse_flag",
        resource_id=flag.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=flag.tenant_id,
        after={"status": flag.status},
        reason=body.resolution,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"abuse_flag_id": flag.id, "status": flag.status}


@router.post("/blocklist", status_code=201)
async def add_blocklist_entry(
    body: BlocklistCreateRequest,
    ctx: StaffContext = Depends(require_permission("abuse_fraud", "W")),
    db: Session = Depends(get_admin_db),
):
    entry = BlocklistEntry(
        entry_type=body.entry_type,
        value=body.value.strip().lower(),
        reason=body.reason,
        added_by=ctx.staff.id,
    )
    db.add(entry)
    db.commit()
    record_audit_event(
        db,
        action="abuse.blocklist_add",
        resource_type="blocklist",
        resource_id=entry.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"type": entry.entry_type, "value": entry.value},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"id": entry.id, "type": entry.entry_type, "value": entry.value}


@router.delete("/blocklist/{entry_id}", status_code=204)
async def remove_blocklist_entry(
    entry_id: str,
    ctx: StaffContext = Depends(require_permission("abuse_fraud", "W")),
    db: Session = Depends(get_admin_db),
):
    entry = db.query(BlocklistEntry).filter(BlocklistEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Blocklist entry not found.")
    val = entry.value
    db.delete(entry)
    db.commit()
    record_audit_event(
        db,
        action="abuse.blocklist_remove",
        resource_type="blocklist",
        resource_id=entry_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before={"value": val},
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
