"""
Pydantic request/response schemas.
These are the only shapes ever serialised to/from the client.
Internal fields (qdrant_col, hashed_key, etc.) are never included.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

_KB_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_\-]{0,62}$")


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: str
    email: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Knowledge Bases
# ---------------------------------------------------------------------------

class CreateKBRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=64)

    @field_validator("display_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "_", v.strip()).strip("_")
        if not cleaned or not _KB_NAME_RE.match(cleaned):
            raise ValueError(
                "Knowledge base name must start with a letter or digit and contain "
                "only letters, digits, underscores, or hyphens (max 64 chars)."
            )
        return cleaned


class KBResponse(BaseModel):
    id: str
    display_name: str
    vectors_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class KBListItem(BaseModel):
    id: str
    display_name: str
    vectors_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Upload / Chat
# ---------------------------------------------------------------------------

class UploadResponse(BaseModel):
    kb_id: str
    file: str
    chunks: int
    status: str


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    kb_id: Optional[str] = Field(None, description="Knowledge base UUID")
    top_k: Optional[int] = Field(None, ge=1, le=20)
    source_filter: Optional[str] = Field(None, max_length=255)


class SourceInfo(BaseModel):
    file: str
    type: str
    location: dict
    relevance_score: float


class ChatResponse(BaseModel):
    answer: str
    sources: List[SourceInfo]
    query: str
    kb_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Widget Keys
# ---------------------------------------------------------------------------

class CreateWidgetKeyRequest(BaseModel):
    label: Optional[str] = Field(None, max_length=100)
    allowed_origins: Optional[List[str]] = Field(
        None,
        description="List of allowed origins, e.g. ['https://example.com']. "
                    "Omit or set null to allow any origin.",
    )


class WidgetKeyCreatedResponse(BaseModel):
    """Returned ONCE at creation — raw_key is never stored and cannot be recovered."""
    id: str
    key_prefix: str
    raw_key: str = Field(..., description="Copy this now — it will not be shown again.")
    label: Optional[str]
    allowed_origins: Optional[List[str]]
    created_at: datetime


class WidgetKeyResponse(BaseModel):
    id: str
    kb_id: str
    key_prefix: str
    label: Optional[str]
    allowed_origins: Optional[List[str]]
    created_at: datetime
    revoked_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

class HealthResponse(BaseModel):
    status: str
    version: str

