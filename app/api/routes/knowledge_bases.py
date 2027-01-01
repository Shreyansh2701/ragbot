"""Knowledge base management, document ingestion pipeline, and purge endpoints."""

import asyncio
import codecs
import contextlib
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
from collections import Counter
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
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json"}
BINARY_SIGNATURES = (b"MZ", b"\x7fELF", b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff")
UPLOAD_READ_CHUNK_SIZE = 65_536
MAX_CONCURRENT_INGESTIONS = 2

UNREADABLE_FILE_MSG = "The file could not be processed. It may be empty, corrupted, or in an unsupported layout."
PROCESSING_FAILED_MSG = "Failed to process the file. Please try again or contact support."
NO_TEXT_MSG = "No readable text chunks could be extracted from this file."

_STAGE_LABELS = {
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

# (keywords, error_code, message or None to show the raw error). First match wins.
_ERROR_RULES = (
    (("password", "encrypted"), "password_protected",
     "The PDF appears to be password-protected. Remove protection and retry."),
    (("unsupported", "extension"), "unsupported_format", None),
    (("too large", "limit"), "file_too_large", None),
    (("quota",), "quota_exceeded", None),
    (("timed out", "timeout"), "vector_store_timeout",
     "Uploading vectors to the vector database timed out. Please retry."),
    (("embed",), "embedding_error", "Failed to generate embeddings for this document. Please retry."),
)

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


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _kb_route(method: str, path: str = "", **options):
    """Register a handler under both /knowledge-bases and /kbs."""
    def register(handler):
        for prefix in ("/knowledge-bases", "/kbs"):
            router.add_api_route(prefix + path, handler, methods=[method], **options)
        return handler
    return register


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=400, detail=detail)


def _new_request_id() -> str:
    return f"req_{uuid.uuid4().hex[:12]}"


def _audit(db: Session, action: str, request: Request, user: User, kb_id: str, **extra) -> None:
    crud.write_audit(
        db, action, user_id=user.id, kb_id=kb_id, ip_addr=get_client_ip(request), extra=extra
    )


def _require_write_access(db: Session, current_user: User) -> str:
    """Enforce workspace write role, tenant access, and maintenance mode; return owner_id."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    tenant = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    check_maintenance_mode(db, is_write=True, region=tenant.get("region") if tenant else None)
    return owner_id


def _require_ingestion_access(db: Session, current_user: User) -> str:
    """Enforce workspace write role and ingestion controls; return owner_id."""
    require_workspace_role(current_user, {"owner", "admin", "member"})
    owner_id = get_workspace_owner_id(current_user)
    check_ingestion_allowed(db, owner_id)
    return owner_id


def _kb_vectors_count(kb: KnowledgeBase) -> int:
    try:
        info = get_collection_info(kb.qdrant_col)
        return int(info.get("points_count") or info.get("vectors_count") or 0)
    except Exception:
        return 0


def _kb_response(
    db: Session,
    kb: KnowledgeBase,
    *,
    docs: Optional[List[DocumentRecord]] = None,
    vectors: Optional[int] = None,
    schema=KBResponse,
):
    """Build the API view of a KB, loading documents / vector count only if not supplied."""
    if docs is None:
        docs = crud.list_documents_for_kbs(db, [kb.id]).get(kb.id, [])
    if vectors is None:
        vectors = 0 if docs else _kb_vectors_count(kb)
    return schema(
        id=kb.id,
        display_name=kb.display_name,
        environment="live" if kb.environment == "live" else "test",
        max_documents=kb.get_max_documents(),
        pipeline_settings=kb.get_pipeline_settings(),
        created_at=kb.created_at,
        updated_at=kb.updated_at,
        **crud.compute_kb_metrics_from_docs(docs, qdrant_vectors_count=vectors),
    )


async def _create_kb(
    db: Session,
    owner_id: str,
    name: str,
    *,
    environment: str,
    pipeline_settings: Optional[Dict] = None,
    failure_detail: str,
) -> KnowledgeBase:
    """Create the DB row and its Qdrant collection, rolling the row back if Qdrant fails."""
    try:
        kb = crud.create_kb(
            db, owner_id, name, environment=environment, pipeline_settings=pipeline_settings
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    try:
        await run_in_threadpool(ensure_collection, kb.qdrant_col)
    except Exception as exc:
        logger.error("Failed to create Qdrant collection for KB %s: %s", kb.id, exc)
        crud.delete_kb(db, kb)
        raise HTTPException(status_code=500, detail=failure_detail)
    _invalidate_collection_exists_cache(kb.qdrant_col)
    return kb


# ---------------------------------------------------------------------------
# Upload staging and validation
# ---------------------------------------------------------------------------

def _format_size_label(total_bytes: int) -> str:
    if total_bytes >= 1024 * 1024:
        return f"{total_bytes / (1024 * 1024):.1f} MB"
    return f"{max(1, round(total_bytes / 1024))} KB"


def _ensure_staging_dir(kb_id: str, doc_id: str) -> Path:
    """Create and restrict (0700) the transient staging directory for an uploaded document."""
    base_dir = Path(settings.UPLOAD_STORAGE_DIR) / kb_id / doc_id
    base_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(base_dir, 0o700)
    return base_dir


def _delete_staged_file(file_path: Optional[str]) -> None:
    """Remove a temporary uploaded file and its staging directory from disk."""
    if not file_path:
        return
    try:
        path = Path(file_path)
        path.unlink(missing_ok=True)
        shutil.rmtree(path.parent, ignore_errors=True)
    except Exception as exc:
        logger.debug("Could not delete staged upload '%s': %s", file_path, exc)


def _cleanup_expired_staged_files() -> None:
    """Delete staged failed/orphaned upload files older than UPLOAD_STAGING_TTL_SECONDS."""
    ttl = settings.UPLOAD_STAGING_TTL_SECONDS
    root = Path(settings.UPLOAD_STORAGE_DIR)
    if ttl <= 0 or not root.exists():
        return
    cutoff = time.time() - ttl
    try:
        for kb_dir in filter(Path.is_dir, root.iterdir()):
            for doc_dir in filter(Path.is_dir, kb_dir.iterdir()):
                with contextlib.suppress(OSError):
                    if doc_dir.stat().st_mtime < cutoff:
                        shutil.rmtree(doc_dir, ignore_errors=True)
            with contextlib.suppress(OSError):
                if not any(kb_dir.iterdir()):
                    kb_dir.rmdir()
    except Exception as exc:
        logger.debug("Failed sweeping expired staged uploads: %s", exc)


def _validate_docx(path: Path, head: bytes, max_bytes: int) -> None:
    if not head.startswith(b"PK\x03\x04") or not zipfile.is_zipfile(path):
        raise _bad_request("File content is not a valid DOCX archive.")
    max_uncompressed = min(max_bytes * 5, 50 * 1024 * 1024)
    total = 0
    try:
        with zipfile.ZipFile(path) as zf:
            if not {"[Content_Types].xml", "word/document.xml"} <= set(zf.namelist()):
                raise _bad_request("Archive is missing required DOCX document structure.")
            for info in zf.infolist():
                if info.is_dir():
                    continue
                with zf.open(info) as member:
                    while chunk := member.read(UPLOAD_READ_CHUNK_SIZE):
                        total += len(chunk)
                        if total > max_uncompressed:
                            raise _bad_request("DOCX uncompressed content exceeds safety limit.")
    except HTTPException:
        raise
    except Exception:
        raise _bad_request("Invalid or corrupted DOCX archive.")


def _validate_text(path: Path, suffix: str, head: bytes) -> None:
    binary_msg = f"Binary content is not allowed in {suffix} files."
    if b"\x00" in head:
        raise _bad_request(binary_msg)
    if head.startswith(BINARY_SIGNATURES):
        raise _bad_request(f"File content signature does not match {suffix} text format.")
    # Incremental: a multi-byte character may be split across two chunks.
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with open(path, "rb") as fh:
            while chunk := fh.read(UPLOAD_READ_CHUNK_SIZE):
                if b"\x00" in chunk:
                    raise _bad_request(binary_msg)
                decoder.decode(chunk)
        decoder.decode(b"", final=True)  # reject a file that ends mid-character
    except UnicodeDecodeError:
        raise _bad_request(f"File must be valid UTF-8 text for {suffix} format.")


def _validate_uploaded_file_content(path: Path, suffix: str, max_bytes: int) -> None:
    """Verify actual file signature/structure matches the declared extension and is not a zip-bomb."""
    if path.stat().st_size == 0:
        raise _bad_request("Uploaded file is empty.")
    with open(path, "rb") as fh:
        head = fh.read(4096)
    if suffix == ".pdf":
        if not head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"%PDF-"):
            raise _bad_request("File content does not match PDF signature (%PDF-).")
    elif suffix == ".docx":
        _validate_docx(path, head, max_bytes)
    elif suffix in TEXT_EXTENSIONS:
        _validate_text(path, suffix, head)


async def _save_upload_to_disk(
    file: UploadFile, kb_id: str, doc_id: str, filename: str, remaining_storage: int
) -> Tuple[str, int, str]:
    """Stream upload to transient staging storage (0700), enforcing size/type/quota and computing sha256."""
    _cleanup_expired_staged_files()
    base_dir = _ensure_staging_dir(kb_id, doc_id)
    dest_path = base_dir / filename
    max_bytes = settings.QUOTA_MAX_UPLOAD_MB * 1024 * 1024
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
                if total > remaining_storage:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Workspace storage limit ({settings.QUOTA_MAX_STORAGE_MB} MB) exceeded.",
                    )
                hasher.update(chunk)
                out.write(chunk)
        _validate_uploaded_file_content(dest_path, Path(filename).suffix.lower(), max_bytes)
    except BaseException:
        dest_path.unlink(missing_ok=True)
        shutil.rmtree(base_dir, ignore_errors=True)
        raise
    return str(dest_path), total, hasher.hexdigest()


def _enforce_kb_document_limit(db: Session, kb: KnowledgeBase) -> None:
    """Raise 403 when the KB has reached its configured per-KB document upload limit."""
    max_docs = kb.get_max_documents()
    if crud.count_quota_documents_for_kb(db, kb.id) >= max_docs:
        noun = "document" if max_docs == 1 else "documents"
        raise HTTPException(
            status_code=403,
            detail=(
                f"Document limit reached ({max_docs} {noun} per knowledge base). "
                "Delete an existing document or contact your administrator to increase the limit."
            ),
        )


def _remaining_storage_bytes(db: Session, owner_id: str) -> int:
    rows = db.query(DocumentRecord).filter(
        DocumentRecord.owner_id == owner_id,
        DocumentRecord.is_sample.is_(False),
        DocumentRecord.stage.notin_(("purged", "deleting")),
    )
    used = sum(d.size_bytes or 0 for d in rows.all())
    return max(0, settings.QUOTA_MAX_STORAGE_MB * 1024 * 1024 - used)


def _new_document(
    kb: KnowledgeBase,
    user: User,
    *,
    doc_id: str,
    filename: str,
    content_hash: str,
    size: int,
    path: str,
    is_sample: bool = False,
) -> DocumentRecord:
    return DocumentRecord(
        id=doc_id,
        kb_id=kb.id,
        owner_id=get_workspace_owner_id(user),
        filename=filename,
        content_hash=content_hash,
        size_bytes=size,
        size_label=_format_size_label(size),
        stage="uploading",
        progress=15,
        is_sample=is_sample,
        uploaded_by=user.email,
        request_id=_new_request_id(),
        storage_path=path,
    )


async def _stage_upload(db: Session, kb: KnowledgeBase, user: User, file: UploadFile) -> DocumentRecord:
    """Check access, quotas and type, stage the file, and create its DocumentRecord."""
    owner_id = _require_ingestion_access(db, user)
    _enforce_kb_document_limit(db, kb)

    raw_name = Path(file.filename or "document").name
    filename = re.sub(r"[^a-zA-Z0-9_.\- ]", "_", raw_name).strip().lstrip(".")
    suffix = Path(filename).suffix.lower()
    if not filename or suffix not in ALLOWED_UPLOAD_EXTENSIONS:
        raise _bad_request(
            f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_UPLOAD_EXTENSIONS))}"
        )

    doc_id = str(uuid.uuid4())
    path, size, content_hash = await _save_upload_to_disk(
        file, kb.id, doc_id, filename, _remaining_storage_bytes(db, owner_id)
    )
    doc = _new_document(
        kb, user, doc_id=doc_id, filename=filename, content_hash=content_hash, size=size, path=path
    )
    try:
        # Lock the KB row and re-check so parallel uploads cannot exceed the limit.
        locked_kb = (
            db.query(KnowledgeBase).filter(KnowledgeBase.id == kb.id).with_for_update().first()
        )
        if not locked_kb:
            raise HTTPException(status_code=404, detail="Knowledge base not found.")
        _enforce_kb_document_limit(db, locked_kb)
        db.add(doc)
        db.commit()
        db.refresh(doc)
    except Exception:
        db.rollback()
        _delete_staged_file(path)
        raise
    return doc


# ---------------------------------------------------------------------------
# Ingestion
# ---------------------------------------------------------------------------

def _classify_error(exc: Exception) -> Tuple[str, str]:
    msg = str(exc) or "Document processing failed."
    lower = msg.lower()
    for keywords, code, friendly in _ERROR_RULES:
        if any(word in lower for word in keywords):
            return code, friendly or msg
    if isinstance(exc, IngestionError):
        return "parse_error", msg
    if isinstance(exc, ValueError):
        return "parse_error", UNREADABLE_FILE_MSG
    return "embedding_error", PROCESSING_FAILED_MSG


def _ingestion_http_error(exc: Exception, fallback: str, *, value_error_is_400: bool = True) -> HTTPException:
    if isinstance(exc, IngestionError):
        return _bad_request(str(exc))
    if value_error_is_400 and isinstance(exc, ValueError):
        return _bad_request(UNREADABLE_FILE_MSG)
    return HTTPException(status_code=500, detail=fallback)


def _stage_status_label(stage: str, progress: int) -> str:
    if stage == "embedding" and progress >= 94:
        return "Uploading vectors"
    return _STAGE_LABELS.get(stage, stage.title())


async def _run_document_ingestion(
    db: Session,
    kb: KnowledgeBase,
    doc: DocumentRecord,
    on_progress: Optional[Callable[[str, int], None]] = None,
) -> Dict:
    """Ingest the document's staged file, recording each stage on its DocumentRecord."""
    from app.db.session import SessionLocal

    file_path = doc.storage_path

    def _emit(stage: str, pct: int) -> None:
        if on_progress:
            with contextlib.suppress(Exception):
                on_progress(stage, pct)

    def _progress(stage: str, pct: int) -> None:
        with SessionLocal() as s:
            crud.update_document_stage(s, doc.id, stage, progress=pct)
        _emit(stage, pct)

    def _mark_failed(code: str, message: str) -> None:
        crud.update_document_stage(
            db, doc.id, "failed", progress=0, error_code=code, error_message=message
        )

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
        code, message = _classify_error(exc)
        logger.error("Ingestion failed for KB %s doc %s (%s): %s", kb.id, doc.id, code, exc, exc_info=True)
        _mark_failed(code, message)
        raise

    chunk_count = int(result.get("chunks", 0) or 0)
    if chunk_count == 0 and result.get("status") == "empty":
        _mark_failed("parse_error", NO_TEXT_MSG)
        raise IngestionError(NO_TEXT_MSG)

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


def _finish_ingestion(
    db: Session,
    kb: KnowledgeBase,
    doc: DocumentRecord,
    user: User,
    request: Request,
    result: Dict,
    action: str,
    status: str = "success",
    **audit_extra,
) -> UploadResponse:
    """Record usage and audit for a successful ingestion, then build the response."""
    chunks = int(result.get("chunks", 0) or 0)
    record_usage_and_cost_event(
        db,
        owner_id=kb.owner_id,
        kb_id=kb.id,
        event_type="embedding_tokens",
        model_id=kb.get_pipeline_settings().get("embedding_model") or settings.EMBEDDING_MODEL,
        embedding_tokens=max(1, chunks * 250),
        ingested_pages=max(1, chunks),
        user_id=user.id,
        request_id=doc.request_id,
        environment=kb.environment or "test",
    )
    _audit(db, action, request, user, kb.id,
           document_id=doc.id, filename=doc.filename, chunks=chunks, **audit_extra)
    return UploadResponse(
        document_id=doc.id,
        kb_id=kb.id,
        file=doc.filename,
        chunks=chunks,
        status=status,
        stage="indexed",
        is_sample=bool(doc.is_sample),
    )


async def _ingest_upload(
    db: Session,
    kb: KnowledgeBase,
    doc: DocumentRecord,
    user: User,
    request: Request,
    *,
    raise_on_error: bool,
    on_progress: Optional[Callable[[str, int], None]] = None,
) -> UploadResponse:
    try:
        result = await _run_document_ingestion(db, kb, doc, on_progress)
    except Exception as exc:
        if raise_on_error:
            raise _ingestion_http_error(exc, PROCESSING_FAILED_MSG)
        return UploadResponse(
            document_id=doc.id, kb_id=kb.id, file=doc.filename,
            chunks=0, status="failed", stage="failed",
        )
    return _finish_ingestion(
        db, kb, doc, user, request, result, "UPLOAD",
        status=result.get("status", "success"), size=doc.size_label,
    )


def _stream_upload(request: Request, kb_id: str, doc_id: str, user_id: str) -> StreamingResponse:
    """Ingest in a background task, emitting one NDJSON line per stage."""

    def _progress_event(stage: str, pct: int) -> Dict:
        return {
            "type": "progress",
            "document_id": doc_id,
            "stage": stage,
            "status": _stage_status_label(stage, pct),
            "progress": pct,
        }

    async def _event_stream():
        from app.db.session import SessionLocal

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Optional[Dict]] = asyncio.Queue()

        def _on_progress(stage: str, pct: int) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, _progress_event(stage, pct))

        async def _worker() -> None:
            # Own session: the request's session is not usable once streaming starts.
            s = SessionLocal()
            try:
                kb = s.query(KnowledgeBase).filter_by(id=kb_id).first()
                doc = s.query(DocumentRecord).filter_by(id=doc_id).first()
                user = s.query(User).filter_by(id=user_id).first()
                if not kb or not doc or not user:
                    await queue.put({"type": "error", "detail": "Upload record not found."})
                    return
                resp = await _ingest_upload(
                    s, kb, doc, user, request, raise_on_error=False, on_progress=_on_progress
                )
                await queue.put({"type": "complete", "result": resp.model_dump()})
            except Exception as exc:
                logger.error("Streaming upload failed for doc %s: %s", doc_id, exc, exc_info=True)
                await queue.put({"type": "error", "detail": "Failed to process the file."})
            finally:
                s.close()
                await queue.put(None)

        task = asyncio.create_task(_worker())
        yield json.dumps(_progress_event("uploading", 20)) + "\n"
        try:
            while (event := await queue.get()) is not None:
                yield json.dumps(event) + "\n"
        finally:
            if not task.done():
                await task

    return StreamingResponse(
        _event_stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# Knowledge Base CRUD (supports /knowledge-bases and /kbs aliases)
# ---------------------------------------------------------------------------

@_kb_route("GET", response_model=List[KBListItem], tags=["Knowledge Base"])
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
    legacy_kbs = []  # no SQL DocumentRecord rows, so ask Qdrant for their vector count
    for kb, exists in zip(kbs, exists_flags):
        if exists is False:
            logger.warning(
                "KB '%s' (id=%s): Qdrant collection '%s' reported missing; keeping DB record.",
                kb.display_name, kb.id, kb.qdrant_col,
            )
        elif exists and not docs_by_kb.get(kb.id):
            legacy_kbs.append(kb)

    counts = await asyncio.gather(*(run_in_threadpool(_kb_vectors_count, kb) for kb in legacy_kbs))
    vectors = {kb.id: count for kb, count in zip(legacy_kbs, counts)}
    return [
        _kb_response(db, kb, docs=docs_by_kb.get(kb.id, []), vectors=vectors.get(kb.id, 0), schema=KBListItem)
        for kb in kbs
    ]


@_kb_route("GET", "/{kb_id}", response_model=KBResponse, tags=["Knowledge Base"])
async def get_knowledge_base(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return detail for a single owned knowledge base including computed state."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    docs = crud.list_documents_for_kbs(db, [kb.id]).get(kb.id, [])
    vectors = 0 if docs else await run_in_threadpool(_kb_vectors_count, kb)
    return _kb_response(db, kb, docs=docs, vectors=vectors)


@_kb_route("POST", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
@limiter.limit(settings.RATE_LIMIT_API)
async def create_knowledge_base(
    request: Request,
    body: CreateKBRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new knowledge base in `test` or `live` environment."""
    owner_id = _require_write_access(db, current_user)
    kb = await _create_kb(
        db, owner_id, body.display_name,
        environment=body.environment,
        failure_detail="Could not provision vector store collection.",
    )
    crud.mark_onboarding_step(db, owner_id, "kb_created", True)
    _audit(db, "KB_CREATE", request, current_user, kb.id,
           display_name=kb.display_name, environment=kb.environment)
    return _kb_response(db, kb, docs=[], vectors=0)


@_kb_route("PATCH", "/{kb_id}", response_model=KBResponse, tags=["Knowledge Base"])
async def update_knowledge_base(
    kb_id: str,
    request: Request,
    body: UpdateKBRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update display name or pipeline settings on an owned knowledge base."""
    _require_write_access(db, current_user)
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    try:
        kb = crud.update_kb(
            db, kb, display_name=body.display_name, pipeline_settings=body.pipeline_settings
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    _audit(db, "KB_UPDATE", request, current_user, kb.id, display_name=kb.display_name)
    return _kb_response(db, kb)


@_kb_route("POST", "/{kb_id}/promote", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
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
    owner_id = _require_write_access(db, current_user)
    source_kb = get_owned_kb_or_404(kb_id, current_user, db)
    if source_kb.environment == "live":
        raise _bad_request("Source knowledge base is already in live environment.")

    settings_copy = source_kb.get_pipeline_settings()
    if body.target_kb_id:
        target_kb = get_owned_kb_or_404(body.target_kb_id, current_user, db)
        if target_kb.environment != "live":
            raise _bad_request("Target knowledge base must be in live environment.")
        target_kb = crud.update_kb(db, target_kb, pipeline_settings=settings_copy)
    else:
        target_kb = await _create_kb(
            db, owner_id, (body.target_name or source_kb.display_name).strip(),
            environment="live",
            pipeline_settings=settings_copy,
            failure_detail="Could not provision live vector store collection.",
        )
    _audit(db, "KB_PROMOTE", request, current_user, target_kb.id,
           source_kb_id=source_kb.id, target_kb_id=target_kb.id)
    return _kb_response(db, target_kb)


@_kb_route("DELETE", "/{kb_id}", status_code=204, tags=["Knowledge Base"])
async def delete_knowledge_base(
    kb_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a knowledge base, its stored files, and its Qdrant collection."""
    _require_write_access(db, current_user)
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    qdrant_col = kb.qdrant_col
    display_name = kb.display_name

    invalidate_kb_cache(qdrant_col)
    _invalidate_collection_exists_cache(qdrant_col)
    crud.delete_kb(db, kb)
    # Remove stored files on disk for this KB
    shutil.rmtree(Path(settings.UPLOAD_STORAGE_DIR) / kb_id, ignore_errors=True)

    try:
        delete_collection(qdrant_col)
    except Exception as exc:
        logger.error("KB %s DB row deleted but Qdrant deletion failed: %s", kb_id, exc)
        _audit(db, "KB_DELETE_QDRANT_FAIL", request, current_user, kb_id,
               qdrant_col=qdrant_col, error=str(exc))
    else:
        _audit(db, "KB_DELETE", request, current_user, kb_id, display_name=display_name)


# ---------------------------------------------------------------------------
# Upload & Sample Document
# ---------------------------------------------------------------------------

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
        raise _bad_request("kb_id is required.")
    kb = get_owned_kb_or_404(kb_id.strip(), current_user, db)
    doc = await _stage_upload(db, kb, current_user, file)
    return await _ingest_upload(db, kb, doc, current_user, request, raise_on_error=True)


@_kb_route("POST", "/{kb_id}/documents", response_model=UploadResponse, tags=["Ingestion"])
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
    doc = await _stage_upload(db, kb, current_user, file)
    if stream == 1 or "application/x-ndjson" in request.headers.get("accept", "").lower():
        return _stream_upload(request, kb.id, doc.id, current_user.id)
    return await _ingest_upload(db, kb, doc, current_user, request, raise_on_error=False)


@_kb_route("POST", "/{kb_id}/sample-document", response_model=UploadResponse, tags=["Ingestion"])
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
    _require_ingestion_access(db, current_user)
    kb = get_owned_kb_or_404(kb_id, current_user, db)

    sample_src = PROJECT_ROOT / "knowledge" / "company_policies.txt"
    if sample_src.exists():
        content, name = sample_src.read_bytes(), "sample_company_guide.txt"
    else:
        content, name = _DEFAULT_SAMPLE_DOC.encode("utf-8"), "sample_getting_started.md"

    doc_id = str(uuid.uuid4())
    path = _ensure_staging_dir(kb.id, doc_id) / name
    path.write_bytes(content)
    doc = _new_document(
        kb, current_user, doc_id=doc_id, filename=name,
        content_hash=hashlib.sha256(content).hexdigest(),
        size=len(content), path=str(path), is_sample=True,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    try:
        result = await _run_document_ingestion(db, kb, doc)
    except Exception as exc:
        if not isinstance(exc, IngestionError):
            logger.error("Sample document ingestion failed for KB %s: %s", kb.id, exc, exc_info=True)
        raise _ingestion_http_error(exc, "Sample document ingestion failed.", value_error_is_400=False)
    return _finish_ingestion(db, kb, doc, current_user, request, result, "SAMPLE_UPLOAD")


# ---------------------------------------------------------------------------
# Document Listing, Content Preview, Retry, and Purge Deletion
# ---------------------------------------------------------------------------

def _to_doc_response(doc: DocumentRecord) -> DocumentItemResponse:
    return DocumentItemResponse(
        id=doc.id,
        kb_id=doc.kb_id,
        filename=doc.filename,
        status=_STAGE_LABELS.get(doc.stage, doc.stage.title()),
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


def _get_qdrant_file_counts(collection_name: str) -> Dict[str, int]:
    """Return per-file chunk counts for a collection without downloading chunk text."""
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

    scanned: Counter = Counter()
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
                scanned[fn] += 1
        if next_offset is None or not records:
            break
        offset = next_offset
    return dict(scanned)


def _legacy_documents(db: Session, kb_id: str, file_counts: Dict[str, int]) -> List[DocumentItemResponse]:
    """Describe files that exist only in Qdrant, enriched from old UPLOAD audit entries."""
    meta: Dict[str, Tuple[str, str]] = {}
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.kb_id == kb_id, AuditLog.action == "UPLOAD")
        .order_by(AuditLog.created_at.desc())
        .all()
    )
    for log in logs:
        with contextlib.suppress(Exception):
            data = json.loads(log.extra or "")
            name = data.get("filename")
            if name and name not in meta:
                meta[name] = (data.get("size", "—"), log.created_at.strftime("%b %d, %Y"))

    items = []
    for name, count in file_counts.items():
        size, added = meta.get(name, ("—", "In Vector Store"))
        items.append(
            DocumentItemResponse(
                id=f"{'legacy' if name in meta else 'qdrant'}:{name}",
                kb_id=kb_id,
                filename=name,
                status="Indexed",
                stage="indexed",
                progress=100,
                chunks=count,
                size=size,
                added=added,
            )
        )
    return items


@_kb_route("GET", "/{kb_id}/documents", response_model=List[DocumentItemResponse], tags=["Knowledge Base"])
async def list_kb_documents(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List documents in an owned knowledge base with pipeline stages and error info."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    doc_rows = crud.list_documents_for_kb(db, kb.id, get_workspace_owner_id(current_user))
    # When SQL tracks documents for this KB, skip Qdrant scans and never resurrect
    # deleted/missing documents from audit_log.
    if doc_rows:
        return [_to_doc_response(d) for d in doc_rows]

    try:
        file_counts = await run_in_threadpool(_get_qdrant_file_counts, kb.qdrant_col)
    except Exception as exc:
        logger.debug("Could not count Qdrant files for KB %s: %s", kb.id, exc)
        return []
    return _legacy_documents(db, kb.id, file_counts) if file_counts else []


def _indexed_chunks(collection_name: str, filename: str) -> List[Dict]:
    chunks: List[Dict] = []
    try:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        records, _ = get_client().scroll(
            collection_name=collection_name,
            scroll_filter=Filter(
                should=[
                    FieldCondition(key=key, match=MatchValue(value=filename))
                    for key in ("source_file", "source")
                ]
            ),
            limit=100,
            with_payload=True,
            with_vectors=False,
        )
        for rec in records:
            payload = rec.payload or {}
            chunks.append(
                {
                    "chunk_index": payload.get("chunk_index", len(chunks)),
                    "text": payload.get("text", ""),
                    "page": payload.get("page"),
                    "rows": payload.get("rows"),
                }
            )
        chunks.sort(key=lambda c: c.get("chunk_index") or 0)
    except Exception as exc:
        logger.debug("Scroll chunks for content preview failed: %s", exc)
    return chunks


def _staged_text(doc: Optional[DocumentRecord]) -> str:
    if doc and doc.storage_path:
        path = Path(doc.storage_path)
        if path.suffix.lower() in TEXT_EXTENSIONS and path.exists():
            with contextlib.suppress(Exception):
                return path.read_text(encoding="utf-8", errors="replace")[:50000]
    return ""


@_kb_route("GET", "/{kb_id}/documents/content", tags=["Knowledge Base"])
async def get_document_content_by_filename(
    kb_id: str,
    filename: str = Query(..., min_length=1, max_length=255),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve stored document text or indexed chunks for citation highlighting (CHAT-1)."""
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    doc = crud.get_owned_document_by_filename(db, kb.id, get_workspace_owner_id(current_user), filename)
    return {
        "kb_id": kb.id,
        "filename": filename,
        "document_id": doc.id if doc else None,
        "raw_text": _staged_text(doc),
        "chunks": _indexed_chunks(kb.qdrant_col, filename),
    }


def _get_owned_document_or_404(db: Session, doc_id: str, owner_id: str) -> DocumentRecord:
    doc = crud.get_owned_document(db, doc_id, owner_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return doc


@router.post("/documents/{doc_id}/retry", response_model=UploadResponse, tags=["Ingestion"])
@limiter.limit(settings.RATE_LIMIT_API)
async def retry_document_ingestion(
    doc_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retry ingestion for a failed document owned by the caller's workspace."""
    owner_id = _require_ingestion_access(db, current_user)
    doc = _get_owned_document_or_404(db, doc_id, owner_id)
    kb = get_owned_kb_or_404(doc.kb_id, current_user, db)
    if not doc.storage_path or not Path(doc.storage_path).exists():
        raise _bad_request("Stored file is no longer available for retry. Please upload the file again.")

    doc.request_id = _new_request_id()
    crud.update_document_stage(db, doc.id, "queued", progress=10, error_code=None, error_message=None)
    try:
        result = await _run_document_ingestion(db, kb, doc)
    except Exception as exc:
        if not isinstance(exc, ValueError):
            logger.error("Retry ingestion failed for doc %s: %s", doc.id, exc, exc_info=True)
        raise _ingestion_http_error(exc, "Document ingestion retry failed.")
    return _finish_ingestion(db, kb, doc, current_user, request, result, "DOCUMENT_RETRY")


def _purge_document(
    db: Session,
    kb: KnowledgeBase,
    filename: str,
    doc: Optional[DocumentRecord],
    user: User,
    request: Request,
) -> None:
    """
    Mark document as deleting (immediately excluded from retrieval),
    remove Qdrant chunks, invalidate cache, delete stored file, and mark purged.
    """
    if doc:
        crud.update_document_stage(db, doc.id, "deleting", progress=0)

    if not delete_file_chunks(kb.qdrant_col, filename):
        message = f"Failed to delete chunks for '{filename}' from vector store."
        if doc:
            crud.update_document_stage(
                db, doc.id, "failed", error_code="purge_error", error_message=message
            )
        logger.error("Failed to delete chunks for '%s' in collection '%s'", filename, kb.qdrant_col)
        raise HTTPException(status_code=500, detail=message)

    invalidate_kb_cache(kb.qdrant_col)
    crud.delete_file_audit_logs(db, kb.id, filename)
    if doc:
        _delete_staged_file(doc.storage_path)
        crud.update_document_stage(db, doc.id, "purged", progress=100, chunks_count=0)
    _audit(db, "DOCUMENT_DELETE", request, user, kb.id,
           filename=filename, document_id=doc.id if doc else None)


@router.delete("/documents/{doc_id}", status_code=204, tags=["Knowledge Base"])
async def delete_document_by_id(
    doc_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete and purge a document by its ID."""
    owner_id = _require_write_access(db, current_user)
    doc = _get_owned_document_or_404(db, doc_id, owner_id)
    kb = get_owned_kb_or_404(doc.kb_id, current_user, db)
    _purge_document(db, kb, doc.filename, doc, current_user, request)


@_kb_route("DELETE", "/{kb_id}/documents/{filename:path}", status_code=204, tags=["Knowledge Base"])
async def delete_kb_document(
    kb_id: str,
    filename: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a document and all its chunks from the knowledge base by filename."""
    owner_id = _require_write_access(db, current_user)
    if not filename or len(filename) > 255:
        raise _bad_request("Invalid filename.")
    kb = get_owned_kb_or_404(kb_id, current_user, db)
    doc = crud.get_owned_document_by_filename(db, kb.id, owner_id, filename)
    _purge_document(db, kb, filename, doc, current_user, request)