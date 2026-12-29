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
from admin.backend.email import send_staff_password_reset_email
from admin.backend.models import (
    StaffInvite,
    StaffPasswordResetToken,
    StaffRole,
    StaffSession,
    StaffUser,
    _now,
)
from admin.backend.rate_limit import admin_limiter
from admin.backend.schemas import (
    AcceptStaffInviteRequest,
    BootstrapOwnerRequest,
    MfaEnrollConfirmRequest,
    MfaVerifyRequest,
    StaffForgotPasswordRequest,
    StaffLoginRequest,
    StaffProfileResponse,
    StaffResetPasswordRequest,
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
from app.core.security import mask_email
import secrets

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/auth", tags=["Admin Auth"])

_GENERIC_STAFF_RESET_MESSAGE = (
    "If an active staff account exists for that email address, a password reset link has been sent."
)


def _check_staff_lockout(staff: StaffUser, db: Session, request: Request, action: str) -> None:
    now = _now()
    locked_until = getattr(staff, "locked_until", None)
    if locked_until and locked_until > now:
        remaining = int((locked_until - now).total_seconds())
        record_audit_event(
            db,
            action=f"{action}_locked",
            resource_type="staff_user",
            resource_id=staff.id,
            actor_id=staff.id,
            actor_role=staff.role_id,
            outcome="denied",
            reason=f"Account locked for {remaining}s after repeated failed attempts",
            ip_address=get_client_ip(request),
            request_id=get_request_id(request),
        )
        raise HTTPException(
            status_code=423,
            detail=f"Account temporarily locked due to repeated failed attempts. Retry in {max(1, remaining)} seconds.",
            headers={"Retry-After": str(max(1, remaining))},
        )
    if locked_until and locked_until <= now:
        staff.locked_until = None
        staff.failed_login_count = 0
        db.commit()


def _record_failed_attempt(staff: StaffUser, db: Session) -> bool:
    """Increment failed attempts and lock account when threshold is reached. Returns True if newly locked."""
    staff.failed_login_count = (staff.failed_login_count or 0) + 1
    locked = False
    if staff.failed_login_count >= admin_settings.AUTH_MAX_FAILED_ATTEMPTS:
        staff.locked_until = _now() + timedelta(minutes=admin_settings.AUTH_LOCKOUT_MINUTES)
        locked = True
    db.commit()
    return locked


def _clear_failed_attempts(staff: StaffUser) -> None:
    staff.failed_login_count = 0
    staff.locked_until = None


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
    _clear_failed_attempts(staff)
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
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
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
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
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
        secret = None
        if staff.mfa_secret_enc:
            try:
                secret = decrypt_totp_secret(staff.mfa_secret_enc)
            except ValueError:
                logger.warning("Regenerating undecryptable pending MFA secret for staff_id=%s", staff.id)
        if not secret:
            secret = generate_totp_secret()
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
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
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
    if staff and staff.status == "active":
        _check_staff_lockout(staff, db, request, "staff.login")
    if not staff or staff.status != "active" or not verify_password(body.password, staff.hashed_pw):
        locked_now = False
        if staff:
            locked_now = _record_failed_attempt(staff, db)
        record_audit_event(
            db,
            action="staff.login_locked" if locked_now else "staff.login_failed",
            resource_type="staff_user",
            resource_id=staff.id if staff else None,
            actor_id=staff.id if staff else None,
            actor_role=staff.role_id if staff else None,
            outcome="failed",
            after={"email": email, "locked": locked_now},
            ip_address=client_ip,
            request_id=get_request_id(request),
        )
        if locked_now:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked due to repeated failed attempts.",
                headers={"Retry-After": str(admin_settings.AUTH_LOCKOUT_MINUTES * 60)},
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid staff email or password.")

    if not staff.mfa_enabled or not staff.mfa_secret_enc:
        secret = None
        if staff.mfa_secret_enc:
            try:
                secret = decrypt_totp_secret(staff.mfa_secret_enc)
            except ValueError:
                logger.warning("Regenerating undecryptable pending MFA secret for staff_id=%s", staff.id)
        if not secret:
            secret = generate_totp_secret()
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
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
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
    _check_staff_lockout(staff, db, request, "staff.mfa_enroll")

    try:
        secret = decrypt_totp_secret(staff.mfa_secret_enc)
    except ValueError:
        logger.error("Failed to decrypt pending MFA secret during enrollment for staff_id=%s", staff.id)
        raise HTTPException(
            status_code=409,
            detail="Stored MFA setup secret could not be decrypted. Please sign in again to generate a new QR code.",
        )
    if not verify_totp_code(secret, body.totp_code):
        locked_now = _record_failed_attempt(staff, db)
        if locked_now:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked due to repeated failed MFA attempts.",
                headers={"Retry-After": str(admin_settings.AUTH_LOCKOUT_MINUTES * 60)},
            )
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
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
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
    _check_staff_lockout(staff, db, request, "staff.mfa")

    method_used = "totp"
    verified = False
    if body.totp_code:
        try:
            secret = decrypt_totp_secret(staff.mfa_secret_enc)
        except ValueError:
            logger.error(
                "Failed to decrypt MFA secret for staff_id=%s (ADMIN_ENCRYPTION_KEY or ADMIN_JWT_SECRET_KEY changed).",
                staff.id,
            )
            record_audit_event(
                db,
                action="staff.mfa_decrypt_failed",
                resource_type="staff_user",
                resource_id=staff.id,
                actor_id=staff.id,
                actor_role=staff.role_id,
                outcome="failed",
                ip_address=get_client_ip(request),
                request_id=get_request_id(request),
            )
            raise HTTPException(
                status_code=409,
                detail=(
                    "Stored MFA secret could not be decrypted because the admin encryption key changed. "
                    "Use a one-time recovery code to sign in, or ask a Platform Owner to reset your MFA."
                ),
            )
        verified = verify_totp_code(secret, body.totp_code)
    elif body.recovery_code:
        ok, updated_hashes = consume_recovery_code(body.recovery_code, staff.recovery_codes_hash)
        if ok:
            staff.recovery_codes_hash = updated_hashes
            db.commit()
            verified = True
            method_used = "recovery_code"

    if not verified:
        locked_now = _record_failed_attempt(staff, db)
        record_audit_event(
            db,
            action="staff.mfa_locked" if locked_now else "staff.mfa_failed",
            resource_type="staff_user",
            resource_id=staff.id,
            actor_id=staff.id,
            actor_role=staff.role_id,
            outcome="failed",
            after={"locked": locked_now},
            ip_address=get_client_ip(request),
            request_id=get_request_id(request),
        )
        if locked_now:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked due to repeated failed MFA attempts.",
                headers={"Retry-After": str(admin_settings.AUTH_LOCKOUT_MINUTES * 60)},
            )
        raise HTTPException(status_code=401, detail="Invalid MFA verification code.")

    return _issue_session_tokens(db, staff=staff, request=request, response=response, mfa_method=method_used)


