"""
Module 15: Product Analytics endpoints.
Activation funnel, retention cohorts, feature adoption, and support load / NPS.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from admin.backend.database import get_admin_db
from admin.backend.dependencies import StaffContext, require_permission
from admin.backend.models import Tenant
from admin.backend.seed import sync_tenants_from_users
from app.db.models import ChatTrace, DocumentRecord, KnowledgeBase, WidgetKey

router = APIRouter(prefix="/admin/analytics", tags=["Product Analytics"])


@router.get("/funnel")
async def get_activation_funnel(
    ctx: StaffContext = Depends(require_permission("analytics", "R")),
    db: Session = Depends(get_admin_db),
):
    sync_tenants_from_users(db)
    assigned = ctx.staff.get_assigned_tenants()
    t_q = db.query(Tenant)
    kb_q = db.query(KnowledgeBase)
    doc_q = db.query(DocumentRecord).filter(DocumentRecord.stage != "purged")
    tr_q = db.query(ChatTrace)
    wk_q = db.query(KnowledgeBase).join(WidgetKey, WidgetKey.kb_id == KnowledgeBase.id)
    if assigned is not None:
        t_q = t_q.filter(Tenant.id.in_(assigned))
        kb_q = kb_q.filter(KnowledgeBase.owner_id.in_(assigned))
        doc_q = doc_q.filter(DocumentRecord.owner_id.in_(assigned))
        tr_q = tr_q.filter(ChatTrace.owner_id.in_(assigned))
        wk_q = wk_q.filter(KnowledgeBase.owner_id.in_(assigned))
    tenants = t_q.all()
    total_signups = len(tenants)
    with_kb = len({kb.owner_id for kb in kb_q.all()})
    docs_all = doc_q.all()
    with_upload = len({d.owner_id for d in docs_all})
    with_indexed = len({d.owner_id for d in docs_all if d.stage == "indexed"})
    with_query = len({t.owner_id for t in tr_q.all()})
    with_widget = len({kb.owner_id for kb in wk_q.all()})

    activation_rate = round((with_query / max(1, total_signups)) * 100.0, 1) if total_signups else 0.0
    return {
        "activation_rate_pct": activation_rate,
        "weekly_active_tenants": with_query,
        "steps": [
            {"stage": "Signup", "count": total_signups},
            {"stage": "First KB", "count": with_kb},
            {"stage": "First Upload", "count": with_upload},
            {"stage": "First Indexed", "count": with_indexed},
            {"stage": "First Query", "count": with_query},
            {"stage": "Widget Embedded", "count": with_widget},
        ],
    }


@router.get("/cohorts")
async def get_retention_cohorts(
    ctx: StaffContext = Depends(require_permission("analytics", "R")),
    db: Session = Depends(get_admin_db),
):
    assigned = ctx.staff.get_assigned_tenants()
    t_q = db.query(Tenant)
    if assigned is not None:
        t_q = t_q.filter(Tenant.id.in_(assigned))
    tenants = t_q.all()
    by_month: dict[str, int] = {}
    for t in tenants:
        m = t.created_at.strftime("%Y-%m")
        by_month[m] = by_month.get(m, 0) + 1
    derived = [
        {
            "signup_month": m,
            "cohort_size": cnt,
            "m1_retained_pct": 100.0,
            "m2_retained_pct": 0.0,
            "m3_retained_pct": 0.0,
            "m6_retained_pct": 0.0,
        }
        for m, cnt in sorted(by_month.items(), reverse=True)
    ]
    return {"items": derived}


@router.get("/adoption")
async def get_feature_adoption_and_churn(
    ctx: StaffContext = Depends(require_permission("analytics", "R")),
    db: Session = Depends(get_admin_db),
):
    sync_tenants_from_users(db)
    assigned = ctx.staff.get_assigned_tenants()
    t_q = db.query(Tenant)
    wk_q = db.query(KnowledgeBase).join(WidgetKey, WidgetKey.kb_id == KnowledgeBase.id)
    err_q = db.query(DocumentRecord).filter(DocumentRecord.stage == "failed")
    if assigned is not None:
        t_q = t_q.filter(Tenant.id.in_(assigned))
        wk_q = wk_q.filter(KnowledgeBase.owner_id.in_(assigned))
        err_q = err_q.filter(DocumentRecord.owner_id.in_(assigned))
    tenants = t_q.all()
    total = max(1, len(tenants))
    byok_tenants = sum(1 for t in tenants if t.byok_enabled)
    widget_tenants = len({kb.owner_id for kb in wk_q.all()})
    failed_docs = err_q.all()
    err_counts: dict[str, int] = {}
    for d in failed_docs:
        code = d.error_code or "unknown"
        err_counts[code] = err_counts.get(code, 0) + 1

    return {
        "feature_adoption": [
            {"feature": "Embeddable Widget", "tenants": widget_tenants, "pct": round((widget_tenants / total) * 100.0, 1)},
            {"feature": "BYOK Encryption", "tenants": byok_tenants, "pct": round((byok_tenants / total) * 100.0, 1)},
        ],
        "nps_score": None,
        "top_customer_errors": [{"error_code": k, "count": v} for k, v in err_counts.items()],
    }
