"""
Module 3: Users & Staff Management endpoints.
- Cross-tenant user directory (metadata-only, never passwords/content)
- Support-safe user actions (unlock, resend invite, force logout, disable, MFA reset w/ approval)
- Staff account CRUD, role change (approval required for Owner), tenant restriction, offboarding
"""

from __future__ import annotations

import json
import secrets
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.config import admin_settings
from admin.backend.database import get_admin_db
from admin.backend.dependencies import (
    StaffContext,
    require_permission,
    require_step_up,
)
from admin.backend.email import send_staff_invite_email
from admin.backend.models import (
    StaffInvite,
    StaffRole,
    StaffSession,
    StaffUser,
    Tenant,
    _now,
)
from admin.backend.routes.audit_governance import (
    create_approval_request,
    execute_critical_action_directly,
    requires_peer_approval,
)
from admin.backend.schemas import (
    CreateStaffRequest,
    ReasonOnlyRequest,
    TenantUserActionRequest,
    UpdateStaffRequest,
)
from admin.backend.security import hash_invite_token, hash_password, has_permission
from app.db.models import RefreshToken, User, WorkspaceInvite

router = APIRouter(tags=["Users & Staff"])


# ---------------------------------------------------------------------------
# Cross-tenant User Directory
# ---------------------------------------------------------------------------


@router.get("/admin/users")
async def list_tenant_users(
    tenant_id: Optional[str] = None,
    role: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    email_domain: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ctx: StaffContext = Depends(require_permission("users_staff", {"R", "R_TENANT_USERS"})),
    db: Session = Depends(get_admin_db),
):
    q = db.query(User)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter((User.id.in_(assigned)) | (User.workspace_owner_id.in_(assigned)))
    if tenant_id:
        q = q.filter((User.id == tenant_id) | (User.workspace_owner_id == tenant_id))
    if status_filter == "active":
        q = q.filter(User.is_active.is_(True))
    elif status_filter == "disabled":
        q = q.filter(User.is_active.is_(False))
    if email_domain:
        q = q.filter(User.email.ilike(f"%@{email_domain.strip()}"))
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((User.email.ilike(like)) | (User.workspace_name.ilike(like)))

    rows = q.order_by(User.created_at.desc()).all()
    tenants_map = {t.id: t.name for t in db.query(Tenant).all()}

    filtered = []
    for u in rows:
        u_role = u.role.value if hasattr(u.role, "value") else str(u.role)
        if role and u_role != role:
            continue
        ws_id = u.get_workspace_owner_id()
        filtered.append(
            {
                "id": u.id,
                "email": u.email,
                "name": u.email.split("@")[0],
                "tenant_id": ws_id,
                "tenant_name": tenants_map.get(ws_id, u.get_workspace_name()),
                "tenant_role": u_role,
                "auth_method": "password",
                "mfa_enabled": False,
                "status": "active" if u.is_active else "disabled",
                "last_login_at": None,
                "created_at": u.created_at.isoformat(),
            }
        )

    total = len(filtered)
    start = (page - 1) * page_size
    return {"items": filtered[start : start + page_size], "total": total, "page": page, "page_size": page_size}


