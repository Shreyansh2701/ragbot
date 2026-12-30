"""
SQLAlchemy ORM models.

Tables:
  users            – registered accounts + workspace metadata & onboarding progress
  knowledge_bases  – per-user KB ownership, environment (test/live); Qdrant collection is internal
  documents        – document ingestion lifecycle, stage, error codes, purge state
  widget_keys      – chat-only, KB- and environment-scoped keys for third-party embeds
  chat_traces      – per-query trace metadata for grounded feedback attribution
  feedback         – thumbs up/down ratings linked to trace_id
  refresh_tokens   – revocable JTI store for refresh token rotation
  audit_log        – immutable event log (no document content, no secrets)
"""

from __future__ import annotations

import enum
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.config import settings
from app.db.session import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _enum_values(enum_cls) -> list[str]:
    return [member.value for member in enum_cls]


class UserRole(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


DEFAULT_ONBOARDING_PROGRESS = {
    "kb_created": False,
    "doc_uploaded": False,
    "chat_tested": False,
    "widget_embedded": False,
}


# ---------------------------------------------------------------------------
# Users / Tenant Workspaces
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_pw = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    workspace_name = Column(String(120), nullable=True)
    workspace_owner_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    role = Column(
        SAEnum(UserRole, values_callable=_enum_values, name="user_role"),
        default=UserRole.OWNER,
        nullable=False,
    )
    onboarding_progress = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    knowledge_bases = relationship(
        "KnowledgeBase", back_populates="owner", cascade="all, delete-orphan"
    )
    refresh_tokens = relationship(
        "RefreshToken", back_populates="user", cascade="all, delete-orphan"
    )

    def get_workspace_owner_id(self) -> str:
        return self.workspace_owner_id or self.id

    def get_workspace_name(self) -> str:
        if self.workspace_name and self.workspace_name.strip():
            return self.workspace_name.strip()
        prefix = self.email.split("@")[0] if self.email else "Workspace"
        return f"{prefix}'s Workspace"

    def get_onboarding_progress(self) -> dict:
        data = dict(DEFAULT_ONBOARDING_PROGRESS)
        if self.onboarding_progress:
            try:
                parsed = json.loads(self.onboarding_progress)
                if isinstance(parsed, dict):
                    for key in data:
                        if key in parsed:
                            data[key] = bool(parsed[key])
            except (json.JSONDecodeError, TypeError):
                pass
        return data

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email}>"


# ---------------------------------------------------------------------------
# Knowledge Bases
# ---------------------------------------------------------------------------

