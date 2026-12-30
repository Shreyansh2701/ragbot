"""Workspace, onboarding, usage, and activity endpoints."""

from __future__ import annotations

import json
import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import get_client_ip, get_workspace_owner_id, require_workspace_role
from app.core.config import settings
from app.core.security import get_current_user
from app.db.models import (
    AuditLog,
    ChatFeedback,
    ChatTrace,
    DocumentRecord,
    KnowledgeBase,
    SupportTicket,
    SupportTicketMessage,
    User,
    UserRole,
    _now,
)
from app.db.session import get_db
from app.schemas import (
    AddWorkspaceMemberRequest,
    CreateSupportTicketRequest,
    CreateWorkspaceInviteRequest,
    ReplySupportTicketRequest,
    SupportTicketDetail,
    SupportTicketsListResponse,
    UpdateCustomerTicketStatusRequest,
    UpdateWorkspaceMemberRequest,
    WorkspaceConfigUrls,
    WorkspaceInviteItem,
    WorkspaceMemberItem,
    WorkspaceMembersResponse,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
    WorkspaceUsageSummary,
)

router = APIRouter(tags=["Workspace"])


def _build_workspace_response(user: User, db: Session, request: Request) -> WorkspaceResponse:
    ws_owner = crud.get_workspace_owner(db, user)
    owner_id = ws_owner.id
    kbs = crud.list_kbs_for_user(db, owner_id)
    test_kbs = [k for k in kbs if (k.environment or "test") == "test"]
    live_kbs = [k for k in kbs if (k.environment or "test") == "live"]

    # Non-sample, non-purged documents count toward storage/doc quota
    docs = (
        db.query(DocumentRecord)
        .filter(
            DocumentRecord.owner_id == owner_id,
            DocumentRecord.stage != "purged",
        )
        .all()
    )
    quota_docs = [d for d in docs if not d.is_sample and d.stage != "deleting"]
    chunks_count = sum(d.chunks_count or 0 for d in docs if d.stage == "indexed")
    storage_bytes = sum(d.size_bytes or 0 for d in quota_docs)

    month_start = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    queries_this_month = (
        db.query(ChatTrace)
        .filter(ChatTrace.owner_id == owner_id, ChatTrace.created_at >= month_start)
        .count()
    )
    test_kb_ids = [k.id for k in test_kbs]
    test_widget_queries_this_month = (
        db.query(AuditLog)
        .filter(
            AuditLog.action == "CHAT",
            AuditLog.widget_key_id.isnot(None),
            AuditLog.kb_id.in_(test_kb_ids),
            AuditLog.created_at >= month_start,
        )
        .count()
        if test_kb_ids
        else 0
    )

    progress = ws_owner.get_onboarding_progress()
    if kbs:
        progress["kb_created"] = True
    if any(d.stage == "indexed" for d in docs):
        progress["doc_uploaded"] = True
    if queries_this_month > 0:
        progress["chat_tested"] = True

    storage_limit_bytes = settings.QUOTA_MAX_STORAGE_MB * 1024 * 1024
    origin = str(request.base_url).rstrip("/")
    public_api_url = settings.resolve_public_api_url(origin)
    widget_cdn_url = settings.resolve_widget_cdn_url(origin)

    return WorkspaceResponse(
        id=owner_id,
        workspace_name=ws_owner.get_workspace_name(),
        owner_email=ws_owner.email,
        role=user.role or UserRole.OWNER,
        onboarding_progress=progress,
        usage=WorkspaceUsageSummary(
            kbs_used=len(kbs),
            test_kbs_count=len(test_kbs),
            live_kbs_count=len(live_kbs),
            documents_count=len(quota_docs),
            chunks_count=chunks_count,
            storage_bytes=storage_bytes,
            storage_limit_bytes=storage_limit_bytes,
            queries_this_month=queries_this_month,
            test_widget_queries_this_month=test_widget_queries_this_month,
        ),
        urls=WorkspaceConfigUrls(
            environment=settings.ENVIRONMENT,
            public_api_url=public_api_url,
            widget_cdn_url=widget_cdn_url,
            https_enforced=settings.is_production,
        ),
    )


