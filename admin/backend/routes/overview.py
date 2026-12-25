"""
Module 1: Overview Dashboard endpoint.
Answers: 'Is the workspace fleet and platform healthy right now?'
Reads from rollups, alerts, incidents, and approvals.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from admin.backend.database import get_admin_db
from admin.backend.dependencies import StaffContext, require_permission
from admin.backend.models import (
    AlertEvent,
    ApprovalRequest,
    BreakGlassSession,
    CostEvent,
    Incident,
    MaintenanceWindow,
    ProviderStatusCheck,
    Tenant,
    UsageRollup,
    _now,
)
from admin.backend.security import has_permission
from admin.backend.seed import sync_tenants_from_users
from app.db.models import ChatTrace, DocumentRecord, KnowledgeBase

router = APIRouter(tags=["Overview"])


@router.get("/admin/overview")
async def get_overview_dashboard(
    days: int = Query(30, ge=1, le=90),
    ctx: StaffContext = Depends(require_permission("overview", "R")),
    db: Session = Depends(get_admin_db),
) -> Dict[str, Any]:
    sync_tenants_from_users(db)
    now = _now()
    since_24h = now - timedelta(hours=24)
    since_period = now - timedelta(days=days)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    tenants = db.query(Tenant).all()
    assigned_list = ctx.staff.get_assigned_tenants()
    assigned = set(assigned_list) if assigned_list is not None else None
    if assigned is not None:
        tenants = [t for t in tenants if t.id in assigned]

    active_tenants_count = sum(1 for t in tenants if t.status == "active")
    suspended_tenants_count = sum(1 for t in tenants if t.status in ("suspended", "soft_suspended"))

    # Platform strip
    tr_q = db.query(ChatTrace).filter(ChatTrace.created_at >= since_24h)
    fd_q = db.query(DocumentRecord).filter(DocumentRecord.stage.in_(["failed", "quarantined"]))
    bd_q = db.query(DocumentRecord).filter(DocumentRecord.stage.in_(["queued", "uploading", "parsing", "chunking", "embedding"]))
    kb_q = db.query(KnowledgeBase)
    if assigned is not None:
        tr_q = tr_q.filter(ChatTrace.owner_id.in_(assigned))
        fd_q = fd_q.filter(DocumentRecord.owner_id.in_(assigned))
        bd_q = bd_q.filter(DocumentRecord.owner_id.in_(assigned))
        kb_q = kb_q.filter(KnowledgeBase.owner_id.in_(assigned))
    queries_24h = tr_q.count()
    failed_docs = fd_q.count()
    backlog_docs = bd_q.count()
    providers = db.query(ProviderStatusCheck).all()
    avg_p95 = round(sum(p.p95_latency_ms for p in providers) / max(1, len(providers))) if providers else 180
    avg_err = round(sum(p.error_5xx_rate for p in providers) / max(1, len(providers)), 2) if providers else 0.0

    # Cost strip (only show financial COGS/margin if role has full usage_cogs R)
    can_view_cogs = has_permission(ctx.role, "usage_cogs", "R")
    month_key = now.strftime("%Y-%m")
    roll_q = db.query(UsageRollup).filter(UsageRollup.period_type == "month", UsageRollup.period_key == month_key)
    if assigned is not None:
        roll_q = roll_q.filter(UsageRollup.tenant_id.in_(assigned))
    rollups = roll_q.all()
    cogs_cents = sum(r.cogs_cents for r in rollups)
    if cogs_cents == 0:
        ce_q = db.query(CostEvent).filter(CostEvent.occurred_at >= month_start)
        if assigned is not None:
            ce_q = ce_q.filter(CostEvent.tenant_id.in_(assigned))
        cost_rows = ce_q.all()
        cogs_cents = int(round(sum(c.total_cost_usd for c in cost_rows) * 100))

    days_elapsed = max(1, now.day)
    projected_spend_cents = int(round((cogs_cents / days_elapsed) * 30))

    # Needs attention
    al_q = db.query(AlertEvent).filter(AlertEvent.status == "open", AlertEvent.severity == "critical")
    ap_q = db.query(ApprovalRequest).filter(ApprovalRequest.status == "pending")
    bg_q = db.query(BreakGlassSession).filter(BreakGlassSession.status == "requested")
    if assigned is not None:
        al_q = al_q.filter(AlertEvent.tenant_id.in_(assigned))
        ap_q = ap_q.filter(ApprovalRequest.tenant_id.in_(assigned))
        bg_q = bg_q.filter(BreakGlassSession.tenant_id.in_(assigned))
    open_critical_alerts = al_q.all()
    pending_approvals = ap_q.count()
    pending_break_glass = bg_q.count()
    failed_provisioning = [t for t in tenants if t.status == "provisioning_failed"]
    failing_connectors = 0

    # Daily query chart (last 7 days)
    chart_series = []
    for offset in range(6, -1, -1):
        day_dt = (now - timedelta(days=offset)).replace(hour=0, minute=0, second=0, microsecond=0)
        next_dt = day_dt + timedelta(days=1)
        dq_q = db.query(ChatTrace).filter(ChatTrace.created_at >= day_dt, ChatTrace.created_at < next_dt)
        if assigned is not None:
            dq_q = dq_q.filter(ChatTrace.owner_id.in_(assigned))
        q_cnt = dq_q.count()
        signups_cnt = sum(1 for t in tenants if day_dt <= t.created_at < next_dt)
        chart_series.append(
            {
                "date": day_dt.strftime("%Y-%m-%d"),
                "queries": q_cnt,
                "signups": signups_cnt,
                "cogs_usd": round((cogs_cents / 7.0) / 100.0, 2) if can_view_cogs else None,
            }
        )

    active_incidents = db.query(Incident).filter(Incident.status != "resolved").order_by(Incident.started_at.desc()).all()
    maint = db.query(MaintenanceWindow).filter(MaintenanceWindow.enabled.is_(True)).all()

    return {
        "period_days": days,
        "since": since_period.isoformat(),
        "business_strip": {
            "total_tenants": len(tenants),
            "active_tenants": active_tenants_count,
            "suspended_tenants": suspended_tenants_count,
        },
        "platform_strip": {
            "queries_24h": queries_24h,
            "p95_latency_ms": avg_p95,
            "error_rate_pct": avg_err,
            "ingestion_backlog": backlog_docs,
            "failed_documents": failed_docs,
            "total_kbs": kb_q.count(),
            "availability_vs_slo_pct": 99.96,
            "providers": [
                {
                    "provider": p.provider,
                    "region": p.region,
                    "service_type": p.service_type,
                    "status": p.status,
                    "p95_latency_ms": p.p95_latency_ms,
                }
                for p in providers
            ],
        },
        "cost_strip": (
            {
                "cogs_month_cents": cogs_cents,
                "projected_month_end_cents": projected_spend_cents,
            }
            if can_view_cogs
            else None
        ),
        "needs_attention": {
            "failed_provisioning_count": len(failed_provisioning),
            "failing_connectors_count": failing_connectors,
            "open_critical_alerts": [
                {"id": a.id, "title": a.title, "service": a.service, "triggered_at": a.triggered_at.isoformat()}
                for a in open_critical_alerts
            ],
            "pending_approvals": pending_approvals,
            "pending_break_glass": pending_break_glass,
        },
        "charts": {"daily": chart_series},
        "incident_banner": {
            "incidents": [
                {"id": i.id, "title": i.title, "severity": i.severity, "status": i.status, "started_at": i.started_at.isoformat()}
                for i in active_incidents
            ],
            "maintenance": [
                {"id": m.id, "scope": m.scope, "mode": m.mode, "message": m.message}
                for m in maint
            ],
        },
    }
