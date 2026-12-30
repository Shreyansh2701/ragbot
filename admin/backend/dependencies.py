"""
FastAPI security & governance dependencies for the Super Admin Panel.
Enforces staff authentication, IP allowlist, absolute/idle session expiry,
RBAC matrix, tenant scoping, step-up re-authentication, and friction checks.
"""

from __future__ import annotations

import ipaddress
import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Iterable, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.config import admin_settings
from admin.backend.database import get_admin_db
from admin.backend.models import StaffSession, StaffUser, _now
from admin.backend.security import decode_staff_token, has_permission, is_ip_allowed

logger = logging.getLogger(__name__)


@dataclass
class StaffContext:
    staff: StaffUser
    session: StaffSession
    client_ip: str
    request_id: str

    @property
    def role(self) -> str:
        return self.staff.role_id

    @property
    def is_step_up_fresh(self) -> bool:
        if not self.session.last_step_up_at:
            return False
        cutoff = _now() - timedelta(minutes=admin_settings.STEP_UP_TTL_MINUTES)
        return self.session.last_step_up_at >= cutoff


def _ip_matches_entries(ip_str: str, entries: list[str]) -> bool:
    clean = (ip_str or "").strip()
    if not clean or not entries:
        return False
    try:
        ip_obj = ipaddress.ip_address(clean)
    except ValueError:
        return clean in entries
    for entry in entries:
        if entry == clean:
            return True
        try:
            if "/" in entry:
                if ip_obj in ipaddress.ip_network(entry, strict=False):
                    return True
            elif ip_obj == ipaddress.ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def get_client_ip(request: Request) -> str:
    """Extract client IP safely.

    Only trusts X-Forwarded-For when the immediate peer is explicitly listed in
    ADMIN_TRUSTED_PROXIES, and walks the chain right-to-left to return the first
    untrusted hop (preventing spoofed leftmost X-Forwarded-For values).
    """
    peer_ip = request.client.host if request.client else "unknown"
    trusted = admin_settings.trusted_proxy_entries()
    xff = request.headers.get("x-forwarded-for")
    if xff and trusted and _ip_matches_entries(peer_ip, trusted):
        hops = [h.strip() for h in xff.split(",") if h.strip()]
        for hop in reversed(hops):
            try:
                ipaddress.ip_address(hop)
            except ValueError:
                continue
            if not _ip_matches_entries(hop, trusted):
                return hop
        # All hops were trusted proxies; fall back to leftmost valid hop
        for hop in hops:
            try:
                ipaddress.ip_address(hop)
                return hop
            except ValueError:
                continue
    return peer_ip


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or f"adm_{uuid.uuid4().hex[:12]}"


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:].strip()
    return None


async def get_current_staff_ctx(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: Session = Depends(get_admin_db),
) -> StaffContext:
    client_ip = get_client_ip(request)
    if not is_ip_allowed(client_ip):
        logger.warning("Admin access blocked by IP allowlist: ip=%s", client_ip)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted to approved corporate VPN / IP allowlist.",
        )

    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Staff authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_staff_token(token, expected_type="admin_access")
    staff_id = payload.get("sub")
    session_id = payload.get("sid")
    if not staff_id or not session_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid staff session claim.")

    staff = db.query(StaffUser).filter(StaffUser.id == staff_id).first()
    if not staff or staff.status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Staff account is inactive or offboarded.")
    if not staff.mfa_enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Mandatory MFA enrollment incomplete.")

    session = db.query(StaffSession).filter(StaffSession.id == session_id, StaffSession.staff_id == staff.id).first()
    now = _now()
    if not session or session.revoked_at is not None or not session.mfa_verified_at:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Staff session has been revoked.")
    if now >= session.expires_at:
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Staff session reached maximum lifetime.")
    if now >= session.idle_expires_at:
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Staff session expired due to inactivity.")

    # Roll idle timeout on valid activity
    session.last_activity_at = now
    session.idle_expires_at = now + timedelta(minutes=admin_settings.SESSION_IDLE_MINUTES)
    db.commit()

    return StaffContext(
        staff=staff,
        session=session,
        client_ip=client_ip,
        request_id=get_request_id(request),
    )


def require_permission(module: str, required: str | Iterable[str]):
    """Dependency factory enforcing Section 2.3 RBAC matrix server-side."""

    def _checker(
        request: Request,
        ctx: StaffContext = Depends(get_current_staff_ctx),
        db: Session = Depends(get_admin_db),
    ) -> StaffContext:
        if not has_permission(ctx.role, module, required):
            record_audit_event(
                db,
                action="rbac.denied",
                resource_type=module,
                actor_id=ctx.staff.id,
                actor_role=ctx.role,
                outcome="denied",
                reason=f"Role '{ctx.role}' lacks permission {required} on '{module}'",
                ip_address=ctx.client_ip,
                request_id=ctx.request_id,
                session_id=ctx.session.id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{ctx.role}' is not permitted to perform this action on '{module}'.",
            )
        return ctx

    return _checker


def enforce_tenant_scope(ctx: StaffContext, tenant_id: str) -> None:
    """Enforce optional per-staff assigned_tenant_ids restriction."""
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None and tenant_id not in assigned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff account is restricted to assigned tenants only.",
        )


def require_fleet_wide_staff(ctx: StaffContext) -> None:
    """Reject tenant-scoped staff from global/fleet-wide platform endpoints."""
    if ctx.staff.get_assigned_tenants() is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This global platform operation is restricted to fleet-wide staff.",
        )


def require_step_up(ctx: StaffContext) -> None:
    """Ensure the staff member re-authenticated within STEP_UP_TTL_MINUTES."""
    if not ctx.is_step_up_fresh:
        raise HTTPException(
            status_code=428,
            detail="Step-up re-authentication required before performing this privileged action.",
            headers={"X-Step-Up-Required": "true"},
        )


def require_reason(reason: Optional[str]) -> str:
    clean = (reason or "").strip()
    if len(clean) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A descriptive reason (at least 4 characters) is required for this action.",
        )
    return clean


def require_typed_confirmation(provided: Optional[str], expected: str) -> None:
    if (provided or "").strip() != expected.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Typed confirmation mismatch. Expected exact phrase: '{expected}'.",
        )
