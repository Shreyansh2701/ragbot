"""Knowledge base management and document ingestion endpoints."""

import asyncio
import json
import logging
import re
import tempfile
from pathlib import Path
from typing import List, Tuple

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import get_client_ip, get_owned_kb_or_404
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import get_current_user
from app.db.models import AuditLog, KnowledgeBase, User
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
from app.schemas import CreateKBRequest, KBListItem, KBResponse, UploadResponse
from app.services.cache import invalidate_kb_cache
from app.services.quota import check_kb_quota

logger = logging.getLogger(__name__)

router = APIRouter()

ALLOWED_UPLOAD_EXTENSIONS = {".csv", ".pdf", ".docx", ".txt", ".md", ".json"}
UPLOAD_READ_CHUNK_SIZE = 65_536
MAX_CONCURRENT_INGESTIONS = 2  # caps simultaneous parsing/embedding jobs

_ingest_semaphore = asyncio.Semaphore(MAX_CONCURRENT_INGESTIONS)


def _kb_vectors_count(kb: KnowledgeBase) -> int:
    try:
        info = get_collection_info(kb.qdrant_col)
        return int(info.get("points_count") or info.get("vectors_count") or 0)
    except Exception:
        return 0


async def _save_upload_to_temp(file: UploadFile, suffix: str, max_bytes: int) -> Tuple[str, int]:
    """
    Stream an upload to a temp file, enforcing the size limit as we go.
    Returns (temp_path, total_bytes). Cleans up the temp file itself on failure.
    """
    tmp_path = None
    total = 0
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp_path = tmp.name
            while chunk := await file.read(UPLOAD_READ_CHUNK_SIZE):
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds the {settings.QUOTA_MAX_UPLOAD_MB} MB upload limit.",
                    )
                tmp.write(chunk)
    except BaseException:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)
        raise
    return tmp_path, total


