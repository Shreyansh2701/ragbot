"""Knowledge base management, document ingestion pipeline, and purge endpoints."""

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import (
    get_client_ip,
    get_owned_kb_or_404,
    get_workspace_owner_id,
    require_workspace_role,
)
from app.core.config import PROJECT_ROOT, settings
from app.core.rate_limit import limiter
from app.core.security import get_current_user
from app.db.models import AuditLog, DocumentRecord, KnowledgeBase, User
from app.db.session import get_db
from app.rag.ingestion import IngestionError, ingest_file
from app.rag.vector_store import (
    collection_exists,
    delete_collection,
    delete_file_chunks,
    ensure_collection,
    get_client,
    get_collection_info,
)
from app.schemas import (
    CreateKBRequest,
    DocumentItemResponse,
    KBListItem,
    KBResponse,
    PromoteKBRequest,
    UpdateKBRequest,
    UploadResponse,
)
from app.services.admin_controls import (
    check_ingestion_allowed,
    check_maintenance_mode,
    check_tenant_access,
    record_usage_and_cost_event,
)
from app.services.cache import invalidate_kb_cache

logger = logging.getLogger(__name__)

router = APIRouter()

ALLOWED_UPLOAD_EXTENSIONS = {".csv", ".pdf", ".docx", ".txt", ".md", ".json"}
UPLOAD_READ_CHUNK_SIZE = 65_536
MAX_CONCURRENT_INGESTIONS = 2

_ingest_semaphore = asyncio.Semaphore(MAX_CONCURRENT_INGESTIONS)
_collection_exists_lock = threading.Lock()
_collection_exists_cache: Dict[str, float] = {}
_COLLECTION_EXISTS_TTL_SECONDS = 15.0


def _cached_collection_exists(qdrant_col: str) -> Optional[bool]:
    """Check Qdrant collection existence with a brief TTL cache. Returns None on transport error."""
    now = time.monotonic()
    with _collection_exists_lock:
        expires_at = _collection_exists_cache.get(qdrant_col)
        if expires_at is not None and now < expires_at:
            return True
    try:
        exists = collection_exists(qdrant_col, raise_on_error=True)
    except Exception as exc:
        logger.warning("Qdrant existence check failed for '%s': %s", qdrant_col, exc)
        return None
    with _collection_exists_lock:
        if exists:
            _collection_exists_cache[qdrant_col] = time.monotonic() + _COLLECTION_EXISTS_TTL_SECONDS
        else:
            _collection_exists_cache.pop(qdrant_col, None)
    return exists


def _invalidate_collection_exists_cache(qdrant_col: str) -> None:
    with _collection_exists_lock:
        _collection_exists_cache.pop(qdrant_col, None)

_DEFAULT_SAMPLE_DOC = """# GlobalChatbot Sample Knowledge Base Guide

## Overview
GlobalChatbot is a multi-tenant Retrieval-Augmented Generation (RAG) workspace that lets teams upload internal documentation, test grounded answers in real time, and embed a scoped chat widget on any website.

## Workspace & Environments
- **Test Environment**: Use `test` knowledge bases and `wk_test_...` widget keys while iterating on prompts, chunking, and documents.
- **Live Environment**: Promote your pipeline settings to a `live` knowledge base and use `wk_live_...` widget keys in production.

## Security & Tenant Isolation
- Every knowledge base is strictly isolated to its owner workspace.
- Widget keys only grant `query:read` access to a single bound knowledge base and validate request `Origin` headers.
- Deleting a document immediately excludes it from retrieval and purges its vectors, stored file, and semantic cache entries.

## Support Hours & SLA
- Standard support hours: Monday to Friday, 9:00 AM to 6:00 PM UTC.
- Urgent security issues are triaged 24/7 via security@globalchatbot.example.
"""


def _kb_vectors_count(kb: KnowledgeBase) -> int:
    try:
        info = get_collection_info(kb.qdrant_col)
        return int(info.get("points_count") or info.get("vectors_count") or 0)
    except Exception:
        return 0


def _format_size_label(total_bytes: int) -> str:
    if total_bytes >= 1024 * 1024:
        return f"{total_bytes / (1024 * 1024):.1f} MB"
    return f"{max(1, round(total_bytes / 1024))} KB"


def _classify_error(exc: Exception) -> Tuple[str, str]:
    msg = str(exc) or "Document processing failed."
    lower = msg.lower()
    if "password" in lower or "encrypted" in lower:
        return "password_protected", "The PDF appears to be password-protected. Remove protection and retry."
    if "unsupported" in lower or "extension" in lower:
        return "unsupported_format", msg
    if "too large" in lower or "limit" in lower:
        return "file_too_large", msg
    if "quota" in lower:
        return "quota_exceeded", msg
    if "timed out" in lower or "timeout" in lower:
        return "vector_store_timeout", "Uploading vectors to the vector database timed out. Please retry."
    if "embed" in lower:
        return "embedding_error", "Failed to generate embeddings for this document. Please retry."
    if isinstance(exc, IngestionError):
        return "parse_error", msg
    if isinstance(exc, ValueError):
        return "parse_error", "The file could not be processed. It may be empty, corrupted, or in an unsupported layout."
    return "embedding_error", "Failed to process the file. Please try again or contact support."


def _to_kb_list_item(
    db: Session,
    kb: KnowledgeBase,
    *,
    docs: Optional[List[DocumentRecord]] = None,
    qdrant_vectors_count: Optional[int] = None,
) -> KBListItem:
    vec_count = (
        qdrant_vectors_count
        if qdrant_vectors_count is not None
        else (_kb_vectors_count(kb) if not docs else 0)
    )
    metrics = (
        crud.compute_kb_metrics_from_docs(docs, qdrant_vectors_count=vec_count)
        if docs is not None
        else crud.compute_kb_metrics(db, kb, qdrant_vectors_count=vec_count)
    )
    return KBListItem(
        id=kb.id,
        display_name=kb.display_name,
        environment="live" if kb.environment == "live" else "test",
        state=metrics["state"],
        vectors_count=metrics["vectors_count"],
        chunk_count=metrics["chunk_count"],
        document_count=metrics["document_count"],
        indexed_document_count=metrics["indexed_document_count"],
        failed_document_count=metrics["failed_document_count"],
        indexing_document_count=metrics["indexing_document_count"],
        pipeline_settings=kb.get_pipeline_settings(),
        created_at=kb.created_at,
        updated_at=kb.updated_at,
    )