class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (
        UniqueConstraint("owner_id", "display_name", "environment", name="uq_kb_owner_name_env"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    display_name = Column(String(64), nullable=False)
    environment = Column(String(10), default="test", nullable=False)
    # Internal Qdrant collection name — NEVER exposed to clients
    qdrant_col = Column(String(100), nullable=False, unique=True)
    pipeline_settings = Column(Text, nullable=True)
    max_documents = Column(
        Integer,
        nullable=False,
        default=lambda: settings.QUOTA_DEFAULT_MAX_DOCS_PER_KB,
        server_default="3",
    )
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    owner = relationship("User", back_populates="knowledge_bases")
    widget_keys = relationship(
        "WidgetKey", back_populates="kb", cascade="all, delete-orphan"
    )
    documents = relationship(
        "DocumentRecord", back_populates="kb", cascade="all, delete-orphan"
    )

    def get_pipeline_settings(self) -> dict:
        defaults = {"top_k": 5, "temperature": 0.2}
        if not self.pipeline_settings:
            return defaults
        try:
            parsed = json.loads(self.pipeline_settings)
            if isinstance(parsed, dict):
                return {**defaults, **parsed}
        except (json.JSONDecodeError, TypeError):
            pass
        return defaults

    def get_max_documents(self) -> int:
        if self.max_documents is None:
            return settings.QUOTA_DEFAULT_MAX_DOCS_PER_KB
        return max(1, int(self.max_documents))

    def __repr__(self) -> str:
        return f"<KnowledgeBase id={self.id} name={self.display_name} env={self.environment}>"


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

class DocumentRecord(Base):
    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=_uuid)
    kb_id = Column(String(36), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    content_hash = Column(String(64), nullable=True, index=True)
    size_bytes = Column(Integer, default=0, nullable=False)
    size_label = Column(String(32), default="—", nullable=False)
    # queued | uploading | parsing | chunking | embedding | indexed | failed | quarantined | deleting | purged
    stage = Column(String(30), default="queued", nullable=False, index=True)
    progress = Column(Integer, default=0, nullable=False)
    chunks_count = Column(Integer, default=0, nullable=False)
    is_sample = Column(Boolean, default=False, nullable=False)
    uploaded_by = Column(String(255), nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    request_id = Column(String(64), nullable=True)
    storage_path = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    kb = relationship("KnowledgeBase", back_populates="documents")

    def __repr__(self) -> str:
        return f"<DocumentRecord id={self.id} filename={self.filename} stage={self.stage}>"


# ---------------------------------------------------------------------------
# Widget Keys
# ---------------------------------------------------------------------------

class WidgetKey(Base):
    __tablename__ = "widget_keys"

    id = Column(String(36), primary_key=True, default=_uuid)
    kb_id = Column(String(36), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False)
    label = Column(String(100), nullable=True)
    environment = Column(String(10), default="test", nullable=False)
    # Argon2id hash of the raw random token
    hashed_key = Column(Text, nullable=False)
    # Prefix of the raw token (e.g. "wk_test_AbCd1234") — safe to display in UI
    key_prefix = Column(String(24), nullable=False, index=True)
    # JSON array of scopes, default ["query:read"]
    scopes = Column(Text, default='["query:read"]', nullable=True)
    # JSON array of allowed origins, e.g. '["https://example.com"]', or NULL for any
    allowed_origins = Column(Text, nullable=True)
    rate_limit = Column(Integer, default=60, nullable=False)
    monthly_query_cap = Column(Integer, nullable=True)
    monthly_queries_used = Column(Integer, default=0, nullable=False)
    expires_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    grace_expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    revoked_at = Column(DateTime, nullable=True)

    kb = relationship("KnowledgeBase", back_populates="widget_keys")

    @property
    def is_active(self) -> bool:
        now = _now()
        if self.revoked_at is not None:
            return False
        if self.expires_at is not None and self.expires_at <= now:
            return False
        if self.grace_expires_at is not None and self.grace_expires_at <= now:
            return False
        return True

    def get_allowed_origins(self) -> list[str] | None:
        """Return parsed allowed_origins list or None (any origin)."""
        if not self.allowed_origins:
            return None
        try:
            return json.loads(self.allowed_origins)
        except (json.JSONDecodeError, TypeError):
            return None

    def get_scopes(self) -> list[str]:
        if not self.scopes:
            return ["query:read"]
        try:
            parsed = json.loads(self.scopes)
            if isinstance(parsed, list) and parsed:
                return [str(s) for s in parsed]
        except (json.JSONDecodeError, TypeError):
            pass
        return ["query:read"]

    def __repr__(self) -> str:
        return f"<WidgetKey id={self.id} prefix={self.key_prefix}>"


# ---------------------------------------------------------------------------
# Chat Traces & Feedback
# ---------------------------------------------------------------------------

class ChatTrace(Base):
    __tablename__ = "chat_traces"

    id = Column(String(64), primary_key=True, default=_uuid)
    kb_id = Column(String(36), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    query = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    retrieved_chunk_ids = Column(Text, nullable=True)
    config_version = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class ChatFeedback(Base):
    __tablename__ = "feedback"

    id = Column(String(36), primary_key=True, default=_uuid)
    trace_id = Column(String(64), nullable=False, index=True)
    kb_id = Column(String(36), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), nullable=True)
    rating = Column(String(10), nullable=False)  # up | down
    reason_code = Column(String(40), nullable=True)
    comment = Column(Text, nullable=True)
    query = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    retrieved_chunk_ids = Column(Text, nullable=True)
    config_version = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class WorkspaceInvite(Base):
    __tablename__ = "workspace_invites"

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    role = Column(
        SAEnum(UserRole, values_callable=_enum_values, name="user_role"),
        default=UserRole.MEMBER,
        nullable=False,
    )
    token = Column(String(128), unique=True, nullable=False, index=True)
    invited_by_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    expires_at = Column(DateTime, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    @property
    def is_pending(self) -> bool:
        return self.accepted_at is None and self.revoked_at is None and self.expires_at > _now()


# ---------------------------------------------------------------------------
# Refresh Tokens
# ---------------------------------------------------------------------------

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    jti = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="refresh_tokens")

    @property
    def is_valid(self) -> bool:
        return self.revoked_at is None and self.expires_at > _now()

    def __repr__(self) -> str:
        return f"<RefreshToken jti={self.jti}>"


# ---------------------------------------------------------------------------
# Password Reset Tokens
# ---------------------------------------------------------------------------

class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    requested_ip = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    @property
    def is_valid(self) -> bool:
        return self.used_at is None and self.revoked_at is None and self.expires_at > _now()

    def __repr__(self) -> str:
        return f"<PasswordResetToken id={self.id} user_id={self.user_id}>"


# ---------------------------------------------------------------------------
# Audit Log
# ---------------------------------------------------------------------------

class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    widget_key_id = Column(String(36), nullable=True)
    action = Column(String(50), nullable=False, index=True)
    kb_id = Column(String(36), nullable=True)
    ip_addr = Column(String(50), nullable=True)
    # JSON metadata — must NEVER contain document content or secrets
    extra = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False, index=True)

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id} action={self.action}>"


# Indexes for common query patterns
Index("ix_audit_log_user_action", AuditLog.user_id, AuditLog.action)
Index("ix_kb_owner_name", KnowledgeBase.owner_id, KnowledgeBase.display_name)
Index("ix_documents_kb_stage", DocumentRecord.kb_id, DocumentRecord.stage)


# ---------------------------------------------------------------------------
# Customer Support Tickets (Shared with Super Admin Support Tools)
# ---------------------------------------------------------------------------

class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id = Column(String(36), primary_key=True, default=_uuid)
    ticket_number = Column(String(32), unique=True, nullable=False, index=True)
    workspace_owner_id = Column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id = Column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by_email = Column(String(255), nullable=False)
    subject = Column(String(200), nullable=False)
    category = Column(String(48), default="general", nullable=False)
    priority = Column(String(24), default="normal", nullable=False, index=True)
    status = Column(String(32), default="open", nullable=False, index=True)
    kb_id = Column(String(36), nullable=True)
    trace_id = Column(String(120), nullable=True)
    assigned_staff_id = Column(String(36), nullable=True, index=True)
    assigned_staff_email = Column(String(255), nullable=True)
    last_reply_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False, index=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    messages = relationship(
        "SupportTicketMessage",
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="SupportTicketMessage.created_at.asc()",
    )


class SupportTicketMessage(Base):
    __tablename__ = "support_ticket_messages"

    id = Column(String(36), primary_key=True, default=_uuid)
    ticket_id = Column(
        String(36), ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_type = Column(String(24), nullable=False)  # customer | staff
    author_id = Column(String(36), nullable=True)
    author_email = Column(String(255), nullable=False)
    author_name = Column(String(120), nullable=True)
    body = Column(Text, nullable=False)
    is_internal = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False, index=True)

    ticket = relationship("SupportTicket", back_populates="messages")


Index("ix_support_ticket_owner_status", SupportTicket.workspace_owner_id, SupportTicket.status)