@router.post("/step-up")
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
async def step_up_auth(
    request: Request,
    body: StepUpRequest,
    ctx: StaffContext = Depends(get_current_staff_ctx),
    db: Session = Depends(get_admin_db),
):
    """Re-authenticate with password + TOTP before destructive/financial actions."""
    _check_staff_lockout(ctx.staff, db, request, "staff.step_up")
    pw_ok = verify_password(body.password, ctx.staff.hashed_pw)
    totp_ok = False
    if ctx.staff.mfa_secret_enc:
        try:
            totp_ok = verify_totp_code(decrypt_totp_secret(ctx.staff.mfa_secret_enc), body.totp_code)
        except ValueError:
            logger.error("Failed to decrypt MFA secret during step-up for staff_id=%s", ctx.staff.id)
            raise HTTPException(
                status_code=409,
                detail="Stored MFA secret could not be decrypted because the admin encryption key changed.",
            )
    if not pw_ok or not totp_ok:
        locked_now = _record_failed_attempt(ctx.staff, db)
        if locked_now:
            ctx.session.revoked_at = _now()
            db.commit()
        record_audit_event(
            db,
            action="staff.step_up_locked" if locked_now else "staff.step_up_failed",
            resource_type="staff_session",
            resource_id=ctx.session.id,
            actor_id=ctx.staff.id,
            actor_role=ctx.role,
            outcome="failed",
            after={"locked": locked_now},
            ip_address=ctx.client_ip,
            request_id=ctx.request_id,
            session_id=ctx.session.id,
        )
        if locked_now:
            raise HTTPException(
                status_code=423,
                detail="Account temporarily locked due to repeated failed step-up attempts.",
                headers={"Retry-After": str(admin_settings.AUTH_LOCKOUT_MINUTES * 60)},
            )
        raise HTTPException(
            status_code=401,
            detail="Step-up password verification failed." if not pw_ok else "Step-up TOTP verification failed.",
        )

    now = _now()
    _clear_failed_attempts(ctx.staff)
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
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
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


def _get_valid_staff_reset_token(db: Session, raw_token: str) -> tuple[StaffPasswordResetToken, StaffUser]:
    token_hash = hash_invite_token(raw_token)
    row = db.query(StaffPasswordResetToken).filter(StaffPasswordResetToken.token_hash == token_hash).first()
    if not row or not row.is_valid:
        raise HTTPException(status_code=404, detail="Password reset link is invalid or has expired.")
    staff = db.query(StaffUser).filter(StaffUser.id == row.staff_id, StaffUser.status == "active").first()
    if not staff:
        raise HTTPException(status_code=404, detail="Password reset link is invalid or has expired.")
    return row, staff


