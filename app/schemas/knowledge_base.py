"""Knowledge base and upload request/response schemas."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

_KB_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_\-]{0,62}$")


class CreateKBRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=64)

    @field_validator("display_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        val = v.strip()
        if not val or not _KB_NAME_RE.match(val):
            raise ValueError(
                "Knowledge base name must start with a letter or digit and contain "
                "only letters, digits, underscores, or hyphens (max 63 chars)."
            )
        return val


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


class UploadResponse(BaseModel):
    kb_id: str
    file: str
    chunks: int
    status: str