@router.post("/admin/users/{user_id}/unlock")
async def unlock_tenant_user(
    user_id: str,
    body: TenantUserActionRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", {"W", "W_SUPPORT_USER"})),
    db: Session = Depends(get_admin_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user.is_active = True
    db.commit()
    record_audit_event(
        db,
        action="tenant_user.unlock",
        resource_type="user",
        resource_id=user.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=user.get_workspace_owner_id(),
        after={"is_active": True},
        reason=body.reason,
        ticket_ref=body.ticket_ref,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"user_id": user.id, "status": "active"}


@router.post("/admin/users/{user_id}/force-logout")
async def force_logout_tenant_user(
    user_id: str,
    body: TenantUserActionRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", {"W", "W_SUPPORT_USER"})),
    db: Session = Depends(get_admin_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    revoked = (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .update({"revoked_at": _now()})
    )
    db.commit()
    record_audit_event(
        db,
        action="tenant_user.force_logout",
        resource_type="user",
        resource_id=user.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=user.get_workspace_owner_id(),
        after={"revoked_sessions": revoked},
        reason=body.reason,
        ticket_ref=body.ticket_ref,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"user_id": user.id, "revoked_sessions": revoked}


@router.post("/admin/users/{user_id}/resend-invite")
async def resend_tenant_user_invite(
    user_id: str,
    body: TenantUserActionRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", {"W", "W_SUPPORT_USER"})),
    db: Session = Depends(get_admin_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    ws_owner = user.get_workspace_owner_id()
    inv = WorkspaceInvite(
        workspace_owner_id=ws_owner,
        email=user.email,
        role=user.role,
        token=secrets.token_urlsafe(32),
        expires_at=_now() + timedelta(days=7),
    )
    db.add(inv)
    db.commit()
    record_audit_event(
        db,
        action="tenant_user.resend_invite",
        resource_type="workspace_invite",
        resource_id=inv.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=ws_owner,
        reason=body.reason,
        ticket_ref=body.ticket_ref,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"user_id": user.id, "invite_id": inv.id, "expires_at": inv.expires_at.isoformat()}


@router.post("/admin/users/{user_id}/disable")
async def disable_tenant_user(
    user_id: str,
    body: TenantUserActionRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", "W")),
    db: Session = Depends(get_admin_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user.is_active = False
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": _now()}
    )
    db.commit()
    record_audit_event(
        db,
        action="tenant_user.disable",
        resource_type="user",
        resource_id=user.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=user.get_workspace_owner_id(),
        after={"is_active": False},
        reason=body.reason,
        ticket_ref=body.ticket_ref,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"user_id": user.id, "status": "disabled"}


@router.post("/admin/users/{user_id}/reset-mfa")
async def request_tenant_user_mfa_reset(
    user_id: str,
    body: TenantUserActionRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", {"W", "W_SUPPORT_USER"})),
    db: Session = Depends(get_admin_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if not requires_peer_approval(ctx):
        exec_result = execute_critical_action_directly(
            db,
            ctx=ctx,
            action="user.reset_mfa",
            resource_type="user",
            resource_id=user.id,
            tenant_id=user.get_workspace_owner_id(),
            reason=body.reason,
            payload={"email": user.email},
        )
        return {"status": "executed", **exec_result}
    approval = create_approval_request(
        db,
        ctx=ctx,
        action="user.reset_mfa",
        resource_type="user",
        resource_id=user.id,
        tenant_id=user.get_workspace_owner_id(),
        reason=body.reason,
        payload={"email": user.email},
    )
    return {"status": "pending_approval", "approval_id": approval.approval_id}


# ---------------------------------------------------------------------------
# Platform Staff Accounts
# ---------------------------------------------------------------------------


def _serialize_staff(s: StaffUser) -> dict:
    return {
        "staff_id": s.id,
        "email": s.email,
        "name": s.name,
        "role_id": s.role_id,
        "assigned_tenant_ids": s.get_assigned_tenants(),
        "mfa_enabled": s.mfa_enabled,
        "mfa_methods": s.get_mfa_methods(),
        "status": s.status,
        "last_login_at": s.last_login_at.isoformat() if s.last_login_at else None,
        "last_login_ip": s.last_login_ip,
        "created_at": s.created_at.isoformat(),
    }


@router.get("/admin/staff")
async def list_staff_accounts(
    ctx: StaffContext = Depends(require_permission("users_staff", "R")),
    db: Session = Depends(get_admin_db),
):
    rows = db.query(StaffUser).order_by(StaffUser.created_at.asc()).all()
    mfa_cov = round((sum(1 for r in rows if r.mfa_enabled) / max(1, len(rows))) * 100.0, 1)
    stale_cutoff = _now() - timedelta(days=90)
    stale_count = sum(1 for r in rows if r.last_login_at and r.last_login_at < stale_cutoff)
    return {
        "items": [_serialize_staff(r) for r in rows],
        "kpis": {
            "total_staff": len(rows),
            "mfa_coverage_pct": mfa_cov,
            "stale_accounts": stale_count,
            "privileged_count": sum(1 for r in rows if r.role_id in {"owner", "security", "ops"}),
        },
    }


def _issue_and_send_staff_invite(
    db: Session,
    *,
    staff: StaffUser,
    ctx: StaffContext,
    is_resend: bool = False,
) -> dict:
    """Revoke prior pending invites, persist a hashed one-time token, and email the invite link."""
    now = _now()
    db.query(StaffInvite).filter(
        StaffInvite.staff_id == staff.id,
        StaffInvite.accepted_at.is_(None),
        StaffInvite.revoked_at.is_(None),
    ).update({"revoked_at": now})

    raw_token = secrets.token_urlsafe(32)
    expires_hours = admin_settings.STAFF_INVITE_TTL_HOURS
    invite = StaffInvite(
        staff_id=staff.id,
        email=staff.email,
        token_hash=hash_invite_token(raw_token),
        invited_by=ctx.staff.id,
        expires_at=now + timedelta(hours=expires_hours),
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)

    invite_url = f"{admin_settings.PANEL_URL}/accept-invite?token={raw_token}"
    delivery = send_staff_invite_email(
        to_email=staff.email,
        recipient_name=staff.name,
        role_id=staff.role_id,
        invited_by_name=ctx.staff.name,
        invite_url=invite_url,
        expires_hours=expires_hours,
        is_resend=is_resend,
    )
    return {
        "invite_id": invite.id,
        "invite_url": invite_url,
        "invite_expires_at": invite.expires_at.isoformat(),
        "email_sent": bool(delivery["sent"]),
        "email_provider": delivery["provider"],
        "email_error": delivery["error"],
    }


@router.post("/admin/staff", status_code=201)
async def create_staff_account(
    body: CreateStaffRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", "W")),
    db: Session = Depends(get_admin_db),
):
    if body.role_id == StaffRole.OWNER.value and not has_permission(ctx.role, "users_staff", "A"):
        raise HTTPException(status_code=403, detail="Only an Owner can provision another Owner account.")
    clean_email = body.email.lower().strip()
    if db.query(StaffUser).filter(StaffUser.email == clean_email).first():
        raise HTTPException(status_code=409, detail="Staff account with this email already exists.")

    initial_password = body.password if body.password else secrets.token_urlsafe(48)
    staff = StaffUser(
        email=clean_email,
        name=body.name.strip(),
        hashed_pw=hash_password(initial_password),
        role_id=body.role_id,
        assigned_tenant_ids=json.dumps(body.assigned_tenant_ids) if body.assigned_tenant_ids else None,
        mfa_enabled=False,
        status="active",
        created_by=ctx.staff.id,
    )
    db.add(staff)
    db.commit()
    db.refresh(staff)

    invite_info = _issue_and_send_staff_invite(db, staff=staff, ctx=ctx, is_resend=False)

    record_audit_event(
        db,
        action="staff.create",
        resource_type="staff_user",
        resource_id=staff.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={
            "email": staff.email,
            "role_id": staff.role_id,
            "email_sent": invite_info["email_sent"],
            "email_provider": invite_info["email_provider"],
        },
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {**_serialize_staff(staff), **invite_info}


@router.post("/admin/staff/{staff_id}/resend-invite")
async def resend_staff_invite(
    staff_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", "W")),
    db: Session = Depends(get_admin_db),
):
    """Send a fresh one-time password-setup invite email to an active staff member."""
    target = db.query(StaffUser).filter(StaffUser.id == staff_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Staff account not found.")
    if target.status != "active":
        raise HTTPException(status_code=400, detail="Cannot send invite to an inactive or offboarded staff account.")

    invite_info = _issue_and_send_staff_invite(db, staff=target, ctx=ctx, is_resend=True)

    record_audit_event(
        db,
        action="staff.invite_resent",
        resource_type="staff_user",
        resource_id=target.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={
            "email": target.email,
            "email_sent": invite_info["email_sent"],
            "email_provider": invite_info["email_provider"],
        },
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {**_serialize_staff(target), **invite_info}


@router.patch("/admin/staff/{staff_id}")
async def update_staff_account(
    staff_id: str,
    body: UpdateStaffRequest,
    ctx: StaffContext = Depends(require_permission("users_staff", "W")),
    db: Session = Depends(get_admin_db),
):
    target = db.query(StaffUser).filter(StaffUser.id == staff_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Staff account not found.")

    before = {"role_id": target.role_id, "status": target.status, "mfa_enabled": target.mfa_enabled}

    if body.role_id is not None and body.role_id != target.role_id:
        if not has_permission(ctx.role, "users_staff", "A"):
            raise HTTPException(status_code=403, detail="Only an Owner can change a staff member's role.")
        if target.id == ctx.staff.id and body.role_id != StaffRole.OWNER.value:
            raise HTTPException(status_code=400, detail="You cannot remove your own Owner role.")

    # Changing role to Owner requires peer approval when configured
    if body.role_id == StaffRole.OWNER.value and target.role_id != StaffRole.OWNER.value:
        require_step_up(ctx)
        if requires_peer_approval(ctx):
            approval = create_approval_request(
                db,
                ctx=ctx,
                action="staff.grant_or_change_owner",
                resource_type="staff_user",
                resource_id=target.id,
                tenant_id=None,
                reason=body.reason,
                payload={"target_email": target.email, "from_role": target.role_id},
            )
            return {"status": "pending_approval", "approval_id": approval.approval_id}

    if body.role_id is not None:
        target.role_id = body.role_id
    if body.assigned_tenant_ids is not None:
        target.assigned_tenant_ids = json.dumps(body.assigned_tenant_ids) if body.assigned_tenant_ids else None
    if body.force_mfa_reenroll:
        target.mfa_enabled = False
        target.mfa_secret_enc = None
    if body.status is not None:
        if target.id == ctx.staff.id and body.status != "active":
            raise HTTPException(status_code=400, detail="You cannot offboard or suspend your own active account.")
        target.status = body.status
        if body.status != "active":
            db.query(StaffSession).filter(StaffSession.staff_id == target.id, StaffSession.revoked_at.is_(None)).update(
                {"revoked_at": _now()}
            )
    db.commit()
    db.refresh(target)

    record_audit_event(
        db,
        action="staff.role_update" if body.role_id else "staff.update",
        resource_type="staff_user",
        resource_id=target.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        before=before,
        after={"role_id": target.role_id, "status": target.status, "mfa_enabled": target.mfa_enabled},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return _serialize_staff(target)
