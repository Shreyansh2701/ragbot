"""
CRUD helpers — database queries isolated from API layer.
All multi-tenant isolation logic flows through here.
"""

import json
import logging
import secrets
import uuid as _uuid_mod
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password, hash_reset_token, normalize_origin
from app.db.models import (
    DEFAULT_ONBOARDING_PROGRESS,
    AuditLog,
    ChatFeedback,
    ChatTrace,
    DocumentRecord,
    KnowledgeBase,
    PasswordResetToken,
    RefreshToken,
    User,
    UserRole,
    WidgetKey,
    WorkspaceInvite,
    _now,
)

logger = logging.getLogger(__name__)

INDEXING_STAGES = {"queued", "uploading", "parsing", "chunking", "embedding"}
FAILED_STAGES = {"failed", "quarantined"}
DELETING_STAGES = {"deleting", "purged"}


# ---------------------------------------------------------------------------
# Users & Workspace
# ---------------------------------------------------------------------------

def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter_by(email=email.lower().strip()).first()


def get_user_by_id(db: Session, user_id: str) -> Optional[User]:
    return db.query(User).filter_by(id=user_id, is_active=True).first()


def create_user(
    db: Session,
    email: str,
    plain_password: str,
    workspace_name: Optional[str] = None,
    *,
    workspace_owner_id: Optional[str] = None,
    role: UserRole = UserRole.OWNER,
) -> User:
    """Create a new user. Raises ValueError if e-mail already exists."""
    clean_email = email.lower().strip()
    if get_user_by_email(db, clean_email):
        raise ValueError("An account with this email already exists.")
    default_ws = workspace_name.strip() if workspace_name and workspace_name.strip() else f"{clean_email.split('@')[0]}'s Workspace"
    user = User(
        email=clean_email,
        hashed_pw=hash_password(plain_password),
        workspace_name=default_ws,
        workspace_owner_id=workspace_owner_id,
        role=role,
        onboarding_progress=json.dumps(DEFAULT_ONBOARDING_PROGRESS),
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise ValueError("An account with this email already exists.")
    return user


def get_workspace_owner(db: Session, user: User) -> User:
    """Return the root workspace owner User for *user* (self if *user* owns the workspace)."""
    if user.workspace_owner_id:
        owner = db.query(User).filter_by(id=user.workspace_owner_id, is_active=True).first()
        if owner:
            return owner
    return user


def list_workspace_members(db: Session, workspace_owner_id: str) -> List[User]:
    """Return the workspace owner plus all active members assigned to that workspace."""
    owner = db.query(User).filter_by(id=workspace_owner_id, is_active=True).first()
    members = (
        db.query(User)
        .filter(User.workspace_owner_id == workspace_owner_id, User.is_active.is_(True))
        .order_by(User.created_at.asc())
        .all()
    )
    out: List[User] = []
    if owner:
        out.append(owner)
    for m in members:
        if m.id != workspace_owner_id:
            out.append(m)
    return out


def get_workspace_member(db: Session, workspace_owner_id: str, member_id: str) -> Optional[User]:
    return (
        db.query(User)
        .filter(
            User.id == member_id,
            User.workspace_owner_id == workspace_owner_id,
            User.is_active.is_(True),
        )
        .first()
    )


def create_workspace_invite(
    db: Session,
    *,
    workspace_owner_id: str,
    email: str,
    role: UserRole,
    invited_by_id: str,
    expires_days: int = 7,
) -> WorkspaceInvite:
    clean_email = email.lower().strip()
    now = _now()
    # Revoke any previous pending invites for the same email in this workspace
    existing = (
        db.query(WorkspaceInvite)
        .filter(
            WorkspaceInvite.workspace_owner_id == workspace_owner_id,
            WorkspaceInvite.email == clean_email,
            WorkspaceInvite.accepted_at.is_(None),
            WorkspaceInvite.revoked_at.is_(None),
        )
        .all()
    )
    for inv in existing:
        inv.revoked_at = now

    invite = WorkspaceInvite(
        workspace_owner_id=workspace_owner_id,
        email=clean_email,
        role=role,
        token=secrets.token_urlsafe(32),
        invited_by_id=invited_by_id,
        expires_at=now + timedelta(days=expires_days),
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return invite


def list_workspace_invites(db: Session, workspace_owner_id: str) -> List[WorkspaceInvite]:
    now = _now()
    return (
        db.query(WorkspaceInvite)
        .filter(
            WorkspaceInvite.workspace_owner_id == workspace_owner_id,
            WorkspaceInvite.accepted_at.is_(None),
            WorkspaceInvite.revoked_at.is_(None),
            WorkspaceInvite.expires_at > now,
        )
        .order_by(WorkspaceInvite.created_at.desc())
        .all()
    )


def get_valid_workspace_invite(db: Session, token: str) -> Optional[WorkspaceInvite]:
    invite = db.query(WorkspaceInvite).filter(WorkspaceInvite.token == token.strip()).first()
    if invite and invite.is_pending:
        return invite
    return None


def get_workspace_invite_by_id(
    db: Session, invite_id: str, workspace_owner_id: str
) -> Optional[WorkspaceInvite]:
    return (
        db.query(WorkspaceInvite)
        .filter(
            WorkspaceInvite.id == invite_id,
            WorkspaceInvite.workspace_owner_id == workspace_owner_id,
        )
        .first()
    )


def update_workspace(
    db: Session,
    user: User,
    *,
    workspace_name: Optional[str] = None,
    onboarding_progress: Optional[Dict[str, bool]] = None,
) -> User:
    if workspace_name is not None and workspace_name.strip():
        user.workspace_name = workspace_name.strip()
    if onboarding_progress is not None:
        current = user.get_onboarding_progress()
        for key in DEFAULT_ONBOARDING_PROGRESS:
            if key in onboarding_progress:
                current[key] = bool(onboarding_progress[key])
        user.onboarding_progress = json.dumps(current)
    db.commit()
    db.refresh(user)
    return user


def mark_onboarding_step(db: Session, user_id: str, step: str, value: bool = True) -> None:
    if step not in DEFAULT_ONBOARDING_PROGRESS:
        return
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        return
    progress = user.get_onboarding_progress()
    if progress.get(step) == value:
        return
    progress[step] = value
    user.onboarding_progress = json.dumps(progress)
    db.commit()


# ---------------------------------------------------------------------------
# Refresh tokens
# ---------------------------------------------------------------------------

def create_refresh_token_row(db: Session, jti: str, user_id: str) -> RefreshToken:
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
# Password reset tokens
# ---------------------------------------------------------------------------

def create_password_reset_token(
    db: Session,
    *,
    user_id: str,
    requested_ip: Optional[str] = None,
    expires_minutes: int = 30,
) -> Tuple[PasswordResetToken, str]:
    """Revoke prior pending reset tokens for *user_id* and store a hashed new one."""
    now = _now()
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user_id,
        PasswordResetToken.used_at.is_(None),
        PasswordResetToken.revoked_at.is_(None),
    ).update({"revoked_at": now})

    raw_token = secrets.token_urlsafe(32)
    row = PasswordResetToken(
        user_id=user_id,
        token_hash=hash_reset_token(raw_token),
        expires_at=now + timedelta(minutes=expires_minutes),
        requested_ip=requested_ip,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, raw_token


def get_valid_password_reset_token(db: Session, raw_token: str) -> Optional[PasswordResetToken]:
    token_hash = hash_reset_token(raw_token)
    row = db.query(PasswordResetToken).filter_by(token_hash=token_hash).first()
    if row and row.is_valid:
        return row
    return None


def complete_password_reset(
    db: Session,
    *,
    reset_row: PasswordResetToken,
    user: User,
    new_hashed_pw: str,
) -> None:
    """Atomically update password, consume reset token, revoke other reset tokens & sessions."""
    now = _now()
    user.hashed_pw = new_hashed_pw
    reset_row.used_at = now
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.id != reset_row.id,
        PasswordResetToken.used_at.is_(None),
        PasswordResetToken.revoked_at.is_(None),
    ).update({"revoked_at": now})
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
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


def create_kb(
    db: Session,
    owner_id: str,
    display_name: str,
    environment: str = "test",
    pipeline_settings: Optional[Dict[str, Any]] = None,
) -> KnowledgeBase:
    """
    Create a new KB row. Generates an internal Qdrant collection name: kb_<uuid>.
    Raises ValueError on duplicate name+environment for this owner.
    """
    kb_uuid = str(_uuid_mod.uuid4())
    qdrant_col = f"kb_{kb_uuid.replace('-', '')}"
    env = "live" if environment == "live" else "test"

    kb = KnowledgeBase(
        id=kb_uuid,
        owner_id=owner_id,
        display_name=display_name.strip(),
        environment=env,
        qdrant_col=qdrant_col,
        pipeline_settings=json.dumps(pipeline_settings) if pipeline_settings else None,
        max_documents=settings.QUOTA_DEFAULT_MAX_DOCS_PER_KB,
    )
    db.add(kb)
    try:
        db.commit()
        db.refresh(kb)
    except IntegrityError:
        db.rollback()
        raise ValueError(f"A {env} knowledge base named '{display_name}' already exists.")
    return kb


def update_kb(
    db: Session,
    kb: KnowledgeBase,
    *,
    display_name: Optional[str] = None,
    pipeline_settings: Optional[Dict[str, Any]] = None,
) -> KnowledgeBase:
    if display_name is not None:
        kb.display_name = display_name.strip()
    if pipeline_settings is not None:
        merged = {**kb.get_pipeline_settings(), **pipeline_settings}
        kb.pipeline_settings = json.dumps(merged)
    kb.updated_at = _now()
    try:
        db.commit()
        db.refresh(kb)
    except IntegrityError:
        db.rollback()
        raise ValueError(f"A {kb.environment} knowledge base named '{kb.display_name}' already exists.")
    return kb


def delete_kb(db: Session, kb: KnowledgeBase) -> None:
    """Delete the KB ownership row while preserving AuditLog history."""
    db.delete(kb)
    db.commit()


def compute_kb_metrics_from_docs(
    docs: List[DocumentRecord],
    qdrant_vectors_count: int = 0,
) -> Dict[str, Any]:
    """Compute canonical KB state and counts from preloaded DocumentRecord rows."""
    active_docs = [d for d in docs if d.stage != "deleting"]
    indexed_docs = [d for d in active_docs if d.stage == "indexed"]
    indexing_docs = [d for d in active_docs if d.stage in INDEXING_STAGES]
    failed_docs = [d for d in active_docs if d.stage in FAILED_STAGES]

    doc_count = len(active_docs)
    quota_doc_count = sum(1 for d in active_docs if not d.is_sample)
    indexed_count = len(indexed_docs)
    indexing_count = len(indexing_docs)
    failed_count = len(failed_docs)
    chunk_count = sum(d.chunks_count or 0 for d in indexed_docs)

    if qdrant_vectors_count > chunk_count:
        chunk_count = qdrant_vectors_count

    if doc_count == 0 and qdrant_vectors_count > 0:
        # Legacy collection populated via CLI without DocumentRecord rows
        state = "ready"
        doc_count = 1
        indexed_count = 1
    elif doc_count == 0:
        state = "empty"
    elif indexing_count > 0:
        state = "indexing"
    elif failed_count > 0 and indexed_count == 0:
        state = "failed"
    elif failed_count > 0 and indexed_count > 0:
        state = "degraded"
    elif indexed_count > 0:
        state = "ready"
    else:
        state = "empty"

    return {
        "state": state,
        "document_count": doc_count,
        "quota_document_count": quota_doc_count,
        "indexed_document_count": indexed_count,
        "indexing_document_count": indexing_count,
        "failed_document_count": failed_count,
        "chunk_count": chunk_count,
        "vectors_count": max(chunk_count, qdrant_vectors_count),
    }


def compute_kb_metrics(
    db: Session,
    kb: KnowledgeBase,
    qdrant_vectors_count: int = 0,
) -> Dict[str, Any]:
    """
    Compute canonical KB state and counts from DocumentRecord rows (plus legacy fallback
    when vectors exist in Qdrant without DocumentRecord rows).
    """
    docs = (
        db.query(DocumentRecord)
        .filter(DocumentRecord.kb_id == kb.id, DocumentRecord.stage != "purged")
        .all()
    )
    return compute_kb_metrics_from_docs(docs, qdrant_vectors_count=qdrant_vectors_count)


def list_documents_for_kbs(db: Session, kb_ids: List[str]) -> Dict[str, List[DocumentRecord]]:
    """Fetch all non-purged DocumentRecord rows for a batch of KBs in a single query."""
    if not kb_ids:
        return {}
    rows = (
        db.query(DocumentRecord)
        .filter(DocumentRecord.kb_id.in_(kb_ids), DocumentRecord.stage != "purged")
        .all()
    )
    grouped: Dict[str, List[DocumentRecord]] = {kid: [] for kid in kb_ids}
    for row in rows:
        grouped.setdefault(row.kb_id, []).append(row)
    return grouped


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


def get_owned_document(db: Session, doc_id: str, owner_id: str) -> Optional[DocumentRecord]:
    return (
        db.query(DocumentRecord)
        .filter(DocumentRecord.id == doc_id, DocumentRecord.owner_id == owner_id, DocumentRecord.stage != "purged")
        .first()
    )


def get_owned_document_by_filename(
    db: Session, kb_id: str, owner_id: str, filename: str
) -> Optional[DocumentRecord]:
    return (
        db.query(DocumentRecord)
        .filter(
            DocumentRecord.kb_id == kb_id,
            DocumentRecord.owner_id == owner_id,
            DocumentRecord.filename == filename,
            DocumentRecord.stage != "purged",
        )
        .order_by(DocumentRecord.created_at.desc())
        .first()
    )


def list_documents_for_kb(db: Session, kb_id: str, owner_id: str) -> List[DocumentRecord]:
    return (
        db.query(DocumentRecord)
        .filter(
            DocumentRecord.kb_id == kb_id,
            DocumentRecord.owner_id == owner_id,
            DocumentRecord.stage != "purged",
        )
        .order_by(DocumentRecord.created_at.desc())
        .all()
    )


def count_quota_documents_for_kb(db: Session, kb_id: str) -> int:
    """Count non-sample, active (non-purged, non-deleting) documents in a KB."""
    return (
        db.query(DocumentRecord)
        .filter(
            DocumentRecord.kb_id == kb_id,
            DocumentRecord.is_sample.is_(False),
            DocumentRecord.stage.notin_(("purged", "deleting")),
        )
        .count()
    )


def update_document_stage(
    db: Session,
    doc_id: str,
    stage: str,
    *,
    progress: Optional[int] = None,
    chunks_count: Optional[int] = None,
    error_code: Optional[str] = None,
    error_message: Optional[str] = None,
    clear_storage_path: bool = False,
) -> Optional[DocumentRecord]:
    doc = db.query(DocumentRecord).filter_by(id=doc_id).first()
    if not doc:
        return None
    doc.stage = stage
    if progress is not None:
        doc.progress = progress
    if chunks_count is not None:
        doc.chunks_count = chunks_count
    doc.error_code = error_code
    doc.error_message = error_message
    if clear_storage_path:
        doc.storage_path = None
    doc.updated_at = _now()
    db.commit()
    db.refresh(doc)
    return doc


def get_deleting_filenames(db: Session, kb_id: str) -> List[str]:
    """Return filenames being deleted, or purged without a re-uploaded indexed copy."""
    rows = (
        db.query(DocumentRecord.filename, DocumentRecord.stage)
        .filter(
            DocumentRecord.kb_id == kb_id,
            DocumentRecord.stage.in_(DELETING_STAGES | {"indexed"}),
        )
        .all()
    )
    indexed = {fn for fn, st in rows if st == "indexed"}
    deleting = {fn for fn, st in rows if st == "deleting"}
    purged_only = {fn for fn, st in rows if st == "purged" and fn not in indexed}
    return sorted(deleting | purged_only)


# ---------------------------------------------------------------------------
# Widget Keys
# ---------------------------------------------------------------------------

def _clean_origins(allowed_origins: Optional[List[str]]) -> Optional[List[str]]:
    if not allowed_origins:
        return None
    cleaned = [normalize_origin(o) for o in allowed_origins if o and normalize_origin(o)]
    return cleaned if cleaned else None


def create_widget_key(
    db: Session,
    kb_id: str,
    key_prefix: str,
    hashed_key: str,
    *,
    environment: str = "test",
    label: Optional[str] = None,
    allowed_origins: Optional[List[str]] = None,
    scopes: Optional[List[str]] = None,
    rate_limit: int = 60,
    monthly_query_cap: Optional[int] = None,
    expires_at: Optional[datetime] = None,
) -> WidgetKey:
    clean_origins = _clean_origins(allowed_origins)
    clean_scopes = [s for s in (scopes or ["query:read"]) if s] or ["query:read"]
    wk = WidgetKey(
        kb_id=kb_id,
        environment="live" if environment == "live" else "test",
        label=label,
        hashed_key=hashed_key,
        key_prefix=key_prefix,
        scopes=json.dumps(clean_scopes),
        allowed_origins=json.dumps(clean_origins) if clean_origins else None,
        rate_limit=rate_limit,
        monthly_query_cap=monthly_query_cap,
        expires_at=expires_at,
    )
    db.add(wk)
    db.commit()
    db.refresh(wk)
    return wk


def list_widget_keys_for_kb(db: Session, kb_id: str) -> List[WidgetKey]:
    return (
        db.query(WidgetKey)
        .filter_by(kb_id=kb_id)
        .order_by(WidgetKey.created_at.desc())
        .all()
    )


def get_owned_widget_key(db: Session, key_id: str, owner_id: str) -> Optional[WidgetKey]:
    return (
        db.query(WidgetKey)
        .join(KnowledgeBase, WidgetKey.kb_id == KnowledgeBase.id)
        .filter(WidgetKey.id == key_id, KnowledgeBase.owner_id == owner_id)
        .first()
    )


def update_widget_key(
    db: Session,
    wk: WidgetKey,
    *,
    label: Optional[str] = None,
    allowed_origins: Optional[List[str]] = None,
    update_origins: bool = False,
    rate_limit: Optional[int] = None,
    monthly_query_cap: Optional[int] = None,
    update_monthly_cap: bool = False,
    expires_at: Optional[datetime] = None,
    update_expiry: bool = False,
) -> WidgetKey:
    if label is not None:
        wk.label = label.strip() or None
    if update_origins:
        clean = _clean_origins(allowed_origins)
        wk.allowed_origins = json.dumps(clean) if clean else None
    if rate_limit is not None:
        wk.rate_limit = rate_limit
    if update_monthly_cap:
        wk.monthly_query_cap = monthly_query_cap
    if update_expiry:
        wk.expires_at = expires_at
    db.commit()
    db.refresh(wk)
    return wk


def rotate_widget_key(
    db: Session,
    old_key: WidgetKey,
    new_prefix: str,
    new_hashed: str,
    grace_hours: int = 24,
) -> Tuple[WidgetKey, WidgetKey]:
    """Create a replacement key with identical settings and place old_key in grace period (or revoke immediately)."""
    now = _now()
    if grace_hours <= 0:
        old_key.revoked_at = now
    else:
        old_key.grace_expires_at = now + timedelta(hours=grace_hours)

    new_key = WidgetKey(
        kb_id=old_key.kb_id,
        environment=old_key.environment,
        label=old_key.label,
        hashed_key=new_hashed,
        key_prefix=new_prefix,
        scopes=old_key.scopes,
        allowed_origins=old_key.allowed_origins,
        rate_limit=old_key.rate_limit,
        monthly_query_cap=old_key.monthly_query_cap,
        expires_at=old_key.expires_at,
    )
    db.add(new_key)
    db.commit()
    db.refresh(old_key)
    db.refresh(new_key)
    return old_key, new_key


def revoke_widget_key(db: Session, key_id: str, kb_id: str) -> Optional[WidgetKey]:
    """Revoke a widget key. Returns the row or None if not found."""
    wk = db.query(WidgetKey).filter_by(id=key_id, kb_id=kb_id).first()
    if wk:
        wk.revoked_at = _now()
        db.commit()
    return wk


def delete_widget_key(db: Session, wk: WidgetKey) -> None:
    db.delete(wk)
    db.commit()


# ---------------------------------------------------------------------------
# Chat Traces & Feedback
# ---------------------------------------------------------------------------

def create_chat_trace(
    db: Session,
    *,
    trace_id: str,
    kb_id: str,
    owner_id: str,
    query: str,
    answer: str,
    retrieved_chunk_ids: List[str],
    config_version: str,
) -> ChatTrace:
    trace = ChatTrace(
        id=trace_id,
        kb_id=kb_id,
        owner_id=owner_id,
        query=query,
        answer=answer,
        retrieved_chunk_ids=json.dumps(retrieved_chunk_ids),
        config_version=config_version,
    )
    db.add(trace)
    db.commit()
    return trace


def get_owned_chat_trace(db: Session, trace_id: str, owner_id: str) -> Optional[ChatTrace]:
    return db.query(ChatTrace).filter_by(id=trace_id, owner_id=owner_id).first()


def purge_expired_chat_traces(db: Session, retention_days: Optional[int] = None) -> int:
    """Delete chat traces older than retention_days to limit stored PII/query history."""
    days = max(1, int(retention_days if retention_days is not None else settings.CHAT_TRACE_RETENTION_DAYS))
    cutoff = _now() - timedelta(days=days)
    deleted = (
        db.query(ChatTrace)
        .filter(ChatTrace.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    if deleted:
        db.commit()
    return int(deleted or 0)


def create_feedback(
    db: Session,
    *,
    trace: ChatTrace,
    user_id: Optional[str],
    rating: str,
    reason_code: Optional[str],
    comment: Optional[str],
) -> ChatFeedback:
    fb = ChatFeedback(
        trace_id=trace.id,
        kb_id=trace.kb_id,
        owner_id=trace.owner_id,
        user_id=user_id,
        rating=rating,
        reason_code=reason_code,
        comment=comment,
        query=trace.query,
        answer=trace.answer,
        retrieved_chunk_ids=trace.retrieved_chunk_ids,
        config_version=trace.config_version,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return fb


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


def list_audit_logs_for_workspace(db: Session, workspace_owner_id: str, limit: int = 100) -> List[AuditLog]:
    member_ids = [m.id for m in list_workspace_members(db, workspace_owner_id)]
    kb_ids = [k.id for k in list_kbs_for_user(db, workspace_owner_id)]
    filters = []
    if member_ids:
        filters.append(AuditLog.user_id.in_(member_ids))
    if kb_ids:
        filters.append(AuditLog.kb_id.in_(kb_ids))
    if not filters:
        return []
    return (
        db.query(AuditLog)
        .filter(or_(*filters))
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )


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
