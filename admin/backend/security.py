"""
Super Admin authentication, TOTP MFA (RFC 6238), Fernet secret wrapping,
IP allowlist checks, separate JWT issuance, and Section 2.3 RBAC matrix.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, Optional, Tuple
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status
from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext

from admin.backend.config import admin_settings
from admin.backend.models import StaffRole

logger = logging.getLogger(__name__)

_pwd_ctx = CryptContext(schemes=["argon2"], deprecated="auto")

ADMIN_REFRESH_COOKIE_NAME = "gcb_admin_refresh"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(plain: str) -> str:
    return _pwd_ctx.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _pwd_ctx.verify(plain, hashed)
    except Exception:
        return False


def hash_invite_token(raw_token: str) -> str:
    """SHA-256 hash a raw invite token so plaintext tokens are never stored in DB."""
    return hashlib.sha256((raw_token or "").strip().encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Fernet encryption for TOTP secrets at rest
# ---------------------------------------------------------------------------


def _fernet() -> Fernet:
    return Fernet(admin_settings.fernet_key_bytes())


def encrypt_totp_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_totp_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Stored MFA secret could not be decrypted.") from exc


# ---------------------------------------------------------------------------
# RFC 6238 TOTP MFA (pure Python stdlib — zero external dependency)
# ---------------------------------------------------------------------------


def generate_totp_secret(length_bytes: int = 20) -> str:
    raw = secrets.token_bytes(length_bytes)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def build_totp_uri(secret: str, email: str, issuer: str = "GlobalChatbot Super Admin") -> str:
    label = quote(f"{issuer}:{email}")
    iss = quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={iss}&algorithm=SHA1&digits=6&period=30"


def compute_totp_code(secret: str, *, for_time: Optional[int] = None, step_seconds: int = 30, digits: int = 6) -> str:
    padded = secret.strip().upper().replace(" ", "")
    padding = (-len(padded)) % 8
    key = base64.b32decode(padded + ("=" * padding), casefold=True)
    ts = int(time.time()) if for_time is None else int(for_time)
    counter = ts // step_seconds
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp_code(secret: str, code: str, *, window: int = 1, step_seconds: int = 30) -> bool:
    clean = (code or "").strip().replace(" ", "")
    if not clean.isdigit() or len(clean) != 6:
        return False
    now_ts = int(time.time())
    for delta in range(-window, window + 1):
        expected = compute_totp_code(secret, for_time=now_ts + delta * step_seconds, step_seconds=step_seconds)
        if hmac.compare_digest(expected, clean):
            return True
    return False


def generate_recovery_codes(count: int = 6) -> Tuple[list[str], str]:
    raw_codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(count)]
    hashed = [_pwd_ctx.hash(c) for c in raw_codes]
    return raw_codes, json.dumps(hashed)


def consume_recovery_code(code: str, hashes_json: Optional[str]) -> Tuple[bool, Optional[str]]:
    if not hashes_json or not code:
        return False, hashes_json
    try:
        hashes: list[str] = json.loads(hashes_json)
    except Exception:
        return False, hashes_json
    clean = code.strip().upper()
    for idx, h in enumerate(hashes):
        if verify_password(clean, h):
            remaining = hashes[:idx] + hashes[idx + 1 :]
            return True, json.dumps(remaining)
    return False, hashes_json


# ---------------------------------------------------------------------------
# Staff JWT & Cookies (strictly isolated from customer auth)
# ---------------------------------------------------------------------------


def create_staff_token(
    staff_id: str,
    *,
    session_id: str,
    role: str,
    token_type: str,
    expires_delta: timedelta,
    jti: Optional[str] = None,
) -> str:
    now = _utcnow()
    payload: Dict[str, Any] = {
        "sub": staff_id,
        "sid": session_id,
        "role": role,
        "type": token_type,
        "iss": admin_settings.JWT_ISSUER,
        "aud": admin_settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": now + expires_delta,
    }
    if jti:
        payload["jti"] = jti
    return jwt.encode(payload, admin_settings.JWT_SECRET_KEY, algorithm=admin_settings.JWT_ALGORITHM)


def create_mfa_challenge_token(staff_id: str, purpose: str) -> str:
    """Short-lived 5-min pre-auth token for MFA enrollment or verification."""
    now = _utcnow()
    payload = {
        "sub": staff_id,
        "type": purpose,  # admin_mfa_setup | admin_mfa_challenge
        "iss": admin_settings.JWT_ISSUER,
        "aud": admin_settings.JWT_AUDIENCE,
        "exp": now + timedelta(minutes=5),
    }
    return jwt.encode(payload, admin_settings.JWT_SECRET_KEY, algorithm=admin_settings.JWT_ALGORITHM)


def decode_staff_token(token: str, *, expected_type: str) -> dict:
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired staff authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            admin_settings.JWT_SECRET_KEY,
            algorithms=[admin_settings.JWT_ALGORITHM],
            issuer=admin_settings.JWT_ISSUER,
            audience=admin_settings.JWT_AUDIENCE,
        )
    except ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Staff token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except JWTError:
        raise exc

    if payload.get("type") != expected_type or not payload.get("sub"):
        raise exc
    return payload


def set_admin_refresh_cookie(response, token: str) -> None:
    response.set_cookie(
        key=ADMIN_REFRESH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=admin_settings.effective_cookie_secure,
        samesite="strict",
        max_age=admin_settings.SESSION_ABSOLUTE_HOURS * 3600,
        path="/admin/auth/refresh",
    )


def clear_admin_refresh_cookie(response) -> None:
    response.delete_cookie(
        key=ADMIN_REFRESH_COOKIE_NAME,
        path="/admin/auth/refresh",
        httponly=True,
        secure=admin_settings.effective_cookie_secure,
        samesite="strict",
    )


# ---------------------------------------------------------------------------
# Network / IP Allowlist Enforcement
# ---------------------------------------------------------------------------


def is_ip_allowed(client_ip: str) -> bool:
    entries = admin_settings.ip_allowlist_entries()
    if not entries:
        return True
    clean_ip = (client_ip or "").strip()
    if clean_ip in {"testclient", "localhost"}:
        return any(e in {"127.0.0.1", "::1", "localhost", "testclient"} or e.startswith("127.") for e in entries)
    try:
        ip_obj = ipaddress.ip_address(clean_ip)
    except ValueError:
        return False

    for entry in entries:
        if entry == clean_ip:
            return True
        try:
            if "/" in entry:
                if ip_obj in ipaddress.ip_network(entry, strict=False):
                    return True
            else:
                if ip_obj == ipaddress.ip_address(entry):
                    return True
        except ValueError:
            continue
    return False


# ---------------------------------------------------------------------------
# Section 2.3 RBAC Permission Matrix
# ---------------------------------------------------------------------------

# Actions: R (read), W (write), A (approve), B (break-glass)
# Optional scoped tokens stored alongside base letters for fine-grained checks.
ROLE_MATRIX: Dict[str, Dict[str, set[str]]] = {
    StaffRole.OWNER.value: {
        "overview": {"R"},
        "tenants": {"R", "W", "A"},
        "users_staff": {"R", "W", "A"},
        "usage_cogs": {"R", "W", "A"},
        "config": {"R", "W", "A"},
        "kb_ops": {"R", "W"},
        "observability": {"R"},
        "security_compliance": {"R", "W", "A"},
        "audit_log": {"R", "EXPORT"},
        "support_tools": {"R", "W"},
        "keys_webhooks": {"R", "W", "A"},
        "abuse_fraud": {"R", "W", "A"},
        "analytics": {"R"},
        "tenant_content": {"B"},
    },
    StaffRole.OPS.value: {
        "overview": {"R"},
        "tenants": {"R", "W"},
        "users_staff": set(),
        "usage_cogs": {"R"},
        "config": {"R", "W"},
        "kb_ops": {"R", "W"},
        "observability": {"R", "W", "A"},
        "security_compliance": {"R"},
        "audit_log": set(),
        "support_tools": {"R", "W"},
        "keys_webhooks": {"R", "W"},
        "abuse_fraud": {"R"},
        "analytics": {"R"},
        "tenant_content": set(),
    },
    StaffRole.SUPPORT.value: {
        "overview": {"R"},
        "tenants": {"R"},
        "users_staff": {"R_TENANT_USERS", "W_SUPPORT_USER"},
        "usage_cogs": {"R_USAGE_ONLY"},
        "config": {"R"},
        "kb_ops": {"R", "W_SUPPORT_KB"},
        "observability": {"R"},
        "security_compliance": set(),
        "audit_log": set(),
        "support_tools": {"R", "W"},
        "keys_webhooks": {"R"},
        "abuse_fraud": {"R"},
        "analytics": set(),
        "tenant_content": {"B"},
    },
    StaffRole.FINANCE.value: {
        "overview": {"R"},
        "tenants": {"R"},
        "users_staff": set(),
        "usage_cogs": {"R"},
        "config": set(),
        "kb_ops": set(),
        "observability": set(),
        "security_compliance": set(),
        "audit_log": set(),
        "support_tools": {"R"},
        "keys_webhooks": set(),
        "abuse_fraud": {"R"},
        "analytics": {"R"},
        "tenant_content": set(),
    },
    StaffRole.SECURITY.value: {
        "overview": {"R"},
        "tenants": {"R"},
        "users_staff": {"R", "W"},
        "usage_cogs": set(),
        "config": {"R"},
        "kb_ops": {"R"},
        "observability": {"R"},
        "security_compliance": {"R", "W", "A"},
        "audit_log": {"R", "EXPORT"},
        "support_tools": {"R"},
        "keys_webhooks": {"R", "W_EMERGENCY_REVOKE"},
        "abuse_fraud": {"R", "W", "A"},
        "analytics": set(),
        "tenant_content": {"B"},
    },
    StaffRole.CS.value: {
        "overview": {"R"},
        "tenants": {"R", "W_LIMITED"},
        "users_staff": {"R_TENANT_USERS"},
        "usage_cogs": {"R_USAGE_ONLY"},
        "config": set(),
        "kb_ops": {"R"},
        "observability": set(),
        "security_compliance": set(),
        "audit_log": set(),
        "support_tools": {"R"},
        "keys_webhooks": set(),
        "abuse_fraud": set(),
        "analytics": {"R"},
        "tenant_content": set(),
    },
    StaffRole.ANALYST.value: {
        "overview": {"R"},
        "tenants": {"R"},
        "users_staff": set(),
        "usage_cogs": {"R"},
        "config": set(),
        "kb_ops": set(),
        "observability": set(),
        "security_compliance": set(),
        "audit_log": set(),
        "support_tools": set(),
        "keys_webhooks": set(),
        "abuse_fraud": set(),
        "analytics": {"R"},
        "tenant_content": set(),
    },
}

# Section 2.4 Actions requiring two-person approval
TWO_PERSON_APPROVAL_ACTIONS = {
    "tenant.permanent_delete",
    "tenant.hard_suspend_purge",
    "credential.rotate_provider_key",
    "break_glass.grant",
    "keys.global_emergency_revoke",
    "audit.modify_retention",
    "staff.grant_or_change_owner",
}


def get_role_permissions_summary(role: str) -> Dict[str, list[str]]:
    matrix = ROLE_MATRIX.get(role, {})
    return {mod: sorted(perms) for mod, perms in matrix.items()}


def has_permission(role: str, module: str, required: str | Iterable[str]) -> bool:
    perms = ROLE_MATRIX.get(role, {}).get(module, set())
    if isinstance(required, str):
        req_set = {required}
    else:
        req_set = set(required)
    # Full R covers R_USAGE_ONLY and R_TENANT_USERS; full W covers scoped W_* tokens
    expanded = set(perms)
    if "R" in perms:
        expanded.update({"R_USAGE_ONLY", "R_TENANT_USERS"})
    if "W" in perms:
        expanded.update({"W_LIMITED", "W_SUPPORT_USER", "W_SUPPORT_KB", "W_EMERGENCY_REVOKE"})
    return bool(expanded & req_set)
