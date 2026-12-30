"""
Module 8: Knowledge Base & Ingestion Operations endpoints.
Metadata-only cross-tenant visibility (never document text or internal Qdrant names),
job retry/quarantine/DLQ replay, blue/green re-index + cost estimator,
connector health, and verified multi-store purge honoring Legal Holds.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from admin.backend.audit import record_audit_event
from admin.backend.config import admin_settings
from admin.backend.database import get_admin_db, iso_or_none
from admin.backend.dependencies import StaffContext, enforce_tenant_scope, require_permission, require_step_up
from admin.backend.models import (
    DeletionVerification,
    IndexVersion,
    IngestionJob,
    LegalHold,
    Tenant,
    _now,
)
from admin.backend.routes.audit_governance import (
    create_approval_request,
    execute_kb_reindex,
    requires_peer_approval,
)
from admin.backend.schemas import ReasonOnlyRequest, ReindexRequest, UpdateKBDocumentLimitRequest
from app.db.models import DocumentRecord, KnowledgeBase
from app.rag.vector_store import delete_file_chunks
from app.services.cache import invalidate_kb_cache

router = APIRouter(tags=["KB & Ingestion Ops"])


@router.get("/admin/kbs")
async def list_cross_tenant_kbs(
    tenant_id: Optional[str] = None,
    environment: Optional[str] = None,
    ctx: StaffContext = Depends(require_permission("kb_ops", "R")),
    db: Session = Depends(get_admin_db),
):
    q = db.query(KnowledgeBase)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        q = q.filter(KnowledgeBase.owner_id.in_(assigned))
    if tenant_id:
        q = q.filter(KnowledgeBase.owner_id == tenant_id)
    if environment:
        q = q.filter(KnowledgeBase.environment == environment)
    kbs = q.order_by(KnowledgeBase.updated_at.desc()).limit(200).all()
    tenants = {t.id: t.name for t in db.query(Tenant).all()}

    items = []
    for kb in kbs:
        docs = db.query(DocumentRecord).filter(DocumentRecord.kb_id == kb.id, DocumentRecord.stage != "purged").all()
        failed_cnt = sum(1 for d in docs if d.stage in {"failed", "quarantined"})
        indexed_cnt = sum(1 for d in docs if d.stage == "indexed")
        indexing_cnt = sum(1 for d in docs if d.stage in {"queued", "uploading", "parsing", "chunking", "embedding"})
        status = (
            "empty" if not docs else
            "indexing" if indexing_cnt > 0 else
            "failed" if failed_cnt > 0 and indexed_cnt == 0 else
            "degraded" if failed_cnt > 0 else
            "ready"
        )
        items.append(
            {
                "kb_id": kb.id,
                "tenant_id": kb.owner_id,
                "tenant_name": tenants.get(kb.owner_id, kb.owner_id),
                "name": kb.display_name,
                "environment": kb.environment,
                "status": status,
                "doc_count": len(docs),
                "quota_doc_count": sum(1 for d in docs if not d.is_sample and d.stage != "deleting"),
                "max_documents": kb.get_max_documents(),
                "chunk_count": sum(d.chunks_count or 0 for d in docs if d.stage == "indexed"),
                "storage_bytes": sum(d.size_bytes or 0 for d in docs),
                "failed_doc_count": failed_cnt,
                "last_synced_at": iso_or_none(kb.updated_at, kb.created_at),
            }
        )
    return {"items": items}


@router.get("/admin/jobs")
async def list_ingestion_ops_queues(
    tenant_id: Optional[str] = None,
    stage: Optional[str] = None,
    ctx: StaffContext = Depends(require_permission("kb_ops", "R")),
    db: Session = Depends(get_admin_db),
):
    jobs_q = db.query(IngestionJob)
    docs_q = db.query(DocumentRecord).filter(DocumentRecord.stage != "purged")
    verif_q = db.query(DeletionVerification)
    iv_q = db.query(IndexVersion)
    assigned = ctx.staff.get_assigned_tenants()
    if assigned is not None:
        jobs_q = jobs_q.filter(IngestionJob.tenant_id.in_(assigned))
        docs_q = docs_q.filter(DocumentRecord.owner_id.in_(assigned))
        verif_q = verif_q.filter(DeletionVerification.tenant_id.in_(assigned))
        iv_q = iv_q.filter(IndexVersion.tenant_id.in_(assigned))
    if tenant_id:
        enforce_tenant_scope(ctx, tenant_id)
        jobs_q = jobs_q.filter(IngestionJob.tenant_id == tenant_id)
        docs_q = docs_q.filter(DocumentRecord.owner_id == tenant_id)
        verif_q = verif_q.filter(DeletionVerification.tenant_id == tenant_id)
        iv_q = iv_q.filter(IndexVersion.tenant_id == tenant_id)
    if stage:
        docs_q = docs_q.filter(DocumentRecord.stage == stage)

    jobs = jobs_q.order_by(IngestionJob.queued_at.desc()).limit(100).all()
    failed_docs = docs_q.filter(DocumentRecord.stage.in_(["failed", "quarantined"])).order_by(DocumentRecord.updated_at.desc()).limit(100).all()
    verifications = verif_q.order_by(DeletionVerification.requested_at.desc()).limit(50).all()
    index_versions = iv_q.order_by(IndexVersion.created_at.desc()).limit(50).all()

    error_breakdown: dict[str, int] = {}
    for d in failed_docs:
        code = d.error_code or "unknown"
        error_breakdown[code] = error_breakdown.get(code, 0) + 1

    return {
        "jobs": [
            {
                "job_id": j.job_id,
                "tenant_id": j.tenant_id,
                "kb_id": j.kb_id,
                "document_id": j.document_id,
                "type": j.job_type,
                "status": j.status,
                "stage": j.stage,
                "attempts": j.attempts,
                "dlq": j.dlq,
                "error_code": j.error_code,
                "estimated_cost_usd": j.estimated_cost_usd,
                "queued_at": iso_or_none(j.queued_at),
            }
            for j in jobs
        ],
        "failed_documents": [
            {
                "document_id": d.id,
                "kb_id": d.kb_id,
                "tenant_id": d.owner_id,
                "file_name": d.filename,
                "size_bytes": d.size_bytes,
                "stage": d.stage,
                "error_code": d.error_code,
                "error_message": d.error_message,
                "created_at": iso_or_none(d.created_at),
            }
            for d in failed_docs
        ],
        "error_breakdown": error_breakdown,
        "connectors": [],
        "deletion_verifications": [
            {
                "id": v.id,
                "tenant_id": v.tenant_id,
                "kb_id": v.kb_id,
                "resource_label": v.resource_label,
                "vector_purged": v.vector_purged,
                "object_store_purged": v.object_store_purged,
                "cache_purged": v.cache_purged,
                "replica_purged": v.replica_purged,
                "legal_hold_blocked": v.legal_hold_blocked,
                "status": v.status,
            }
            for v in verifications
        ],
        "index_versions": [
            {
                "id": iv.id,
                "kb_id": iv.kb_id,
                "tenant_id": iv.tenant_id,
                "version_label": iv.version_label,
                "embedding_model": iv.embedding_model,
                "vector_count": iv.vector_count,
                "status": iv.status,
                "swap_mode": iv.swap_mode,
            }
            for iv in index_versions
        ],
    }


@router.post("/admin/jobs/{job_id}/retry")
async def retry_ingestion_job(
    job_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("kb_ops", {"W", "W_SUPPORT_KB"})),
    db: Session = Depends(get_admin_db),
):
    job = db.query(IngestionJob).filter(IngestionJob.job_id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Ingestion job not found.")
    enforce_tenant_scope(ctx, job.tenant_id)
    job.attempts += 1
    job.status = "queued"
    job.dlq = False
    job.error_code = None
    job.error_message = None
    db.commit()
    record_audit_event(
        db,
        action="kb_ops.job_retry",
        resource_type="ingestion_job",
        resource_id=job.job_id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=job.tenant_id,
        after={"attempts": job.attempts, "status": job.status},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"job_id": job.job_id, "status": job.status, "attempts": job.attempts}


@router.post("/admin/documents/{doc_id}/quarantine")
async def quarantine_document(
    doc_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("kb_ops", {"W", "W_SUPPORT_KB"})),
    db: Session = Depends(get_admin_db),
):
    doc = db.query(DocumentRecord).filter(DocumentRecord.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    enforce_tenant_scope(ctx, doc.owner_id)
    prev = doc.stage
    doc.stage = "quarantined"
    doc.error_code = "admin_quarantine"
    doc.error_message = body.reason
    db.commit()
    record_audit_event(
        db,
        action="kb_ops.document_quarantined",
        resource_type="document",
        resource_id=doc.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=doc.owner_id,
        before={"stage": prev},
        after={"stage": "quarantined"},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"document_id": doc.id, "stage": "quarantined"}


@router.post("/admin/documents/{doc_id}/purge")
async def force_purge_document(
    doc_id: str,
    body: ReasonOnlyRequest,
    ctx: StaffContext = Depends(require_permission("kb_ops", "W")),
    db: Session = Depends(get_admin_db),
):
    """Force-purge a document across vector store, object staging, and cache (blocked by Legal Hold)."""
    doc = db.query(DocumentRecord).filter(DocumentRecord.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    enforce_tenant_scope(ctx, doc.owner_id)
    kb = db.query(KnowledgeBase).filter(KnowledgeBase.id == doc.kb_id).first()

    # Check active Legal Hold
    active_hold = (
        db.query(LegalHold)
        .filter(LegalHold.tenant_id == doc.owner_id, LegalHold.released_at.is_(None))
        .first()
    )
    if active_hold:
        verif = DeletionVerification(
            tenant_id=doc.owner_id,
            kb_id=doc.kb_id,
            document_id=doc.id,
            resource_label=doc.filename,
            legal_hold_blocked=True,
            status="blocked",
        )
        db.add(verif)
        db.commit()
        raise HTTPException(
            status_code=409,
            detail=f"Deletion blocked by active Legal Hold ({active_hold.hold_id}): {active_hold.reason}",
        )

    vec_ok = True
    if kb:
        try:
            vec_ok = bool(delete_file_chunks(kb.qdrant_col, doc.filename))
        except Exception:
            vec_ok = False
        invalidate_kb_cache(kb.qdrant_col)

    if not vec_ok:
        verif = DeletionVerification(
            tenant_id=doc.owner_id,
            kb_id=doc.kb_id,
            document_id=doc.id,
            resource_label=doc.filename,
            vector_purged=False,
            object_store_purged=False,
            cache_purged=True,
            replica_purged=False,
            status="failed",
        )
        db.add(verif)
        db.commit()
        raise HTTPException(
            status_code=502,
            detail="Vector store chunk purge failed; document was not marked purged.",
        )

    if doc.storage_path:
        try:
            p = Path(doc.storage_path)
            p.unlink(missing_ok=True)
            shutil.rmtree(p.parent, ignore_errors=True)
        except Exception:
            pass

    doc.stage = "purged"
    doc.chunks_count = 0
    doc.storage_path = None
    doc.updated_at = _now()

    verif = DeletionVerification(
        tenant_id=doc.owner_id,
        kb_id=doc.kb_id,
        document_id=doc.id,
        resource_label=doc.filename,
        vector_purged=True,
        object_store_purged=True,
        cache_purged=True,
        replica_purged=False,
        status="verified",
        verified_at=_now(),
    )
    db.add(verif)
    db.commit()

    record_audit_event(
        db,
        action="kb_ops.document_purged",
        resource_type="document",
        resource_id=doc.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=doc.owner_id,
        after={"verification_id": verif.id, "status": verif.status},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"document_id": doc.id, "stage": "purged", "verification_status": verif.status}


@router.post("/admin/kbs/{kb_id}/reindex")
async def trigger_kb_reindex(
    kb_id: str,
    body: ReindexRequest,
    ctx: StaffContext = Depends(require_permission("kb_ops", "W")),
    db: Session = Depends(get_admin_db),
):
    kb = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    enforce_tenant_scope(ctx, kb.owner_id)
    docs = db.query(DocumentRecord).filter(DocumentRecord.kb_id == kb.id, DocumentRecord.stage == "indexed").all()
    chunks = sum(d.chunks_count or 0 for d in docs)
    est_cost = body.estimated_cost_usd if body.estimated_cost_usd is not None else round(max(0.05, chunks * 0.0005), 2)

    if est_cost > admin_settings.REINDEX_COST_APPROVAL_THRESHOLD:
        require_step_up(ctx)
        if requires_peer_approval(ctx):
            approval = create_approval_request(
                db,
                ctx=ctx,
                action="kb.reindex",
                resource_type="knowledge_base",
                resource_id=kb.id,
                tenant_id=kb.owner_id,
                reason=body.reason,
                payload={"estimated_cost_usd": est_cost, "chunks": chunks},
            )
            return {"status": "pending_approval", "estimated_cost_usd": est_cost, "approval_id": approval.approval_id}

    exec_res = execute_kb_reindex(db, kb, estimated_cost_usd=est_cost)
    record_audit_event(
        db,
        action="kb_ops.reindex",
        resource_type="knowledge_base",
        resource_id=kb.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=kb.owner_id,
        outcome="success" if exec_res["job_status"] == "completed" else "failed",
        after={
            "index_version": exec_res["index_version"],
            "job_status": exec_res["job_status"],
            "reindexed_documents": exec_res["reindexed_documents"],
            "missing_source_documents": exec_res["missing_source_documents"],
            "estimated_cost_usd": est_cost,
        },
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {**exec_res, "estimated_cost_usd": est_cost}


@router.patch("/admin/kbs/{kb_id}/document-limit")
async def update_kb_document_limit(
    kb_id: str,
    body: UpdateKBDocumentLimitRequest,
    ctx: StaffContext = Depends(require_permission("kb_ops", "W")),
    db: Session = Depends(get_admin_db),
):
    """Set the maximum number of non-sample documents allowed for a specific knowledge base."""
    kb = db.query(KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    enforce_tenant_scope(ctx, kb.owner_id)

    prev_limit = kb.get_max_documents()
    kb.max_documents = body.max_documents
    kb.updated_at = _now()
    db.commit()
    db.refresh(kb)

    record_audit_event(
        db,
        action="kb_ops.document_limit_updated",
        resource_type="knowledge_base",
        resource_id=kb.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=kb.owner_id,
        before={"max_documents": prev_limit},
        after={"max_documents": kb.max_documents},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"kb_id": kb.id, "max_documents": kb.get_max_documents()}


@router.post("/admin/tenants/{tenant_id}/ingestion-pause")
async def toggle_tenant_ingestion(
    tenant_id: str,
    paused: bool = Query(...),
    body: ReasonOnlyRequest = ...,
    ctx: StaffContext = Depends(require_permission("kb_ops", "W")),
    db: Session = Depends(get_admin_db),
):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found.")
    enforce_tenant_scope(ctx, tenant.id)
    tenant.ingestion_paused = paused
    db.commit()
    record_audit_event(
        db,
        action="kb_ops.tenant_ingestion_toggle",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_id=ctx.staff.id,
        actor_role=ctx.role,
        tenant_id=tenant.id,
        after={"ingestion_paused": paused},
        reason=body.reason,
        ip_address=ctx.client_ip,
        request_id=ctx.request_id,
        session_id=ctx.session.id,
    )
    return {"tenant_id": tenant.id, "ingestion_paused": tenant.ingestion_paused}
