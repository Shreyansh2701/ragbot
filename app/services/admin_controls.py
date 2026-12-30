"""Read-only checks and usage metering helpers linking the customer app to Super Admin tables.

Uses plain SQL (no `admin.backend` import) so the customer API stays isolated
and works unchanged on minimal test DBs without Super Admin tables.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
import weakref
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from fastapi import HTTPException, status
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_table_cache_lock = threading.Lock()
_table_exists_cache: "weakref.WeakKeyDictionary[Engine, Dict[str, Tuple[bool, float]]]" = (
    weakref.WeakKeyDictionary()
)
_TABLE_EXISTS_TRUE_TTL = 300.0
_TABLE_EXISTS_FALSE_TTL = 60.0


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _has_table(db: Session, name: str) -> bool:
    try:
        bind = db.get_bind()
        engine = bind.engine if hasattr(bind, "engine") else bind
        now = time.monotonic()
        with _table_cache_lock:
            per_engine = _table_exists_cache.get(engine)
            if per_engine is not None:
                entry = per_engine.get(name)
                if entry is not None and now < entry[1]:
                    return entry[0]
        exists = bool(inspect(db.connection()).has_table(name))
        ttl = _TABLE_EXISTS_TRUE_TTL if exists else _TABLE_EXISTS_FALSE_TTL
        with _table_cache_lock:
            per_engine = _table_exists_cache.setdefault(engine, {})
            per_engine[name] = (exists, now + ttl)
        return exists
    except Exception:
        return False


def _rows(db: Session, sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    return [dict(r) for r in db.execute(text(sql), params or {}).mappings().all()]


def _row(db: Session, sql: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    r = db.execute(text(sql), params or {}).mappings().first()
    return dict(r) if r else None


def get_tenant_control_row(db: Session, owner_id: str) -> Optional[Dict[str, Any]]:
    if not owner_id or not _has_table(db, "tenants"):
        return None
    try:
        return _row(
            db,
            "SELECT id, status, region, ingestion_paused FROM tenants "
            "WHERE owner_user_id = :oid OR id = :oid LIMIT 1",
            {"oid": owner_id},
        )
    except Exception:
        return None


_STATUS_ERRORS = {
    "suspended": "Account is suspended.",
    "deleted": "Account has been deleted.",
    "pending_deletion": "Account is scheduled for deletion and temporarily disabled.",
    "soft_suspended": "Account is soft-suspended. Queries and modifications are temporarily paused.",
}


def check_tenant_access(
    db: Session,
    owner_id: str,
    *,
    allow_soft_suspended: bool = False,
) -> Optional[Dict[str, Any]]:
    tenant = get_tenant_control_row(db, owner_id)
    if not tenant:
        return None
    st = (tenant.get("status") or "active").lower()
    if st in _STATUS_ERRORS and not (st == "soft_suspended" and allow_soft_suspended):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_STATUS_ERRORS[st])
    return tenant


def check_maintenance_mode(db: Session, *, is_write: bool = False, region: Optional[str] = None) -> None:
    if not _has_table(db, "maintenance_windows"):
        return
    try:
        windows = _rows(db, "SELECT scope, mode, message FROM maintenance_windows WHERE enabled = 1 OR enabled = TRUE")
    except Exception:
        return
    scopes = {"global", *( [f"region:{region}"] if region else [] )}
    for w in windows:
        if w.get("scope") not in scopes:
            continue
        mode = (w.get("mode") or "read_only").lower()
        if mode == "full_maintenance" or (mode == "read_only" and is_write):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=w.get("message") or "Platform is undergoing scheduled maintenance.",
            )


def check_ingestion_allowed(db: Session, owner_id: str) -> None:
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    if tenant and bool(tenant.get("ingestion_paused")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Document ingestion is currently paused for this workspace.",
        )


def is_feature_enabled(
    db: Session,
    flag_key: str,
    *,
    tenant_id: Optional[str] = None,
    region: Optional[str] = None,
    default: bool = True,
) -> bool:
    if not _has_table(db, "feature_flags"):
        return default
    try:
        row = _row(
            db,
            "SELECT default_state, targeting_mode, targeting_json FROM feature_flags WHERE key = :k LIMIT 1",
            {"k": flag_key},
        )
    except Exception:
        return default
    if not row:
        return default
    if not bool(row.get("default_state")):
        return False

    mode = (row.get("targeting_mode") or "all").lower()
    if mode == "all":
        return True
    try:
        t = json.loads(row.get("targeting_json") or "{}")
    except Exception:
        t = {}
    if mode == "tenants":
        return bool(tenant_id and tenant_id in (t.get("tenant_ids") or t.get("tenants") or []))
    if mode == "regions":
        return bool(region and region in (t.get("regions") or []))
    if mode == "percentage":
        pct = float(t.get("percentage", 100))
        bucket = int(hashlib.sha256(f"{flag_key}:{tenant_id or 'global'}".encode()).hexdigest()[:8], 16) % 100
        return bucket < pct
    return True


def _host(origin: str) -> str:
    raw = (origin or "").strip().lower()
    return urlparse(raw).netloc.lower() if "://" in raw else raw.split("/")[0].lower()


def check_blocklists(
    db: Session,
    *,
    email: Optional[str] = None,
    ip: Optional[str] = None,
    widget_origin: Optional[str] = None,
    is_signup: bool = False,
) -> None:
    em = (email or "").strip().lower()
    domain = em.split("@", 1)[1] if "@" in em else ""
    cip = (ip or "").strip().lower()
    orig = (widget_origin or "").strip().lower().rstrip("/")
    ohost = _host(orig)

    if _has_table(db, "blocklists"):
        try:
            entries = _rows(db, "SELECT entry_type, value FROM blocklists")
        except Exception:
            entries = []
        for e in entries:
            et = (e.get("entry_type") or "").lower()
            val = (e.get("value") or "").strip().lower().rstrip("/")
            if not val:
                continue
            blocked = (
                (et == "email" and em == val)
                or (et == "domain" and domain and (domain == val or domain.endswith("." + val)))
                or (et == "ip" and cip == val)
                or (et == "widget_origin" and orig and (orig == val or ohost == _host(val)))
            )
            if blocked:
                raise HTTPException(status_code=403, detail=f"Access denied: {et} is blocked.")

    if is_signup and _has_table(db, "system_settings"):
        try:
            cfg = {
                r["key"]: json.loads(r["value_json"])
                for r in _rows(
                    db,
                    "SELECT key, value_json FROM system_settings "
                    "WHERE key IN ('signup_mode', 'blocked_signup_domains', 'allowed_signup_domains')",
                )
            }
        except Exception:
            return
        if str(cfg.get("signup_mode") or "open").lower() == "closed":
            raise HTTPException(status_code=403, detail="New workspace signups are currently closed.")
        blocked_d = {str(d).lower().strip() for d in (cfg.get("blocked_signup_domains") or [])}
        if domain and domain in blocked_d:
            raise HTTPException(status_code=403, detail="Registration from this email domain is not allowed.")
        allowed_d = {str(d).lower().strip() for d in (cfg.get("allowed_signup_domains") or [])}
        if allowed_d and domain and domain not in allowed_d:
            raise HTTPException(status_code=403, detail="Registration is restricted to approved email domains.")


def check_tenant_budget(db: Session, owner_id: str) -> Optional[str]:
    """Return fallback_model_id if policy is degrade_model, or raise 429 if policy is block."""
    if not _has_table(db, "budgets") or not _has_table(db, "cost_events"):
        return None
    try:
        tenant = get_tenant_control_row(db, owner_id)
        tid = tenant["id"] if tenant else owner_id
        b = _row(
            db,
            "SELECT monthly_cap_usd, hard_threshold_pct, enforcement_policy, fallback_model_id "
            "FROM budgets WHERE tenant_id = :tid LIMIT 1",
            {"tid": tid},
        )
        if not b or float(b.get("monthly_cap_usd") or 0) <= 0:
            return None
        month_start = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent_row = _row(
            db,
            "SELECT COALESCE(SUM(total_cost_usd), 0.0) AS s FROM cost_events WHERE tenant_id = :tid AND occurred_at >= :ms",
            {"tid": tid, "ms": month_start},
        )
        limit = float(b["monthly_cap_usd"]) * (float(b.get("hard_threshold_pct") or 100) / 100.0)
        if float(spent_row["s"] if spent_row else 0.0) < limit:
            return None
        policy = (b.get("enforcement_policy") or "alert_only").lower()
        if policy == "block":
            raise HTTPException(status_code=429, detail="Monthly usage budget cap exceeded for this workspace.")
        if policy == "degrade_model" and b.get("fallback_model_id"):
            return str(b["fallback_model_id"])
    except HTTPException:
        raise
    except Exception:
        pass
    return None


def _model_price(db: Session, model_id: Optional[str]) -> tuple[float, float, str]:
    if model_id and _has_table(db, "model_catalog"):
        try:
            r = _row(
                db,
                "SELECT input_price_per_1m, output_price_per_1m, provider FROM model_catalog WHERE model_id = :m LIMIT 1",
                {"m": model_id},
            )
            if r:
                return float(r["input_price_per_1m"] or 0), float(r["output_price_per_1m"] or 0), str(r["provider"] or "unknown")
        except Exception:
            pass
    return 0.50, 0.70, "groq"


def record_usage_and_cost_event(
    db: Session,
    *,
    owner_id: str,
    kb_id: Optional[str],
    event_type: str,
    model_id: Optional[str] = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    embedding_tokens: int = 0,
    ingested_pages: int = 0,
    api_key_id: Optional[str] = None,
    user_id: Optional[str] = None,
    request_id: Optional[str] = None,
    trace_id: Optional[str] = None,
    environment: str = "live",
) -> None:
    if not _has_table(db, "usage_events") or not _has_table(db, "cost_events"):
        return
    has_rollups = _has_table(db, "usage_rollups")
    try:
        tenant = get_tenant_control_row(db, owner_id)
        tid = tenant["id"] if tenant else owner_id
        now = _now()
        in_p, out_p, provider = _model_price(db, model_id)
        uid = str(uuid.uuid4())

        if event_type == "query":
            qty = float(max(0, input_tokens + output_tokens))
            cost = (max(0, input_tokens) * in_p + max(0, output_tokens) * out_p) / 1_000_000.0
            comp, unit = "llm", "tokens"
        elif event_type in {"ingest_page", "embedding_tokens"}:
            qty = float(max(1, embedding_tokens or ingested_pages))
            cost = (max(0, embedding_tokens) * max(0.01, in_p)) / 1_000_000.0
            comp, unit = "embedding", ("tokens" if embedding_tokens else "pages")
        else:
            qty, cost, comp, unit = 1.0, 0.0, "compute", "count"

        db.execute(
            text(
                "INSERT INTO usage_events (usage_event_id, tenant_id, kb_id, api_key_id, user_id, event_type, "
                "model_id, provider, quantity, unit, request_id, trace_id, occurred_at, recorded_at, environment) "
                "VALUES (:uid, :tid, :kid, :akid, :user_id, :et, :mid, :prov, :qty, :unit, :rid, :trid, :now, :now, :env)"
            ),
            dict(
                uid=uid, tid=tid, kid=kb_id, akid=api_key_id, user_id=user_id, et=event_type,
                mid=model_id, prov=provider, qty=qty, unit=unit, rid=request_id, trid=trace_id,
                now=now, env=environment or "live",
            ),
        )
        db.execute(
            text(
                "INSERT INTO cost_events (cost_event_id, usage_event_id, tenant_id, component, unit_cost_usd, "
                "quantity, total_cost_usd, currency, price_version_id, occurred_at) "
                "VALUES (:cid, :uid, :tid, :comp, :uc, :qty, :tc, 'USD', NULL, :now)"
            ),
            dict(cid=str(uuid.uuid4()), uid=uid, tid=tid, comp=comp, uc=round(cost / qty, 10) if qty else 0.0, qty=qty, tc=round(cost, 8), now=now),
        )
        if has_rollups:
            q_inc = 1 if event_type == "query" else 0
            c_inc = int(round(cost * 100))
            for pt, pk in (("day", now.strftime("%Y-%m-%d")), ("month", now.strftime("%Y-%m"))):
                cur = _row(
                    db,
                    "SELECT id, queries_count, llm_input_tokens, llm_output_tokens, embedding_tokens, ingested_pages, cogs_cents "
                    "FROM usage_rollups WHERE tenant_id = :tid AND period_type = :pt AND period_key = :pk LIMIT 1",
                    {"tid": tid, "pt": pt, "pk": pk},
                )
                if cur:
                    db.execute(
                        text(
                            "UPDATE usage_rollups SET queries_count=:q, llm_input_tokens=:li, llm_output_tokens=:lo, "
                            "embedding_tokens=:em, ingested_pages=:pg, cogs_cents=:cc, updated_at=:now WHERE id=:id"
                        ),
                        dict(
                            id=cur["id"], q=int(cur["queries_count"] or 0) + q_inc,
                            li=int(cur["llm_input_tokens"] or 0) + max(0, input_tokens),
                            lo=int(cur["llm_output_tokens"] or 0) + max(0, output_tokens),
                            em=int(cur["embedding_tokens"] or 0) + max(0, embedding_tokens),
                            pg=int(cur["ingested_pages"] or 0) + max(0, ingested_pages),
                            cc=int(cur["cogs_cents"] or 0) + c_inc, now=now,
                        ),
                    )
                else:
                    db.execute(
                        text(
                            "INSERT INTO usage_rollups (id, tenant_id, period_type, period_key, queries_count, "
                            "llm_input_tokens, llm_output_tokens, embedding_tokens, rerank_calls, ingested_pages, "
                            "storage_gb, vector_count, api_calls, cogs_cents, updated_at) "
                            "VALUES (:id, :tid, :pt, :pk, :q, :li, :lo, :em, 0, :pg, 0.0, 0, 0, :cc, :now)"
                        ),
                        dict(
                            id=str(uuid.uuid4()), tid=tid, pt=pt, pk=pk, q=q_inc,
                            li=max(0, input_tokens), lo=max(0, output_tokens),
                            em=max(0, embedding_tokens), pg=max(0, ingested_pages), cc=c_inc, now=now,
                        ),
                    )
        db.commit()
    except Exception as exc:
        logger.warning("Failed to record usage/cost event (%s): %s", event_type, exc)
        db.rollback()
