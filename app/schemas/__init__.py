"""
Pydantic request/response schemas.
These are the only shapes ever serialised to/from the client.
Internal fields (qdrant_col, hashed_key, etc.) are never included.
"""

from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.schemas.chat import ChatHistoryItem, ChatRequest, ChatResponse, SourceInfo
from app.schemas.knowledge_base import CreateKBRequest, KBListItem, KBResponse, UploadResponse
from app.schemas.system import HealthResponse
from app.schemas.widget import CreateWidgetKeyRequest, WidgetKeyCreatedResponse, WidgetKeyResponse

__all__ = [
    "ChatHistoryItem",
    "ChatRequest",
    "ChatResponse",
    "CreateKBRequest",
    "CreateWidgetKeyRequest",
    "HealthResponse",
    "KBListItem",
    "KBResponse",
    "LoginRequest",
    "RegisterRequest",
    "SourceInfo",
    "TokenResponse",
    "UploadResponse",
    "UserResponse",
    "WidgetKeyCreatedResponse",
    "WidgetKeyResponse",
]
