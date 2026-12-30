"""Chat and feedback request/response schemas."""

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
    chunk_id: Optional[str] = None
    file: str
    type: str
    location: dict
    relevance_score: float
    excerpt: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    sources: List[SourceInfo]
    query: str
    kb_id: Optional[str] = None
    trace_id: Optional[str] = None
    grounded: bool = True


class FeedbackRequest(BaseModel):
    trace_id: str = Field(..., min_length=1, max_length=64)
    rating: Literal["up", "down"]
    reason_code: Optional[Literal["wrong", "incomplete", "not_grounded", "other"]] = None
    comment: Optional[str] = Field(None, max_length=1000)


class FeedbackResponse(BaseModel):
    id: str
    trace_id: str
    rating: Literal["up", "down"]
    reason_code: Optional[str] = None
    status: str = "recorded"