@router.get("/workspace", response_model=WorkspaceResponse)
async def get_workspace(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return workspace name, onboarding progress, usage, and configured public URLs."""
    return _build_workspace_response(current_user, db, request)


@router.patch("/workspace", response_model=WorkspaceResponse)
async def update_workspace_endpoint(
    request: Request,
    body: WorkspaceUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update workspace name or onboarding progress."""
    if body.workspace_name is not None:
        require_workspace_role(current_user, {"owner", "admin"})
    if body.onboarding_progress is not None:
        require_workspace_role(current_user, {"owner", "admin", "member"})
    ws_owner = crud.get_workspace_owner(db, current_user)
    crud.update_workspace(
        db,
        ws_owner,
        workspace_name=body.workspace_name,
        onboarding_progress=body.onboarding_progress,
    )
    return _build_workspace_response(current_user, db, request)


def _invite_url(request: Request, token: str) -> str:
    if settings.FRONTEND_URL:
        return f"{settings.FRONTEND_URL}/app/register?invite={token}"
    if settings.PUBLIC_API_URL:
        return f"{settings.resolve_public_api_url()}/app/register?invite={token}"
    host = (request.base_url.hostname or "").lower() if request.base_url else ""
    if not settings.is_production and host in {"localhost", "127.0.0.1", "::1", "testserver"}:
        origin = settings.resolve_public_api_url(str(request.base_url).rstrip("/"))
        return f"{origin}/app/register?invite={token}"
    raise HTTPException(
        status_code=503,
        detail="FRONTEND_URL or PUBLIC_API_URL must be configured to generate workspace invite links.",
    )


@router.get("/workspace/members", response_model=WorkspaceMembersResponse)
async def list_workspace_members_endpoint(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List workspace members and pending invite links (owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    owner_id = get_workspace_owner_id(current_user)
    members = crud.list_workspace_members(db, owner_id)
    invites = crud.list_workspace_invites(db, owner_id)
    return WorkspaceMembersResponse(
        members=[
            WorkspaceMemberItem(
                id=m.id,
                email=m.email,
                role=m.role or UserRole.MEMBER,
                is_owner=(m.id == owner_id),
                created_at=m.created_at,
            )
            for m in members
        ],
        invites=[
            WorkspaceInviteItem(
                id=inv.id,
                email=inv.email,
                role=inv.role,
                invite_url=_invite_url(request, inv.token),
                expires_at=inv.expires_at,
                created_at=inv.created_at,
            )
            for inv in invites
        ],
    )


@router.post("/workspace/members", response_model=WorkspaceMemberItem, status_code=201)
async def add_workspace_member_endpoint(
    request: Request,
    body: AddWorkspaceMemberRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a member account directly inside the current workspace (owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    if body.role == UserRole.OWNER:
        raise HTTPException(status_code=400, detail="Cannot assign the owner role to another member.")

    ws_owner = crud.get_workspace_owner(db, current_user)
    clean_email = body.email.lower().strip()
    existing = crud.get_user_by_email(db, clean_email)
    if existing:
        if existing.get_workspace_owner_id() == ws_owner.id:
            raise HTTPException(status_code=409, detail="This user is already a member of this workspace.")
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Create an invite link instead.",
        )

    member = crud.create_user(
        db,
        clean_email,
        body.password,
        workspace_name=ws_owner.get_workspace_name(),
        workspace_owner_id=ws_owner.id,
        role=body.role,
    )
    crud.write_audit(
        db,
        "MEMBER_ADD",
        user_id=current_user.id,
        ip_addr=get_client_ip(request),
        extra={"member_id": member.id, "email": member.email, "role": body.role.value},
    )
    return WorkspaceMemberItem(
        id=member.id,
        email=member.email,
        role=member.role,
        is_owner=False,
        created_at=member.created_at,
    )


@router.patch("/workspace/members/{member_id}", response_model=WorkspaceMemberItem)
async def update_workspace_member_endpoint(
    member_id: str,
    request: Request,
    body: UpdateWorkspaceMemberRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update a workspace member's role (owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    if body.role == UserRole.OWNER:
        raise HTTPException(status_code=400, detail="Cannot assign the owner role.")

    owner_id = get_workspace_owner_id(current_user)
    if member_id == owner_id:
        raise HTTPException(status_code=400, detail="Workspace owner role cannot be changed.")
    if member_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot change your own role.")

    member = crud.get_workspace_member(db, owner_id, member_id)
    if not member:
        raise HTTPException(status_code=404, detail="Member not found.")

    member.role = body.role
    db.commit()
    db.refresh(member)
    crud.write_audit(
        db,
        "MEMBER_ROLE_UPDATE",
        user_id=current_user.id,
        ip_addr=get_client_ip(request),
        extra={"member_id": member.id, "role": body.role.value},
    )
    return WorkspaceMemberItem(
        id=member.id,
        email=member.email,
        role=member.role,
        is_owner=False,
        created_at=member.created_at,
    )


@router.delete("/workspace/members/{member_id}", status_code=204)
async def remove_workspace_member_endpoint(
    member_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove a member from the workspace and revoke their active sessions (owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    owner_id = get_workspace_owner_id(current_user)
    if member_id == owner_id:
        raise HTTPException(status_code=400, detail="Workspace owner cannot be removed.")
    if member_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot remove yourself from the workspace.")

    member = crud.get_workspace_member(db, owner_id, member_id)
    if not member:
        raise HTTPException(status_code=404, detail="Member not found.")

    crud.revoke_all_user_refresh_tokens(db, member.id)
    member.workspace_owner_id = None
    member.role = UserRole.OWNER
    db.commit()
    crud.write_audit(
        db,
        "MEMBER_REMOVE",
        user_id=current_user.id,
        ip_addr=get_client_ip(request),
        extra={"member_id": member.id, "email": member.email},
    )


@router.post("/workspace/invites", response_model=WorkspaceInviteItem, status_code=201)
async def create_workspace_invite_endpoint(
    request: Request,
    body: CreateWorkspaceInviteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate a 7-day invite link for a new teammate (owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    if body.role == UserRole.OWNER:
        raise HTTPException(status_code=400, detail="Cannot invite a member as owner.")

    owner_id = get_workspace_owner_id(current_user)
    clean_email = body.email.lower().strip()
    existing = crud.get_user_by_email(db, clean_email)
    if existing and existing.get_workspace_owner_id() == owner_id:
        raise HTTPException(status_code=409, detail="This user is already a member of this workspace.")

    invite = crud.create_workspace_invite(
        db,
        workspace_owner_id=owner_id,
        email=clean_email,
        role=body.role,
        invited_by_id=current_user.id,
    )
    crud.write_audit(
        db,
        "MEMBER_INVITE_CREATE",
        user_id=current_user.id,
        ip_addr=get_client_ip(request),
        extra={"invite_id": invite.id, "email": invite.email, "role": body.role.value},
    )
    return WorkspaceInviteItem(
        id=invite.id,
        email=invite.email,
        role=invite.role,
        invite_url=_invite_url(request, invite.token),
        expires_at=invite.expires_at,
        created_at=invite.created_at,
    )


@router.delete("/workspace/invites/{invite_id}", status_code=204)
async def revoke_workspace_invite_endpoint(
    invite_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke a pending workspace invite link (owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    owner_id = get_workspace_owner_id(current_user)
    invite = crud.get_workspace_invite_by_id(db, invite_id, owner_id)
    if not invite:
        raise HTTPException(status_code=404, detail="Invite not found.")
    invite.revoked_at = _now()
    db.commit()
    crud.write_audit(
        db,
        "MEMBER_INVITE_REVOKE",
        user_id=current_user.id,
        ip_addr=get_client_ip(request),
        extra={"invite_id": invite.id, "email": invite.email},
    )


@router.get("/workspace/activity")
async def list_workspace_activity(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[dict]:
    """Return recent audit events for the current workspace (owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    logs = crud.list_audit_logs_for_workspace(db, get_workspace_owner_id(current_user), limit=100)
    out = []
    for log in logs:
        extra = {}
        if log.extra:
            try:
                extra = json.loads(log.extra)
            except Exception:
                extra = {}
        out.append(
            {
                "id": log.id,
                "action": log.action,
                "kb_id": log.kb_id,
                "widget_key_id": log.widget_key_id,
                "ip_addr": log.ip_addr,
                "extra": extra,
                "created_at": log.created_at.isoformat(),
            }
        )
    return out


@router.get("/workspace/feedback")
async def list_workspace_feedback(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[dict]:
    """Return tenant-admin chat feedback ratings and trace references."""
    require_workspace_role(current_user, {"owner", "admin"})
    rows = (
        db.query(ChatFeedback)
        .filter(ChatFeedback.owner_id == get_workspace_owner_id(current_user))
        .order_by(ChatFeedback.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": fb.id,
            "trace_id": fb.trace_id,
            "kb_id": fb.kb_id,
            "rating": fb.rating,
            "reason_code": fb.reason_code,
            "comment": fb.comment,
            "query": fb.query,
            "answer": fb.answer,
            "config_version": fb.config_version,
            "created_at": fb.created_at.isoformat(),
        }
        for fb in rows
    ]


def _serialize_customer_ticket(
    db: Session, ticket: SupportTicket, *, include_messages: bool = False
) -> dict:
    visible_q = (
        db.query(SupportTicketMessage)
        .filter(
            SupportTicketMessage.ticket_id == ticket.id,
            SupportTicketMessage.is_internal.is_(False),
        )
        .order_by(SupportTicketMessage.created_at.asc())
    )
    if include_messages:
        msgs = visible_q.all()
        msg_count = len(msgs)
    else:
        msgs = []
        msg_count = visible_q.count()

    data = {
        "id": ticket.id,
        "ticket_number": ticket.ticket_number,
        "subject": ticket.subject,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "created_by_email": ticket.created_by_email,
        "kb_id": ticket.kb_id,
        "trace_id": ticket.trace_id,
        "assigned_staff_email": ticket.assigned_staff_email,
        "message_count": msg_count,
        "last_reply_at": ticket.last_reply_at,
        "created_at": ticket.created_at,
        "updated_at": ticket.updated_at,
    }
    if include_messages:
        data["messages"] = [
            {
                "id": m.id,
                "author_type": m.author_type,
                "author_email": m.author_email,
                "author_name": m.author_name,
                "body": m.body,
                "created_at": m.created_at,
            }
            for m in msgs
        ]
    return data


@router.get("/workspace/tickets", response_model=SupportTicketsListResponse)
async def list_workspace_tickets(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List support tickets raised inside the current user's workspace."""
    owner_id = get_workspace_owner_id(current_user)
    rows = (
        db.query(SupportTicket)
        .filter(SupportTicket.workspace_owner_id == owner_id)
        .order_by(SupportTicket.updated_at.desc(), SupportTicket.created_at.desc())
        .all()
    )
    counts_rows = (
        db.query(SupportTicketMessage.ticket_id, func.count(SupportTicketMessage.id))
        .join(SupportTicket, SupportTicket.id == SupportTicketMessage.ticket_id)
        .filter(
            SupportTicket.workspace_owner_id == owner_id,
            SupportTicketMessage.is_internal.is_(False),
        )
        .group_by(SupportTicketMessage.ticket_id)
        .all()
    )
    count_map = {tid: int(cnt) for tid, cnt in counts_rows}
    return {
        "items": [
            {
                "id": t.id,
                "ticket_number": t.ticket_number,
                "subject": t.subject,
                "category": t.category,
                "priority": t.priority,
                "status": t.status,
                "created_by_email": t.created_by_email,
                "kb_id": t.kb_id,
                "trace_id": t.trace_id,
                "assigned_staff_email": t.assigned_staff_email,
                "message_count": count_map.get(t.id, 0),
                "last_reply_at": t.last_reply_at,
                "created_at": t.created_at,
                "updated_at": t.updated_at,
            }
            for t in rows
        ]
    }


@router.post("/workspace/tickets", status_code=201, response_model=SupportTicketDetail)
async def create_workspace_ticket(
    request: Request,
    body: CreateSupportTicketRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Raise a new support ticket visible to workspace members and platform Super Admin staff."""
    owner_id = get_workspace_owner_id(current_user)
    subject = body.subject.strip()
    message = body.message.strip()
    if len(subject) < 3 or len(message) < 5:
        raise HTTPException(
            status_code=400,
            detail="Please provide a concise subject (min 3 chars) and description (min 5 chars).",
        )

    clean_kb_id = (body.kb_id or "").strip() or None
    if clean_kb_id:
        kb = (
            db.query(KnowledgeBase)
            .filter(KnowledgeBase.id == clean_kb_id, KnowledgeBase.owner_id == owner_id)
            .first()
        )
        if not kb:
            raise HTTPException(status_code=404, detail="Selected knowledge base was not found.")

    clean_trace_id = (body.trace_id or "").strip() or None
    now = _now()
    ticket = SupportTicket(
        ticket_number=f"TKT-{now:%Y%m}-{uuid.uuid4().hex[:6].upper()}",
        workspace_owner_id=owner_id,
        created_by_user_id=current_user.id,
        created_by_email=current_user.email,
        subject=subject,
        category=body.category,
        priority=body.priority,
        status="open",
        kb_id=clean_kb_id,
        trace_id=clean_trace_id,
        last_reply_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    db.flush()

    db.add(
        SupportTicketMessage(
            ticket_id=ticket.id,
            author_type="customer",
            author_id=current_user.id,
            author_email=current_user.email,
            author_name=current_user.email.split("@")[0],
            body=message,
            is_internal=False,
            created_at=now,
        )
    )
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="SUPPORT_TICKET_CREATE",
            kb_id=clean_kb_id,
            ip_addr=get_client_ip(request),
            extra=json.dumps(
                {
                    "ticket_id": ticket.id,
                    "ticket_number": ticket.ticket_number,
                    "category": body.category,
                    "priority": body.priority,
                }
            ),
        )
    )
    db.commit()
    db.refresh(ticket)
    return _serialize_customer_ticket(db, ticket, include_messages=True)


@router.get("/workspace/tickets/{ticket_id}", response_model=SupportTicketDetail)
async def get_workspace_ticket(
    ticket_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fetch ticket details and non-internal conversation messages within the user's workspace."""
    owner_id = get_workspace_owner_id(current_user)
    ticket = (
        db.query(SupportTicket)
        .filter(SupportTicket.id == ticket_id, SupportTicket.workspace_owner_id == owner_id)
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found.")
    return _serialize_customer_ticket(db, ticket, include_messages=True)


@router.post("/workspace/tickets/{ticket_id}/messages", response_model=SupportTicketDetail)
async def reply_workspace_ticket(
    ticket_id: str,
    body: ReplySupportTicketRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Append a customer reply to an existing workspace support ticket."""
    owner_id = get_workspace_owner_id(current_user)
    ticket = (
        db.query(SupportTicket)
        .filter(SupportTicket.id == ticket_id, SupportTicket.workspace_owner_id == owner_id)
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found.")

    clean_msg = body.message.strip()
    if not clean_msg:
        raise HTTPException(status_code=400, detail="Reply message cannot be empty.")

    now = _now()
    db.add(
        SupportTicketMessage(
            ticket_id=ticket.id,
            author_type="customer",
            author_id=current_user.id,
            author_email=current_user.email,
            author_name=current_user.email.split("@")[0],
            body=clean_msg,
            is_internal=False,
            created_at=now,
        )
    )
    ticket.last_reply_at = now
    ticket.updated_at = now
    if ticket.status in ("waiting_on_customer", "resolved", "closed"):
        ticket.status = "open"
        ticket.resolved_at = None

    db.commit()
    db.refresh(ticket)
    return _serialize_customer_ticket(db, ticket, include_messages=True)


@router.patch("/workspace/tickets/{ticket_id}", response_model=SupportTicketDetail)
async def update_workspace_ticket_status(
    ticket_id: str,
    body: UpdateCustomerTicketStatusRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Close or reopen a workspace ticket (allowed for ticket creator or workspace owner/admin)."""
    owner_id = get_workspace_owner_id(current_user)
    ticket = (
        db.query(SupportTicket)
        .filter(SupportTicket.id == ticket_id, SupportTicket.workspace_owner_id == owner_id)
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found.")

    role_val = current_user.role.value if isinstance(current_user.role, UserRole) else str(current_user.role or "")
    if ticket.created_by_user_id != current_user.id and role_val not in ("owner", "admin"):
        raise HTTPException(
            status_code=403,
            detail="Only the ticket requester or workspace owner/admin can change ticket status.",
        )

    now = _now()
    ticket.status = body.status
    ticket.updated_at = now
    ticket.resolved_at = now if body.status == "closed" else None
    db.commit()
    db.refresh(ticket)
    return _serialize_customer_ticket(db, ticket, include_messages=True)
