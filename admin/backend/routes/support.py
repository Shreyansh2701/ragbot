"""
Module 12: Support Tools endpoints.
Global search (by tenant name/ID, email, KB ID, request/trace ID, key prefix),
tenant support card, and metadata-only trace lookup (never raw query/answer without break-glass).
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.database import get_admin_db, iso_or_none, safe_json_loads
from admin.backend.dependencies import StaffContext, require_permission
from admin.backend.models import (
    ServiceTrace,
    StaffUser,
    Tenant,
    TenantNote,
    _now,
)
from admin.backend.schemas import SupportTicketReplyRequest, SupportTicketUpdateRequest
from admin.backend.seed import sync_tenants_from_users
from app.db.models import (
    ChatTrace,
    DocumentRecord,
    KnowledgeBase,
    SupportTicket,
    SupportTicketMessage,
    User,
    WidgetKey,
)

router = APIRouter(prefix="/admin/support", tags=["Support Tools"])


@router.get("/search")
async def global_support_search(
    q: str = Query(..., min_length=2, max_length=120),
    ctx: StaffContext = Depends(require_permission("support_tools", "R")),
    db: Session = Depends(get_admin_db),
):
    sync_tenants_from_users(db)
    term = q.strip()
    like = f"%{term}%"
    assigned = ctx.staff.get_assigned_tenants()

    t_q = db.query(Tenant).filter((Tenant.name.ilike(like)) | (Tenant.id.ilike(like)) | (Tenant.slug.ilike(like)))
    if assigned is not None:
        t_q = t_q.filter(Tenant.id.in_(assigned))
    tenants = t_q.limit(10).all()

    u_q = db.query(User).filter(User.email.ilike(like))
    if assigned is not None:
        u_q = u_q.filter((User.id.in_(assigned)) | (User.workspace_owner_id.in_(assigned)))
    users = u_q.limit(10).all()

    kb_q = db.query(KnowledgeBase).filter((KnowledgeBase.id.ilike(like)) | (KnowledgeBase.display_name.ilike(like)))
    if assigned is not None:
        kb_q = kb_q.filter(KnowledgeBase.owner_id.in_(assigned))
    kbs = kb_q.limit(10).all()

    keys = db.query(WidgetKey).filter(WidgetKey.key_prefix.ilike(like)).limit(10).all()
    traces = db.query(ChatTrace).filter(ChatTrace.id.ilike(like)).limit(10).all()
    tk_q = db.query(SupportTicket).filter(
        (SupportTicket.ticket_number.ilike(like))
        | (SupportTicket.subject.ilike(like))
        | (SupportTicket.created_by_email.ilike(like))
    )
    allowed_owners = _allowed_owner_ids_for_staff(ctx, db)
    if allowed_owners is not None:
        tk_q = tk_q.filter(SupportTicket.workspace_owner_id.in_(allowed_owners))
    tickets = tk_q.order_by(SupportTicket.created_at.desc()).limit(10).all()
    tenants_by_owner = _tenant_map_by_owner(db)

    return {
        "query": term,
        "tenants": [{"id": t.id, "name": t.name, "status": t.status} for t in tenants],
        "users": [{"id": u.id, "email": u.email, "tenant_id": u.get_workspace_owner_id()} for u in users],
        "knowledge_bases": [{"id": k.id, "name": k.display_name, "environment": k.environment, "tenant_id": k.owner_id} for k in kbs],
        "widget_keys": [{"id": wk.id, "key_prefix": wk.key_prefix, "kb_id": wk.kb_id, "environment": wk.environment} for wk in keys],
        "traces": [{"trace_id": tr.id, "kb_id": tr.kb_id, "tenant_id": tr.owner_id, "created_at": tr.created_at.isoformat()} for tr in traces],
        "tickets": [
            {
                "id": tk.id,
                "ticket_number": tk.ticket_number,
                "subject": tk.subject,
                "status": tk.status,
                "priority": tk.priority,
                "tenant_id": (tenants_by_owner.get(tk.workspace_owner_id).id if tenants_by_owner.get(tk.workspace_owner_id) else tk.workspace_owner_id),
            }
            for tk in tickets
        ],
    }


@router.get("/traces/{trace_or_request_id}")
async def lookup_trace_metadata(
    trace_or_request_id: str,
    ctx: StaffContext = Depends(require_permission("support_tools", "R")),
    db: Session = Depends(get_admin_db),
):
    """Metadata-only trace inspection (never reveals query or answer text)."""
    svc = (
        db.query(ServiceTrace)
        .filter((ServiceTrace.trace_id == trace_or_request_id) | (ServiceTrace.request_id == trace_or_request_id))
        .first()
    )
    if svc:
        return {
            "trace_id": svc.trace_id,
            "request_id": svc.request_id,
            "tenant_id": svc.tenant_id,
            "kb_id": svc.kb_id,
            "model_id": svc.model_id,
            "stage_timings_ms": {
                "embed": svc.embed_ms,
                "retrieval": svc.retrieval_ms,
                "rerank": svc.rerank_ms,
                "llm_ttft": svc.llm_ttft_ms,
                "total": svc.total_ms,
            },
            "retrieval_count": svc.retrieval_count,
            "error_code": svc.error_code,
            "content_redacted": True,
            "created_at": svc.created_at.isoformat(),
        }

    ct = db.query(ChatTrace).filter(ChatTrace.id == trace_or_request_id).first()
    if not ct:
        raise HTTPException(status_code=404, detail="Trace or request ID not found.")
    chunks = safe_json_loads(ct.retrieved_chunk_ids, [])
    return {
        "trace_id": ct.id,
        "tenant_id": ct.owner_id,
        "kb_id": ct.kb_id,
        "config_version": ct.config_version,
        "retrieval_count": len(chunks) if isinstance(chunks, list) else 0,
        "content_redacted": True,
        "created_at": iso_or_none(ct.created_at),
    }


@router.get("/stuck-jobs")
async def list_stuck_jobs(
    ctx: StaffContext = Depends(require_permission("support_tools", "R")),
    db: Session = Depends(get_admin_db),
):
    stuck_docs = (
        db.query(DocumentRecord)
        .filter(DocumentRecord.stage.in_(["queued", "uploading", "parsing", "chunking", "embedding", "failed"]))
        .order_by(DocumentRecord.updated_at.asc())
        .limit(50)
        .all()
    )
    notes = db.query(TenantNote).order_by(TenantNote.created_at.desc()).limit(30).all()
    return {
        "stuck_documents": [
            {
                "document_id": d.id,
                "tenant_id": d.owner_id,
                "kb_id": d.kb_id,
                "filename": d.filename,
                "stage": d.stage,
                "error_code": d.error_code,
                "updated_at": iso_or_none(d.updated_at, d.created_at),
            }
            for d in stuck_docs
        ],
        "recent_notes": [
            {
                "id": n.id,
                "tenant_id": n.tenant_id,
                "author_email": n.author_email,
                "body": n.body,
                "created_at": iso_or_none(n.created_at),
            }
            for n in notes
        ],
    }


def _tenant_map_by_owner(db: Session) -> dict[str, Tenant]:
    tenants = db.query(Tenant).all()
    out: dict[str, Tenant] = {}
    for t in tenants:
        out[t.id] = t
        if t.owner_user_id:
            out[t.owner_user_id] = t
    return out


def _allowed_owner_ids_for_staff(ctx: StaffContext, db: Session) -> Optional[set[str]]:
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is None:
        return None
    allowed = set(assigned)
    rows = db.query(Tenant).filter(Tenant.id.in_(assigned)).all()
    for t in rows:
        allowed.add(t.id)
        if t.owner_user_id:
            allowed.add(t.owner_user_id)
    return allowed


def _serialize_admin_ticket(
    db: Session,
    ticket: SupportTicket,
    tenants_by_owner: dict[str, Tenant],
    *,
    msg_count: Optional[int] = None,
    include_messages: bool = False,
) -> dict:
    tenant = tenants_by_owner.get(ticket.workspace_owner_id)
    if include_messages:
        msgs = (
            db.query(SupportTicketMessage)
            .filter(SupportTicketMessage.ticket_id == ticket.id)
            .order_by(SupportTicketMessage.created_at.asc())
            .all()
        )
        total_msgs = len(msgs)
    else:
        msgs = []
        total_msgs = (
            msg_count
            if msg_count is not None
            else db.query(SupportTicketMessage).filter(SupportTicketMessage.ticket_id == ticket.id).count()
        )

    out = {
        "id": ticket.id,
        "ticket_number": ticket.ticket_number,
        "workspace_owner_id": ticket.workspace_owner_id,
        "tenant_id": tenant.id if tenant else ticket.workspace_owner_id,
        "tenant_name": tenant.name if tenant else ticket.created_by_email,
        "created_by_email": ticket.created_by_email,
        "subject": ticket.subject,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "kb_id": ticket.kb_id,
        "trace_id": ticket.trace_id,
        "assigned_staff_id": ticket.assigned_staff_id,
        "assigned_staff_email": ticket.assigned_staff_email,
        "message_count": total_msgs,
        "last_reply_at": iso_or_none(ticket.last_reply_at),
        "resolved_at": iso_or_none(ticket.resolved_at),
        "created_at": iso_or_none(ticket.created_at),
        "updated_at": iso_or_none(ticket.updated_at),
    }
    if include_messages:
        out["messages"] = [
            {
                "id": m.id,
                "author_type": m.author_type,
                "author_id": m.author_id,
                "author_email": m.author_email,
                "author_name": m.author_name,
                "body": m.body,
                "is_internal": bool(m.is_internal),
                "created_at": iso_or_none(m.created_at),
            }
            for m in msgs
        ]
    return out


@router.get("/tickets")
async def list_support_tickets(
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    tenant_id: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    ctx: StaffContext = Depends(require_permission("support_tools", "R")),
    db: Session = Depends(get_admin_db),
):
    """List customer support tickets visible to platform owners and support/ops staff."""
    sync_tenants_from_users(db)
    tenants_by_owner = _tenant_map_by_owner(db)
    allowed_owners = _allowed_owner_ids_for_staff(ctx, db)

    base_q = db.query(SupportTicket)
    if allowed_owners is not None:
        base_q = base_q.filter(SupportTicket.workspace_owner_id.in_(allowed_owners))

    all_visible = base_q.all()
    counts = {
        "total": len(all_visible),
        "open": sum(1 for t in all_visible if t.status == "open"),
        "in_progress": sum(1 for t in all_visible if t.status == "in_progress"),
        "waiting_on_customer": sum(1 for t in all_visible if t.status == "waiting_on_customer"),
        "resolved": sum(1 for t in all_visible if t.status == "resolved"),
        "closed": sum(1 for t in all_visible if t.status == "closed"),
    }

    filt_q = base_q
    if status and status != "all":
        filt_q = filt_q.filter(SupportTicket.status == status)
    if priority and priority != "all":
        filt_q = filt_q.filter(SupportTicket.priority == priority)
    if tenant_id:
        t_match = db.query(Tenant).filter(Tenant.id == tenant_id).first()
        target_owner = t_match.owner_user_id if (t_match and t_match.owner_user_id) else tenant_id
        filt_q = filt_q.filter(
            (SupportTicket.workspace_owner_id == target_owner)
            | (SupportTicket.workspace_owner_id == tenant_id)
        )
    if q and q.strip():
        like = f"%{q.strip()}%"
        filt_q = filt_q.filter(
            (SupportTicket.ticket_number.ilike(like))
            | (SupportTicket.subject.ilike(like))
            | (SupportTicket.created_by_email.ilike(like))
        )

    tickets = filt_q.order_by(SupportTicket.updated_at.desc(), SupportTicket.created_at.desc()).limit(100).all()
    ticket_ids = [t.id for t in tickets]
    msg_counts: dict[str, int] = {}
    if ticket_ids:
        rows = (
            db.query(SupportTicketMessage.ticket_id, func.count(SupportTicketMessage.id))
            .filter(SupportTicketMessage.ticket_id.in_(ticket_ids))
            .group_by(SupportTicketMessage.ticket_id)
            .all()
        )
        msg_counts = {tid: int(cnt) for tid, cnt in rows}

    staff_list = (
        db.query(StaffUser)
        .filter(StaffUser.status == "active")
        .order_by(StaffUser.name.asc())
        .all()
    )
    return {
        "counts": counts,
        "items": [
            _serialize_admin_ticket(db, tk, tenants_by_owner, msg_count=msg_counts.get(tk.id, 0))
            for tk in tickets
        ],
        "assignable_staff": [
            {"id": s.id, "name": s.name, "email": s.email, "role_id": s.role_id}
            for s in staff_list
        ],
    }


@router.get("/tickets/{ticket_id}")
async def get_support_ticket_detail(
    ticket_id: str,
    ctx: StaffContext = Depends(require_permission("support_tools", "R")),
    db: Session = Depends(get_admin_db),
):
    """Fetch full customer ticket thread (including internal staff notes) for Super Admin."""
    sync_tenants_from_users(db)
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found.")
    allowed_owners = _allowed_owner_ids_for_staff(ctx, db)
    if allowed_owners is not None and ticket.workspace_owner_id not in allowed_owners:
        raise HTTPException(status_code=403, detail="Not assigned to this tenant.")
    return _serialize_admin_ticket(db, ticket, _tenant_map_by_owner(db), include_messages=True)


@router.post("/tickets/{ticket_id}/reply")
async def reply_support_ticket(
    ticket_id: str,
    body: SupportTicketReplyRequest,
    ctx: StaffContext = Depends(require_permission("support_tools", "W")),
    db: Session = Depends(get_admin_db),
):
    """Post a public reply to the customer or an internal staff-only note."""
    sync_tenants_from_users(db)
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found.")
    allowed_owners = _allowed_owner_ids_for_staff(ctx, db)
    if allowed_owners is not None and ticket.workspace_owner_id not in allowed_owners:
        raise HTTPException(status_code=403, detail="Not assigned to this tenant.")

    clean_msg = body.message.strip()
    if not clean_msg:
        raise HTTPException(status_code=400, detail="Reply message cannot be empty.")

    now = _now()
    prev_status = ticket.status
    db.add(
        SupportTicketMessage(
            ticket_id=ticket.id,
            author_type="staff",
            author_id=ctx.staff.id,
            author_email=ctx.staff.email,
            author_name=ctx.staff.name,
            body=clean_msg,
            is_internal=body.is_internal,
            created_at=now,
        )
    )
    ticket.last_reply_at = now
    ticket.updated_at = now
    if body.next_status:
        ticket.status = body.next_status
        ticket.resolved_at = now if body.next_status in ("resolved", "closed") else None
    elif not body.is_internal and ticket.status in ("open", "in_progress"):
        ticket.status = "waiting_on_customer"

    db.commit()
    db.refresh(ticket)

    tenants_by_owner = _tenant_map_by_owner(db)
    tenant = tenants_by_owner.get(ticket.workspace_owner_id)
    record_audit_event(
        db,
        action="support_ticket.reply",
        resource_type="support_ticket",
        resource_id=ticket.id,
        tenant_id=tenant.id if tenant else ticket.workspace_owner_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before={"status": prev_status},
        after={"status": ticket.status, "is_internal": body.is_internal},
        reason=f"Support ticket reply ({'internal note' if body.is_internal else 'customer reply'})",
        ticket_ref=ticket.ticket_number,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _serialize_admin_ticket(db, ticket, tenants_by_owner, include_messages=True)


@router.patch("/tickets/{ticket_id}")
async def update_support_ticket(
    ticket_id: str,
    body: SupportTicketUpdateRequest,
    ctx: StaffContext = Depends(require_permission("support_tools", "W")),
    db: Session = Depends(get_admin_db),
):
    """Update ticket status, priority, or assigned platform staff member."""
    sync_tenants_from_users(db)
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found.")
    allowed_owners = _allowed_owner_ids_for_staff(ctx, db)
    if allowed_owners is not None and ticket.workspace_owner_id not in allowed_owners:
        raise HTTPException(status_code=403, detail="Not assigned to this tenant.")

    before = {
        "status": ticket.status,
        "priority": ticket.priority,
        "assigned_staff_id": ticket.assigned_staff_id,
    }
    now = _now()
    if body.status is not None:
        ticket.status = body.status
        ticket.resolved_at = now if body.status in ("resolved", "closed") else None
    if body.priority is not None:
        ticket.priority = body.priority
    if body.assigned_staff_id is not None:
        cleaned_staff_id = body.assigned_staff_id.strip()
        if not cleaned_staff_id:
            ticket.assigned_staff_id = None
            ticket.assigned_staff_email = None
        else:
            assignee = db.query(StaffUser).filter(StaffUser.id == cleaned_staff_id).first()
            if not assignee or assignee.status != "active":
                raise HTTPException(status_code=404, detail="Assignee staff user not found or inactive.")
            ticket.assigned_staff_id = assignee.id
            ticket.assigned_staff_email = assignee.email

    ticket.updated_at = now
    db.commit()
    db.refresh(ticket)

    tenants_by_owner = _tenant_map_by_owner(db)
    tenant = tenants_by_owner.get(ticket.workspace_owner_id)
    record_audit_event(
        db,
        action="support_ticket.update",
        resource_type="support_ticket",
        resource_id=ticket.id,
        tenant_id=tenant.id if tenant else ticket.workspace_owner_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before=before,
        after={
            "status": ticket.status,
            "priority": ticket.priority,
            "assigned_staff_id": ticket.assigned_staff_id,
        },
        reason="Support ticket triage update",
        ticket_ref=ticket.ticket_number,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _serialize_admin_ticket(db, ticket, tenants_by_owner, include_messages=True)
