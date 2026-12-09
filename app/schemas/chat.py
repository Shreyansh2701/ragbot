"""Chat request and response schemas."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant", "bot"]
    content: str = Field(..., min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    kb_id: Optional[str] = Field(None, description="Knowledge base UUID")
    top_k: Optional[int] = Field(None, ge=1, le=20)
    source_filter: Optional[str] = Field(None, max_length=255)
    history: List[ChatHistoryItem] = Field(default_factory=list, max_length=20)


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
