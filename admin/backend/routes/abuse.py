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
from admin.backend.dependencies import (
    StaffContext,
    enforce_tenant_scope,
    require_fleet_wide_staff,
    require_permission,
)
from admin.backend.models import BlocklistEntry
from admin.backend.schemas import BlocklistCreateRequest

router = APIRouter(prefix="/admin/abuse", tags=["Abuse & Fraud"])


@router.get("")
async def get_abuse_overview(
    ctx: StaffContext = Depends(require_permission("abuse_fraud", "R")),
    db: Session = Depends(get_admin_db),
):
    assigned = ctx.staff.get_assigned_tenants()
    blocklist = db.query(BlocklistEntry).order_by(BlocklistEntry.created_at.desc()).all() if assigned is None else []
    return {
        "flags": [],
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


@router.post("/blocklist", status_code=201)
async def add_blocklist_entry(
    body: BlocklistCreateRequest,
    ctx: StaffContext = Depends(require_permission("abuse_fraud", "W")),
    db: Session = Depends(get_admin_db),
):
    require_fleet_wide_staff(ctx)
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
    require_fleet_wide_staff(ctx)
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