def _to_kb_response(
    db: Session,
    kb: KnowledgeBase,
    *,
    docs: Optional[List[DocumentRecord]] = None,
    qdrant_vectors_count: Optional[int] = None,
) -> KBResponse:
    if docs is None:
        docs = crud.list_documents_for_kbs(db, [kb.id]).get(kb.id, [])
    vec_count = (
        qdrant_vectors_count
        if qdrant_vectors_count is not None
        else (_kb_vectors_count(kb) if not docs else 0)
    )
    metrics = crud.compute_kb_metrics_from_docs(docs, qdrant_vectors_count=vec_count)
    return KBResponse(
        id=kb.id,
        display_name=kb.display_name,
        environment="live" if kb.environment == "live" else "test",
        state=metrics["state"],
        vectors_count=metrics["vectors_count"],
        chunk_count=metrics["chunk_count"],
        document_count=metrics["document_count"],
        indexed_document_count=metrics["indexed_document_count"],
        failed_document_count=metrics["failed_document_count"],
        indexing_document_count=metrics["indexing_document_count"],
        pipeline_settings=kb.get_pipeline_settings(),
        created_at=kb.created_at,
        updated_at=kb.updated_at,
    )


def _to_doc_response(doc: DocumentRecord) -> DocumentItemResponse:
    stage_labels = {
        "queued": "Queued",
        "uploading": "Uploading",
        "parsing": "Parsing",
        "chunking": "Chunking",
        "embedding": "Embedding",
        "indexed": "Indexed",
        "failed": "Failed",
        "quarantined": "Quarantined",
        "deleting": "Deleting...",
        "purged": "Purged",
    }
    return DocumentItemResponse(
        id=doc.id,
        kb_id=doc.kb_id,
        filename=doc.filename,
        status=stage_labels.get(doc.stage, doc.stage.title()),
        stage=doc.stage,
        progress=doc.progress,
        chunks=doc.chunks_count or 0,
        size=doc.size_label or "—",
        size_bytes=doc.size_bytes or 0,
        is_sample=bool(doc.is_sample),
        uploaded_by=doc.uploaded_by,
        error_code=doc.error_code,
        error_message=doc.error_message,
        request_id=doc.request_id,
        added=doc.created_at.strftime("%b %d, %Y") if doc.created_at else "Just now",
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _delete_staged_file(file_path: Optional[str]) -> None:
    """Remove a temporary uploaded file and its staging directory from disk."""
    if not file_path:
        return
    try:
        p = Path(file_path)
        p.unlink(missing_ok=True)
        shutil.rmtree(p.parent, ignore_errors=True)
    except Exception as exc:
        logger.debug("Could not delete staged upload '%s': %s", file_path, exc)


def _cleanup_expired_staged_files() -> None:
    """Delete staged failed/orphaned upload files older than UPLOAD_STAGING_TTL_SECONDS."""
    ttl = settings.UPLOAD_STAGING_TTL_SECONDS
    if ttl <= 0:
        return
    root = Path(settings.UPLOAD_STORAGE_DIR)
    if not root.exists():
        return
    cutoff = time.time() - ttl
    try:
        for kb_dir in root.iterdir():
            if not kb_dir.is_dir():
                continue
            for doc_dir in kb_dir.iterdir():
                if not doc_dir.is_dir():
                    continue
                try:
                    mtime = doc_dir.stat().st_mtime
                    if mtime < cutoff:
                        shutil.rmtree(doc_dir, ignore_errors=True)
                except OSError:
                    pass
            try:
                if not any(kb_dir.iterdir()):
                    kb_dir.rmdir()
            except OSError:
                pass
    except Exception as exc:
        logger.debug("Failed sweeping expired staged uploads: %s", exc)


def _validate_uploaded_file_content(dest_path: Path, suffix: str, max_bytes: int) -> None:
    """Verify actual file signature/structure matches the declared extension and is not a zip-bomb."""
    if dest_path.stat().st_size == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    with open(dest_path, "rb") as fh:
        head = fh.read(4096)

    if suffix == ".pdf":
        stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
        if not stripped.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail="File content does not match PDF signature (%PDF-).",
            )
        return

    if suffix == ".docx":
        if not head.startswith(b"PK\x03\x04") or not zipfile.is_zipfile(dest_path):
            raise HTTPException(
                status_code=400,
                detail="File content is not a valid DOCX archive.",
            )
        max_uncompressed = max(max_bytes * 5, 50 * 1024 * 1024)
        total_uncompressed = 0
        try:
            with zipfile.ZipFile(dest_path, "r") as zf:
                names = set(zf.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                    raise HTTPException(
                        status_code=400,
                        detail="Archive is missing required DOCX document structure.",
                    )
                for info in zf.infolist():
                    total_uncompressed += info.file_size
                    if total_uncompressed > max_uncompressed:
                        raise HTTPException(
                            status_code=400,
                            detail="DOCX uncompressed content exceeds safety limit.",
                        )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid or corrupted DOCX archive.")
        return

    if suffix in {".txt", ".md", ".csv", ".json"}:
        if b"\x00" in head:
            raise HTTPException(
                status_code=400,
                detail=f"Binary content is not allowed in {suffix} files.",
            )
        if head.startswith((b"MZ", b"\x7fELF", b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff")):
            raise HTTPException(
                status_code=400,
                detail=f"File content signature does not match {suffix} text format.",
            )
        try:
            with open(dest_path, "rb") as fh:
                while chunk := fh.read(UPLOAD_READ_CHUNK_SIZE):
                    if b"\x00" in chunk:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Binary content is not allowed in {suffix} files.",
                        )
                    chunk.decode("utf-8")
        except HTTPException:
            raise
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=400,
                detail=f"File must be valid UTF-8 text for {suffix} format.",
            )


async def _save_upload_to_disk(
    file: UploadFile,
    kb_id: str,
    doc_id: str,
    safe_filename: str,
    max_bytes: int,
    remaining_storage_bytes: Optional[int] = None,
) -> Tuple[str, int, str]:
    """Stream upload to transient staging storage (0700), enforcing size/type/quota and computing sha256."""
    _cleanup_expired_staged_files()
    base_dir = Path(settings.UPLOAD_STORAGE_DIR) / kb_id / doc_id
    base_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base_dir, 0o700)
    except OSError:
        pass
    dest_path = base_dir / safe_filename

    total = 0
    hasher = hashlib.sha256()
    try:
        with open(dest_path, "wb") as out:
            while chunk := await file.read(UPLOAD_READ_CHUNK_SIZE):
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds the {settings.QUOTA_MAX_UPLOAD_MB} MB upload limit.",
                    )
                if remaining_storage_bytes is not None and total > remaining_storage_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Workspace storage limit ({settings.QUOTA_MAX_STORAGE_MB} MB) exceeded.",
                    )
                hasher.update(chunk)
                out.write(chunk)
        _validate_uploaded_file_content(dest_path, Path(safe_filename).suffix.lower(), max_bytes)
    except BaseException:
        dest_path.unlink(missing_ok=True)
        shutil.rmtree(base_dir, ignore_errors=True)
        raise
    return str(dest_path), total, hasher.hexdigest()


