"""
Super Admin staff authentication, zero-staff Owner bootstrap,
mandatory RFC 6238 TOTP MFA enrollment/verification, step-up re-auth,
session refresh (CSRF-protected), and logout.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.config import admin_settings
from admin.backend.database import get_admin_db
from admin.backend.dependencies import StaffContext, get_client_ip, get_current_staff_ctx, get_request_id
from admin.backend.models import StaffInvite, StaffRole, StaffSession, StaffUser, _now
from admin.backend.schemas import (
    AcceptStaffInviteRequest,
    BootstrapOwnerRequest,
    MfaEnrollConfirmRequest,
    MfaVerifyRequest,
    StaffLoginRequest,
    StaffProfileResponse,
    StepUpRequest,
)
from admin.backend.security import (
    ADMIN_REFRESH_COOKIE_NAME,
    build_totp_uri,
    clear_admin_refresh_cookie,
    consume_recovery_code,
    create_mfa_challenge_token,
    create_staff_token,
    decode_staff_token,
    decrypt_totp_secret,
    encrypt_totp_secret,
    generate_recovery_codes,
    generate_totp_secret,
    get_role_permissions_summary,
    hash_invite_token,
    hash_password,
    is_ip_allowed,
    set_admin_refresh_cookie,
    verify_password,
    verify_totp_code,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/auth", tags=["Admin Auth"])


def _verify_refresh_csrf(request: Request) -> None:
    sec_fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
    if sec_fetch_site == "cross-site":
        raise HTTPException(status_code=403, detail="Cross-site refresh request blocked.")

    raw_origin = request.headers.get("origin", "").strip()
    if not raw_origin:
        referer = request.headers.get("referer", "").strip()
        if referer:
            parsed = urlparse(referer)
            if parsed.scheme and parsed.netloc:
                raw_origin = f"{parsed.scheme}://{parsed.netloc}"
    if not raw_origin:
        return

    req_origin = raw_origin.rstrip("/").lower()
    allowed = {o.rstrip("/").lower() for o in admin_settings.allowed_origins_list()}
    base_origin = str(request.base_url).rstrip("/").lower()
    if base_origin:
        allowed.add(base_origin)
    if req_origin not in allowed:
        raise HTTPException(status_code=403, detail="Refresh origin not allowed.")


def _issue_session_tokens(
    db: Session,
    *,
    staff: StaffUser,
    request: Request,
    response: Response,
    mfa_method: str,
) -> dict:
    now = _now()
    jti = str(uuid.uuid4())
    session = StaffSession(
        staff_id=staff.id,
        refresh_jti=jti,
        ip_address=get_client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:255],
        mfa_verified_at=now,
        last_activity_at=now,
        idle_expires_at=now + timedelta(minutes=admin_settings.SESSION_IDLE_MINUTES),
        expires_at=now + timedelta(hours=admin_settings.SESSION_ABSOLUTE_HOURS),
    )
    db.add(session)
    staff.last_login_at = now
    staff.last_login_ip = get_client_ip(request)
    staff.failed_login_count = 0
    db.commit()
    db.refresh(session)

    access = create_staff_token(
        staff.id,
        session_id=session.id,
        role=staff.role_id,
        token_type="admin_access",
        expires_delta=timedelta(minutes=admin_settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    refresh = create_staff_token(
        staff.id,
        session_id=session.id,
        role=staff.role_id,
        token_type="admin_refresh",
        expires_delta=timedelta(hours=admin_settings.SESSION_ABSOLUTE_HOURS),
        jti=jti,
    )
    set_admin_refresh_cookie(response, refresh)

    record_audit_event(
        db,
        action="staff.login",
        resource_type="staff_session",
        resource_id=session.id,
        actor_id=staff.id,
        actor_role=staff.role_id,
        after={"mfa_method": mfa_method},
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=get_request_id(request),
        session_id=session.id,
    )
    return {
        "access_token": access,
        "token_type": "bearer",
        "mfa_required": False,
        "mfa_setup_required": False,
        "session_id": session.id,
        "expires_at": session.expires_at.isoformat(),
    }


@router.get("/bootstrap-status")
async def bootstrap_status(request: Request, db: Session = Depends(get_admin_db)):
    if not is_ip_allowed(get_client_ip(request)):
        raise HTTPException(status_code=403, detail="Access restricted to approved IP allowlist.")
    has_staff = db.query(StaffUser).count() > 0
    return {"needs_bootstrap": not has_staff, "environment": admin_settings.ENVIRONMENT}


@router.post("/bootstrap", status_code=201)
async def bootstrap_initial_owner(
    request: Request,
    body: BootstrapOwnerRequest,
    db: Session = Depends(get_admin_db),
):
    """One-time Owner account creation when zero staff accounts exist."""
    client_ip = get_client_ip(request)
    if not is_ip_allowed(client_ip):
        raise HTTPException(status_code=403, detail="Access restricted to approved IP allowlist.")
    if db.query(StaffUser).count() > 0:
        raise HTTPException(status_code=403, detail="Bootstrap disabled: staff accounts already exist.")

    secret = generate_totp_secret()
    owner = StaffUser(
        email=body.email.lower().strip(),
        name=body.name.strip(),
        hashed_pw=hash_password(body.password),
        role_id=StaffRole.OWNER.value,
        mfa_enabled=False,
        mfa_secret_enc=encrypt_totp_secret(secret),
        status="active",
    )
    db.add(owner)
    db.commit()
    db.refresh(owner)

    record_audit_event(
        db,
        action="staff.bootstrap_owner",
        resource_type="staff_user",
        resource_id=owner.id,
        actor_type="system",
        after={"email": owner.email, "role_id": owner.role_id},
        reason="One-time initial Owner bootstrap",
        ip_address=client_ip,
        request_id=get_request_id(request),
    )

    challenge_token = create_mfa_challenge_token(owner.id, "admin_mfa_setup")
    return {
        "mfa_setup_required": True,
        "challenge_token": challenge_token,
        "totp_secret": secret,
        "totp_uri": build_totp_uri(secret, owner.email),
    }


def _get_valid_staff_invite(db: Session, raw_token: str) -> tuple[StaffInvite, StaffUser]:
    token_hash = hash_invite_token(raw_token)
    invite = db.query(StaffInvite).filter(StaffInvite.token_hash == token_hash).first()
    now = _now()
    if (
        not invite
        or invite.accepted_at is not None
        or invite.revoked_at is not None
        or now >= invite.expires_at
    ):
        raise HTTPException(status_code=404, detail="Invite link is invalid or has expired.")
    staff = db.query(StaffUser).filter(StaffUser.id == invite.staff_id, StaffUser.status == "active").first()
    if not staff:
        raise HTTPException(status_code=404, detail="Invite link is invalid or has expired.")
    return invite, staff


@router.get("/invite/{token}")
async def preview_staff_invite(
    token: str,
    request: Request,
    db: Session = Depends(get_admin_db),
):
    """Validate a one-time staff invite token and return display metadata."""
    if not is_ip_allowed(get_client_ip(request)):
        raise HTTPException(status_code=403, detail="Access restricted to approved corporate VPN / IP allowlist.")
    invite, staff = _get_valid_staff_invite(db, token)
    return {
        "email": staff.email,
        "name": staff.name,
        "role_id": staff.role_id,
        "mfa_enabled": staff.mfa_enabled,
        "expires_at": invite.expires_at.isoformat(),
    }


@router.post("/accept-invite")
async def accept_staff_invite(
    request: Request,
    body: AcceptStaffInviteRequest,
    db: Session = Depends(get_admin_db),
):
    """Accept a staff invitation, set the member's own password, and begin MFA check/enrollment."""
    client_ip = get_client_ip(request)
    if not is_ip_allowed(client_ip):
        raise HTTPException(status_code=403, detail="Access restricted to approved corporate VPN / IP allowlist.")

    invite, staff = _get_valid_staff_invite(db, body.token)
    now = _now()
    staff.hashed_pw = hash_password(body.password)
    staff.failed_login_count = 0
    invite.accepted_at = now
    db.query(StaffSession).filter(StaffSession.staff_id == staff.id, StaffSession.revoked_at.is_(None)).update(
        {"revoked_at": now}
    )

    if not staff.mfa_enabled or not staff.mfa_secret_enc:
        secret = decrypt_totp_secret(staff.mfa_secret_enc) if staff.mfa_secret_enc else generate_totp_secret()
        if not staff.mfa_secret_enc:
            staff.mfa_secret_enc = encrypt_totp_secret(secret)
        challenge_token = create_mfa_challenge_token(staff.id, "admin_mfa_setup")
        response_payload = {
            "email": staff.email,
            "mfa_required": True,
            "mfa_setup_required": True,
            "challenge_token": challenge_token,
            "totp_secret": secret,
            "totp_uri": build_totp_uri(secret, staff.email),
        }
    else:
        challenge_token = create_mfa_challenge_token(staff.id, "admin_mfa_challenge")
        response_payload = {
            "email": staff.email,
            "mfa_required": True,
            "mfa_setup_required": False,
            "challenge_token": challenge_token,
            "mfa_methods": staff.get_mfa_methods(),
        }

    db.commit()
    record_audit_event(
        db,
        action="staff.invite_accepted",
        resource_type="staff_user",
        resource_id=staff.id,
        actor_id=staff.id,
        actor_role=staff.role_id,
        after={"email": staff.email, "invite_id": invite.id},
        ip_address=client_ip,
        request_id=get_request_id(request),
    )
    return response_payload


