"""
Authentication service.

Responsibilities:
  - Argon2id password hashing (via passlib)
  - JWT access-token and refresh-token creation / verification
  - FastAPI dependencies: get_current_user, get_current_user_or_widget
  - Refresh-token cookie helpers
  - Environment-prefixed widget-key generation (wk_test_ / wk_live_),
    origin verification, scope checking, expiry/grace/rate-limit enforcement
"""

import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, Optional, Tuple
from urllib.parse import urlparse

from fastapi import Depends, Header, HTTPException, Request, status
from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import KnowledgeBase, User, WidgetKey, _now
from app.db.session import get_db
from app.services.admin_controls import check_blocklists, check_maintenance_mode, check_tenant_access

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

_pwd_ctx = CryptContext(schemes=["argon2"], deprecated="auto")


def hash_password(plain: str) -> str:
    """Return an Argon2id hash of *plain*."""
    return _pwd_ctx.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if *plain* matches *hashed*."""
    return _pwd_ctx.verify(plain, hashed)


def hash_reset_token(raw_token: str) -> str:
    """SHA-256 hash a raw password reset token so plaintext tokens are never stored."""
    return hashlib.sha256((raw_token or "").strip().encode("utf-8")).hexdigest()


def mask_email(email: str) -> str:
    """Mask an email address for unauthenticated reset-token previews (e.g. a***@example.com)."""
    clean = (email or "").strip()
    if "@" not in clean:
        return "***"
    local, domain = clean.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = local[0] + "*"
    else:
        masked_local = local[0] + ("*" * min(4, len(local) - 2)) + local[-1]
    return f"{masked_local}@{domain}"


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------

_ALGORITHM = settings.JWT_ALGORITHM


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(user_id: str) -> str:
    """Create a short-lived access JWT."""
    exp = _utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": user_id, "type": "access", "exp": exp}
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=_ALGORITHM)


def create_refresh_jwt(user_id: str, jti: str) -> str:
    """Create a long-lived refresh JWT. The *jti* is stored in the DB for revocation."""
    exp = _utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {"sub": user_id, "type": "refresh", "jti": jti, "exp": exp}
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=_ALGORITHM)


def decode_token(token: str, *, expected_type: str) -> dict:
    """
    Decode and validate a JWT. Raises HTTPException 401 on any failure.
    *expected_type* must be "access" or "refresh".
    """
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[_ALGORITHM])
    except ExpiredSignatureError:
        logger.warning("JWT rejected: expired %s token", expected_type)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except JWTError:
        logger.warning("JWT rejected: invalid %s token", expected_type)
        raise credentials_exc

    if payload.get("type") != expected_type:
        logger.warning("JWT rejected: unexpected token type for %s", expected_type)
        raise credentials_exc
    if not payload.get("sub"):
        logger.warning("JWT rejected: missing subject in %s token", expected_type)
        raise credentials_exc
    return payload


# ---------------------------------------------------------------------------
# Refresh-token cookie helpers
# ---------------------------------------------------------------------------

REFRESH_COOKIE_NAME = "gcb_refresh"


def set_refresh_cookie(response, token: str) -> None:
    """Attach the refresh token as a hardened HttpOnly cookie."""
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="strict",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86_400,
        path="/auth/refresh",
    )


def clear_refresh_cookie(response) -> None:
    """Remove the refresh token cookie on logout."""
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/auth/refresh",
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="strict",
    )


# ---------------------------------------------------------------------------
# Widget key generation & per-key rate limiting
# ---------------------------------------------------------------------------

_LEGACY_PREFIX = "wk_"
_LEGACY_RAND_PREFIX_LEN = 8
_ENV_PREFIX_MAP = {"test": "wk_test_", "live": "wk_live_"}
_ENV_RAND_PREFIX_LEN = 8  # "wk_test_" (8) + 8 = 16 chars stored as key_prefix

_rate_lock = threading.Lock()
_key_request_windows: Dict[str, Deque[float]] = defaultdict(deque)
_MAX_RATE_LIMIT_KEYS = 2000
_redis_rpm_backoff_until = 0.0
_WIDGET_KEY_SHA256_PREFIX = "sha256:"


def _prune_rate_windows_locked(cutoff: float) -> None:
    """Drop expired timestamps and empty key entries so memory stays bounded."""
    stale_keys = []
    for k, dq in _key_request_windows.items():
        while dq and dq[0] < cutoff:
            dq.popleft()
        if not dq:
            stale_keys.append(k)
    for k in stale_keys:
        del _key_request_windows[k]


def _check_widget_key_rpm_redis(key_id: str, limit: int) -> Optional[bool]:
    """Check per-key RPM via Redis (shared across workers). Returns None if Redis unavailable."""
    global _redis_rpm_backoff_until
    if time.monotonic() < _redis_rpm_backoff_until:
        return None
    try:
        from app.services.cache import _get_client

        bucket = int(time.time()) // 60
        rkey = f"wkrpm:{key_id}:{bucket}"
        client = _get_client()
        pipe = client.pipeline(transaction=True)
        pipe.incr(rkey)
        pipe.expire(rkey, 65)
        count = int(pipe.execute()[0])
        return count <= limit
    except Exception:
        _redis_rpm_backoff_until = time.monotonic() + 30.0
        return None


def _check_widget_key_rate_limit(wk: WidgetKey, db: Session) -> None:
    """Enforce per-key RPM (Redis-backed when available, bounded in-memory fallback)."""
    limit = max(1, int(wk.rate_limit or 60))

    redis_allowed = _check_widget_key_rpm_redis(wk.id, limit)
    if redis_allowed is False:
        logger.warning(
            "Widget key RPM rate limit exceeded (%d/min): key_id=%s prefix=%s",
            limit,
            wk.id,
            wk.key_prefix,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Widget key rate limit exceeded ({limit}/min).",
        )
    if redis_allowed is True:
        return

    now_ts = time.monotonic()
    cutoff = now_ts - 60.0

    with _rate_lock:
        if len(_key_request_windows) > _MAX_RATE_LIMIT_KEYS:
            _prune_rate_windows_locked(cutoff)
        dq = _key_request_windows[wk.id]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if not dq and len(_key_request_windows) > _MAX_RATE_LIMIT_KEYS:
            del _key_request_windows[wk.id]
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limiter busy; please retry.",
            )
        if len(dq) >= limit:
            logger.warning(
                "Widget key RPM rate limit exceeded (%d/min): key_id=%s prefix=%s",
                limit,
                wk.id,
                wk.key_prefix,
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Widget key rate limit exceeded ({limit}/min).",
            )
        dq.append(now_ts)


def _hash_widget_key(raw_key: str) -> str:
    """Fast SHA-256 digest for high-entropy random widget keys."""
    return _WIDGET_KEY_SHA256_PREFIX + hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_widget_key(environment: str = "test") -> Tuple[str, str, str]:
    """
    Generate a new environment-prefixed widget key.
    Returns:
        (raw_key, key_prefix, hashed_key)
        raw_key    – shown ONCE to the user, never stored plain
        key_prefix – e.g. 'wk_test_AbCd1234' (stored plain for UI & lookup)
        hashed_key – SHA-256 hash of raw_key (stored in DB; high-entropy token)
    """
    env = "live" if environment == "live" else "test"
    env_prefix = _ENV_PREFIX_MAP[env]
    random_part = secrets.token_urlsafe(32)
    raw_key = env_prefix + random_part
    key_prefix = raw_key[: len(env_prefix) + _ENV_RAND_PREFIX_LEN]
    hashed_key = _hash_widget_key(raw_key)
    return raw_key, key_prefix, hashed_key


def verify_widget_key(raw_key: str, hashed: str) -> bool:
    """Verify widget key using constant-time SHA-256 (with Argon2id fallback for legacy keys)."""
    if not raw_key or not hashed:
        return False
    digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    if hashed.startswith(_WIDGET_KEY_SHA256_PREFIX):
        return hmac.compare_digest(hashed[len(_WIDGET_KEY_SHA256_PREFIX):], digest)
    if len(hashed) == 64 and all(c in "0123456789abcdefABCDEF" for c in hashed):
        return hmac.compare_digest(hashed.lower(), digest)
    return _pwd_ctx.verify(raw_key, hashed)


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------

def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:]
    return None


async def get_current_user(
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> User:
    """
    Dependency: resolves the current authenticated user from the Bearer token.
    Raises HTTP 401 if missing, invalid, or user is inactive.
    """
    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide 'Authorization: Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(token, expected_type="access")
    user = db.query(User).filter_by(id=payload["sub"], is_active=True).first()
    if not user:
        logger.warning("Access denied: user not found or inactive (sub=%s)", payload.get("sub"))
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive.")
    if user.workspace_owner_id:
        owner = db.query(User).filter_by(id=user.workspace_owner_id, is_active=True).first()
        if not owner:
            logger.warning("Access denied: workspace owner inactive for user_id=%s", user.id)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Workspace owner is inactive.",
            )
    check_tenant_access(db, user.get_workspace_owner_id(), allow_soft_suspended=True)
    return user


async def get_current_user_or_widget(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_widget_key: Optional[str] = Header(None, alias="X-Widget-Key"),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> Tuple[Optional[User], Optional[WidgetKey]]:
    """
    Dependency for POST /chat: accepts either a user Bearer token or a widget key.
    Returns (user, None) for authenticated users, or (None, widget_key) for widget keys.
    Raises 401 if neither is valid.
    """
    bearer = _extract_bearer(authorization)
    if bearer:
        payload = decode_token(bearer, expected_type="access")
        user = db.query(User).filter_by(id=payload["sub"], is_active=True).first()
        if not user:
            logger.warning("Chat access denied: user not found or inactive (sub=%s)", payload.get("sub"))
            raise HTTPException(status_code=401, detail="User not found or inactive.")
        if user.workspace_owner_id:
            owner = db.query(User).filter_by(id=user.workspace_owner_id, is_active=True).first()
            if not owner:
                logger.warning("Chat access denied: workspace owner inactive for user_id=%s", user.id)
                raise HTTPException(status_code=401, detail="Workspace owner is inactive.")
        check_tenant_access(db, user.get_workspace_owner_id(), allow_soft_suspended=False)
        return user, None

    raw_key = x_widget_key or x_api_key
    if raw_key:
        wk = resolve_widget_key(raw_key, request, db)
        return None, wk

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Provide 'Authorization: Bearer <token>' or 'X-Widget-Key: <key>'.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def normalize_origin(val: str) -> str:
    """Normalize origin string to scheme://host[:port] in lowercase without trailing slash."""
    if not val:
        return ""
    val = val.strip().lower()
    if any(ch.isspace() for ch in val):
        return ""
    if "://" in val:
        if not (val.startswith("http://") or val.startswith("https://")):
            return ""
    else:
        val = "https://" + val
    parsed = urlparse(val)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or "*" in parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}"


