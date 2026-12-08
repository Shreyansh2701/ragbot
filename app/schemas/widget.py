"""Widget key request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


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
