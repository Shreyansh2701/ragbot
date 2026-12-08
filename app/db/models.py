"""
SQLAlchemy ORM models.

Tables:
  users            – registered accounts
  knowledge_bases  – per-user KB ownership; Qdrant collection name is internal
  widget_keys      – chat-only, KB-scoped keys for third-party embeds
  refresh_tokens   – revocable JTI store for refresh token rotation
  audit_log        – immutable event log (no document content, no secrets)
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.db.session import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_pw = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)

    knowledge_bases = relationship(
        "KnowledgeBase", back_populates="owner", cascade="all, delete-orphan"
    )
    refresh_tokens = relationship(
        "RefreshToken", back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email}>"


# ---------------------------------------------------------------------------
# Knowledge Bases
# ---------------------------------------------------------------------------

class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (
        UniqueConstraint("owner_id", "display_name", name="uq_kb_owner_name"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    display_name = Column(String(64), nullable=False)
    # Internal Qdrant collection name — NEVER exposed to clients
    qdrant_col = Column(String(100), nullable=False, unique=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    owner = relationship("User", back_populates="knowledge_bases")
    widget_keys = relationship(
        "WidgetKey", back_populates="kb", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<KnowledgeBase id={self.id} name={self.display_name}>"


# ---------------------------------------------------------------------------
# Widget Keys
# ---------------------------------------------------------------------------

class WidgetKey(Base):
    __tablename__ = "widget_keys"

    id = Column(String(36), primary_key=True, default=_uuid)
    kb_id = Column(String(36), ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False)
    label = Column(String(100), nullable=True)
    # Argon2id hash of the raw random token
    hashed_key = Column(Text, nullable=False)
    # First 8 chars of the raw token — shown in UI for identification, safe to store plain
    key_prefix = Column(String(10), nullable=False, index=True)
    # JSON array of allowed origins, e.g. '["https://example.com"]', or NULL for any
    allowed_origins = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    revoked_at = Column(DateTime, nullable=True)

    kb = relationship("KnowledgeBase", back_populates="widget_keys")

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    def get_allowed_origins(self) -> list[str] | None:
        """Return parsed allowed_origins list or None (any origin)."""
        if not self.allowed_origins:
            return None
        try:
            return json.loads(self.allowed_origins)
        except (json.JSONDecodeError, TypeError):
            return None

    def __repr__(self) -> str:
        return f"<WidgetKey id={self.id} prefix={self.key_prefix}>"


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
