"""Aggregate router for the Super Admin API."""

from fastapi import APIRouter

from admin.backend.routes import (
    abuse,
    analytics,
    audit_governance,
    auth,
    config,
    kb_ops,
    keys_webhooks,
    observability,
    overview,
    security_compliance,
    support,
    tenants,
    usage_cogs,
    users_staff,
)

admin_api_router = APIRouter()
admin_api_router.include_router(auth.router)
admin_api_router.include_router(overview.router)
admin_api_router.include_router(tenants.router)
admin_api_router.include_router(users_staff.router)
admin_api_router.include_router(usage_cogs.router)
admin_api_router.include_router(config.router)
admin_api_router.include_router(kb_ops.router)
admin_api_router.include_router(observability.router)
admin_api_router.include_router(security_compliance.router)
admin_api_router.include_router(audit_governance.router)
admin_api_router.include_router(support.router)
admin_api_router.include_router(keys_webhooks.router)
admin_api_router.include_router(abuse.router)
admin_api_router.include_router(analytics.router)
