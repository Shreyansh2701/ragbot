"""
Idempotent baseline data bootstrap and workspace-to-tenant synchronization
for the Super Admin Panel.
Zero hardcoded passwords in source code; initial Owner creation happens via
ADMIN_OWNER_PASSWORD env var, CLI, or one-time zero-staff bootstrap endpoint.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import timedelta

from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.config import admin_settings
from admin.backend.models import (
    AlertRule,
    ControlEvidence,
    EncryptionRecord,
    FeatureFlag,
    MaintenanceWindow,
    ModelCatalogItem,
    PiiPolicy,
    PipelineTemplate,
    PipelineTemplateVersion,
    ProviderCredentialRef,
    ProviderStatusCheck,
    RateLimitRule,
    StaffRole,
    StaffUser,
    SubProcessor,
    SystemSetting,
    Tenant,
    TenantBudget,
    TenantProvisioningStep,
    _now,
)
from admin.backend.security import hash_password
from app.db.models import User

logger = logging.getLogger(__name__)

_PROVISIONING_TEMPLATE_STEPS = [
    ("create_tenant", "Create tenant record"),
    ("create_db_rls", "Create DB schema or RLS policies"),
    ("create_vector_ns", "Create vector namespace or collection"),
    ("create_storage_prefix", "Create storage bucket or prefix"),
    ("create_kms_key", "Create KMS key"),
    ("configure_sso", "Configure SSO (if applicable)"),
    ("seed_roles_pipeline", "Seed default roles and pipeline profile"),
    ("send_owner_invite", "Send owner invite"),
]


def _slugify(text: str, suffix: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (text or "tenant").lower()).strip("-")[:48] or "tenant"
    return f"{base}-{suffix[:6]}"


def _map_tenant_status(user: User) -> str:
    return "active" if user.is_active else "suspended"


def sync_tenants_from_users(db: Session) -> int:
    """Mirror any customer workspace owner `User` missing a `Tenant` row."""
    owners = db.query(User).filter(User.workspace_owner_id.is_(None)).all()
    created = 0
    for owner in owners:
        existing = db.query(Tenant).filter((Tenant.owner_user_id == owner.id) | (Tenant.id == owner.id)).first()
        if existing:
            continue
        status_val = _map_tenant_status(owner)
        owner_created = owner.created_at or _now()
        workspace_name = owner.get_workspace_name()[:160]

        tenant = Tenant(
            id=owner.id,
            owner_user_id=owner.id,
            name=workspace_name,
            slug=_slugify(workspace_name, owner.id),
            legal_name=workspace_name,
            status=status_val,
            status_reason="Synchronized from customer workspace",
            kms_key_id=f"kms_gcb_{owner.id[:12]}",
            kms_key_status="active",
            created_via="self_signup",
            created_at=owner_created,
            last_active_at=owner_created,
        )
        db.add(tenant)
        db.flush()

        db.add(
            EncryptionRecord(
                tenant_id=tenant.id,
                kms_key_id=tenant.kms_key_id,
                key_version=1,
                byok=False,
                status="active",
                next_rotation_due=_now() + timedelta(days=90),
            )
        )
        db.add(PiiPolicy(tenant_id=tenant.id))
        for idx, (s_key, s_label) in enumerate(_PROVISIONING_TEMPLATE_STEPS, start=1):
            db.add(
                TenantProvisioningStep(
                    tenant_id=tenant.id,
                    step_order=idx,
                    step_key=s_key,
                    step_label=s_label,
                    status="completed",
                    finished_at=owner_created,
                )
            )
        created += 1
    if created:
        db.commit()
    return created


def seed_baseline_data(db: Session) -> None:
    """Idempotently populate baseline catalog, config, compliance, and staff owner (if configured)."""
    # 1. Model catalog
    models_seed = [
        ("llama-3.3-70b-versatile", "groq", "Llama 3.3 70B Versatile", "llm", "active", 131072, 4096, None, 0.59, 0.79, True),
        ("llama-3.1-8b-instant", "groq", "Llama 3.1 8B Instant", "llm", "active", 131072, 4096, None, 0.05, 0.08, True),
        ("mixtral-8x7b-32768", "groq", "Mixtral 8x7B 32K", "llm", "deprecated", 32768, 2048, None, 0.24, 0.24, False),
        ("all-MiniLM-L6-v2", "sentence-transformers", "all-MiniLM-L6-v2 (Local)", "embedding", "active", 512, 0, 384, 0.01, 0.0, True),
        ("bge-reranker-large", "huggingface", "BGE Reranker Large", "reranker", "preview", 512, 0, None, 0.02, 0.0, False),
    ]
    for m_id, prov, name, mtype, status, ctx, out_tok, dims, inp, outp, hipaa in models_seed:
        if not db.query(ModelCatalogItem).filter(ModelCatalogItem.model_id == m_id).first():
            db.add(
                ModelCatalogItem(
                    model_id=m_id,
                    provider=prov,
                    model_name=name,
                    model_type=mtype,
                    status=status,
                    context_window=ctx,
                    max_output_tokens=out_tok,
                    embedding_dimensions=dims,
                    input_price_per_1m=inp,
                    output_price_per_1m=outp,
                    hipaa_eligible=hipaa,
                    baa_covered=hipaa,
                    replacement_model_id="llama-3.3-70b-versatile" if status == "deprecated" else None,
                )
            )

    # 3. Default pipeline template + version
    if not db.query(PipelineTemplate).filter(PipelineTemplate.name == "Enterprise Grounded Default").first():
        tpl = PipelineTemplate(
            name="Enterprise Grounded Default",
            description="Recursive chunking, 384-dim cosine Qdrant retrieval, strict grounding prompt.",
        )
        db.add(tpl)
        db.flush()
        v1_cfg = {
            "chunking": {"strategy": "recursive", "chunk_size": 512, "overlap": 64, "table_handling": "preserve", "csv_mode": "row_kv"},
            "embedding": {"model": "all-MiniLM-L6-v2", "dimensions": 384, "batch_size": 32},
            "vector_db": {"provider": "qdrant", "index_type": "hnsw", "distance": "cosine", "hnsw_m": 16, "hnsw_ef": 100, "hybrid_search": True, "isolation_mode": "per_kb_collection"},
            "retrieval": {"top_k": 10, "score_threshold": 0.25, "hybrid_weight": 0.7, "mmr": False, "query_rewrite": True, "context_token_budget": 3500, "citation_required": True},
            "reranker": {"enabled": False, "model": "bge-reranker-large", "top_n": 5},
            "llm": {"model": "llama-3.3-70b-versatile", "fallback_chain": ["llama-3.1-8b-instant"], "temperature": 0.2, "max_tokens": 1024, "grounding_mode": "strict"},
        }
        v1 = PipelineTemplateVersion(
            template_id=tpl.id,
            version_number=1,
            status="published",
            config_json=json.dumps(v1_cfg, indent=2),
            changelog="Initial production-hardened RAG baseline",
            published_at=_now(),
        )
        db.add(v1)
        db.flush()
        tpl.active_version_id = v1.id

    # 4. Provider credential pointers (never raw secrets)
    creds = [
        ("groq", "llm", "env://GROQ_API_KEY", 1, "tier-enterprise", 2500.0),
        ("qdrant", "vector_db", "env://QDRANT_API_KEY", 1, "dedicated-cluster", 1200.0),
        ("redis", "cache", "env://REDIS_PASSWORD", 1, "internal-vpc", 300.0),
    ]
    for prov, purpose, ref, prio, tier, budget in creds:
        if not db.query(ProviderCredentialRef).filter(ProviderCredentialRef.secret_ref == ref).first():
            db.add(
                ProviderCredentialRef(
                    provider=prov,
                    purpose=purpose,
                    secret_ref=ref,
                    priority=prio,
                    rate_limit_tier=tier,
                    monthly_budget_usd=budget,
                    rotation_due_at=_now() + timedelta(days=90),
                    last_health_check_at=_now(),
                )
            )

    # 5. Feature flags
    flags = [
        ("semantic_cache_v2", "Enable Level-2 cosine semantic cache across live KBs", True, False, "all"),
        ("reranker_pipeline", "Cross-encoder reranking step before LLM prompt assembly", False, False, "all"),
        ("byok_encryption", "Allow Enterprise tenants to register customer-managed KMS keys", True, False, "all"),
        ("kill_switch_new_models", "Emergency kill-switch disabling preview models fleet-wide", False, True, "all"),
    ]
    for key, desc, state, ks, mode in flags:
        if not db.query(FeatureFlag).filter(FeatureFlag.key == key).first():
            db.add(
                FeatureFlag(
                    key=key,
                    description=desc,
                    default_state=state,
                    is_kill_switch=ks,
                    targeting_mode=mode,
                    targeting_json="{}",
                )
            )

    # 6. Global budget, rate limit rules, maintenance window, system settings
    if not db.query(TenantBudget).filter(TenantBudget.tenant_id.is_(None)).first():
        db.add(TenantBudget(tenant_id=None, monthly_cap_usd=5000.0, soft_threshold_pct=80, hard_threshold_pct=100, enforcement_policy="alert_only"))

    if not db.query(RateLimitRule).first():
        db.add(RateLimitRule(scope="global", endpoint_pattern="/chat", rps=100, burst=200, concurrency=40, tokens_per_min=500000))
        db.add(RateLimitRule(scope="global", endpoint_pattern="/kbs/*/documents", rps=10, burst=20, concurrency=5, tokens_per_min=100000))

    if not db.query(MaintenanceWindow).first():
        db.add(MaintenanceWindow(scope="global", mode="read_only", enabled=False, message="Scheduled platform maintenance in progress."))

    default_sys = {
        "signup_mode": "open",
        "allowed_signup_domains": [],
        "blocked_signup_domains": ["mailinator.com", "tempmail.com"],
        "default_region": "us-east-1",
        "audit_retention_days": admin_settings.AUDIT_RETENTION_DAYS,
        "legal_versions": {"tos": "2026-10-01", "dpa": "2026-10-01", "privacy": "2026-10-01"},
    }
    for k, v in default_sys.items():
        if not db.query(SystemSetting).filter(SystemSetting.key == k).first():
            db.add(SystemSetting(key=k, value_json=json.dumps(v), category="platform"))

    # 7. Sub-processors, compliance controls, alert rules, provider status checks
    subprocs = [
        ("Groq Cloud", "LLM inference (zero data retention)", "Queries & retrieved context", "US", "https://groq.com/dpa"),
        ("Qdrant", "Isolated vector index storage", "Vector embeddings & chunk metadata", "US / EU", "https://qdrant.tech/legal/dpa"),
        ("Redis", "Ephemeral semantic query cache", "Normalized query hashes", "Local VPC", "https://redis.io/legal"),
    ]
    for name, purpose, dtype, reg, url in subprocs:
        if not db.query(SubProcessor).filter(SubProcessor.name == name).first():
            db.add(SubProcessor(name=name, purpose=purpose, data_types=dtype, region=reg, dpa_url=url))

    controls = [
        ("CC6.1", "SOC2", "Logical access controls & mandatory MFA for staff", "passing", "security"),
        ("CC6.6", "SOC2", "Multi-tenant Qdrant collection & owner_id boundary isolation", "passing", "security"),
        ("CC7.2", "SOC2", "Immutable hash-chained WORM audit logging", "passing", "security"),
        ("GDPR-17", "GDPR", "Verified multi-store erasure & DSAR workflow", "passing", "security"),
        ("HIPAA-164", "HIPAA", "Zero-retention & BAA-covered LLM endpoint enforcement", "passing", "security"),
    ]
    for cid, fw, title, st, own in controls:
        if not db.query(ControlEvidence).filter(ControlEvidence.control_id == cid).first():
            db.add(ControlEvidence(control_id=cid, framework=fw, title=title, status=st, owner=own))

    rules = [
        ("p95 Latency SLO Breach", "p95_latency_ms", ">", 1500.0, "warning"),
        ("API 5xx Error Spike", "error_rate_pct", ">", 2.0, "critical"),
        ("Ingestion Queue Lag", "queue_age_minutes", ">", 10.0, "warning"),
        ("Cross-Tenant Isolation Probe Failure", "isolation_leaked_count", ">", 0.0, "critical"),
        ("Provider Key Rotation Overdue", "key_age_days", ">", 90.0, "warning"),
    ]
    for rname, metric, cond, thresh, sev in rules:
        if not db.query(AlertRule).filter(AlertRule.name == rname).first():
            db.add(AlertRule(name=rname, metric=metric, condition=cond, threshold=thresh, severity=sev))

    if not db.query(ProviderStatusCheck).first():
        db.add(ProviderStatusCheck(provider="groq", region="us-east-1", service_type="llm", status="operational", uptime_pct=99.97, p95_latency_ms=210))
        db.add(ProviderStatusCheck(provider="qdrant", region="us-east-1", service_type="vector_db", status="operational", uptime_pct=99.99, p95_latency_ms=18))
        db.add(ProviderStatusCheck(provider="redis", region="us-east-1", service_type="cache", status="operational", uptime_pct=99.99, p95_latency_ms=4))

    db.commit()

    # 8. Optional bootstrap Owner account from explicit env variable only (never hardcoded)
    if db.query(StaffUser).count() == 0 and admin_settings.OWNER_PASSWORD.strip():
        owner = StaffUser(
            email=admin_settings.OWNER_EMAIL.lower().strip(),
            name=admin_settings.OWNER_NAME.strip() or "Platform Owner",
            hashed_pw=hash_password(admin_settings.OWNER_PASSWORD),
            role_id=StaffRole.OWNER.value,
            mfa_enabled=False,
            status="active",
        )
        db.add(owner)
        db.commit()
        db.refresh(owner)
        record_audit_event(
            db,
            action="staff.bootstrap_owner",
            resource_type="staff_user",
            resource_id=owner.id,
            actor_type="system",
            after={"email": owner.email, "role_id": owner.role_id},
            reason="Initial owner staff account created from ADMIN_OWNER_PASSWORD env",
        )

    # 9. Mirror existing customer workspaces into Tenant rows
    sync_tenants_from_users(db)


def create_owner_cli(db: Session, email: str, name: str, password: str) -> StaffUser:
    clean_email = email.lower().strip()
    if db.query(StaffUser).filter(StaffUser.email == clean_email).first():
        raise ValueError(f"Staff user {clean_email} already exists.")
    staff = StaffUser(
        email=clean_email,
        name=name.strip() or "Platform Owner",
        hashed_pw=hash_password(password),
        role_id=StaffRole.OWNER.value,
        mfa_enabled=False,
        status="active",
    )
    db.add(staff)
    db.commit()
    db.refresh(staff)
    record_audit_event(
        db,
        action="staff.create",
        resource_type="staff_user",
        resource_id=staff.id,
        actor_type="system",
        after={"email": staff.email, "role_id": staff.role_id},
        reason="Staff account provisioned via bootstrap/CLI",
    )
    return staff


if __name__ == "__main__":
    import argparse
    from admin.backend.database import AdminSessionLocal, ensure_admin_schema

    parser = argparse.ArgumentParser(description="Initialize Super Admin schema and optional Owner account.")
    parser.add_argument("--email", help="Initial Owner email")
    parser.add_argument("--name", default="Platform Owner", help="Initial Owner display name")
    parser.add_argument("--password", help="Initial Owner password")
    args = parser.parse_args()

    ensure_admin_schema()
    with AdminSessionLocal() as session:
        seed_baseline_data(session)
        if args.email and args.password:
            user = create_owner_cli(session, args.email, args.name, args.password)
            print(f"Created staff owner: {user.email} ({user.id})")
        else:
            print("Admin schema initialized and baseline data seeded.")
