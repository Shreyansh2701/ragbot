"""Widget key request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.security import normalize_origin

_ALLOWED_WIDGET_SCOPES = {"query:read"}


def _validate_origins(origins: Optional[List[str]]) -> Optional[List[str]]:
    if origins is None:
        return None
    if len(origins) > 50:
        raise ValueError("At most 50 allowed origins may be configured per widget key.")
    cleaned: List[str] = []
    for raw in origins:
        if not isinstance(raw, str) or len(raw.strip()) > 255:
            raise ValueError("Each allowed origin must be a string up to 255 characters.")
        norm = normalize_origin(raw)
        if not norm:
            raise ValueError(f"Invalid origin '{raw}'. Use an exact http(s)://host[:port] origin without wildcards.")
        cleaned.append(norm)
    return cleaned


class CreateWidgetKeyRequest(BaseModel):
    label: Optional[str] = Field(None, max_length=100)
    allowed_origins: Optional[List[str]] = Field(
        None,
        description="List of exact allowed origins, e.g. ['https://www.example.com'].",
    )
    scopes: List[str] = Field(default_factory=lambda: ["query:read"])
    rate_limit: int = Field(60, ge=1, le=10000)
    monthly_query_cap: Optional[int] = Field(None, ge=1, le=10_000_000)
    expires_at: Optional[datetime] = None

    @field_validator("scopes")
    @classmethod
    def validate_scopes(cls, v: List[str]) -> List[str]:
        if not v:
            return ["query:read"]
        invalid = [s for s in v if s not in _ALLOWED_WIDGET_SCOPES]
        if invalid:
            raise ValueError(f"Unsupported widget key scope(s): {', '.join(invalid)}")
        return list(dict.fromkeys(v))

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return _validate_origins(v)


class UpdateWidgetKeyRequest(BaseModel):
    label: Optional[str] = Field(None, max_length=100)
    allowed_origins: Optional[List[str]] = None
    rate_limit: Optional[int] = Field(None, ge=1, le=10000)
    monthly_query_cap: Optional[int] = Field(None, ge=1, le=10_000_000)
    expires_at: Optional[datetime] = None

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return _validate_origins(v)


class RotateWidgetKeyRequest(BaseModel):
    grace_hours: int = Field(24, ge=0, le=720)


class WidgetKeyCreatedResponse(BaseModel):
    """Returned ONCE at creation/rotation — raw_key is never stored and cannot be recovered."""
    id: str
    kb_id: str
    environment: Literal["test", "live"] = "test"
    key_prefix: str
    raw_key: str = Field(..., description="Copy this now — it will not be shown again.")
    label: Optional[str] = None
    scopes: List[str] = Field(default_factory=lambda: ["query:read"])
    allowed_origins: Optional[List[str]] = None
    rate_limit: int = 60
    monthly_query_cap: Optional[int] = None
    expires_at: Optional[datetime] = None
    created_at: datetime


class WidgetKeyResponse(BaseModel):
    id: str
    kb_id: str
    kb_name: Optional[str] = None
    environment: Literal["test", "live"] = "test"
    key_prefix: str
    label: Optional[str] = None
    scopes: List[str] = Field(default_factory=lambda: ["query:read"])
    allowed_origins: Optional[List[str]] = None
    rate_limit: int = 60
    monthly_query_cap: Optional[int] = None
    monthly_queries_used: int = 0
    expires_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    grace_expires_at: Optional[datetime] = None
    created_at: datetime
    revoked_at: Optional[datetime] = None
    status: str = "active"

    model_config = {"from_attributes": True}


class WidgetConfigResponse(BaseModel):
    kb_id: str
    kb_name: str
    bot_title: Optional[str] = None
    environment: Literal["test", "live"]
    state: str
    ready: bool
    api_url: str
    widget_cdn_url: str
