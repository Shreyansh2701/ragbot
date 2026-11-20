"""
Authentication service.

Responsibilities:
  - Argon2id password hashing (via passlib)
  - JWT access-token and refresh-token creation / verification
  - FastAPI dependencies: get_current_user, get_current_user_from_widget_key
  - Refresh-token cookie helpers
  - Widget-key generation and verification
"""

import json
import logging
import os
import secrets
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import KnowledgeBase, RefreshToken, User, WidgetKey, _now
from config import settings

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
    Decode and validate a JWT.  Raises HTTPException 401 on any failure.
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
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except JWTError:
        raise credentials_exc

    if payload.get("type") != expected_type:
        raise credentials_exc
    if not payload.get("sub"):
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
        secure=settings.COOKIE_SECURE,   # False in dev, True in prod
        samesite="strict",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86_400,
        path="/auth/refresh",            # cookie only sent to refresh endpoint
    )


def clear_refresh_cookie(response) -> None:
    """Remove the refresh token cookie on logout."""
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/auth/refresh",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="strict",
    )


# ---------------------------------------------------------------------------
# Widget key generation
# ---------------------------------------------------------------------------

_WIDGET_KEY_PREFIX = "wk_"
_KEY_PREFIX_LEN = 8   # chars after "wk_" stored plain for UI identification


def generate_widget_key() -> Tuple[str, str, str]:
    """
    Generate a new widget key.
    Returns:
        (raw_key, key_prefix, hashed_key)
        raw_key    – shown ONCE to the user, never stored plain
        key_prefix – first _KEY_PREFIX_LEN chars of the random part (stored plain)
        hashed_key – Argon2id hash of raw_key (stored in DB)
    """
    random_part = secrets.token_urlsafe(32)
    raw_key = _WIDGET_KEY_PREFIX + random_part
    key_prefix = random_part[:_KEY_PREFIX_LEN]
    hashed_key = _pwd_ctx.hash(raw_key)
    return raw_key, key_prefix, hashed_key


def verify_widget_key(raw_key: str, hashed: str) -> bool:
    """Return True if raw_key matches hashed."""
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
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive.")
    return user


async def get_current_user_or_widget(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_widget_key: Optional[str] = Header(None, alias="X-Widget-Key"),
    # Legacy header — still accepted during deprecation window, widget keys only
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> Tuple[Optional[User], Optional[WidgetKey]]:
    """
    Dependency for POST /chat: accepts either a user Bearer token or a widget key.
    Returns (user, None) for authenticated users, or (None, widget_key) for widget keys.
    Raises 401 if neither is valid.
    """
    # --- User path ---
    bearer = _extract_bearer(authorization)
    if bearer:
        payload = decode_token(bearer, expected_type="access")
        user = db.query(User).filter_by(id=payload["sub"], is_active=True).first()
        if not user:
            raise HTTPException(status_code=401, detail="User not found or inactive.")
        return user, None

    # --- Widget key path (X-Widget-Key or legacy X-API-Key) ---
    raw_key = x_widget_key or x_api_key
    if raw_key:
        wk = _resolve_widget_key(raw_key, request, db)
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
    if not (val.startswith("http://") or val.startswith("https://")):
        val = "https://" + val
    parsed = urlparse(val)
    if not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}"


def _resolve_widget_key(raw_key: str, request: Request, db: Session) -> WidgetKey:
    """
    Validate a raw widget key:
    1. Extract prefix.
    2. Load candidate rows by prefix.
    3. Verify Argon2id hash.
    4. Check not revoked.
    5. Check allowed_origins against request Origin (or Referer fallback).
    """
    if raw_key.startswith(_WIDGET_KEY_PREFIX):
        prefix = raw_key[len(_WIDGET_KEY_PREFIX):][:_KEY_PREFIX_LEN]
    else:
        prefix = raw_key[:_KEY_PREFIX_LEN]

    candidates = (
        db.query(WidgetKey)
        .filter(WidgetKey.key_prefix == prefix, WidgetKey.revoked_at.is_(None))
        .all()
    )
    matched: Optional[WidgetKey] = None
    for candidate in candidates:
        if verify_widget_key(raw_key, candidate.hashed_key):
            matched = candidate
            break

    if not matched:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked widget key.")

    # Enforce origin restriction
    origins = matched.get_allowed_origins()
    if origins is not None:
        raw_origin = request.headers.get("origin", "").strip()
        if not raw_origin:
            # Fallback to Referer header if Origin header was omitted
            referer = request.headers.get("referer", "").strip()
            if referer:
                raw_origin = normalize_origin(referer)

        req_origin = normalize_origin(raw_origin)
        normalized_allowed = {normalize_origin(o) for o in origins if o}

        if req_origin not in normalized_allowed:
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

    return matched