@router.post("/forgot-password")
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
async def staff_forgot_password(
    request: Request,
    body: StaffForgotPasswordRequest,
    db: Session = Depends(get_admin_db),
):
    """Send a one-time Super Admin password reset email without leaking account existence."""
    client_ip = get_client_ip(request)
    if not is_ip_allowed(client_ip):
        raise HTTPException(status_code=403, detail="Access restricted to approved corporate VPN / IP allowlist.")

    email = body.email.lower().strip()
    staff = db.query(StaffUser).filter(StaffUser.email == email).first()
    if staff and staff.status == "active":
        now = _now()
        db.query(StaffPasswordResetToken).filter(
            StaffPasswordResetToken.staff_id == staff.id,
            StaffPasswordResetToken.used_at.is_(None),
            StaffPasswordResetToken.revoked_at.is_(None),
        ).update({"revoked_at": now})

        raw_token = secrets.token_urlsafe(32)
        expires_minutes = admin_settings.PASSWORD_RESET_TTL_MINUTES
        reset_row = StaffPasswordResetToken(
            staff_id=staff.id,
            token_hash=hash_invite_token(raw_token),
            expires_at=now + timedelta(minutes=expires_minutes),
            requested_ip=client_ip,
        )
        db.add(reset_row)
        db.commit()

        reset_url = f"{admin_settings.PANEL_URL}/reset-password?token={raw_token}"
        delivery = send_staff_password_reset_email(
            to_email=staff.email,
            recipient_name=staff.name,
            reset_url=reset_url,
            expires_minutes=expires_minutes,
        )
        record_audit_event(
            db,
            action="staff.password_reset_requested",
            resource_type="staff_user",
            resource_id=staff.id,
            actor_id=staff.id,
            actor_role=staff.role_id,
            after={
                "email_sent": bool(delivery["sent"]),
                "email_provider": delivery["provider"],
            },
            ip_address=client_ip,
            request_id=get_request_id(request),
        )
    else:
        logger.info("Staff password reset requested for non-existent or inactive email=%s from ip=%s", email, client_ip)

    return {"message": _GENERIC_STAFF_RESET_MESSAGE}


@router.get("/reset-password/{token}")
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
async def preview_staff_password_reset(
    token: str,
    request: Request,
    db: Session = Depends(get_admin_db),
):
    """Validate a one-time staff password reset token and return masked metadata."""
    if not is_ip_allowed(get_client_ip(request)):
        raise HTTPException(status_code=403, detail="Access restricted to approved corporate VPN / IP allowlist.")
    row, staff = _get_valid_staff_reset_token(db, token)
    return {
        "valid": True,
        "email": mask_email(staff.email),
        "mfa_enabled": staff.mfa_enabled,
        "expires_at": row.expires_at.isoformat(),
    }


@router.post("/reset-password")
@admin_limiter.limit(admin_settings.RATE_LIMIT_AUTH)
async def staff_reset_password(
    request: Request,
    response: Response,
    body: StaffResetPasswordRequest,
    db: Session = Depends(get_admin_db),
):
    """Reset a staff member's password while preserving mandatory TOTP MFA and revoking all sessions."""
    client_ip = get_client_ip(request)
    if not is_ip_allowed(client_ip):
        raise HTTPException(status_code=403, detail="Access restricted to approved corporate VPN / IP allowlist.")

    token_hash = hash_invite_token(body.token)
    row = db.query(StaffPasswordResetToken).filter(StaffPasswordResetToken.token_hash == token_hash).first()
    staff = (
        db.query(StaffUser).filter(StaffUser.id == row.staff_id, StaffUser.status == "active").first()
        if row and row.is_valid
        else None
    )
    if not row or not staff:
        record_audit_event(
            db,
            action="staff.password_reset_failed",
            resource_type="staff_user",
            resource_id=row.staff_id if row else None,
            outcome="failed",
            ip_address=client_ip,
            request_id=get_request_id(request),
        )
        raise HTTPException(status_code=400, detail="Password reset link is invalid or has expired.")

    now = _now()
    staff.hashed_pw = hash_password(body.password)
    _clear_failed_attempts(staff)
    row.used_at = now
    db.query(StaffPasswordResetToken).filter(
        StaffPasswordResetToken.staff_id == staff.id,
        StaffPasswordResetToken.id != row.id,
        StaffPasswordResetToken.used_at.is_(None),
        StaffPasswordResetToken.revoked_at.is_(None),
    ).update({"revoked_at": now})
    db.query(StaffSession).filter(
        StaffSession.staff_id == staff.id,
        StaffSession.revoked_at.is_(None),
    ).update({"revoked_at": now})
    db.commit()

    clear_admin_refresh_cookie(response)
    record_audit_event(
        db,
        action="staff.password_reset_completed",
        resource_type="staff_user",
        resource_id=staff.id,
        actor_id=staff.id,
        actor_role=staff.role_id,
        after={"mfa_preserved": bool(staff.mfa_enabled)},
        ip_address=client_ip,
        request_id=get_request_id(request),
    )
    return {
        "message": "Password updated successfully. Sign in with your new password and authenticator app."
    }
