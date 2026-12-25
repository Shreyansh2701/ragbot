"""Authentication endpoints."""

import logging
import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import get_client_ip
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import (
    REFRESH_COOKIE_NAME,
    clear_refresh_cookie,
    create_access_token,
    create_refresh_jwt,
    decode_token,
    get_current_user,
    normalize_origin,
    set_refresh_cookie,
    verify_password,
)
from app.db.models import User, _now
from app.db.session import get_db
from app.schemas import InvitePreviewResponse, LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services.admin_controls import check_blocklists, check_maintenance_mode, check_tenant_access

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Auth"])


def _verify_refresh_csrf(request: Request) -> None:
    """Reject cross-site cookie refresh requests using Sec-Fetch-Site and Origin/Referer."""
    sec_fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
    if sec_fetch_site == "cross-site":
        logger.warning("CSRF check rejected /auth/refresh (Sec-Fetch-Site=cross-site)")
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

    req_origin = normalize_origin(raw_origin)
    allowed = {
        normalize_origin(o)
        for o in settings.allowed_origins_list()
        if o and o != "*"
    }
    base_origin = normalize_origin(str(request.base_url).rstrip("/"))
    if base_origin:
        allowed.add(base_origin)
    if settings.PUBLIC_API_URL:
        pub_origin = normalize_origin(settings.PUBLIC_API_URL)
        if pub_origin:
            allowed.add(pub_origin)

    if not req_origin or req_origin not in allowed:
        logger.warning("CSRF check rejected /auth/refresh from origin '%s'", raw_origin)
        raise HTTPException(status_code=403, detail="Refresh request origin not allowed.")


@router.get("/invite/{token}", response_model=InvitePreviewResponse)
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def get_invite_preview(request: Request, token: str, db: Session = Depends(get_db)):
    """Return workspace and role info for a valid pending invite token."""
    invite = crud.get_valid_workspace_invite(db, token)
    if not invite:
        raise HTTPException(status_code=404, detail="Invite link is invalid or has expired.")
    owner = crud.get_user_by_id(db, invite.workspace_owner_id)
    if not owner:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    return InvitePreviewResponse(
        email=invite.email,
        role=invite.role,
        workspace_name=owner.get_workspace_name(),
        expires_at=invite.expires_at,
    )


@router.post("/register", response_model=TokenResponse)
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def register(
    request: Request,
    response: Response,
    body: RegisterRequest,
    db: Session = Depends(get_db),
):
    """Register a new account (or accept a workspace invite). Returns access token; sets refresh cookie."""
    client_ip = get_client_ip(request)
    check_maintenance_mode(db, is_write=True)
    check_blocklists(db, email=body.email, ip=client_ip, is_signup=not bool(body.invite_token))

    invite = None
    if body.invite_token:
        invite = crud.get_valid_workspace_invite(db, body.invite_token)
        if not invite:
            raise HTTPException(status_code=400, detail="Invite link is invalid or has expired.")
        if body.email.lower().strip() != invite.email.lower().strip():
            raise HTTPException(status_code=400, detail="Email must match the invited address.")

    try:
        if invite:
            ws_owner = crud.get_user_by_id(db, invite.workspace_owner_id)
            if not ws_owner:
                raise HTTPException(status_code=400, detail="Workspace owner no longer exists.")
            user = crud.create_user(
                db,
                body.email,
                body.password,
                workspace_name=ws_owner.get_workspace_name(),
                workspace_owner_id=ws_owner.id,
                role=invite.role,
            )
            invite.accepted_at = _now()
            db.commit()
        else:
            user = crud.create_user(db, body.email, body.password, workspace_name=body.workspace_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    jti = str(uuid.uuid4())
    crud.create_refresh_token_row(db, jti, user.id)
    access = create_access_token(user.id)
    refresh_jwt = create_refresh_jwt(user.id, jti)
    set_refresh_cookie(response, refresh_jwt)

    crud.write_audit(db, "REGISTER", user_id=user.id, ip_addr=get_client_ip(request))
    return TokenResponse(access_token=access)


@router.post("/login", response_model=TokenResponse)
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def login(
    request: Request,
    response: Response,
    body: LoginRequest,
    db: Session = Depends(get_db),
):
    """Authenticate and return an access token; sets refresh cookie."""
    ip = get_client_ip(request)
    check_blocklists(db, email=body.email, ip=ip)

    user = crud.get_user_by_email(db, body.email)
    if not user or not user.is_active or not verify_password(body.password, user.hashed_pw):
        logger.warning("Failed login attempt for email=%s from ip=%s", body.email.lower().strip(), ip)
        crud.write_audit(
            db,
            "LOGIN_FAILED",
            user_id=user.id if user else None,
            ip_addr=ip,
            extra={"email": body.email.lower().strip()},
        )
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    check_tenant_access(db, user.get_workspace_owner_id(), allow_soft_suspended=True)

    jti = str(uuid.uuid4())
    crud.create_refresh_token_row(db, jti, user.id)
    access = create_access_token(user.id)
    refresh_jwt = create_refresh_jwt(user.id, jti)
    set_refresh_cookie(response, refresh_jwt)

    crud.write_audit(db, "LOGIN", user_id=user.id, ip_addr=get_client_ip(request))
    return TokenResponse(access_token=access)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def refresh_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Issue a new access token using the HttpOnly refresh cookie.
    Rotates the refresh token (old JTI is revoked, new one issued).
    """
    _verify_refresh_csrf(request)
    gcb_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not gcb_refresh:
        logger.warning("Refresh rejected: missing cookie from ip=%s", get_client_ip(request))
        raise HTTPException(status_code=401, detail="No refresh token cookie found.")

    payload = decode_token(gcb_refresh, expected_type="refresh")
    jti = payload.get("jti")
    if not jti:
        logger.warning("Refresh rejected: malformed token (missing jti) from ip=%s", get_client_ip(request))
        raise HTTPException(status_code=401, detail="Malformed refresh token.")

    rt = crud.get_valid_refresh_token(db, jti)
    if not rt or payload.get("sub") != rt.user_id:
        logger.warning("Refresh rejected: invalid or revoked jti from ip=%s", get_client_ip(request))
        raise HTTPException(status_code=401, detail="Refresh token is invalid or expired.")

    user = crud.get_user_by_id(db, rt.user_id)
    if not user:
        logger.warning("Refresh rejected: user not found/inactive (user_id=%s)", rt.user_id)
        raise HTTPException(status_code=401, detail="User not found.")
    check_tenant_access(db, user.get_workspace_owner_id(), allow_soft_suspended=True)

    # Rotate: revoke old, issue new
    crud.revoke_refresh_token(db, jti)
    new_jti = str(uuid.uuid4())
    crud.create_refresh_token_row(db, new_jti, user.id)
    access = create_access_token(user.id)
    new_refresh = create_refresh_jwt(user.id, new_jti)
    set_refresh_cookie(response, new_refresh)

    return TokenResponse(access_token=access)


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke all refresh tokens and clear the cookie."""
    crud.revoke_all_user_refresh_tokens(db, current_user.id)
    clear_refresh_cookie(response)
    crud.write_audit(db, "LOGOUT", user_id=current_user.id, ip_addr=get_client_ip(request))


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Return the current user's profile."""
    return current_user
