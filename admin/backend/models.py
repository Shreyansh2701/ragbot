"""
Consolidated SQLAlchemy ORM models for the Super Admin Panel.
Covers all domains from Section 19 of the specification without polluting
customer-facing AppBase metadata.
"""

from __future__ import annotations

import enum
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from admin.backend.database import AdminBase


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class StaffRole(str, enum.Enum):
    OWNER = "owner"
    OPS = "ops"
    SUPPORT = "support"
    FINANCE = "finance"
    SECURITY = "security"
    CS = "cs"
    ANALYST = "analyst"


# ---------------------------------------------------------------------------
# 1. Identity (Staff Auth, Sessions, Invites)
# ---------------------------------------------------------------------------


class StaffUser(AdminBase):
    __tablename__ = "staff_users"

    id = Column(String(36), primary_key=True, default=_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    hashed_pw = Column(Text, nullable=False)
    role_id = Column(String(32), default=StaffRole.SUPPORT.value, nullable=False, index=True)
    assigned_tenant_ids = Column(Text, nullable=True)  # JSON array or null for fleet-wide
    mfa_enabled = Column(Boolean, default=False, nullable=False)
    mfa_secret_enc = Column(Text, nullable=True)  # Fernet-encrypted TOTP secret
    mfa_methods = Column(Text, default='["totp"]', nullable=False)
    recovery_codes_hash = Column(Text, nullable=True)  # JSON array of hashed one-time codes
    webauthn_credentials = Column(Text, nullable=True)  # JSON metadata list
    status = Column(String(24), default="active", nullable=False, index=True)  # active | suspended | offboarded
    last_login_at = Column(DateTime, nullable=True)
    last_login_ip = Column(String(64), nullable=True)
    failed_login_count = Column(Integer, default=0, nullable=False)
    created_by = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    sessions = relationship("StaffSession", back_populates="staff", cascade="all, delete-orphan")

    def get_assigned_tenants(self) -> list[str] | None:
        if not self.assigned_tenant_ids:
            return None
        try:
            parsed = json.loads(self.assigned_tenant_ids)
            if isinstance(parsed, list) and len(parsed) > 0:
                return [str(x) for x in parsed]
        except (json.JSONDecodeError, TypeError):
            pass
        return None

    def get_mfa_methods(self) -> list[str]:
        try:
            parsed = json.loads(self.mfa_methods or "[]")
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except (json.JSONDecodeError, TypeError):
            pass
        return ["totp"] if self.mfa_enabled else []


class StaffSession(AdminBase):
    __tablename__ = "staff_sessions"

    id = Column(String(36), primary_key=True, default=_uuid)
    staff_id = Column(String(36), ForeignKey("staff_users.id", ondelete="CASCADE"), nullable=False, index=True)
    refresh_jti = Column(String(64), unique=True, nullable=False, index=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    mfa_verified_at = Column(DateTime, nullable=True)
    last_step_up_at = Column(DateTime, nullable=True)
    last_activity_at = Column(DateTime, default=_now, nullable=False)
    idle_expires_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    staff = relationship("StaffUser", back_populates="sessions")


class StaffInvite(AdminBase):
    __tablename__ = "staff_invites"

    id = Column(String(36), primary_key=True, default=_uuid)
    staff_id = Column(String(36), ForeignKey("staff_users.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    invited_by = Column(String(36), nullable=True)
    expires_at = Column(DateTime, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


# ---------------------------------------------------------------------------
# 2. Tenancy & Provisioning
# ---------------------------------------------------------------------------


class Tenant(AdminBase):
    __tablename__ = "tenants"

    id = Column(String(36), primary_key=True, default=_uuid)
    owner_user_id = Column(String(36), unique=True, nullable=True, index=True)
    name = Column(String(160), nullable=False)
    slug = Column(String(120), unique=True, nullable=False, index=True)
    legal_name = Column(String(200), nullable=True)
    status = Column(String(32), default="active", nullable=False, index=True)
    # pending | provisioning | provisioning_failed | active | trial | past_due | soft_suspended | suspended | pending_deletion | deleted
    status_reason = Column(Text, nullable=True)
    status_changed_at = Column(DateTime, default=_now, nullable=False)
    status_changed_by = Column(String(36), nullable=True)
    region = Column(String(32), default="us-east-1", nullable=False)
    data_residency = Column(String(32), default="us-east-1", nullable=False)
    isolation_tier = Column(String(32), default="pooled_rls", nullable=False)
    # pooled_rls | dedicated_namespace | dedicated_collection | dedicated_infra
    kms_key_id = Column(String(120), nullable=True)
    kms_key_status = Column(String(32), default="active", nullable=False)
    byok_enabled = Column(Boolean, default=False, nullable=False)
    industry = Column(String(80), nullable=True)
    company_size = Column(String(40), nullable=True)
    country = Column(String(64), default="US", nullable=False)
    tags = Column(Text, default="[]", nullable=False)
    data_classification = Column(String(32), default="confidential", nullable=False)
    compliance_flags = Column(Text, default="[]", nullable=False)  # ["GDPR", "SOC2", "HIPAA"]
    csm_owner_id = Column(String(36), nullable=True)
    internal_notes = Column(Text, nullable=True)
    ingestion_paused = Column(Boolean, default=False, nullable=False)
    health_score = Column(Integer, default=85, nullable=False)
    deletion_scheduled_at = Column(DateTime, nullable=True)
    deletion_completed_at = Column(DateTime, nullable=True)
    deletion_certificate_id = Column(String(64), nullable=True)
    tombstone_name_hash = Column(String(64), nullable=True)
    created_via = Column(String(24), default="self_signup", nullable=False)  # self_signup | sales | api
    last_active_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False, index=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    def get_tags(self) -> list[str]:
        try:
            v = json.loads(self.tags or "[]")
            return [str(x) for x in v] if isinstance(v, list) else []
        except Exception:
            return []

    def get_compliance_flags(self) -> list[str]:
        try:
            v = json.loads(self.compliance_flags or "[]")
            return [str(x) for x in v] if isinstance(v, list) else []
        except Exception:
            return []


class TenantStatusHistory(AdminBase):
    __tablename__ = "tenant_status_history"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    from_status = Column(String(32), nullable=True)
    to_status = Column(String(32), nullable=False)
    reason = Column(Text, nullable=False)
    changed_by = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class TenantNote(AdminBase):
    __tablename__ = "tenant_notes"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    author_id = Column(String(36), nullable=False)
    author_email = Column(String(255), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class TenantProvisioningStep(AdminBase):
    __tablename__ = "tenant_provisioning_steps"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    step_order = Column(Integer, nullable=False)
    step_key = Column(String(64), nullable=False)
    step_label = Column(String(120), nullable=False)
    status = Column(String(24), default="completed", nullable=False)  # pending | running | completed | failed | rolled_back
    error_message = Column(Text, nullable=True)
    attempts = Column(Integer, default=1, nullable=False)
    started_at = Column(DateTime, default=_now, nullable=False)
    finished_at = Column(DateTime, nullable=True)


class AdminJob(AdminBase):
    __tablename__ = "admin_jobs"

    id = Column(String(36), primary_key=True, default=_uuid)
    job_type = Column(String(48), nullable=False, index=True)  # tenant_export | reindex | model_migration | crypto_shred | compliance_pack
    tenant_id = Column(String(36), nullable=True, index=True)
    status = Column(String(24), default="queued", nullable=False, index=True)  # queued | running | completed | failed | canceled
    progress = Column(Integer, default=0, nullable=False)
    payload_json = Column(Text, nullable=True)
    result_json = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    requested_by = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    finished_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# 3. Usage, COGS & Budgets
# ---------------------------------------------------------------------------


class UsageEvent(AdminBase):
    __tablename__ = "usage_events"

    usage_event_id = Column(String(64), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    kb_id = Column(String(36), nullable=True, index=True)
    api_key_id = Column(String(36), nullable=True)
    user_id = Column(String(36), nullable=True)
    event_type = Column(String(32), nullable=False, index=True)
    # query | llm_tokens | embedding_tokens | rerank_call | ingest_page | storage_snapshot | api_call
    model_id = Column(String(80), nullable=True)
    provider = Column(String(48), nullable=True)
    quantity = Column(Float, default=0.0, nullable=False)
    unit = Column(String(24), default="count", nullable=False)
    request_id = Column(String(64), nullable=True)
    trace_id = Column(String(64), nullable=True)
    occurred_at = Column(DateTime, default=_now, nullable=False, index=True)
    recorded_at = Column(DateTime, default=_now, nullable=False)
    environment = Column(String(12), default="live", nullable=False)


class UsageRollup(AdminBase):
    __tablename__ = "usage_rollups"
    __table_args__ = (UniqueConstraint("tenant_id", "period_type", "period_key", name="uq_rollup_tenant_period"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    period_type = Column(String(12), nullable=False)  # day | month
    period_key = Column(String(16), nullable=False, index=True)  # YYYY-MM-DD or YYYY-MM
    queries_count = Column(Integer, default=0, nullable=False)
    llm_input_tokens = Column(Integer, default=0, nullable=False)
    llm_output_tokens = Column(Integer, default=0, nullable=False)
    embedding_tokens = Column(Integer, default=0, nullable=False)
    rerank_calls = Column(Integer, default=0, nullable=False)
    ingested_pages = Column(Integer, default=0, nullable=False)
    storage_gb = Column(Float, default=0.0, nullable=False)
    vector_count = Column(Integer, default=0, nullable=False)
    api_calls = Column(Integer, default=0, nullable=False)
    cogs_cents = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class CostEvent(AdminBase):
    __tablename__ = "cost_events"

    cost_event_id = Column(String(36), primary_key=True, default=_uuid)
    usage_event_id = Column(String(64), nullable=True, index=True)
    tenant_id = Column(String(36), nullable=False, index=True)
    component = Column(String(24), nullable=False, index=True)
    # llm | embedding | rerank | vector_db | storage | compute | egress | connector
    unit_cost_usd = Column(Float, default=0.0, nullable=False)
    quantity = Column(Float, default=0.0, nullable=False)
    total_cost_usd = Column(Float, default=0.0, nullable=False)
    currency = Column(String(8), default="USD", nullable=False)
    price_version_id = Column(String(36), nullable=True)
    occurred_at = Column(DateTime, default=_now, nullable=False, index=True)


class TenantBudget(AdminBase):
    __tablename__ = "budgets"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), unique=True, nullable=True, index=True)  # null = global platform budget
    monthly_cap_usd = Column(Float, default=500.0, nullable=False)
    soft_threshold_pct = Column(Integer, default=80, nullable=False)
    hard_threshold_pct = Column(Integer, default=100, nullable=False)
    enforcement_policy = Column(String(24), default="alert_only", nullable=False)
    # alert_only | throttle | degrade_model | block | allow_overage
    fallback_model_id = Column(String(80), nullable=True)
    updated_by = Column(String(36), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class ProviderInvoice(AdminBase):
    __tablename__ = "provider_invoices"

    id = Column(String(36), primary_key=True, default=_uuid)
    provider = Column(String(64), nullable=False)
    period_month = Column(String(10), nullable=False)
    billed_amount_usd = Column(Float, nullable=False)
    computed_cogs_usd = Column(Float, nullable=False)
    status = Column(String(24), default="matched", nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


# ---------------------------------------------------------------------------
# 5. Platform Configuration
# ---------------------------------------------------------------------------


class ModelCatalogItem(AdminBase):
    __tablename__ = "model_catalog"

    model_id = Column(String(80), primary_key=True)
    provider = Column(String(48), nullable=False, index=True)
    model_name = Column(String(120), nullable=False)
    model_type = Column(String(24), nullable=False)  # llm | embedding | reranker
    status = Column(String(24), default="active", nullable=False)  # active | preview | deprecated | retired
    context_window = Column(Integer, default=8192, nullable=False)
    max_output_tokens = Column(Integer, default=2048, nullable=False)
    embedding_dimensions = Column(Integer, nullable=True)
    languages = Column(Text, default='["en"]', nullable=False)
    input_price_per_1m = Column(Float, default=0.0, nullable=False)
    output_price_per_1m = Column(Float, default=0.0, nullable=False)
    price_per_1k_calls = Column(Float, default=0.0, nullable=False)
    price_effective_from = Column(DateTime, default=_now, nullable=False)
    hipaa_eligible = Column(Boolean, default=False, nullable=False)
    baa_covered = Column(Boolean, default=False, nullable=False)
    zero_retention = Column(Boolean, default=True, nullable=False)
    no_training_guarantee = Column(Boolean, default=True, nullable=False)
    regions_available = Column(Text, default='["us-east-1","eu-west-1"]', nullable=False)
    deprecation_date = Column(DateTime, nullable=True)
    replacement_model_id = Column(String(80), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class PipelineTemplate(AdminBase):
    __tablename__ = "pipeline_templates"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(100), unique=True, nullable=False)
    description = Column(Text, nullable=True)
    active_version_id = Column(String(36), nullable=True)
    canary_version_id = Column(String(36), nullable=True)
    canary_percent = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class PipelineTemplateVersion(AdminBase):
    __tablename__ = "pipeline_template_versions"

    id = Column(String(36), primary_key=True, default=_uuid)
    template_id = Column(String(36), ForeignKey("pipeline_templates.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(Integer, nullable=False)
    status = Column(String(24), default="draft", nullable=False)  # draft | canary | published | retired
    config_json = Column(Text, nullable=False)
    changelog = Column(Text, nullable=True)
    created_by = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    published_at = Column(DateTime, nullable=True)


class TenantPipelineConfig(AdminBase):
    __tablename__ = "tenant_pipeline_configs"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), unique=True, nullable=False)
    template_id = Column(String(36), nullable=False)
    template_version_id = Column(String(36), nullable=True)
    overrides_json = Column(Text, default="{}", nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class ProviderCredentialRef(AdminBase):
    __tablename__ = "provider_credentials"

    id = Column(String(36), primary_key=True, default=_uuid)
    provider = Column(String(48), nullable=False)
    purpose = Column(String(32), nullable=False)  # llm | embedding | vector_db | email | sms | payment
    secret_ref = Column(String(160), nullable=False)  # Pointer ONLY — never raw secret
    priority = Column(Integer, default=1, nullable=False)
    rate_limit_tier = Column(String(48), default="standard", nullable=False)
    monthly_budget_usd = Column(Float, default=1000.0, nullable=False)
    status = Column(String(24), default="active", nullable=False)  # active | disabled | failover
    last_rotated_at = Column(DateTime, default=_now, nullable=False)
    rotation_due_at = Column(DateTime, nullable=True)
    last_health_check_at = Column(DateTime, nullable=True)
    last_health_status = Column(String(24), default="healthy", nullable=False)


class FeatureFlag(AdminBase):
    __tablename__ = "feature_flags"

    key = Column(String(80), primary_key=True)
    description = Column(Text, nullable=False)
    default_state = Column(Boolean, default=False, nullable=False)
    is_kill_switch = Column(Boolean, default=False, nullable=False)
    targeting_mode = Column(String(24), default="all", nullable=False)  # all | plans | tenants | percentage | regions
    targeting_json = Column(Text, default="{}", nullable=False)
    owner = Column(String(120), default="platform", nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class FeatureFlagHistory(AdminBase):
    __tablename__ = "feature_flag_history"

    id = Column(String(36), primary_key=True, default=_uuid)
    flag_key = Column(String(80), nullable=False, index=True)
    changed_by = Column(String(36), nullable=True)
    before_json = Column(Text, nullable=True)
    after_json = Column(Text, nullable=True)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class RateLimitRule(AdminBase):
    __tablename__ = "rate_limit_rules"

    id = Column(String(36), primary_key=True, default=_uuid)
    scope = Column(String(24), nullable=False)  # global | plan | tenant | key | endpoint
    target_id = Column(String(80), nullable=True)
    endpoint_pattern = Column(String(120), default="/chat", nullable=False)
    rps = Column(Integer, default=20, nullable=False)
    burst = Column(Integer, default=40, nullable=False)
    concurrency = Column(Integer, default=10, nullable=False)
    tokens_per_min = Column(Integer, default=100000, nullable=False)
    fair_share_weight = Column(Integer, default=100, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class MaintenanceWindow(AdminBase):
    __tablename__ = "maintenance_windows"

    id = Column(String(36), primary_key=True, default=_uuid)
    scope = Column(String(32), default="global", nullable=False)  # global | region:<name>
    mode = Column(String(24), default="read_only", nullable=False)  # read_only | full_maintenance
    enabled = Column(Boolean, default=False, nullable=False)
    message = Column(Text, nullable=False)
    scheduled_start = Column(DateTime, nullable=True)
    scheduled_end = Column(DateTime, nullable=True)
    updated_by = Column(String(36), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class Announcement(AdminBase):
    __tablename__ = "announcements"

    id = Column(String(36), primary_key=True, default=_uuid)
    title = Column(String(160), nullable=False)
    body = Column(Text, nullable=False)
    severity = Column(String(16), default="info", nullable=False)  # info | warning | critical
    target_scope = Column(String(32), default="all", nullable=False)
    target_values_json = Column(Text, default="[]", nullable=False)
    starts_at = Column(DateTime, default=_now, nullable=False)
    ends_at = Column(DateTime, nullable=True)
    active = Column(Boolean, default=True, nullable=False)
    created_by = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class SystemSetting(AdminBase):
    __tablename__ = "system_settings"

    key = Column(String(80), primary_key=True)
    value_json = Column(Text, nullable=False)
    category = Column(String(40), default="general", nullable=False)
    updated_by = Column(String(36), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


# ---------------------------------------------------------------------------
# 6. KB & Ingestion Operations
# ---------------------------------------------------------------------------


class IngestionJob(AdminBase):
    __tablename__ = "ingestion_jobs"

    job_id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    kb_id = Column(String(36), nullable=False, index=True)
    document_id = Column(String(36), nullable=True)
    job_type = Column(String(24), default="ingest", nullable=False)  # ingest | reindex | delete | sync
    status = Column(String(24), default="queued", nullable=False, index=True)  # queued | running | completed | failed | quarantined | canceled
    stage = Column(String(24), default="queued", nullable=False)  # queued | fetched | parsed | chunked | embedded | indexed
    attempts = Column(Integer, default=1, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    worker_id = Column(String(64), nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    dlq = Column(Boolean, default=False, nullable=False, index=True)
    estimated_cost_usd = Column(Float, default=0.0, nullable=False)
    actual_cost_usd = Column(Float, default=0.0, nullable=False)
    queued_at = Column(DateTime, default=_now, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class IndexVersion(AdminBase):
    __tablename__ = "index_versions"

    id = Column(String(36), primary_key=True, default=_uuid)
    kb_id = Column(String(36), nullable=False, index=True)
    tenant_id = Column(String(36), nullable=False, index=True)
    version_label = Column(String(32), nullable=False)
    embedding_model = Column(String(80), nullable=False)
    chunk_config_hash = Column(String(64), nullable=False)
    vector_count = Column(Integer, default=0, nullable=False)
    status = Column(String(24), default="active", nullable=False)  # building | active | retired
    swap_mode = Column(String(24), default="blue_green", nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class TenantConnector(AdminBase):
    __tablename__ = "connectors"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    kb_id = Column(String(36), nullable=True)
    connector_type = Column(String(48), nullable=False)  # gdrive | notion | confluence | s3 | web_crawl | sharepoint
    name = Column(String(120), nullable=False)
    auth_status = Column(String(24), default="connected", nullable=False)  # connected | expiring | expired | disabled
    token_expires_at = Column(DateTime, nullable=True)
    last_sync_at = Column(DateTime, nullable=True)
    last_sync_status = Column(String(24), default="success", nullable=False)
    next_sync_at = Column(DateTime, nullable=True)
    error_count = Column(Integer, default=0, nullable=False)
    docs_synced = Column(Integer, default=0, nullable=False)


class DeletionVerification(AdminBase):
    __tablename__ = "deletion_verifications"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    kb_id = Column(String(36), nullable=False)
    document_id = Column(String(36), nullable=True)
    resource_label = Column(String(255), nullable=False)
    vector_purged = Column(Boolean, default=False, nullable=False)
    object_store_purged = Column(Boolean, default=False, nullable=False)
    cache_purged = Column(Boolean, default=False, nullable=False)
    replica_purged = Column(Boolean, default=False, nullable=False)
    legal_hold_blocked = Column(Boolean, default=False, nullable=False)
    status = Column(String(24), default="pending", nullable=False)  # pending | verified | blocked | failed
    requested_at = Column(DateTime, default=_now, nullable=False)
    verified_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# 7. Keys & Webhooks
# ---------------------------------------------------------------------------


class PlatformAdminKey(AdminBase):
    __tablename__ = "platform_admin_keys"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(120), nullable=False)
    key_prefix = Column(String(24), nullable=False, index=True)
    hashed_key = Column(Text, nullable=False)
    scopes_json = Column(Text, default='["admin:read"]', nullable=False)
    created_by = Column(String(36), nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class WebhookEndpoint(AdminBase):
    __tablename__ = "webhook_endpoints"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    url = Column(String(500), nullable=False)
    events_json = Column(Text, default='["document.indexed","query.completed"]', nullable=False)
    secret_status = Column(String(24), default="configured", nullable=False)
    status = Column(String(24), default="active", nullable=False)  # active | disabled | degraded
    success_rate = Column(Float, default=100.0, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class WebhookDelivery(AdminBase):
    __tablename__ = "webhook_deliveries"

    id = Column(String(36), primary_key=True, default=_uuid)
    endpoint_id = Column(String(36), ForeignKey("webhook_endpoints.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(String(36), nullable=False, index=True)
    event_id = Column(String(64), nullable=False)
    event_type = Column(String(64), nullable=False)
    attempt = Column(Integer, default=1, nullable=False)
    response_code = Column(Integer, nullable=True)
    latency_ms = Column(Integer, default=0, nullable=False)
    status = Column(String(24), default="delivered", nullable=False)  # delivered | failed | dlq
    next_retry_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


# ---------------------------------------------------------------------------
# 8. Security, Isolation & Compliance
# ---------------------------------------------------------------------------


class IsolationTestRun(AdminBase):
    __tablename__ = "isolation_test_runs"

    run_id = Column(String(36), primary_key=True, default=_uuid)
    scenario = Column(String(120), nullable=False)
    tenant_a = Column(String(36), nullable=True)
    tenant_b = Column(String(36), nullable=True)
    result = Column(String(16), nullable=False)  # pass | fail
    leaked_records_count = Column(Integer, default=0, nullable=False)
    details_json = Column(Text, nullable=True)
    trace_id = Column(String(64), nullable=True)
    triggered_by = Column(String(36), nullable=True)
    started_at = Column(DateTime, default=_now, nullable=False)
    finished_at = Column(DateTime, default=_now, nullable=False)


class EncryptionRecord(AdminBase):
    __tablename__ = "encryption_records"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), unique=True, nullable=False)
    kms_key_id = Column(String(120), nullable=False)
    key_version = Column(Integer, default=1, nullable=False)
    byok = Column(Boolean, default=False, nullable=False)
    status = Column(String(24), default="active", nullable=False)  # active | rotating | destroyed
    created_at = Column(DateTime, default=_now, nullable=False)
    last_rotated_at = Column(DateTime, default=_now, nullable=False)
    next_rotation_due = Column(DateTime, nullable=True)


class PiiPolicy(AdminBase):
    __tablename__ = "pii_policies"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), unique=True, nullable=True)  # null = platform default
    entity_types_json = Column(Text, default='["EMAIL","PHONE","SSN","CREDIT_CARD"]', nullable=False)
    confidence_threshold = Column(Float, default=0.8, nullable=False)
    action_ingest = Column(String(16), default="redact", nullable=False)  # allow | flag | redact | block
    action_query = Column(String(16), default="flag", nullable=False)
    action_response = Column(String(16), default="redact", nullable=False)
    custom_patterns_json = Column(Text, default="[]", nullable=False)
    detections_30d = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class ComplianceFlag(AdminBase):
    __tablename__ = "compliance_flags"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    regime = Column(String(24), nullable=False)  # GDPR | HIPAA | SOC2
    status = Column(String(24), default="enabled", nullable=False)
    baa_signed_at = Column(DateTime, nullable=True)
    dpa_signed_at = Column(DateTime, nullable=True)
    evidence_links_json = Column(Text, default="[]", nullable=False)


class DsarRequest(AdminBase):
    __tablename__ = "dsar_requests"

    dsar_id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    request_type = Column(String(24), nullable=False)  # access | erasure | export
    subject_ref = Column(String(120), nullable=False)  # Redacted reference ID/hash
    status = Column(String(24), default="open", nullable=False)  # open | in_progress | completed | blocked_legal_hold
    received_at = Column(DateTime, default=_now, nullable=False)
    due_at = Column(DateTime, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    processed_by = Column(String(36), nullable=True)


class LegalHold(AdminBase):
    __tablename__ = "legal_holds"

    hold_id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    scope = Column(String(80), default="all_tenant_data", nullable=False)
    reason = Column(Text, nullable=False)
    placed_by = Column(String(36), nullable=False)
    placed_at = Column(DateTime, default=_now, nullable=False)
    released_at = Column(DateTime, nullable=True)
    released_by = Column(String(36), nullable=True)


class SubProcessor(AdminBase):
    __tablename__ = "sub_processors"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(120), unique=True, nullable=False)
    purpose = Column(String(160), nullable=False)
    data_types = Column(String(200), nullable=False)
    region = Column(String(64), nullable=False)
    dpa_url = Column(String(300), nullable=True)
    added_at = Column(DateTime, default=_now, nullable=False)


class ControlEvidence(AdminBase):
    __tablename__ = "control_evidence"

    control_id = Column(String(32), primary_key=True)
    framework = Column(String(24), nullable=False, index=True)  # SOC2 | GDPR | HIPAA
    title = Column(String(160), nullable=False)
    status = Column(String(24), default="passing", nullable=False)  # passing | attention | failing
    last_verified_at = Column(DateTime, default=_now, nullable=False)
    evidence_artifact_url = Column(String(300), nullable=True)
    owner = Column(String(80), nullable=False)


class SecurityFinding(AdminBase):
    __tablename__ = "security_findings"

    id = Column(String(36), primary_key=True, default=_uuid)
    title = Column(String(200), nullable=False)
    severity = Column(String(16), nullable=False)  # low | medium | high | critical
    status = Column(String(24), default="open", nullable=False)  # open | mitigating | resolved
    owner = Column(String(120), nullable=False)
    due_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


# ---------------------------------------------------------------------------
# 9. Governance: Hash-chained Audit Log, Break-Glass, Two-Person Approvals
# ---------------------------------------------------------------------------


class AdminAuditEvent(AdminBase):
    __tablename__ = "admin_audit_events"

    event_id = Column(String(36), primary_key=True, default=_uuid)
    sequence_number = Column(Integer, unique=True, nullable=False, index=True)
    timestamp = Column(DateTime, default=_now, nullable=False, index=True)
    actor_type = Column(String(24), default="staff", nullable=False)  # staff | tenant_user | system | api_key
    actor_id = Column(String(36), nullable=True, index=True)
    actor_role = Column(String(32), nullable=True)
    tenant_id = Column(String(36), nullable=True, index=True)
    action = Column(String(80), nullable=False, index=True)
    resource_type = Column(String(48), nullable=False)
    resource_id = Column(String(80), nullable=True)
    outcome = Column(String(16), default="success", nullable=False)  # success | denied | failed
    before_json = Column(Text, nullable=True)
    after_json = Column(Text, nullable=True)
    reason = Column(Text, nullable=True)
    ticket_ref = Column(String(80), nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    request_id = Column(String(64), nullable=True)
    session_id = Column(String(36), nullable=True)
    break_glass_session_id = Column(String(36), nullable=True)
    prev_hash = Column(String(64), nullable=False)
    hash = Column(String(64), nullable=False, index=True)


class BreakGlassSession(AdminBase):
    __tablename__ = "break_glass_sessions"

    session_id = Column(String(36), primary_key=True, default=_uuid)
    requested_by = Column(String(36), nullable=False, index=True)
    requested_by_email = Column(String(255), nullable=False)
    tenant_id = Column(String(36), nullable=False, index=True)
    scope = Column(String(160), nullable=False)  # e.g. kb:<id>, trace:<id>, doc:<id>
    justification = Column(Text, nullable=False)
    ticket_ref = Column(String(80), nullable=False)
    duration_minutes = Column(Integer, default=60, nullable=False)
    approved_by = Column(String(36), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    starts_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    status = Column(String(24), default="requested", nullable=False, index=True)
    # requested | active | expired | revoked | denied
    actions_taken_json = Column(Text, default="[]", nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class ApprovalRequest(AdminBase):
    __tablename__ = "approval_requests"

    approval_id = Column(String(36), primary_key=True, default=_uuid)
    action = Column(String(80), nullable=False, index=True)
    resource_type = Column(String(48), nullable=False)
    resource_id = Column(String(80), nullable=False)
    tenant_id = Column(String(36), nullable=True, index=True)
    requested_by = Column(String(36), nullable=False)
    requested_by_email = Column(String(255), nullable=False)
    reason = Column(Text, nullable=False)
    payload_json = Column(Text, default="{}", nullable=False)
    required_approvals = Column(Integer, default=1, nullable=False)
    approvals_json = Column(Text, default="[]", nullable=False)
    status = Column(String(24), default="pending", nullable=False, index=True)  # pending | approved | rejected | expired | executed
    approved_by = Column(String(36), nullable=True)
    decided_at = Column(DateTime, nullable=True)
    decision_note = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


# ---------------------------------------------------------------------------
# 10. Operations, Observability, Alerts & Incidents
# ---------------------------------------------------------------------------


class AlertRule(AdminBase):
    __tablename__ = "alert_rules"

    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(120), unique=True, nullable=False)
    description = Column(Text, nullable=True)
    metric = Column(String(64), nullable=False)
    condition = Column(String(16), default=">", nullable=False)
    threshold = Column(Float, nullable=False)
    window_minutes = Column(Integer, default=5, nullable=False)
    scope = Column(String(48), default="global", nullable=False)
    severity = Column(String(16), default="warning", nullable=False)  # info | warning | critical
    routing = Column(String(64), default="slack", nullable=False)
    silenced_until = Column(DateTime, nullable=True)
    owner = Column(String(80), default="ops", nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)


class AlertEvent(AdminBase):
    __tablename__ = "alerts"

    id = Column(String(36), primary_key=True, default=_uuid)
    rule_id = Column(String(36), nullable=True)
    title = Column(String(180), nullable=False)
    tenant_id = Column(String(36), nullable=True, index=True)
    service = Column(String(48), default="api", nullable=False)
    severity = Column(String(16), default="warning", nullable=False, index=True)
    status = Column(String(24), default="open", nullable=False, index=True)  # open | acknowledged | silenced | resolved
    acknowledged_by = Column(String(36), nullable=True)
    silenced_until = Column(DateTime, nullable=True)
    details = Column(Text, nullable=True)
    triggered_at = Column(DateTime, default=_now, nullable=False)
    resolved_at = Column(DateTime, nullable=True)


class Incident(AdminBase):
    __tablename__ = "incidents"

    id = Column(String(36), primary_key=True, default=_uuid)
    title = Column(String(180), nullable=False)
    severity = Column(String(16), default="sev2", nullable=False)  # sev1 | sev2 | sev3
    status = Column(String(24), default="investigating", nullable=False)  # investigating | identified | monitoring | resolved
    affected_tenants_json = Column(Text, default="[]", nullable=False)
    commander = Column(String(120), nullable=False)
    postmortem_link = Column(String(300), nullable=True)
    started_at = Column(DateTime, default=_now, nullable=False)
    resolved_at = Column(DateTime, nullable=True)


class IncidentUpdate(AdminBase):
    __tablename__ = "incident_updates"

    id = Column(String(36), primary_key=True, default=_uuid)
    incident_id = Column(String(36), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(24), nullable=False)
    message = Column(Text, nullable=False)
    author_id = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class ProviderStatusCheck(AdminBase):
    __tablename__ = "provider_status_checks"

    id = Column(String(36), primary_key=True, default=_uuid)
    provider = Column(String(48), nullable=False)
    region = Column(String(32), default="us-east-1", nullable=False)
    service_type = Column(String(24), default="llm", nullable=False)  # llm | embedding | vector_db | cache
    status = Column(String(24), default="operational", nullable=False)  # operational | degraded | outage | failover_active
    uptime_pct = Column(Float, default=99.98, nullable=False)
    p95_latency_ms = Column(Integer, default=180, nullable=False)
    error_429_rate = Column(Float, default=0.0, nullable=False)
    error_5xx_rate = Column(Float, default=0.0, nullable=False)
    failover_target = Column(String(48), nullable=True)
    checked_at = Column(DateTime, default=_now, nullable=False)


class PlatformLogEntry(AdminBase):
    __tablename__ = "platform_logs"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    request_id = Column(String(64), nullable=False, index=True)
    trace_id = Column(String(64), nullable=True, index=True)
    service = Column(String(32), nullable=False)
    severity = Column(String(16), default="info", nullable=False)
    error_code = Column(String(64), nullable=True)
    message_redacted = Column(Text, nullable=False)  # NEVER prompt or document text
    environment = Column(String(12), default="live", nullable=False)
    region = Column(String(32), default="us-east-1", nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False, index=True)


class ServiceTrace(AdminBase):
    __tablename__ = "service_traces"

    trace_id = Column(String(64), primary_key=True)
    tenant_id = Column(String(36), nullable=False, index=True)
    kb_id = Column(String(36), nullable=True)
    request_id = Column(String(64), nullable=False, index=True)
    model_id = Column(String(80), nullable=True)
    embed_ms = Column(Integer, default=12, nullable=False)
    retrieval_ms = Column(Integer, default=24, nullable=False)
    rerank_ms = Column(Integer, default=0, nullable=False)
    llm_ttft_ms = Column(Integer, default=140, nullable=False)
    total_ms = Column(Integer, default=320, nullable=False)
    retrieval_count = Column(Integer, default=5, nullable=False)
    error_code = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False, index=True)


# ---------------------------------------------------------------------------
# 11. Risk: Abuse & Fraud
# ---------------------------------------------------------------------------


class AbuseFlag(AdminBase):
    __tablename__ = "abuse_flags"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    flag_type = Column(String(32), nullable=False, index=True)  # signup_risk | usage_abuse | content_policy | payment_fraud
    risk_score = Column(Integer, default=50, nullable=False)
    signals_json = Column(Text, default="[]", nullable=False)
    category = Column(String(64), nullable=True)  # Metadata category only
    status = Column(String(24), default="open", nullable=False, index=True)  # open | reviewing | cleared | actioned
    reviewer_id = Column(String(36), nullable=True)
    resolution = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    resolved_at = Column(DateTime, nullable=True)


class BlocklistEntry(AdminBase):
    __tablename__ = "blocklists"

    id = Column(String(36), primary_key=True, default=_uuid)
    entry_type = Column(String(24), nullable=False, index=True)  # email | domain | ip | widget_origin
    value = Column(String(255), nullable=False)
    reason = Column(Text, nullable=False)
    added_by = Column(String(36), nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


# ---------------------------------------------------------------------------
# 12. Product Analytics
# ---------------------------------------------------------------------------


class CohortMetric(AdminBase):
    __tablename__ = "cohorts"

    id = Column(String(36), primary_key=True, default=_uuid)
    signup_month = Column(String(10), nullable=False, index=True)
    cohort_size = Column(Integer, default=0, nullable=False)
    m1_retained_pct = Column(Float, default=0.0, nullable=False)
    m2_retained_pct = Column(Float, default=0.0, nullable=False)
    m3_retained_pct = Column(Float, default=0.0, nullable=False)
    m6_retained_pct = Column(Float, default=0.0, nullable=False)


class NpsResponse(AdminBase):
    __tablename__ = "nps_responses"

    id = Column(String(36), primary_key=True, default=_uuid)
    tenant_id = Column(String(36), nullable=False, index=True)
    score = Column(Integer, nullable=False)  # 0..10
    category = Column(String(16), nullable=False)  # promoter | passive | detractor
    feedback_theme = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


Index("ix_admin_audit_tenant_ts", AdminAuditEvent.tenant_id, AdminAuditEvent.timestamp)
Index("ix_usage_events_tenant_ts", UsageEvent.tenant_id, UsageEvent.occurred_at)
Index("ix_cost_events_tenant_ts", CostEvent.tenant_id, CostEvent.occurred_at)
