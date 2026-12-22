"""Pydantic v2 schemas for Super Admin requests and sanitized responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Auth & MFA
# ---------------------------------------------------------------------------


class BootstrapOwnerRequest(StrictSchema):
    email: EmailStr
    name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=12, max_length=128)


class StaffLoginRequest(StrictSchema):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=256)


class MfaEnrollConfirmRequest(StrictSchema):
    challenge_token: str = Field(..., min_length=10)
    totp_code: str = Field(..., min_length=6, max_length=10)


class MfaVerifyRequest(StrictSchema):
    challenge_token: str = Field(..., min_length=10)
    totp_code: Optional[str] = Field(None, min_length=6, max_length=16)
    recovery_code: Optional[str] = Field(None, min_length=6, max_length=24)


class StepUpRequest(StrictSchema):
    password: str = Field(..., min_length=1, max_length=256)
    totp_code: str = Field(..., min_length=6, max_length=10)


class AcceptStaffInviteRequest(StrictSchema):
    token: str = Field(..., min_length=16, max_length=256)
    password: str = Field(..., min_length=12, max_length=128)


class StaffProfileResponse(BaseModel):
    id: str
    email: str
    name: str
    role_id: str
    status: str
    mfa_enabled: bool
    mfa_methods: List[str]
    assigned_tenant_ids: Optional[List[str]]
    permissions: Dict[str, List[str]]
    session_id: str
    session_expires_at: datetime
    idle_expires_at: datetime
    step_up_valid_until: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Tenants & Lifecycle
# ---------------------------------------------------------------------------


class CreateTenantRequest(StrictSchema):
    name: str = Field(..., min_length=2, max_length=160)
    owner_email: EmailStr
    legal_name: Optional[str] = Field(None, max_length=200)
    region: str = Field("us-east-1", max_length=32)
    isolation_tier: Literal["pooled_rls", "dedicated_namespace", "dedicated_collection", "dedicated_infra"] = "pooled_rls"
    industry: Optional[str] = Field(None, max_length=80)
    company_size: Optional[str] = Field(None, max_length=40)
    country: str = Field("US", max_length=64)
    compliance_flags: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    reason: str = Field(..., min_length=4, max_length=500)


class TenantStatusActionRequest(StrictSchema):
    reason: str = Field(..., min_length=4, max_length=500)
    confirmation_phrase: Optional[str] = Field(None, max_length=160)
    grace_days: int = Field(30, ge=1, le=90)
    ticket_ref: Optional[str] = Field(None, max_length=80)


class TenantUpdateMetaRequest(StrictSchema):
    tags: Optional[List[str]] = None
    csm_owner_id: Optional[str] = Field(None, max_length=36)
    internal_notes: Optional[str] = Field(None, max_length=4000)
    region: Optional[str] = Field(None, max_length=32)
    data_residency: Optional[str] = Field(None, max_length=32)
    isolation_tier: Optional[Literal["pooled_rls", "dedicated_namespace", "dedicated_collection", "dedicated_infra"]] = None
    reason: str = Field(..., min_length=4, max_length=500)


class TenantNoteRequest(StrictSchema):
    body: str = Field(..., min_length=2, max_length=4000)


class TenantCloneConfigRequest(StrictSchema):
    source_tenant_id: str = Field(..., min_length=4, max_length=36)
    reason: str = Field(..., min_length=4, max_length=500)


# ---------------------------------------------------------------------------
# Users & Staff
# ---------------------------------------------------------------------------


class CreateStaffRequest(StrictSchema):
    email: EmailStr
    name: str = Field(..., min_length=2, max_length=120)
    password: Optional[str] = Field(None, min_length=12, max_length=128)
    role_id: Literal["owner", "ops", "support", "finance", "security", "cs", "analyst"]
    assigned_tenant_ids: Optional[List[str]] = None
    reason: str = Field(..., min_length=4, max_length=500)


class UpdateStaffRequest(StrictSchema):
    role_id: Optional[Literal["owner", "ops", "support", "finance", "security", "cs", "analyst"]] = None
    assigned_tenant_ids: Optional[List[str]] = None
    status: Optional[Literal["active", "suspended", "offboarded"]] = None
    force_mfa_reenroll: Optional[bool] = None
    reason: str = Field(..., min_length=4, max_length=500)


class TenantUserActionRequest(StrictSchema):
    reason: str = Field(..., min_length=4, max_length=500)
    ticket_ref: Optional[str] = Field(None, max_length=80)


# ---------------------------------------------------------------------------
# Usage & Budgets
# ---------------------------------------------------------------------------


class BudgetUpdateRequest(StrictSchema):
    monthly_cap_usd: float = Field(..., ge=0.0)
    soft_threshold_pct: int = Field(80, ge=10, le=100)
    hard_threshold_pct: int = Field(100, ge=50, le=200)
    enforcement_policy: Literal["alert_only", "throttle", "degrade_model", "block", "allow_overage"]
    fallback_model_id: Optional[str] = None
    reason: str = Field(..., min_length=4, max_length=500)


# ---------------------------------------------------------------------------
# Config, KB Ops, Observability, Security, Governance
# ---------------------------------------------------------------------------


class ModelUpsertRequest(StrictSchema):
    model_id: str = Field(..., min_length=2, max_length=80)
    provider: str = Field(..., min_length=2, max_length=48)
    model_name: str = Field(..., min_length=2, max_length=120)
    model_type: Literal["llm", "embedding", "reranker"]
    status: Literal["active", "preview", "deprecated", "retired"] = "active"
    context_window: int = Field(8192, ge=128)
    max_output_tokens: int = Field(2048, ge=0)
    input_price_per_1m: float = Field(0.0, ge=0.0)
    output_price_per_1m: float = Field(0.0, ge=0.0)
    hipaa_eligible: bool = False
    baa_covered: bool = False
    replacement_model_id: Optional[str] = None
    reason: str = Field(..., min_length=4, max_length=500)


class ModelMigrateRequest(StrictSchema):
    from_model_id: str
    to_model_id: str
    reason: str = Field(..., min_length=4, max_length=500)


class PipelineTemplateVersionRequest(StrictSchema):
    template_id: Optional[str] = None
    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    config: Dict[str, Any]
    changelog: str = Field(..., min_length=4, max_length=500)
    canary_percent: int = Field(0, ge=0, le=100)


class FeatureFlagUpdateRequest(StrictSchema):
    key: str = Field(..., min_length=2, max_length=80)
    description: Optional[str] = Field(None, max_length=500)
    default_state: bool
    is_kill_switch: bool = False
    targeting_mode: Literal["all", "tenants", "percentage", "regions"] = "all"
    targeting: Dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(..., min_length=4, max_length=500)


class MaintenanceUpdateRequest(StrictSchema):
    scope: str = Field("global", max_length=32)
    mode: Literal["read_only", "full_maintenance"] = "read_only"
    enabled: bool
    message: str = Field(..., min_length=4, max_length=500)
    reason: str = Field(..., min_length=4, max_length=500)


class AnnouncementCreateRequest(StrictSchema):
    title: str = Field(..., min_length=3, max_length=160)
    body: str = Field(..., min_length=4, max_length=2000)
    severity: Literal["info", "warning", "critical"] = "info"
    target_scope: str = Field("all", max_length=32)
    reason: str = Field(..., min_length=4, max_length=500)


class CredentialActionRequest(StrictSchema):
    provider: Optional[str] = None
    purpose: Optional[str] = None
    secret_ref: Optional[str] = None
    priority: Optional[int] = Field(None, ge=1, le=10)
    status: Optional[Literal["active", "disabled", "failover"]] = None
    reason: str = Field(..., min_length=4, max_length=500)


class AlertRuleCreateRequest(StrictSchema):
    name: str = Field(..., min_length=3, max_length=120)
    metric: str = Field(..., min_length=2, max_length=64)
    condition: Literal[">", "<", ">=", "<="] = ">"
    threshold: float
    severity: Literal["info", "warning", "critical"] = "warning"
    routing: str = Field("slack", max_length=64)
    reason: str = Field(..., min_length=4, max_length=500)


class IncidentCreateRequest(StrictSchema):
    title: str = Field(..., min_length=4, max_length=180)
    severity: Literal["sev1", "sev2", "sev3"] = "sev2"
    affected_tenants: List[str] = Field(default_factory=list)
    message: str = Field(..., min_length=4, max_length=1000)


class BreakGlassRequest(StrictSchema):
    tenant_id: str
    scope: str = Field(..., min_length=3, max_length=160)
    justification: str = Field(..., min_length=8, max_length=1000)
    ticket_ref: str = Field(..., min_length=3, max_length=80)
    duration_minutes: int = Field(60, ge=15, le=240)


class ApprovalDecisionRequest(StrictSchema):
    decision: Literal["approved", "rejected"]
    note: str = Field(..., min_length=4, max_length=500)
    confirmation_phrase: Optional[str] = None


class DsarCreateRequest(StrictSchema):
    tenant_id: str
    request_type: Literal["access", "erasure", "export"]
    subject_ref: str = Field(..., min_length=3, max_length=120)
    reason: str = Field(..., min_length=4, max_length=500)


class LegalHoldRequest(StrictSchema):
    tenant_id: str
    scope: str = Field("all_tenant_data", max_length=80)
    reason: str = Field(..., min_length=4, max_length=500)


class PiiPolicyUpdateRequest(StrictSchema):
    tenant_id: Optional[str] = None
    entity_types: List[str] = Field(default_factory=lambda: ["EMAIL", "PHONE", "SSN", "CREDIT_CARD"])
    confidence_threshold: float = Field(0.8, ge=0.1, le=1.0)
    action_ingest: Literal["allow", "flag", "redact", "block"] = "redact"
    action_query: Literal["allow", "flag", "redact", "block"] = "flag"
    action_response: Literal["allow", "flag", "redact", "block"] = "redact"
    reason: str = Field(..., min_length=4, max_length=500)


class BlocklistCreateRequest(StrictSchema):
    entry_type: Literal["email", "domain", "ip", "widget_origin"]
    value: str = Field(..., min_length=2, max_length=255)
    reason: str = Field(..., min_length=4, max_length=500)


class AbuseResolveRequest(StrictSchema):
    status: Literal["reviewing", "cleared", "actioned"]
    resolution: str = Field(..., min_length=4, max_length=500)


class ReindexRequest(StrictSchema):
    reason: str = Field(..., min_length=4, max_length=500)
    estimated_cost_usd: Optional[float] = Field(None, ge=0.0)


class ReasonOnlyRequest(StrictSchema):
    reason: str = Field(..., min_length=4, max_length=500)
    confirmation_phrase: Optional[str] = None
    ticket_ref: Optional[str] = None


class SupportTicketReplyRequest(StrictSchema):
    message: str = Field(..., min_length=1, max_length=4000)
    is_internal: bool = False
    next_status: Optional[Literal["open", "in_progress", "waiting_on_customer", "resolved", "closed"]] = None


class SupportTicketUpdateRequest(StrictSchema):
    status: Optional[Literal["open", "in_progress", "waiting_on_customer", "resolved", "closed"]] = None
    priority: Optional[Literal["low", "normal", "high", "urgent"]] = None
    assigned_staff_id: Optional[str] = Field(default=None, max_length=36)
