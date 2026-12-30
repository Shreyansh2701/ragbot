"""Knowledge base and upload request/response schemas."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field, field_validator

_KB_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_\- ]{2,59}$")
KBEnvironment = Literal["test", "live"]
KBState = Literal["no_kb", "empty", "indexing", "ready", "degraded", "failed"]


class CreateKBRequest(BaseModel):
    display_name: str = Field(..., min_length=3, max_length=60)
    environment: KBEnvironment = "test"

    @field_validator("display_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        val = v.strip()
        if len(val) < 3 or len(val) > 60 or not _KB_NAME_RE.match(val):
            raise ValueError(
                "Knowledge base name must be 3-60 characters, start with a letter or digit, "
                "and contain only letters, numbers, spaces, underscores, or hyphens."
            )
        return val


class PipelineSettingsInput(BaseModel):
    model_config = {"extra": "forbid"}

    top_k: Optional[int] = Field(None, ge=1, le=20)
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    bot_title: Optional[str] = Field(None, max_length=60)

    @field_validator("bot_title")
    @classmethod
    def validate_bot_title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return v.strip()


class UpdateKBRequest(BaseModel):
    display_name: Optional[str] = Field(None, min_length=3, max_length=60)
    pipeline_settings: Optional[Dict[str, Any]] = None

    @field_validator("display_name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        val = v.strip()
        if len(val) < 3 or len(val) > 60 or not _KB_NAME_RE.match(val):
            raise ValueError(
                "Knowledge base name must be 3-60 characters, start with a letter or digit, "
                "and contain only letters, numbers, spaces, underscores, or hyphens."
            )
        return val

    @field_validator("pipeline_settings")
    @classmethod
    def validate_pipeline_settings(
        cls, v: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        if v is None:
            return None
        validated = PipelineSettingsInput.model_validate(v)
        return validated.model_dump(exclude_none=True)


class PromoteKBRequest(BaseModel):
    target_kb_id: Optional[str] = Field(None, max_length=64)
    target_name: Optional[str] = Field(None, min_length=3, max_length=60)

    @field_validator("target_name")
    @classmethod
    def validate_target_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        val = v.strip()
        if len(val) < 3 or len(val) > 60 or not _KB_NAME_RE.match(val):
            raise ValueError(
                "Target knowledge base name must be 3-60 characters, start with a letter or digit, "
                "and contain only letters, numbers, spaces, underscores, or hyphens."
            )
        return val


class KBResponse(BaseModel):
    id: str
    display_name: str
    environment: KBEnvironment = "test"
    state: KBState = "empty"
    vectors_count: int = 0
    chunk_count: int = 0
    document_count: int = 0
    quota_document_count: int = 0
    max_documents: int = 3
    indexed_document_count: int = 0
    failed_document_count: int = 0
    indexing_document_count: int = 0
    pipeline_settings: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class KBListItem(BaseModel):
    id: str
    display_name: str
    environment: KBEnvironment = "test"
    state: KBState = "empty"
    vectors_count: int = 0
    chunk_count: int = 0
    document_count: int = 0
    quota_document_count: int = 0
    max_documents: int = 3
    indexed_document_count: int = 0
    failed_document_count: int = 0
    indexing_document_count: int = 0
    pipeline_settings: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class DocumentItemResponse(BaseModel):
    id: str
    kb_id: str
    filename: str
    status: str
    stage: str
    progress: int = 0
    chunks: int = 0
    size: str = "—"
    size_bytes: int = 0
    is_sample: bool = False
    uploaded_by: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    request_id: Optional[str] = None
    added: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class UploadResponse(BaseModel):
    document_id: str
    kb_id: str
    file: str
    chunks: int
    status: str
    stage: str = "indexed"
    is_sample: bool = False