@router.get("/knowledge-bases", response_model=List[KBListItem], tags=["Knowledge Base"])
async def list_knowledge_bases(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    List knowledge bases owned by the current user.
    Queries the ownership table — never calls Qdrant's global collection list.
    Auto-cleans orphaned KBs whose Qdrant collection no longer exists.
    """
    kbs = crud.list_kbs_for_user(db, current_user.id)
    result = []
    for kb in kbs:
        # Check if the Qdrant collection still exists; if not, auto-cleanup
        if not collection_exists(kb.qdrant_col):
            logger.warning(
                "Orphaned KB '%s' (id=%s): Qdrant collection '%s' missing. Auto-deleting.",
                kb.display_name,
                kb.id,
                kb.qdrant_col,
            )
            invalidate_kb_cache(kb.qdrant_col)
            crud.delete_kb(db, kb)
            continue
        result.append(
            KBListItem(
                id=kb.id,
                display_name=kb.display_name,
                vectors_count=_kb_vectors_count(kb),
                created_at=kb.created_at,
            )
        )
    return result


@router.post("/knowledge-bases", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
@limiter.limit(settings.RATE_LIMIT_API)
async def create_knowledge_base(
    request: Request,
    body: CreateKBRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new knowledge base. Enforces the per-user KB quota."""
    check_kb_quota(db, current_user.id)

    try:
        kb = crud.create_kb(db, current_user.id, body.display_name)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    # Provision the Qdrant collection
    try:
        ensure_collection(kb.qdrant_col)
    except Exception as exc:
        logger.error("Failed to create Qdrant collection for KB %s: %s", kb.id, exc)
        crud.delete_kb(db, kb)
        raise HTTPException(status_code=500, detail="Could not provision vector store collection.")

    crud.write_audit(
        db,
        "KB_CREATE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"display_name": kb.display_name},
    )
    return KBResponse(id=kb.id, display_name=kb.display_name, vectors_count=0, created_at=kb.created_at)


@router.delete("/knowledge-bases/{kb_id}", status_code=204, tags=["Knowledge Base"])
async def delete_knowledge_base(
    kb_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a knowledge base and its Qdrant collection. Returns 404 if not owned."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)

    qdrant_col = kb.qdrant_col
    display_name = kb.display_name

    # Invalidate semantic cache before deleting the KB
    invalidate_kb_cache(qdrant_col)

    # Delete DB row first — if Qdrant fails the row is gone and we log the orphan
    crud.delete_kb(db, kb)

    try:
        delete_collection(qdrant_col)
    except Exception as exc:
        logger.error(
            "KB %s DB row deleted but Qdrant collection '%s' deletion failed: %s",
            kb_id,
            qdrant_col,
            exc,
        )
        # The collection is now orphaned in Qdrant — log for manual cleanup
        crud.write_audit(
            db,
            "KB_DELETE_QDRANT_FAIL",
            user_id=current_user.id,
            kb_id=kb_id,
            ip_addr=get_client_ip(request),
            extra={"qdrant_col": qdrant_col, "error": str(exc)},
        )
        # Still return 204 — the ownership row is gone; data may persist in Qdrant
        return

    crud.write_audit(
        db,
        "KB_DELETE",
        user_id=current_user.id,
        kb_id=kb_id,
        ip_addr=get_client_ip(request),
        extra={"display_name": display_name},
    )


@router.post("/upload", response_model=UploadResponse, tags=["Ingestion"])
@limiter.limit(settings.RATE_LIMIT_API)
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    kb_id: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Upload and ingest a document into an owned knowledge base.
    Supported formats: .csv, .pdf, .docx, .txt, .md, .json
    """
    kb = get_owned_kb_or_404(kb_id, current_user, db)

    # Sanitize filename (no path traversal / special chars) and validate extension
    raw_name = Path(file.filename or "document").name
    safe_filename = re.sub(r"[^a-zA-Z0-9_.\- ]", "_", raw_name).strip()
    suffix = Path(safe_filename).suffix.lower()
    if suffix not in ALLOWED_UPLOAD_EXTENSIONS:
        logger.error(
            "Upload rejected: unsupported file extension '%s' for '%s' in KB %s (user %s)",
            suffix,
            safe_filename,
            kb.id,
            current_user.id,
        )
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_UPLOAD_EXTENSIONS))}",
        )

    # Stream to a temp file with size enforcement
    max_bytes = settings.QUOTA_MAX_UPLOAD_MB * 1024 * 1024
    try:
        tmp_path, total = await _save_upload_to_temp(file, suffix, max_bytes)
    except HTTPException as exc:
        if exc.status_code == 413:
            logger.error(
                "Upload rejected: file '%s' exceeds quota limit of %d MB in KB %s (user %s)",
                safe_filename,
                settings.QUOTA_MAX_UPLOAD_MB,
                kb.id,
                current_user.id,
            )
        raise

    try:
        # Run blocking work in a worker thread so the event loop stays responsive,
        # and limit how many ingestions run at the same time.
        async with _ingest_semaphore:
            result = await run_in_threadpool(
                ingest_file,
                tmp_path,
                collection_name=kb.qdrant_col,
                source_name=safe_filename,
            )
    except IngestionError as exc:
        # Messages we wrote ourselves: safe to show to the client
        logger.error(
            "IngestionError for KB %s, file '%s': %s",
            kb.id,
            safe_filename,
            exc,
            exc_info=True,
        )
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        # Library-originated ValueError: log details, return a generic message
        logger.error(
            "File parsing/validation error for KB %s, file '%s': %s",
            kb.id,
            safe_filename,
            exc,
            exc_info=True,
        )
        raise HTTPException(
            status_code=400,
            detail="The file could not be processed. It may be empty, corrupted, or in an unsupported layout.",
        )
    except Exception as exc:
        logger.error(
            "Unexpected ingestion error for KB %s file %s: %s",
            kb.id,
            safe_filename,
            exc,
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to process the file. Please try again or contact support.",
        )
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    chunk_count = result.get("chunks", 0)

    # Invalidate semantic cache first — new documents change retrieval context
    if chunk_count:
        invalidate_kb_cache(kb.qdrant_col)

    size_label = (
        f"{total / (1024 * 1024):.1f} MB"
        if total >= 1024 * 1024
        else f"{max(1, round(total / 1024))} KB"
    )
    crud.write_audit(
        db,
        "UPLOAD",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"filename": safe_filename, "chunks": chunk_count, "size": size_label},
    )

    return UploadResponse(
        kb_id=kb.id,
        file=safe_filename,
        chunks=chunk_count,
        status=result.get("status", "success"),
    )


@router.get("/knowledge-bases/{kb_id}/documents", tags=["Knowledge Base"])
async def list_kb_documents(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List documents uploaded to an owned knowledge base."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.kb_id == kb.id, AuditLog.action == "UPLOAD")
        .order_by(AuditLog.created_at.desc())
        .all()
    )
    docs = []
    seen = set()
    for log in logs:
        if log.extra:
            try:
                data = json.loads(log.extra)
                fn = data.get("filename")
                if fn and fn not in seen:
                    seen.add(fn)
                    docs.append(
                        {
                            "filename": fn,
                            "status": "Indexed",
                            "added": log.created_at.strftime("%b %d, %Y"),
                            "size": data.get("size", "1.2 MB"),
                            "chunks": data.get("chunks", 1),
                        }
                    )
            except Exception:
                pass

    # Discover distinct files and real chunk counts directly from Qdrant
    qdrant_file_counts = {}
    try:
        client = get_client()
        offset = None
        while True:
            records, next_offset = client.scroll(
                collection_name=kb.qdrant_col,
                limit=100,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for rec in records:
                p = rec.payload or {}
                fn = p.get("source_file") or p.get("source")
                if fn:
                    qdrant_file_counts[fn] = qdrant_file_counts.get(fn, 0) + 1
            if next_offset is None or not records:
                break
            offset = next_offset
    except Exception as exc:
        logger.debug("Could not scroll Qdrant points for KB %s: %s", kb.id, exc)

    # Sync chunk counts for audit-logged docs with real points in Qdrant
    for doc in docs:
        fn = doc["filename"]
        if fn in qdrant_file_counts:
            doc["chunks"] = qdrant_file_counts[fn]

    # If any file exists in Qdrant but its audit log was removed, include it so the user can see and delete it
    for fn, count in qdrant_file_counts.items():
        if fn not in seen:
            seen.add(fn)
            docs.append(
                {
                    "filename": fn,
                    "status": "Indexed",
                    "added": "In Vector Store",
                    "size": "—",
                    "chunks": count,
                }
            )

    return docs


@router.delete("/knowledge-bases/{kb_id}/documents/{filename:path}", status_code=204, tags=["Knowledge Base"])
async def delete_kb_document(
    kb_id: str,
    filename: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Delete a document and all its chunks from the knowledge base:
      - Deletes matching vector points from Qdrant
      - Deletes UPLOAD audit records
      - Invalidates the semantic cache for this KB
    """
    kb = get_owned_kb_or_404(kb_id, current_user, db)

    # 1. Delete points / chunks from Qdrant collection
    success = delete_file_chunks(kb.qdrant_col, filename)
    if not success:
        logger.error("Failed to delete chunks for '%s' in collection '%s'", filename, kb.qdrant_col)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete chunks for '{filename}' from vector store.",
        )

    # 2. Invalidate semantic cache for this KB after Qdrant deletion succeeds
    invalidate_kb_cache(kb.qdrant_col)

    # 3. Delete audit log entries for this file
    crud.delete_file_audit_logs(db, kb.id, filename)

    # 4. Log document deletion audit
    crud.write_audit(
        db,
        "DOCUMENT_DELETE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=get_client_ip(request),
        extra={"filename": filename},
    )