def verify_widget_key_origin(matched: WidgetKey, request: Request) -> None:
    """Enforce allowed_origins restriction on a widget key if configured."""
    origins = matched.get_allowed_origins()
    if origins is None or len(origins) == 0:
        return

    raw_origin = request.headers.get("origin", "").strip()
    if not raw_origin:
        referer = request.headers.get("referer", "").strip()
        if referer:
            raw_origin = normalize_origin(referer)

    req_origin = normalize_origin(raw_origin)
    normalized_allowed = {normalize_origin(o) for o in origins if o}

    if not req_origin or req_origin not in normalized_allowed:
        logger.warning(
            "Widget key rejected: origin '%s' (raw: '%s') not in allowed origins %s",
            req_origin,
            raw_origin,
            normalized_allowed,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Widget key not authorised for origin '{raw_origin or 'unknown'}'.",
        )


def _extract_lookup_prefixes(raw_key: str) -> list[str]:
    prefixes = []
    if raw_key.startswith("wk_test_") or raw_key.startswith("wk_live_"):
        prefixes.append(raw_key[: 8 + _ENV_RAND_PREFIX_LEN])
    elif raw_key.startswith(_LEGACY_PREFIX):
        prefixes.append(raw_key[len(_LEGACY_PREFIX):][:_LEGACY_RAND_PREFIX_LEN])
        prefixes.append(raw_key[: len(_LEGACY_PREFIX) + _LEGACY_RAND_PREFIX_LEN])
    else:
        prefixes.append(raw_key[:_LEGACY_RAND_PREFIX_LEN])
    return list(dict.fromkeys(p for p in prefixes if p))


