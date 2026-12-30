"""
Module 6: Usage, COGS and Margin endpoints.
Strict role boundary: Support & CS only see usage metrics (NEVER COGS/margins).
Cost & margin data is never shown to tenants.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.database import get_admin_db, sanitize_csv_cell
from admin.backend.dependencies import StaffContext, enforce_tenant_scope, require_permission
from admin.backend.models import (
    CostEvent,
    Tenant,
    TenantBudget,
    UsageEvent,
    UsageRollup,
)
from admin.backend.schemas import BudgetUpdateRequest
from admin.backend.security import has_permission
from admin.backend.seed import sync_tenants_from_users
from app.db.models import ChatTrace, DocumentRecord

router = APIRouter(tags=["Usage, COGS & Margin"])


@router.get("/admin/usage")
async def get_usage_explorer(
    tenant_id: Optional[str] = None,
    ctx: StaffContext = Depends(require_permission("usage_cogs", {"R", "R_USAGE_ONLY"})),
    db: Session = Depends(get_admin_db),
) -> Dict[str, Any]:
    sync_tenants_from_users(db)
    include_cogs = has_permission(ctx.role, "usage_cogs", "R")

    assigned = ctx.staff.get_assigned_tenants()
    t_q = db.query(Tenant)
    if assigned is not None:
        t_q = t_q.filter(Tenant.id.in_(assigned))
    tenants = t_q.all()
    if tenant_id:
        enforce_tenant_scope(ctx, tenant_id)
        tenants = [t for t in tenants if t.id == tenant_id]

    quota_monitor = []
    for t in tenants:
        owner_id = t.owner_user_id or t.id
        queries = db.query(ChatTrace).filter(ChatTrace.owner_id == owner_id).count()
        docs = db.query(DocumentRecord).filter(DocumentRecord.owner_id == owner_id, DocumentRecord.stage != "purged").all()
        storage_bytes = sum(d.size_bytes or 0 for d in docs)
        quota_monitor.append(
            {
                "tenant_id": t.id,
                "tenant_name": t.name,
                "queries_count": queries,
                "storage_mb": round(storage_bytes / (1024 * 1024), 2),
                "documents_count": len(docs),
            }
        )

    events_q = db.query(UsageEvent)
    if assigned is not None:
        events_q = events_q.filter(UsageEvent.tenant_id.in_(assigned))
    if tenant_id:
        events_q = events_q.filter(UsageEvent.tenant_id == tenant_id)
    events = events_q.order_by(UsageEvent.occurred_at.desc()).limit(100).all()

    global_budget = db.query(TenantBudget).filter(TenantBudget.tenant_id.is_(None)).first()

    return {
        "include_cogs": include_cogs,
        "quota_monitor": sorted(quota_monitor, key=lambda x: x["queries_count"], reverse=True),
        "recent_events": [
            {
                "usage_event_id": e.usage_event_id,
                "tenant_id": e.tenant_id,
                "kb_id": e.kb_id,
                "event_type": e.event_type,
                "model_id": e.model_id,
                "quantity": e.quantity,
                "unit": e.unit,
                "environment": e.environment,
                "occurred_at": e.occurred_at.isoformat(),
            }
            for e in events
        ],
        "global_budget": (
            {
                "monthly_cap_usd": global_budget.monthly_cap_usd,
                "soft_threshold_pct": global_budget.soft_threshold_pct,
                "hard_threshold_pct": global_budget.hard_threshold_pct,
                "enforcement_policy": global_budget.enforcement_policy,
            }
            if (include_cogs and global_budget)
            else None
        ),
    }


@router.get("/admin/cogs")
async def get_cogs_breakdown(
    ctx: StaffContext = Depends(require_permission("usage_cogs", "R")),
    db: Session = Depends(get_admin_db),
):
    """COGS by component and provider invoice reconciliation (strictly forbidden for Support/CS)."""
    assigned = ctx.staff.get_assigned_tenants()
    cost_q = db.query(CostEvent)
    if assigned is not None:
        cost_q = cost_q.filter(CostEvent.tenant_id.in_(assigned))
    costs = cost_q.all()
    by_comp: Dict[str, float] = {c: 0.0 for c in ("llm", "embedding", "rerank", "vector_db", "storage", "compute", "egress")}
    for ev in costs:
        by_comp[ev.component] = round(by_comp.get(ev.component, 0.0) + ev.total_cost_usd, 4)
    return {
        "total_cogs_usd": round(sum(by_comp.values()), 2),
        "by_component": by_comp,
        "provider_invoices": [],
    }


@router.get("/admin/margins")
async def get_tenant_margins(
    ctx: StaffContext = Depends(require_permission("usage_cogs", "R")),
    db: Session = Depends(get_admin_db),
):
    sync_tenants_from_users(db)
    assigned = ctx.staff.get_assigned_tenants()
    t_q = db.query(Tenant)
    cost_q = db.query(CostEvent)
    roll_q = db.query(UsageRollup).filter(UsageRollup.period_type == "month")
    if assigned is not None:
        t_q = t_q.filter(Tenant.id.in_(assigned))
        cost_q = cost_q.filter(CostEvent.tenant_id.in_(assigned))
        roll_q = roll_q.filter(UsageRollup.tenant_id.in_(assigned))
    tenants = t_q.all()
    costs = cost_q.all()
    rollups = roll_q.all()

    rows = []
    for t in tenants:
        owner_id = t.owner_user_id or t.id
        cogs_usd = round(sum(c.total_cost_usd for c in costs if c.tenant_id == t.id), 4)
        if cogs_usd == 0.0:
            cogs_usd = round(sum(r.cogs_cents for r in rollups if r.tenant_id == t.id) / 100.0, 4)
        q_cnt = db.query(ChatTrace).filter(ChatTrace.owner_id == owner_id).count()
        rows.append(
            {
                "tenant_id": t.id,
                "tenant_name": t.name,
                "queries_count": q_cnt,
                "cogs_usd": cogs_usd,
                "cost_per_query_usd": round(cogs_usd / max(1, q_cnt), 5),
            }
        )
    return {"items": sorted(rows, key=lambda r: r["cogs_usd"], reverse=True)}


@router.put("/admin/tenants/{tenant_id}/budget")
async def update_tenant_budget(
    tenant_id: str,
    body: BudgetUpdateRequest,
    ctx: StaffContext = Depends(require_permission("usage_cogs", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found.")
    enforce_tenant_scope(ctx, tenant.id)
    budget = db.query(TenantBudget).filter(TenantBudget.tenant_id == tenant.id).first()
    if budget:
        budget.monthly_cap_usd = body.monthly_cap_usd
        budget.soft_threshold_pct = body.soft_threshold_pct
        budget.hard_threshold_pct = body.hard_threshold_pct
        budget.enforcement_policy = body.enforcement_policy
        budget.fallback_model_id = body.fallback_model_id
        budget.updated_by = ctx.staff.id
    else:
        budget = TenantBudget(
            tenant_id=tenant.id,
            monthly_cap_usd=body.monthly_cap_usd,
            soft_threshold_pct=body.soft_threshold_pct,
            hard_threshold_pct=body.hard_threshold_pct,
            enforcement_policy=body.enforcement_policy,
            fallback_model_id=body.fallback_model_id,
            updated_by=ctx.staff.id,
        )
        db.add(budget)
    db.commit()
    record_audit_event(
        db,
        action="usage.budget_updated",
        resource_type="budget",
        resource_id=budget.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        after={"monthly_cap_usd": body.monthly_cap_usd, "enforcement_policy": body.enforcement_policy},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"tenant_id": tenant.id, "monthly_cap_usd": budget.monthly_cap_usd, "enforcement_policy": budget.enforcement_policy}


@router.get("/admin/usage/export")
async def export_usage_csv(
    ctx: StaffContext = Depends(require_permission("usage_cogs", {"R", "R_USAGE_ONLY"})),
    db: Session = Depends(get_admin_db),
):
    include_cogs = has_permission(ctx.role, "usage_cogs", "R")
    roll_q = db.query(UsageRollup)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        roll_q = roll_q.filter(UsageRollup.tenant_id.in_(assigned))
    rollups = roll_q.order_by(UsageRollup.period_key.desc()).limit(500).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = ["tenant_id", "period_type", "period_key", "queries_count", "llm_input_tokens", "llm_output_tokens", "storage_gb"]
    if include_cogs:
        header.append("cogs_cents")
    writer.writerow(header)
    for r in rollups:
        row = [sanitize_csv_cell(v) for v in (r.tenant_id, r.period_type, r.period_key, r.queries_count, r.llm_input_tokens, r.llm_output_tokens, r.storage_gb)]
        if include_cogs:
            row.append(r.cogs_cents)
        writer.writerow(row)
    record_audit_event(
        db,
        action="usage.export",
        resource_type="usage_rollup",
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        after={"rows": len(rollups)},
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return Response(content=buf.getvalue(), media_type="text/csv")
