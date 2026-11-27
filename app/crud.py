"""
CRUD helpers — database queries isolated from API layer.
All multi-tenant isolation logic flows through here.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.models import AuditLog, KnowledgeBase, RefreshToken, User, WidgetKey, _now

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter_by(email=email.lower().strip()).first()


def get_user_by_id(db: Session, user_id: str) -> Optional[User]:
    return db.query(User).filter_by(id=user_id, is_active=True).first()


def create_user(db: Session, email: str, plain_password: str) -> User:
    """Create a new user. Raises ValueError if e-mail already exists."""
    if get_user_by_email(db, email):
        raise ValueError("An account with this email already exists.")
    user = User(email=email.lower().strip(), hashed_pw=hash_password(plain_password))
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise ValueError("An account with this email already exists.")
    return user


# ---------------------------------------------------------------------------
# Refresh tokens
# ---------------------------------------------------------------------------

def create_refresh_token_row(db: Session, jti: str, user_id: str) -> RefreshToken:
    from datetime import timedelta
    from config import settings
    rt = RefreshToken(
        jti=jti,
        user_id=user_id,
        expires_at=_now() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(rt)
    db.commit()
    return rt


def revoke_refresh_token(db: Session, jti: str) -> None:
    rt = db.query(RefreshToken).filter_by(jti=jti).first()
    if rt:
        rt.revoked_at = _now()
        db.commit()


def get_valid_refresh_token(db: Session, jti: str) -> Optional[RefreshToken]:
    rt = db.query(RefreshToken).filter_by(jti=jti).first()
    if rt and rt.is_valid:
        return rt
    return None


def revoke_all_user_refresh_tokens(db: Session, user_id: str) -> None:
    """Used on logout or credential change."""
    now = _now()
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
    ).update({"revoked_at": now})
    db.commit()


# ---------------------------------------------------------------------------
# Knowledge Bases
# ---------------------------------------------------------------------------

def list_kbs_for_user(db: Session, owner_id: str) -> List[KnowledgeBase]:
    """Return only this user's KBs — never a global Qdrant list."""
    return (
        db.query(KnowledgeBase)
        .filter_by(owner_id=owner_id)
        .order_by(KnowledgeBase.created_at)
        .all()
    )


def get_owned_kb(db: Session, kb_id: str, owner_id: str) -> Optional[KnowledgeBase]:
    """
    Return the KB only if it belongs to *owner_id*.
    Returns None (caller should raise 404) if it doesn't exist or is owned by someone else.
    We never return 403 — that would reveal the resource exists.
    """
    return db.query(KnowledgeBase).filter_by(id=kb_id, owner_id=owner_id).first()


def get_kb_by_id(db: Session, kb_id: str) -> Optional[KnowledgeBase]:
    """Unconditional lookup — used internally (widget key path, etc.)."""
    return db.query(KnowledgeBase).filter_by(id=kb_id).first()


def create_kb(db: Session, owner_id: str, display_name: str) -> KnowledgeBase:
    """
    Create a new KB row. Generates an internal Qdrant collection name: kb_<uuid>.
    Raises ValueError on duplicate name for this owner.
    """
    import uuid as _uuid_mod
    kb_uuid = str(_uuid_mod.uuid4())
    qdrant_col = f"kb_{kb_uuid.replace('-', '')}"

    kb = KnowledgeBase(
        id=kb_uuid,
        owner_id=owner_id,
        display_name=display_name.strip(),
        qdrant_col=qdrant_col,
    )
    db.add(kb)
    try:
        db.commit()
        db.refresh(kb)
    except IntegrityError:
        db.rollback()
        raise ValueError(f"A knowledge base named '{display_name}' already exists.")
    return kb


def delete_kb(db: Session, kb: KnowledgeBase) -> None:
    """Delete the KB ownership row and associated audit logs. Qdrant collection deletion is done separately."""
    # Delete audit log entries for this KB (they reference kb_id but have no FK cascade)
    db.query(AuditLog).filter(AuditLog.kb_id == kb.id).delete(synchronize_session=False)
    db.delete(kb)
    db.commit()


def count_kbs_for_user(db: Session, owner_id: str) -> int:
    return db.query(KnowledgeBase).filter_by(owner_id=owner_id).count()


# ---------------------------------------------------------------------------
# Widget Keys
# ---------------------------------------------------------------------------

def create_widget_key(
    db: Session,
    kb_id: str,
    key_prefix: str,
    hashed_key: str,
    label: Optional[str] = None,
    allowed_origins: Optional[List[str]] = None,
) -> WidgetKey:
    from app.auth import normalize_origin
    clean_origins = [normalize_origin(o) for o in allowed_origins if o and normalize_origin(o)] if allowed_origins else None
    wk = WidgetKey(
        kb_id=kb_id,
        label=label,
        hashed_key=hashed_key,
        key_prefix=key_prefix,
        allowed_origins=json.dumps(clean_origins) if clean_origins else None,
    )
    db.add(wk)
    db.commit()
    db.refresh(wk)
    return wk


def list_widget_keys_for_kb(db: Session, kb_id: str) -> List[WidgetKey]:
    return (
        db.query(WidgetKey)
        .filter_by(kb_id=kb_id)
        .order_by(WidgetKey.created_at)
        .all()
    )


def revoke_widget_key(db: Session, key_id: str, kb_id: str) -> Optional[WidgetKey]:
    """Revoke a widget key. Returns the row or None if not found."""
    wk = db.query(WidgetKey).filter_by(id=key_id, kb_id=kb_id).first()
    if wk:
        wk.revoked_at = _now()
        db.commit()
    return wk


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

def write_audit(
    db: Session,
    action: str,
    *,
    user_id: Optional[str] = None,
    widget_key_id: Optional[str] = None,
    kb_id: Optional[str] = None,
    ip_addr: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Append an audit record.
    Rules:
      - extra must NOT contain document content or secret values.
      - extra is serialised to JSON string.
    """
    log = AuditLog(
        user_id=user_id,
        widget_key_id=widget_key_id,
        action=action,
        kb_id=kb_id,
        ip_addr=ip_addr,
        extra=json.dumps(extra) if extra else None,
    )
    db.add(log)
    try:
        db.commit()
    except Exception as exc:
        logger.error("Audit log write failed: %s", exc)
        db.rollback()


def delete_file_audit_logs(db: Session, kb_id: str, filename: str) -> int:
    """
    Delete audit log entries for an uploaded file in a knowledge base.
    Returns the count of deleted rows.
    """
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.kb_id == kb_id, AuditLog.action == "UPLOAD")
        .all()
    )
    deleted_count = 0
    for log in logs:
        if log.extra:
            try:
                data = json.loads(log.extra)
                if data.get("filename") == filename:
                    db.delete(log)
                    deleted_count += 1
            except Exception:
                pass
    if deleted_count > 0:
        db.commit()
    return deleted_count