@router.post("/login")
async def staff_login(
    request: Request,
    body: StaffLoginRequest,
    db: Session = Depends(get_admin_db),
):
    client_ip = get_client_ip(request)
    if not is_ip_allowed(client_ip):
        raise HTTPException(status_code=403, detail="Access restricted to approved corporate VPN / IP allowlist.")

    email = body.email.lower().strip()
    staff = db.query(StaffUser).filter(StaffUser.email == email).first()
    if not staff or staff.status != "active" or not verify_password(body.password, staff.hashed_pw):
        if staff:
            staff.failed_login_count = (staff.failed_login_count or 0) + 1
            db.commit()
        record_audit_event(
            db,
            action="staff.login_failed",
            resource_type="staff_user",
            resource_id=staff.id if staff else None,
            actor_id=staff.id if staff else None,
            actor_role=staff.role_id if staff else None,
            outcome="failed",
            after={"email": email},
            ip_address=client_ip,
            request_id=get_request_id(request),
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid staff email or password.")

    if not staff.mfa_enabled or not staff.mfa_secret_enc:
        secret = decrypt_totp_secret(staff.mfa_secret_enc) if staff.mfa_secret_enc else generate_totp_secret()
        if not staff.mfa_secret_enc:
            staff.mfa_secret_enc = encrypt_totp_secret(secret)
            db.commit()
        challenge_token = create_mfa_challenge_token(staff.id, "admin_mfa_setup")
        return {
            "mfa_required": True,
            "mfa_setup_required": True,
            "challenge_token": challenge_token,
            "totp_secret": secret,
            "totp_uri": build_totp_uri(secret, staff.email),
        }

    challenge_token = create_mfa_challenge_token(staff.id, "admin_mfa_challenge")
    return {
        "mfa_required": True,
        "mfa_setup_required": False,
        "challenge_token": challenge_token,
        "mfa_methods": staff.get_mfa_methods(),
    }


@router.post("/mfa/enroll")
async def confirm_mfa_enrollment(
    request: Request,
    response: Response,
    body: MfaEnrollConfirmRequest,
    db: Session = Depends(get_admin_db),
):
    payload = decode_staff_token(body.challenge_token, expected_type="admin_mfa_setup")
    staff = db.query(StaffUser).filter(StaffUser.id == payload["sub"], StaffUser.status == "active").first()
    if not staff or not staff.mfa_secret_enc:
        raise HTTPException(status_code=401, detail="Staff account unavailable for MFA enrollment.")

    secret = decrypt_totp_secret(staff.mfa_secret_enc)
    if not verify_totp_code(secret, body.totp_code):
        raise HTTPException(status_code=401, detail="Invalid 6-digit TOTP authenticator code.")

    raw_codes, hashed_json = generate_recovery_codes()
    staff.mfa_enabled = True
    staff.mfa_methods = json.dumps(["totp", "webauthn_ready"])
    staff.recovery_codes_hash = hashed_json
    db.commit()

    record_audit_event(
        db,
        action="staff.mfa_enrolled",
        resource_type="staff_user",
        resource_id=staff.id,
        actor_id=staff.id,
        actor_role=staff.role_id,
        after={"mfa_enabled": True, "methods": ["totp"]},
        ip_address=get_client_ip(request),
        request_id=get_request_id(request),
    )

    tokens = _issue_session_tokens(db, staff=staff, request=request, response=response, mfa_method="totp_enroll")
    tokens["recovery_codes"] = raw_codes
    return tokens


@router.post("/mfa/verify")
async def verify_mfa_login(
    request: Request,
    response: Response,
    body: MfaVerifyRequest,
    db: Session = Depends(get_admin_db),
):
    payload = decode_staff_token(body.challenge_token, expected_type="admin_mfa_challenge")
    staff = db.query(StaffUser).filter(StaffUser.id == payload["sub"], StaffUser.status == "active").first()
    if not staff or not staff.mfa_enabled or not staff.mfa_secret_enc:
        raise HTTPException(status_code=401, detail="Staff MFA configuration invalid.")

    method_used = "totp"
    verified = False
    if body.totp_code:
        secret = decrypt_totp_secret(staff.mfa_secret_enc)
        verified = verify_totp_code(secret, body.totp_code)
    elif body.recovery_code:
        ok, updated_hashes = consume_recovery_code(body.recovery_code, staff.recovery_codes_hash)
        if ok:
            staff.recovery_codes_hash = updated_hashes
            db.commit()
            verified = True
            method_used = "recovery_code"

    if not verified:
        record_audit_event(
            db,
            action="staff.mfa_failed",
            resource_type="staff_user",
            resource_id=staff.id,
            actor_id=staff.id,
            actor_role=staff.role_id,
            outcome="failed",
            ip_address=get_client_ip(request),
            request_id=get_request_id(request),
        )
        raise HTTPException(status_code=401, detail="Invalid MFA verification code.")

    return _issue_session_tokens(db, staff=staff, request=request, response=response, mfa_method=method_used)


@router.post("/step-up")
async def step_up_auth(
    request: Request,
    body: StepUpRequest,
    ctx: StaffContext = Depends(get_current_staff_ctx),
    db: Session = Depends(get_admin_db),
):
    """Re-authenticate with password + TOTP before destructive/financial actions."""
    if not verify_password(body.password, ctx.staff.hashed_pw):
        raise HTTPException(status_code=401, detail="Step-up password verification failed.")
    if not ctx.staff.mfa_secret_enc or not verify_totp_code(decrypt_totp_secret(ctx.staff.mfa_secret_enc), body.totp_code):
        raise HTTPException(status_code=401, detail="Step-up TOTP verification failed.")

    now = _now()
    ctx.session.last_step_up_at = now
    db.commit()

    record_audit_event(
        db,
        action="staff.step_up",
        resource_type="staff_session",
        resource_id=ctx.session.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    valid_until = now + timedelta(minutes=admin_settings.STEP_UP_TTL_MINUTES)
    return {"step_up_verified": True, "valid_until": valid_until.isoformat()}


@router.post("/refresh")
async def refresh_staff_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_admin_db),
):
    if not is_ip_allowed(get_client_ip(request)):
        raise HTTPException(status_code=403, detail="Access restricted to approved IP allowlist.")
    _verify_refresh_csrf(request)

    raw_cookie = request.cookies.get(ADMIN_REFRESH_COOKIE_NAME)
    if not raw_cookie:
        raise HTTPException(status_code=401, detail="No staff refresh cookie present.")

    payload = decode_staff_token(raw_cookie, expected_type="admin_refresh")
    jti = payload.get("jti")
    session_id = payload.get("sid")
    staff_id = payload.get("sub")
    if not jti or not session_id:
        raise HTTPException(status_code=401, detail="Malformed staff refresh token.")

    session = (
        db.query(StaffSession)
        .filter(StaffSession.id == session_id, StaffSession.refresh_jti == jti, StaffSession.staff_id == staff_id)
        .first()
    )
    now = _now()
    if not session or session.revoked_at is not None or now >= session.expires_at or now >= session.idle_expires_at:
        raise HTTPException(status_code=401, detail="Staff session expired or revoked.")

    staff = db.query(StaffUser).filter(StaffUser.id == staff_id, StaffUser.status == "active").first()
    if not staff or not staff.mfa_enabled:
        raise HTTPException(status_code=401, detail="Staff account inactive.")

    new_jti = str(uuid.uuid4())
    session.refresh_jti = new_jti
    session.last_activity_at = now
    session.idle_expires_at = now + timedelta(minutes=admin_settings.SESSION_IDLE_MINUTES)
    db.commit()

    access = create_staff_token(
        staff.id,
        session_id=session.id,
        role=staff.role_id,
        token_type="admin_access",
        expires_delta=timedelta(minutes=admin_settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    new_refresh = create_staff_token(
        staff.id,
        session_id=session.id,
        role=staff.role_id,
        token_type="admin_refresh",
        expires_delta=max(timedelta(minutes=1), session.expires_at - now),
        jti=new_jti,
    )
    set_admin_refresh_cookie(response, new_refresh)
    return {"access_token": access, "token_type": "bearer"}


@router.post("/logout", status_code=204)
async def staff_logout(
    response: Response,
    ctx: StaffContext = Depends(get_current_staff_ctx),
    db: Session = Depends(get_admin_db),
):
    ctx.session.revoked_at = _now()
    db.commit()
    clear_admin_refresh_cookie(response)
    record_audit_event(
        db,
        action="staff.logout",
        resource_type="staff_session",
        resource_id=ctx.session.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )


@router.get("/me", response_model=StaffProfileResponse)
async def get_staff_me(ctx: StaffContext = Depends(get_current_staff_ctx)):
    step_up_until = (
        ctx.session.last_step_up_at + timedelta(minutes=admin_settings.STEP_UP_TTL_MINUTES)
        if ctx.is_step_up_fresh and ctx.session.last_step_up_at
        else None
    )
    return StaffProfileResponse(
        id=ctx.staff.id,
        email=ctx.staff.email,
        name=ctx.staff.name,
        role_id=ctx.staff.role_id,
        status=ctx.staff.status,
        mfa_enabled=ctx.staff.mfa_enabled,
        mfa_methods=ctx.staff.get_mfa_methods(),
        assigned_tenant_ids=ctx.staff.get_assigned_tenants(),
        permissions=get_role_permissions_summary(ctx.staff.role_id),
        session_id=ctx.session.id,
        session_expires_at=ctx.session.expires_at,
        idle_expires_at=ctx.session.idle_expires_at,
        step_up_valid_until=step_up_until,
    )