async def _run_document_ingestion(
    db: Session,
    kb: KnowledgeBase,
    doc: DocumentRecord,
    file_path: str,
    on_progress: Optional[Callable[[str, int], None]] = None,
) -> Dict:
    """Execute ingestion through stages and update DocumentRecord."""
    from app.db.session import SessionLocal

    def _emit(stage: str, pct: int) -> None:
        if on_progress:
            try:
                on_progress(stage, pct)
            except Exception:
                pass

    def _progress(stage: str, pct: int) -> None:
        s = SessionLocal()
        try:
            crud.update_document_stage(s, doc.id, stage, progress=pct)
        finally:
            s.close()
        _emit(stage, pct)

    try:
        crud.update_document_stage(db, doc.id, "parsing", progress=25)
        _emit("parsing", 25)
        async with _ingest_semaphore:
            result = await run_in_threadpool(
                ingest_file,
                file_path,
                collection_name=kb.qdrant_col,
                source_name=doc.filename,
                progress_callback=_progress,
            )
    except Exception as exc:
        err_code, err_msg = _classify_error(exc)
        logger.error("Ingestion failed for KB %s doc %s (%s): %s", kb.id, doc.id, err_code, exc, exc_info=True)
        crud.update_document_stage(
            db,
            doc.id,
            "failed",
            progress=0,
            error_code=err_code,
            error_message=err_msg,
        )
        raise

    chunk_count = int(result.get("chunks", 0) or 0)
    if chunk_count == 0 and result.get("status") == "empty":
        crud.update_document_stage(
            db,
            doc.id,
            "failed",
            progress=0,
            error_code="parse_error",
            error_message="No readable text chunks could be extracted from this file.",
        )
        raise IngestionError("No readable text chunks could be extracted from this file.")

    invalidate_kb_cache(kb.qdrant_col)
    # Zero-retention: immediately delete staged raw file after successful indexing
    _delete_staged_file(file_path)
    crud.update_document_stage(
        db,
        doc.id,
        "indexed",
        progress=100,
        chunks_count=chunk_count,
        error_code=None,
        error_message=None,
        clear_storage_path=True,
    )
    crud.mark_onboarding_step(db, kb.owner_id, "doc_uploaded", True)
    return result


# ---------------------------------------------------------------------------
# Knowledge Base CRUD (supports /knowledge-bases and /kbs aliases)
# ---------------------------------------------------------------------------