def resolve_widget_key(
    raw_key: str,
    request: Request,
    db: Session,
    *,
    required_scope: str = "query:read",
    enforce_rate_limit: bool = True,
) -> WidgetKey:
    """
    Validate a raw widget key:
    1. Lookup by key_prefix.
    2. Verify Argon2id hash.
    3. Check not revoked, not expired, and within grace period if rotated.
    4. Check required scope.
    5. Check allowed_origins against request Origin (or Referer fallback).
    6. Enforce per-key rate limit and monthly cap, update last_used_at.
    """
    prefixes = _extract_lookup_prefixes(raw_key)
    candidates = (
        db.query(WidgetKey)
        .filter(WidgetKey.key_prefix.in_(prefixes), WidgetKey.revoked_at.is_(None))
        .all()
        if prefixes
        else []
    )
    matched: Optional[WidgetKey] = None
    for candidate in candidates:
        if verify_widget_key(raw_key, candidate.hashed_key):
            matched = candidate
            break

    if not matched or not matched.is_active:
        logger.warning("Rejected invalid or revoked widget key (prefixes=%s)", prefixes)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked widget key.")

    owner = (
        db.query(User)
        .join(KnowledgeBase, KnowledgeBase.owner_id == User.id)
        .filter(KnowledgeBase.id == matched.kb_id)
        .first()
    )
    if not owner or not owner.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is suspended.")

    tenant = check_tenant_access(db, owner.id, allow_soft_suspended=False)
    check_maintenance_mode(
        db,
        is_write=False,
        region=tenant.get("region") if tenant else None,
    )

    from app.api.dependencies import get_client_ip

    req_origin = request.headers.get("origin", "").strip() or request.headers.get("referer", "").strip()
    client_ip = get_client_ip(request)
    check_blocklists(db, ip=client_ip, widget_origin=req_origin or None)

    scopes = matched.get_scopes()
    if required_scope and required_scope not in scopes:
        logger.warning("Widget key %s lacks required scope %s", matched.id, required_scope)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Widget key lacks required scope.")

    verify_widget_key_origin(matched, request)

    if enforce_rate_limit:
        _check_widget_key_rate_limit(matched, db)
        now = _now()
        try:
            if matched.monthly_query_cap is not None:
                res = db.execute(
                    update(WidgetKey)
                    .where(
                        WidgetKey.id == matched.id,
                        WidgetKey.monthly_queries_used < matched.monthly_query_cap,
                    )
                    .values(
                        monthly_queries_used=WidgetKey.monthly_queries_used + 1,
                        last_used_at=now,
                    )
                )
                if res.rowcount == 0:
                    db.rollback()
                    logger.warning(
                        "Widget key monthly cap exceeded: key_id=%s prefix=%s",
                        matched.id,
                        matched.key_prefix,
                    )
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Widget key monthly query cap exceeded.",
                    )
            else:
                db.execute(
                    update(WidgetKey)
                    .where(WidgetKey.id == matched.id)
                    .values(
                        monthly_queries_used=WidgetKey.monthly_queries_used + 1,
                        last_used_at=now,
                    )
                )
            db.commit()
        except HTTPException:
            raise
        except Exception as exc:
            db.rollback()
            logger.error("Failed to enforce widget key monthly quota for key_id=%s: %s", matched.id, exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Quota verification temporarily unavailable. Please retry.",
            )

    return matched
