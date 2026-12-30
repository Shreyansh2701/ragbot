"""Authentication and workspace request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.db.models import DEFAULT_ONBOARDING_PROGRESS, UserRole


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    workspace_name: Optional[str] = Field(None, max_length=120)
    invite_token: Optional[str] = Field(None, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    password: str = Field(..., min_length=8, max_length=128)


class ResetTokenPreviewResponse(BaseModel):
    valid: bool = True
    email: str
    expires_at: datetime


class MessageResponse(BaseModel):
    message: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: str
    email: str
    workspace_name: Optional[str] = None
    role: UserRole = UserRole.OWNER
    created_at: datetime

    model_config = {"from_attributes": True}


class WorkspaceUpdateRequest(BaseModel):
    workspace_name: Optional[str] = Field(None, min_length=2, max_length=120)
    onboarding_progress: Optional[Dict[str, bool]] = None

    @field_validator("workspace_name")
    @classmethod
    def validate_workspace_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        val = v.strip()
        if len(val) < 2 or len(val) > 120:
            raise ValueError("Workspace name must be 2-120 characters.")
        return val

    @field_validator("onboarding_progress")
    @classmethod
    def validate_onboarding_progress(
        cls, v: Optional[Dict[str, bool]]
    ) -> Optional[Dict[str, bool]]:
        if v is None:
            return None
        unknown = set(v.keys()) - set(DEFAULT_ONBOARDING_PROGRESS.keys())
        if unknown:
            raise ValueError(f"Unknown onboarding step(s): {', '.join(sorted(unknown))}")
        return v


class WorkspaceUsageSummary(BaseModel):
    kbs_used: int
    test_kbs_count: int
    live_kbs_count: int
    documents_count: int
    chunks_count: int
    storage_bytes: int
    storage_limit_bytes: int
    queries_this_month: int
    test_widget_queries_this_month: int


class WorkspaceConfigUrls(BaseModel):
    environment: str
    public_api_url: str
    widget_cdn_url: str
    https_enforced: bool


class WorkspaceResponse(BaseModel):
    id: str
    workspace_name: str
    owner_email: str
    role: UserRole
    onboarding_progress: Dict[str, bool]
    usage: WorkspaceUsageSummary
    urls: WorkspaceConfigUrls


class WorkspaceMemberItem(BaseModel):
    id: str
    email: str
    role: UserRole
    is_owner: bool
    created_at: datetime


class WorkspaceInviteItem(BaseModel):
    id: str
    email: str
    role: UserRole
    invite_url: str
    expires_at: datetime
    created_at: datetime


class WorkspaceMembersResponse(BaseModel):
    members: List[WorkspaceMemberItem]
    invites: List[WorkspaceInviteItem]


class AddWorkspaceMemberRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole = UserRole.MEMBER


class UpdateWorkspaceMemberRequest(BaseModel):
    role: UserRole


class CreateWorkspaceInviteRequest(BaseModel):
    email: EmailStr
    role: UserRole = UserRole.MEMBER


class InvitePreviewResponse(BaseModel):
    email: str
    role: UserRole
    workspace_name: str
    expires_at: datetime


class CreateSupportTicketRequest(BaseModel):
    subject: str = Field(..., min_length=3, max_length=200)
    message: str = Field(..., min_length=5, max_length=4000)
    category: Literal["general", "technical", "bug", "security"] = "general"
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    kb_id: Optional[str] = Field(default=None, max_length=36)
    trace_id: Optional[str] = Field(default=None, max_length=120)


class ReplySupportTicketRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class UpdateCustomerTicketStatusRequest(BaseModel):
    status: Literal["open", "closed"]


class SupportTicketMessageItem(BaseModel):
    id: str
    author_type: str
    author_email: str
    author_name: Optional[str] = None
    body: str
    created_at: datetime


class SupportTicketSummary(BaseModel):
    id: str
    ticket_number: str
    subject: str
    category: str
    priority: str
    status: str
    created_by_email: str
    kb_id: Optional[str] = None
    trace_id: Optional[str] = None
    assigned_staff_email: Optional[str] = None
    message_count: int = 0
    last_reply_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class SupportTicketDetail(SupportTicketSummary):
    messages: List[SupportTicketMessageItem] = []


class SupportTicketsListResponse(BaseModel):
    items: List[SupportTicketSummary]