@router.get("/knowledge-bases", response_model=List[KBListItem], tags=["Knowledge Base"])
@router.get("/kbs", response_model=List[KBListItem], tags=["Knowledge Base"])
async def list_knowledge_bases(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List knowledge bases owned by the current workspace with computed state and counts."""
    kbs = crud.list_kbs_for_user(db, get_workspace_owner_id(current_user))
    if not kbs:
        return []

    docs_by_kb = crud.list_documents_for_kbs(db, [kb.id for kb in kbs])
    exists_flags = await asyncio.gather(
        *(run_in_threadpool(_cached_collection_exists, kb.qdrant_col) for kb in kbs)
    )

    # Never auto-delete DB rows inside a GET endpoint — transient Qdrant errors or
    # missing collections only log warnings so customer data is never wiped.
    missing_col_ids = set()
    for kb, exists in zip(kbs, exists_flags):
        if exists is False:
            logger.warning(
                "KB '%s' (id=%s): Qdrant collection '%s' reported missing; keeping DB record.",
                kb.display_name,
                kb.id,
                kb.qdrant_col,
            )
            missing_col_ids.add(kb.id)
        elif exists is None:
            missing_col_ids.add(kb.id)

    # Only query Qdrant vector counts for KBs without SQL DocumentRecord rows (legacy collections)
    empty_doc_kbs = [kb for kb in kbs if not docs_by_kb.get(kb.id) and kb.id not in missing_col_ids]
    vec_counts_by_id: Dict[str, int] = {}
    if empty_doc_kbs:
        vec_counts = await asyncio.gather(
            *(run_in_threadpool(_kb_vectors_count, kb) for kb in empty_doc_kbs)
        )
        vec_counts_by_id = {kb.id: cnt for kb, cnt in zip(empty_doc_kbs, vec_counts)}

    return [
        _to_kb_list_item(
            db,
            kb,
            docs=docs_by_kb.get(kb.id, []),
            qdrant_vectors_count=vec_counts_by_id.get(kb.id, 0),
        )
        for kb in kbs
    ]


@router.get("/knowledge-bases/{kb_id}", response_model=KBResponse, tags=["Knowledge Base"])
@router.get("/kbs/{kb_id}", response_model=KBResponse, tags=["Knowledge Base"])
async def get_knowledge_base(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return detail for a single owned knowledge base including computed state."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    docs = crud.list_documents_for_kbs(db, [kb.id]).get(kb.id, [])
    vec_count = await run_in_threadpool(_kb_vectors_count, kb) if not docs else 0
    return _to_kb_response(db, kb, docs=docs, qdrant_vectors_count=vec_count)


@router.post("/knowledge-bases", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
@router.post("/kbs", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
@limiter.limit(settings.RATE_LIMIT_API)
async def create_knowledge_base(
    request: Request,
    body: CreateKBRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new knowledge base in `test` or `live` environment."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)

    try:
        kb = crud.create_kb(db, owner_id, body.display_name, environment=body.environment)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    try:
        await run_in_threadpool(ensure_collection, kb.qdrant_col)
    except Exception as exc:
        logger.error("Failed to create Qdrant collection for KB %s: %s", kb.id, exc)
        crud.delete_kb(db, kb)
        raise HTTPException(status_code=500, detail="Could not provision vector store collection.")

    _invalidate_collection_exists_cache(kb.qdrant_col)
    crud.mark_onboarding_step(db, owner_id, "kb_created", True)
    crud.write_audit(
        db,
        "KB_CREATE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"display_name": kb.display_name, "environment": kb.environment},
    )
    return _to_kb_response(db, kb, docs=[], qdrant_vectors_count=0)


@router.patch("/knowledge-bases/{kb_id}", response_model=KBResponse, tags=["Knowledge Base"])
@router.patch("/kbs/{kb_id}", response_model=KBResponse, tags=["Knowledge Base"])
async def update_knowledge_base(
    kb_id: str,
    request: Request,
    body: UpdateKBRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update display name or pipeline settings on an owned knowledge base."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    try:
        kb = crud.update_kb(
            db,
            kb,
            display_name=body.display_name,
            pipeline_settings=body.pipeline_settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    crud.write_audit(
        db,
        "KB_UPDATE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"display_name": kb.display_name},
    )
    return _to_kb_response(db, kb)


@router.post("/knowledge-bases/{kb_id}/promote", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
@router.post("/kbs/{kb_id}/promote", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
async def promote_to_live(
    kb_id: str,
    request: Request,
    body: PromoteKBRequest = PromoteKBRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Copy pipeline settings (not documents) from a test KB to a target live KB,
    or create a new live KB with those settings.
    """
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    source_kb = get_owned_kb_or_404(kb_id, current_user, db)
    if source_kb.environment == "live":
        raise HTTPException(status_code=400, detail="Source knowledge base is already in live environment.")

    settings_copy = source_kb.get_pipeline_settings()

    if body.target_kb_id:
        target_kb = get_owned_kb_or_404(body.target_kb_id, current_user, db)
        if target_kb.environment != "live":
            raise HTTPException(status_code=400, detail="Target knowledge base must be in live environment.")
        target_kb = crud.update_kb(db, target_kb, pipeline_settings=settings_copy)
    else:
        target_name = (body.target_name or source_kb.display_name).strip()
        try:
            target_kb = crud.create_kb(
                db,
                owner_id,
                target_name,
                environment="live",
                pipeline_settings=settings_copy,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

        try:
            ensure_collection(target_kb.qdrant_col)
        except Exception as exc:
            logger.error("Failed to create Qdrant collection for promoted KB %s: %s", target_kb.id, exc)
            crud.delete_kb(db, target_kb)
            raise HTTPException(status_code=500, detail="Could not provision live vector store collection.")

    crud.write_audit(
        db,
        "KB_PROMOTE",
        user_id=current_user.id,
        kb_id=target_kb.id,
        ip_addr=get_client_ip(request),
        extra={"source_kb_id": source_kb.id, "target_kb_id": target_kb.id},
    )
    return _to_kb_response(db, target_kb)


@router.delete("/knowledge-bases/{kb_id}", status_code=204, tags=["Knowledge Base"])
@router.delete("/kbs/{kb_id}", status_code=204, tags=["Knowledge Base"])
async def delete_knowledge_base(
    kb_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a knowledge base, its stored files, and its Qdrant collection."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    qdrant_col = kb.qdrant_col
    display_name = kb.display_name

    invalidate_kb_cache(qdrant_col)
    _invalidate_collection_exists_cache(qdrant_col)
    crud.delete_kb(db, kb)

    # Remove stored files on disk for this KB
    kb_storage_dir = Path(settings.UPLOAD_STORAGE_DIR) / kb_id
    shutil.rmtree(kb_storage_dir, ignore_errors=True)

    try:
        delete_collection(qdrant_col)
    except Exception as exc:
        logger.error("KB %s DB row deleted but Qdrant deletion failed: %s", kb_id, exc)
        crud.write_audit(
            db,
            "KB_DELETE_QDRANT_FAIL",
            user_id=current_user.id,
            kb_id=kb_id,
            ip_addr=get_client_ip(request),
            extra={"qdrant_col": qdrant_col, "error": str(exc)},
        )
        return

    crud.write_audit(
        db,
        "KB_DELETE",
        user_id=current_user.id,
        kb_id=kb_id,
        ip_addr=get_client_ip(request),
        extra={"display_name": display_name},
    )


# ---------------------------------------------------------------------------
# Upload & Sample Document
# ---------------------------------------------------------------------------

_UPLOAD_STAGE_LABELS = {
    "queued": "Queued",
    "uploading": "Uploading",
    "parsing": "Parsing",
    "chunking": "Chunking",
    "embedding": "Embedding",
    "indexed": "Indexed",
    "failed": "Failed",
}


def _stage_status_label(stage: str, progress: int) -> str:
    if stage == "embedding" and progress >= 94:
        return "Uploading vectors"
    return _UPLOAD_STAGE_LABELS.get(stage, stage.title())


def _wants_ndjson_stream(request: Request, stream: int = 0) -> bool:
    if stream == 1:
        return True
    accept = (request.headers.get("accept") or "").lower()
    return "application/x-ndjson" in accept


def _prepare_upload_record(
    *,
    file: UploadFile,
    kb: KnowledgeBase,
    current_user: User,
    db: Session,
) -> Tuple[str, str, str, int, int]:
    """Validate permissions, type, and quota before streaming or indexing."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    check_ingestion_allowed(db, owner_id)
    raw_name = Path(file.filename or "document").name
    safe_filename = re.sub(r"[^a-zA-Z0-9_.\- ]", "_", raw_name).strip().lstrip(".")
    suffix = Path(safe_filename).suffix.lower()
    if not safe_filename or suffix not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_UPLOAD_EXTENSIONS))}",
        )

    doc_id = str(uuid.uuid4())
    req_id = f"req_{uuid.uuid4().hex[:12]}"
    max_bytes = settings.QUOTA_MAX_UPLOAD_MB * 1024 * 1024
    max_storage_bytes = settings.QUOTA_MAX_STORAGE_MB * 1024 * 1024
    used_storage_bytes = sum(
        (d.size_bytes or 0)
        for d in db.query(DocumentRecord)
        .filter(
            DocumentRecord.owner_id == owner_id,
            DocumentRecord.is_sample.is_(False),
            DocumentRecord.stage.notin_(("purged", "deleting")),
        )
        .all()
    )
    remaining_storage = max(0, max_storage_bytes - used_storage_bytes)
    return safe_filename, doc_id, req_id, max_bytes, remaining_storage


async def _ingest_and_finalize_upload(
    *,
    request: Request,
    kb: KnowledgeBase,
    doc: DocumentRecord,
    stored_path: str,
    safe_filename: str,
    size_label: str,
    req_id: str,
    current_user: User,
    db: Session,
    raise_on_ingest_error: bool,
    on_progress: Optional[Callable[[str, int], None]] = None,
) -> UploadResponse:
    try:
        result = await _run_document_ingestion(
            db, kb, doc, stored_path, on_progress=on_progress
        )
    except IngestionError as exc:
        if raise_on_ingest_error:
            raise HTTPException(status_code=400, detail=str(exc))
        return UploadResponse(
            document_id=doc.id,
            kb_id=kb.id,
            file=safe_filename,
            chunks=0,
            status="failed",
            stage="failed",
        )
    except ValueError:
        if raise_on_ingest_error:
            raise HTTPException(
                status_code=400,
                detail="The file could not be processed. It may be empty, corrupted, or in an unsupported layout.",
            )
        return UploadResponse(
            document_id=doc.id,
            kb_id=kb.id,
            file=safe_filename,
            chunks=0,
            status="failed",
            stage="failed",
        )
    except Exception:
        if raise_on_ingest_error:
            raise HTTPException(
                status_code=500,
                detail="Failed to process the file. Please try again or contact support.",
            )
        return UploadResponse(
            document_id=doc.id,
            kb_id=kb.id,
            file=safe_filename,
            chunks=0,
            status="failed",
            stage="failed",
        )

    chunk_count = int(result.get("chunks", 0) or 0)
    record_usage_and_cost_event(
        db,
        owner_id=kb.owner_id,
        kb_id=kb.id,
        event_type="embedding_tokens",
        model_id=kb.get_pipeline_settings().get("embedding_model") or settings.EMBEDDING_MODEL,
        embedding_tokens=max(1, chunk_count * 250),
        ingested_pages=max(1, chunk_count),
        user_id=current_user.id,
        request_id=req_id,
        environment=kb.environment or "test",
    )
    crud.write_audit(
        db,
        "UPLOAD",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"document_id": doc.id, "filename": safe_filename, "chunks": chunk_count, "size": size_label},
    )
    return UploadResponse(
        document_id=doc.id,
        kb_id=kb.id,
        file=safe_filename,
        chunks=chunk_count,
        status=result.get("status", "success"),
        stage="indexed",
    )


async def _handle_upload_internal(
    *,
    request: Request,
    file: UploadFile,
    kb: KnowledgeBase,
    current_user: User,
    db: Session,
    raise_on_ingest_error: bool,
) -> UploadResponse:
    safe_filename, doc_id, req_id, max_bytes, remaining_storage = _prepare_upload_record(
        file=file, kb=kb, current_user=current_user, db=db
    )
    stored_path, total, content_hash = await _save_upload_to_disk(
        file,
        kb.id,
        doc_id,
        safe_filename,
        max_bytes,
        remaining_storage_bytes=remaining_storage,
    )
    size_label = _format_size_label(total)

    doc = DocumentRecord(
        id=doc_id,
        kb_id=kb.id,
        owner_id=get_workspace_owner_id(current_user),
        filename=safe_filename,
        content_hash=content_hash,
        size_bytes=total,
        size_label=size_label,
        stage="uploading",
        progress=15,
        is_sample=False,
        uploaded_by=current_user.email,
        request_id=req_id,
        storage_path=stored_path,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    return await _ingest_and_finalize_upload(
        request=request,
        kb=kb,
        doc=doc,
        stored_path=stored_path,
        safe_filename=safe_filename,
        size_label=size_label,
        req_id=req_id,
        current_user=current_user,
        db=db,
        raise_on_ingest_error=raise_on_ingest_error,
    )


@router.post("/upload", response_model=UploadResponse, tags=["Ingestion"])
@limiter.limit(settings.RATE_LIMIT_API)
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    kb_id: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Upload and ingest a document into an owned knowledge base.
    Direct POST /upload without kb_id returns 400.
    """
    if not kb_id or not kb_id.strip():
        raise HTTPException(status_code=400, detail="kb_id is required.")
    kb = get_owned_kb_or_404(kb_id.strip(), current_user, db)
    return await _handle_upload_internal(
        request=request,
        file=file,
        kb=kb,
        current_user=current_user,
        db=db,
        raise_on_ingest_error=True,
    )


@router.post("/kbs/{kb_id}/documents", response_model=UploadResponse, tags=["Ingestion"])
@router.post("/knowledge-bases/{kb_id}/documents", response_model=UploadResponse, tags=["Ingestion"])
@limiter.limit(settings.RATE_LIMIT_API)
async def upload_kb_document(
    kb_id: str,
    request: Request,
    file: UploadFile = File(...),
    stream: int = Query(0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Upload and ingest a document into a specific owned KB, recording failed stages for retry.
    Pass `?stream=1` or `Accept: application/x-ndjson` to receive live NDJSON stage progress
    events without client polling.
    """
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    if not _wants_ndjson_stream(request, stream=stream):
        return await _handle_upload_internal(
            request=request,
            file=file,
            kb=kb,
            current_user=current_user,
            db=db,
            raise_on_ingest_error=False,
        )

    safe_filename, doc_id, req_id, max_bytes, remaining_storage = _prepare_upload_record(
        file=file, kb=kb, current_user=current_user, db=db
    )
    stored_path, total, content_hash = await _save_upload_to_disk(
        file,
        kb.id,
        doc_id,
        safe_filename,
        max_bytes,
        remaining_storage_bytes=remaining_storage,
    )
    size_label = _format_size_label(total)

    doc = DocumentRecord(
        id=doc_id,
        kb_id=kb.id,
        owner_id=get_workspace_owner_id(current_user),
        filename=safe_filename,
        content_hash=content_hash,
        size_bytes=total,
        size_label=size_label,
        stage="uploading",
        progress=15,
        is_sample=False,
        uploaded_by=current_user.email,
        request_id=req_id,
        storage_path=stored_path,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    kb_id_val = kb.id
    user_id_val = current_user.id

    async def _event_stream():
        from app.db.session import SessionLocal

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Optional[Dict]] = asyncio.Queue()

        def _on_progress(stage: str, pct: int) -> None:
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {
                    "type": "progress",
                    "document_id": doc_id,
                    "stage": stage,
                    "status": _stage_status_label(stage, pct),
                    "progress": pct,
                },
            )

        async def _worker() -> None:
            s = SessionLocal()
            try:
                worker_kb = s.query(KnowledgeBase).filter_by(id=kb_id_val).first()
                worker_doc = s.query(DocumentRecord).filter_by(id=doc_id).first()
                worker_user = s.query(User).filter_by(id=user_id_val).first()
                if not worker_kb or not worker_doc or not worker_user:
                    await queue.put({"type": "error", "detail": "Upload record not found."})
                    return
                resp = await _ingest_and_finalize_upload(
                    request=request,
                    kb=worker_kb,
                    doc=worker_doc,
                    stored_path=stored_path,
                    safe_filename=safe_filename,
                    size_label=size_label,
                    req_id=req_id,
                    current_user=worker_user,
                    db=s,
                    raise_on_ingest_error=False,
                    on_progress=_on_progress,
                )
                await queue.put({"type": "complete", "result": resp.model_dump()})
            except Exception as exc:
                logger.error("Streaming upload failed for doc %s: %s", doc_id, exc, exc_info=True)
                await queue.put({"type": "error", "detail": "Failed to process the file."})
            finally:
                s.close()
                await queue.put(None)

        task = asyncio.create_task(_worker())
        yield json.dumps(
            {
                "type": "progress",
                "document_id": doc_id,
                "stage": "uploading",
                "status": "Uploading",
                "progress": 20,
            }
        ) + "\n"
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield json.dumps(event) + "\n"
        finally:
            if not task.done():
                await task

    return StreamingResponse(
        _event_stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/kbs/{kb_id}/sample-document", response_model=UploadResponse, tags=["Ingestion"])
@router.post("/knowledge-bases/{kb_id}/sample-document", response_model=UploadResponse, tags=["Ingestion"])
@limiter.limit(settings.RATE_LIMIT_API)
async def ingest_sample_document(
    kb_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Ingest a bundled sample document through the normal pipeline.
    Marked as `is_sample=True` and excluded from user storage/doc quotas.
    """
    require_workspace_role(current_user, {"owner", "admin", "member"})
    check_ingestion_allowed(db, get_workspace_owner_id(current_user))
    kb = get_owned_kb_or_404(kb_id, current_user, db)

    sample_src = PROJECT_ROOT / "knowledge" / "company_policies.txt"
    if sample_src.exists():
        sample_bytes = sample_src.read_bytes()
        sample_name = "sample_company_guide.txt"
    else:
        sample_bytes = _DEFAULT_SAMPLE_DOC.encode("utf-8")
        sample_name = "sample_getting_started.md"

    doc_id = str(uuid.uuid4())
    req_id = f"req_{uuid.uuid4().hex[:12]}"
    base_dir = Path(settings.UPLOAD_STORAGE_DIR) / kb.id / doc_id
    base_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base_dir, 0o700)
    except OSError:
        pass
    dest_path = base_dir / sample_name
    dest_path.write_bytes(sample_bytes)

    doc = DocumentRecord(
        id=doc_id,
        kb_id=kb.id,
        owner_id=get_workspace_owner_id(current_user),
        filename=sample_name,
        content_hash=hashlib.sha256(sample_bytes).hexdigest(),
        size_bytes=len(sample_bytes),
        size_label=_format_size_label(len(sample_bytes)),
        stage="uploading",
        progress=15,
        is_sample=True,
        uploaded_by=current_user.email,
        request_id=req_id,
        storage_path=str(dest_path),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    try:
        result = await _run_document_ingestion(db, kb, doc, str(dest_path))
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Sample document ingestion failed for KB %s: %s", kb.id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Sample document ingestion failed.")

    chunk_count = int(result.get("chunks", 0) or 0)
    record_usage_and_cost_event(
        db,
        owner_id=kb.owner_id,
        kb_id=kb.id,
        event_type="embedding_tokens",
        model_id=kb.get_pipeline_settings().get("embedding_model") or settings.EMBEDDING_MODEL,
        embedding_tokens=max(1, chunk_count * 250),
        ingested_pages=max(1, chunk_count),
        user_id=current_user.id,
        request_id=req_id,
        environment=kb.environment or "test",
    )
    crud.write_audit(
        db,
        "SAMPLE_UPLOAD",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"document_id": doc.id, "filename": sample_name, "chunks": chunk_count},
    )
    return UploadResponse(
        document_id=doc.id,
        kb_id=kb.id,
        file=sample_name,
        chunks=chunk_count,
        status="success",
        stage="indexed",
        is_sample=True,
    )


# ---------------------------------------------------------------------------
# Document Listing, Content Preview, Retry, and Purge Deletion
# ---------------------------------------------------------------------------

def _get_qdrant_file_counts(
    collection_name: str,
    expected_files: Optional[Dict[str, int]] = None,
) -> Dict[str, int]:
    """Return per-file chunk counts for a collection without downloading chunk text."""
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    client = get_client()
    total_points: Optional[int] = None
    try:
        info = client.get_collection(collection_name)
        raw_total = getattr(info, "points_count", getattr(info, "vectors_count", None))
        if isinstance(raw_total, int):
            total_points = raw_total
            if total_points == 0:
                return {}
    except Exception as exc:
        logger.debug("get_collection failed for '%s': %s", collection_name, exc)

    if hasattr(client, "facet"):
        try:
            facet_res = client.facet(
                collection_name=collection_name,
                key="source_file",
                limit=1000,
                exact=True,
            )
            counts = {
                hit.value: int(hit.count)
                for hit in getattr(facet_res, "hits", [])
                if isinstance(getattr(hit, "value", None), str)
                and isinstance(getattr(hit, "count", None), int)
                and hit.count > 0
            }
            if counts and len(counts) < 1000 and (
                total_points is None or sum(counts.values()) == total_points
            ):
                return counts
        except Exception as exc:
            logger.debug("Facet file-count failed for '%s': %s", collection_name, exc)

    if (
        expected_files
        and total_points is not None
        and len(expected_files) <= 10
        and sum(expected_files.values()) == total_points
    ):
        try:
            verified: Dict[str, int] = {}
            for fn in expected_files:
                cnt_res = client.count(
                    collection_name=collection_name,
                    count_filter=Filter(
                        should=[
                            FieldCondition(key="source_file", match=MatchValue(value=fn)),
                            FieldCondition(key="source", match=MatchValue(value=fn)),
                        ]
                    ),
                    exact=True,
                )
                raw_cnt = getattr(cnt_res, "count", 0)
                cnt = int(raw_cnt) if isinstance(raw_cnt, int) else 0
                if cnt > 0:
                    verified[fn] = cnt
            if sum(verified.values()) == total_points:
                return verified
        except Exception as exc:
            logger.debug("Count verification failed for '%s': %s", collection_name, exc)

    counts: Dict[str, int] = {}
    offset = None
    while True:
        records, next_offset = client.scroll(
            collection_name=collection_name,
            limit=1000,
            offset=offset,
            with_payload=["source_file", "source"],
            with_vectors=False,
        )
        for rec in records:
            payload = rec.payload or {}
            fn = payload.get("source_file") or payload.get("source")
            if fn:
                counts[fn] = counts.get(fn, 0) + 1
        if next_offset is None or not records:
            break
        offset = next_offset
    return counts


@router.get("/knowledge-bases/{kb_id}/documents", response_model=List[DocumentItemResponse], tags=["Knowledge Base"])
@router.get("/kbs/{kb_id}/documents", response_model=List[DocumentItemResponse], tags=["Knowledge Base"])
async def list_kb_documents(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List documents in an owned knowledge base with pipeline stages and error info."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    doc_rows = crud.list_documents_for_kb(db, kb.id, get_workspace_owner_id(current_user))

    items: List[DocumentItemResponse] = [_to_doc_response(d) for d in doc_rows]
    # When SQL tracks documents for this KB, skip Qdrant scans and never resurrect
    # deleted/missing documents from audit_log.
    if items:
        return items

    qdrant_col = kb.qdrant_col
    qdrant_file_counts: Dict[str, int] = {}
    try:
        qdrant_file_counts = await run_in_threadpool(
            _get_qdrant_file_counts,
            qdrant_col,
            None,
        )
    except Exception as exc:
        logger.debug("Could not count Qdrant files for KB %s: %s", kb.id, exc)

    if not qdrant_file_counts:
        return []

    # Only enrich files that actually exist in Qdrant with legacy upload metadata.
    audit_meta_by_filename: Dict[str, Tuple[str, str]] = {}
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.kb_id == kb.id, AuditLog.action == "UPLOAD")
        .order_by(AuditLog.created_at.desc())
        .all()
    )
    for log in logs:
        if not log.extra:
            continue
        try:
            data = json.loads(log.extra)
            fn = data.get("filename")
            if fn and fn not in audit_meta_by_filename:
                audit_meta_by_filename[fn] = (
                    data.get("size", "—"),
                    log.created_at.strftime("%b %d, %Y"),
                )
        except Exception:
            pass

    for fn, count in qdrant_file_counts.items():
        if fn in audit_meta_by_filename:
            size_label, added_label = audit_meta_by_filename[fn]
            items.append(
                DocumentItemResponse(
                    id=f"legacy:{fn}",
                    kb_id=kb.id,
                    filename=fn,
                    status="Indexed",
                    stage="indexed",
                    progress=100,
                    chunks=count,
                    size=size_label,
                    added=added_label,
                )
            )
        else:
            items.append(
                DocumentItemResponse(
                    id=f"qdrant:{fn}",
                    kb_id=kb.id,
                    filename=fn,
                    status="Indexed",
                    stage="indexed",
                    progress=100,
                    chunks=count,
                    size="—",
                    added="In Vector Store",
                )
            )

    return items


@router.get("/knowledge-bases/{kb_id}/documents/content", tags=["Knowledge Base"])
@router.get("/kbs/{kb_id}/documents/content", tags=["Knowledge Base"])
async def get_document_content_by_filename(
    kb_id: str,
    filename: str = Query(..., min_length=1, max_length=255),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve stored document text or indexed chunks for citation highlighting (CHAT-1)."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    doc = crud.get_owned_document_by_filename(db, kb.id, get_workspace_owner_id(current_user), filename)

    chunks_text: List[Dict] = []
    try:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        client = get_client()
        records, _ = client.scroll(
            collection_name=kb.qdrant_col,
            scroll_filter=Filter(
                should=[
                    FieldCondition(key="source_file", match=MatchValue(value=filename)),
                    FieldCondition(key="source", match=MatchValue(value=filename)),
                ]
            ),
            limit=100,
            with_payload=True,
            with_vectors=False,
        )
        for rec in records:
            payload = rec.payload or {}
            chunks_text.append(
                {
                    "chunk_index": payload.get("chunk_index", len(chunks_text)),
                    "text": payload.get("text", ""),
                    "page": payload.get("page"),
                    "rows": payload.get("rows"),
                }
            )
        chunks_text.sort(key=lambda c: (c.get("chunk_index") or 0))
    except Exception as exc:
        logger.debug("Scroll chunks for content preview failed: %s", exc)

    raw_text = ""
    if doc and doc.storage_path and Path(doc.storage_path).exists():
        ext = Path(doc.storage_path).suffix.lower()
        if ext in {".txt", ".md", ".csv", ".json"}:
            try:
                raw_text = Path(doc.storage_path).read_text(encoding="utf-8", errors="replace")[:50000]
            except Exception:
                pass

    return {
        "kb_id": kb.id,
        "filename": filename,
        "document_id": doc.id if doc else None,
        "raw_text": raw_text,
        "chunks": chunks_text,
    }


@router.post("/documents/{doc_id}/retry", response_model=UploadResponse, tags=["Ingestion"])
@limiter.limit(settings.RATE_LIMIT_API)
async def retry_document_ingestion(
    doc_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retry ingestion for a failed document owned by the caller's workspace."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    check_ingestion_allowed(db, get_workspace_owner_id(current_user))
    doc = crud.get_owned_document(db, doc_id, get_workspace_owner_id(current_user))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    kb = get_owned_kb_or_404(doc.kb_id, current_user, db)
    if not doc.storage_path or not Path(doc.storage_path).exists():
        raise HTTPException(
            status_code=400,
            detail="Stored file is no longer available for retry. Please upload the file again.",
        )

    doc.request_id = f"req_{uuid.uuid4().hex[:12]}"
    crud.update_document_stage(db, doc.id, "queued", progress=10, error_code=None, error_message=None)

    try:
        result = await _run_document_ingestion(db, kb, doc, doc.storage_path)
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="The file could not be processed. It may be empty, corrupted, or in an unsupported layout.",
        )
    except Exception as exc:
        logger.error("Retry ingestion failed for doc %s: %s", doc.id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Document ingestion retry failed.")

    chunk_count = int(result.get("chunks", 0) or 0)
    record_usage_and_cost_event(
        db,
        owner_id=kb.owner_id,
        kb_id=kb.id,
        event_type="embedding_tokens",
        model_id=kb.get_pipeline_settings().get("embedding_model") or settings.EMBEDDING_MODEL,
        embedding_tokens=max(1, chunk_count * 250),
        ingested_pages=max(1, chunk_count),
        user_id=current_user.id,
        request_id=doc.request_id,
        environment=kb.environment or "test",
    )
    crud.write_audit(
        db,
        "DOCUMENT_RETRY",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"document_id": doc.id, "filename": doc.filename, "chunks": chunk_count},
    )
    return UploadResponse(
        document_id=doc.id,
        kb_id=kb.id,
        file=doc.filename,
        chunks=chunk_count,
        status="success",
        stage="indexed",
        is_sample=bool(doc.is_sample),
    )


def _purge_document(
    db: Session,
    *,
    kb: KnowledgeBase,
    filename: str,
    doc: Optional[DocumentRecord],
    user_id: str,
    ip_addr: str,
) -> None:
    """
    Mark document as deleting (immediately excluded from retrieval),
    remove Qdrant chunks, invalidate cache, delete stored file, and mark purged.
    """
    if doc:
        crud.update_document_stage(db, doc.id, "deleting", progress=0)

    success = delete_file_chunks(kb.qdrant_col, filename)
    if not success:
        if doc:
            crud.update_document_stage(
                db,
                doc.id,
                "failed",
                error_code="purge_error",
                error_message=f"Failed to delete chunks for '{filename}' from vector store.",
            )
        logger.error("Failed to delete chunks for '%s' in collection '%s'", filename, kb.qdrant_col)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete chunks for '{filename}' from vector store.",
        )

    invalidate_kb_cache(kb.qdrant_col)
    crud.delete_file_audit_logs(db, kb.id, filename)

    if doc:
        if doc.storage_path:
            p = Path(doc.storage_path)
            p.unlink(missing_ok=True)
            shutil.rmtree(p.parent, ignore_errors=True)
        crud.update_document_stage(db, doc.id, "purged", progress=100, chunks_count=0)

    crud.write_audit(
        db,
        "DOCUMENT_DELETE",
        user_id=user_id,
        kb_id=kb.id,
        ip_addr=ip_addr,
        extra={"filename": filename, "document_id": doc.id if doc else None},
    )


@router.delete("/documents/{doc_id}", status_code=204, tags=["Knowledge Base"])
async def delete_document_by_id(
    doc_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete and purge a document by its ID."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    tenant = check_tenant_access(db, get_workspace_owner_id(current_user), allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    doc = crud.get_owned_document(db, doc_id, get_workspace_owner_id(current_user))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    kb = get_owned_kb_or_404(doc.kb_id, current_user, db)
    _purge_document(
        db,
        kb=kb,
        filename=doc.filename,
        doc=doc,
        user_id=current_user.id,
        ip_addr=get_client_ip(request),
    )


@router.delete("/knowledge-bases/{kb_id}/documents/{filename:path}", status_code=204, tags=["Knowledge Base"])
@router.delete("/kbs/{kb_id}/documents/{filename:path}", status_code=204, tags=["Knowledge Base"])
async def delete_kb_document(
    kb_id: str,
    filename: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a document and all its chunks from the knowledge base by filename."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    tenant = check_tenant_access(db, get_workspace_owner_id(current_user), allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    if not filename or len(filename) > 255:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    doc = crud.get_owned_document_by_filename(db, kb.id, get_workspace_owner_id(current_user), filename)
    _purge_document(
        db,
        kb=kb,
        filename=filename,
        doc=doc,
        user_id=current_user.id,
        ip_addr=get_client_ip(request),
    )
