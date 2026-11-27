"""
FastAPI REST API — Phase 2 rewrite.

Auth model:
  - POST /auth/*          – registration, login, token refresh, logout
  - Authorization: Bearer  – all user-facing protected endpoints
  - X-Widget-Key           – POST /chat only (widget embeds)
  - X-API-Key              – legacy, accepted only for POST /chat during deprecation window

Multi-tenant isolation:
  - Every KB operation resolves ownership via get_owned_kb_or_404()
  - Qdrant collection names are never accepted from or returned to clients
  - GET /knowledge-bases filters by owner_id — never calls Qdrant global list
"""

import asyncio
import logging
import re
import shutil
import json
import tempfile
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

import app.crud as crud
from app.auth import (
    REFRESH_COOKIE_NAME,
    clear_refresh_cookie,
    create_access_token,
    create_refresh_jwt,
    decode_token,
    generate_widget_key,
    get_current_user,
    get_current_user_or_widget,
    set_refresh_cookie,
    verify_password,
)
from app.database import engine, get_db
from app.models import Base, KnowledgeBase, User, WidgetKey, AuditLog
from app.quota import check_kb_quota, check_upload_size
from app.cache import get_cache_stats, invalidate_kb_cache
from app.rag import chat as rag_chat
from app.ingestion import IngestionError, ingest_file
from app.vector_store import (
    collection_exists,
    delete_collection,
    delete_file_chunks,
    ensure_collection,
    get_client,
    get_collection_info,
)
from app.schemas import (
    ChatRequest,
    ChatResponse,
    CreateKBRequest,
    CreateWidgetKeyRequest,
    HealthResponse,
    KBListItem,
    KBResponse,
    LoginRequest,
    RegisterRequest,
    SourceInfo,
    TokenResponse,
    UploadResponse,
    UserResponse,
    WidgetKeyCreatedResponse,
    WidgetKeyResponse,
)
from config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------
limiter = Limiter(key_func=get_remote_address)

# ---------------------------------------------------------------------------
# Upload / ingestion settings
# ---------------------------------------------------------------------------
ALLOWED_UPLOAD_EXTENSIONS = {".csv", ".pdf", ".docx", ".txt", ".md", ".json"}
UPLOAD_READ_CHUNK_SIZE = 65_536
MAX_CONCURRENT_INGESTIONS = 2  # caps simultaneous parsing/embedding jobs

_ingest_semaphore = asyncio.Semaphore(MAX_CONCURRENT_INGESTIONS)

# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description="Production-ready multi-tenant RAG Chatbot.",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log all unhandled exceptions to error log file and return standard 500 response."""
    if isinstance(exc, HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    logger.error("Unhandled server exception on %s %s: %s", request.method, request.url.path, exc, exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()]
allow_all = "*" in origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all else origins,
    allow_credentials=not allow_all,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Security Headers Middleware
# ---------------------------------------------------------------------------
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """
    Enforce security headers:
      - X-Content-Type-Options: nosniff
      - Referrer-Policy: strict-origin-when-cross-origin
      - Content-Security-Policy with frame-ancestors:
          * Admin routes: frame-ancestors 'none' (prevents clickjacking)
          * Chat/Widget routes: frame-ancestors * (permits embedding where intended)
    """
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    path = request.url.path
    if path.startswith("/admin") or path.startswith("/app/admin"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "frame-ancestors 'none';"
        )
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "frame-ancestors *;"
        )
    return response

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    return xff.split(",")[0].strip() if xff else (request.client.host if request.client else "unknown")


def _get_owned_kb_or_404(kb_id: str, user: User, db: Session) -> KnowledgeBase:
    """
    Return the KB only if it belongs to *user*.
    Always raises 404 (never 403) to prevent ownership inference.
    """
    kb = crud.get_owned_kb(db, kb_id, user.id)
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    return kb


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


# ---------------------------------------------------------------------------
# Startup: seed admin account
# ---------------------------------------------------------------------------
@app.on_event("startup")
async def on_startup():
    logger.info("GlobalChatbot API starting…")
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:
        logger.warning("Base.metadata.create_all: %s", exc)
    db = next(get_db())
    try:
        user_count = db.query(User).count()
        if user_count == 0 and settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD:
            try:
                admin = crud.create_user(db, settings.ADMIN_EMAIL, settings.ADMIN_PASSWORD)
                logger.info("Seed admin account created: %s", admin.email)
                crud.write_audit(db, "REGISTER", user_id=admin.id, extra={"note": "seed admin"})
            except ValueError:
                pass  # already exists
    finally:
        db.close()
    logger.info("Startup complete.")


# ===========================================================================
# AUTH ENDPOINTS
# ===========================================================================

@app.post("/auth/register", response_model=TokenResponse, tags=["Auth"])
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def register(
    request: Request,
    response: Response,
    body: RegisterRequest,
    db: Session = Depends(get_db),
):
    """Register a new account. Returns an access token; sets refresh cookie."""
    try:
        user = crud.create_user(db, body.email, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    jti = str(uuid.uuid4())
    crud.create_refresh_token_row(db, jti, user.id)
    access = create_access_token(user.id)
    refresh_jwt = create_refresh_jwt(user.id, jti)
    set_refresh_cookie(response, refresh_jwt)

    crud.write_audit(db, "REGISTER", user_id=user.id, ip_addr=_client_ip(request))
    return TokenResponse(access_token=access)


@app.post("/auth/login", response_model=TokenResponse, tags=["Auth"])
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def login(
    request: Request,
    response: Response,
    body: LoginRequest,
    db: Session = Depends(get_db),
):
    """Authenticate and return an access token; sets refresh cookie."""
    user = crud.get_user_by_email(db, body.email)
    if not user or not user.is_active or not verify_password(body.password, user.hashed_pw):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    jti = str(uuid.uuid4())
    crud.create_refresh_token_row(db, jti, user.id)
    access = create_access_token(user.id)
    refresh_jwt = create_refresh_jwt(user.id, jti)
    set_refresh_cookie(response, refresh_jwt)

    crud.write_audit(db, "LOGIN", user_id=user.id, ip_addr=_client_ip(request))
    return TokenResponse(access_token=access)


@app.post("/auth/refresh", response_model=TokenResponse, tags=["Auth"])
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def refresh_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Issue a new access token using the HttpOnly refresh cookie.
    Rotates the refresh token (old JTI is revoked, new one issued).
    """
    gcb_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not gcb_refresh:
        raise HTTPException(status_code=401, detail="No refresh token cookie found.")

    payload = decode_token(gcb_refresh, expected_type="refresh")
    jti = payload.get("jti")
    if not jti:
        raise HTTPException(status_code=401, detail="Malformed refresh token.")

    rt = crud.get_valid_refresh_token(db, jti)
    if not rt:
        raise HTTPException(status_code=401, detail="Refresh token is invalid or expired.")

    user = crud.get_user_by_id(db, rt.user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")

    # Rotate: revoke old, issue new
    crud.revoke_refresh_token(db, jti)
    new_jti = str(uuid.uuid4())
    crud.create_refresh_token_row(db, new_jti, user.id)
    access = create_access_token(user.id)
    new_refresh = create_refresh_jwt(user.id, new_jti)
    set_refresh_cookie(response, new_refresh)

    return TokenResponse(access_token=access)


@app.post("/auth/logout", status_code=204, tags=["Auth"])
async def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke all refresh tokens and clear the cookie."""
    crud.revoke_all_user_refresh_tokens(db, current_user.id)
    clear_refresh_cookie(response)
    crud.write_audit(db, "LOGOUT", user_id=current_user.id, ip_addr=_client_ip(request))


@app.get("/auth/me", response_model=UserResponse, tags=["Auth"])
async def get_me(current_user: User = Depends(get_current_user)):
    """Return the current user's profile."""
    return current_user


# ===========================================================================
# KNOWLEDGE BASE ENDPOINTS
# ===========================================================================

@app.get("/knowledge-bases", response_model=List[KBListItem], tags=["Knowledge Base"])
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
                kb.display_name, kb.id, kb.qdrant_col,
            )
            invalidate_kb_cache(kb.id)
            crud.delete_kb(db, kb)
            continue
        result.append(KBListItem(
            id=kb.id,
            display_name=kb.display_name,
            vectors_count=_kb_vectors_count(kb),
            created_at=kb.created_at,
        ))
    return result


@app.post("/knowledge-bases", response_model=KBResponse, status_code=201, tags=["Knowledge Base"])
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
        db, "KB_CREATE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=_client_ip(request),
        extra={"display_name": kb.display_name},
    )
    return KBResponse(id=kb.id, display_name=kb.display_name, vectors_count=0, created_at=kb.created_at)


@app.delete("/knowledge-bases/{kb_id}", status_code=204, tags=["Knowledge Base"])
async def delete_knowledge_base(
    kb_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a knowledge base and its Qdrant collection. Returns 404 if not owned."""
    kb = _get_owned_kb_or_404(kb_id, current_user, db)

    qdrant_col = kb.qdrant_col
    display_name = kb.display_name

    # Invalidate semantic cache before deleting the KB
    invalidate_kb_cache(kb_id)

    # Delete DB row first — if Qdrant fails the row is gone and we log the orphan
    crud.delete_kb(db, kb)

    try:
        delete_collection(qdrant_col)
    except Exception as exc:
        logger.error(
            "KB %s DB row deleted but Qdrant collection '%s' deletion failed: %s",
            kb_id, qdrant_col, exc,
        )
        # The collection is now orphaned in Qdrant — log for manual cleanup
        crud.write_audit(
            db, "KB_DELETE_QDRANT_FAIL",
            user_id=current_user.id,
            kb_id=kb_id,
            ip_addr=_client_ip(request),
            extra={"qdrant_col": qdrant_col, "error": str(exc)},
        )
        # Still return 204 — the ownership row is gone; data may persist in Qdrant
        return

    crud.write_audit(
        db, "KB_DELETE",
        user_id=current_user.id,
        kb_id=kb_id,
        ip_addr=_client_ip(request),
        extra={"display_name": display_name},
    )


# ===========================================================================
# UPLOAD ENDPOINT
# ===========================================================================

@app.post("/upload", response_model=UploadResponse, tags=["Ingestion"])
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
    kb = _get_owned_kb_or_404(kb_id, current_user, db)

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
        invalidate_kb_cache(kb.id)

    size_label = (
        f"{total / (1024 * 1024):.1f} MB"
        if total >= 1024 * 1024
        else f"{max(1, round(total / 1024))} KB"
    )
    crud.write_audit(
        db, "UPLOAD",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=_client_ip(request),
        extra={"filename": safe_filename, "chunks": chunk_count, "size": size_label},
    )

    return UploadResponse(
        kb_id=kb.id,
        file=safe_filename,
        chunks=chunk_count,
        status=result.get("status", "success"),
    )


@app.get("/knowledge-bases/{kb_id}/documents", tags=["Knowledge Base"])
async def list_kb_documents(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List documents uploaded to an owned knowledge base."""
    kb = _get_owned_kb_or_404(kb_id, current_user, db)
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
                    docs.append({
                        "filename": fn,
                        "status": "Indexed",
                        "added": log.created_at.strftime("%b %d, %Y"),
                        "size": data.get("size", "1.2 MB"),
                        "chunks": data.get("chunks", 1),
                    })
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
            docs.append({
                "filename": fn,
                "status": "Indexed",
                "added": "In Vector Store",
                "size": "—",
                "chunks": count,
            })

    return docs


@app.delete("/knowledge-bases/{kb_id}/documents/{filename:path}", status_code=204, tags=["Knowledge Base"])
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
    kb = _get_owned_kb_or_404(kb_id, current_user, db)

    # Invalidate semantic cache for this KB
    invalidate_kb_cache(kb.id)

    # 1. Delete points / chunks from Qdrant collection
    success = delete_file_chunks(kb.qdrant_col, filename)
    if not success:
        logger.error("Failed to delete chunks for '%s' in collection '%s'", filename, kb.qdrant_col)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete chunks for '{filename}' from vector store.",
        )

    # 2. Delete audit log entries for this file
    crud.delete_file_audit_logs(db, kb.id, filename)

    # 3. Log document deletion audit
    crud.write_audit(
        db,
        "DOCUMENT_DELETE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=_client_ip(request),
        extra={"filename": filename},
    )


# ===========================================================================
# CHAT ENDPOINT
# ===========================================================================

@app.post("/chat", response_model=ChatResponse, tags=["Chat"])
@limiter.limit(settings.RATE_LIMIT_API)
async def chat_endpoint(
    request: Request,
    body: ChatRequest,
    auth: Tuple = Depends(get_current_user_or_widget),
    db: Session = Depends(get_db),
):
    """
    Chat endpoint. Accepts:
      - User Bearer token  → kb_id resolved from request body (must be owned)
      - Widget key         → kb_id is fixed to the key's bound KB (body kb_id ignored)
    """
    user, widget_key = auth

    # --- Resolve which KB to query ---
    if widget_key:
        # Widget key: the KB is pinned server-side; ignore any client-supplied kb_id
        kb = crud.get_kb_by_id(db, widget_key.kb_id)
        if not kb:
            raise HTTPException(status_code=404, detail="Knowledge base not found.")
    else:
        # Authenticated user: kb_id is required and must be owned
        if not body.kb_id:
            raise HTTPException(status_code=400, detail="kb_id is required.")
        kb = _get_owned_kb_or_404(body.kb_id, user, db)

    try:
        result = rag_chat(
            query=body.query,
            top_k=body.top_k,
            # source_filter is applied only within the resolved owned collection
            source_filter=body.source_filter if user else None,
            collection_name=kb.qdrant_col,   # internal name — never from client
        )
    except Exception as exc:
        logger.error("Chat error for KB %s: %s", kb.id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Chat processing error.")

    crud.write_audit(
        db, "CHAT",
        user_id=user.id if user else None,
        widget_key_id=widget_key.id if widget_key else None,
        kb_id=kb.id,
        ip_addr=_client_ip(request),
    )

    return ChatResponse(
        answer=result["answer"],
        sources=[SourceInfo(**s) for s in result.get("sources", [])],
        query=body.query,
        kb_id=kb.id,
    )


# ===========================================================================
# WIDGET KEY ENDPOINTS
# ===========================================================================

@app.post(
    "/knowledge-bases/{kb_id}/widget-keys",
    response_model=WidgetKeyCreatedResponse,
    status_code=201,
    tags=["Widget Keys"],
)
async def create_widget_key_endpoint(
    kb_id: str,
    request: Request,
    body: CreateWidgetKeyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Create a new widget key for a KB.
    The raw key is returned ONCE — store it immediately; it cannot be recovered.
    """
    kb = _get_owned_kb_or_404(kb_id, current_user, db)

    raw_key, key_prefix, hashed_key = generate_widget_key()
    wk = crud.create_widget_key(
        db,
        kb_id=kb.id,
        key_prefix=key_prefix,
        hashed_key=hashed_key,
        label=body.label,
        allowed_origins=body.allowed_origins,
    )

    crud.write_audit(
        db, "KEY_CREATE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=_client_ip(request),
        extra={"key_id": wk.id, "label": body.label},
    )

    return WidgetKeyCreatedResponse(
        id=wk.id,
        key_prefix=wk.key_prefix,
        raw_key=raw_key,
        label=wk.label,
        allowed_origins=wk.get_allowed_origins(),
        created_at=wk.created_at,
    )


@app.get(
    "/knowledge-bases/{kb_id}/widget-keys",
    response_model=List[WidgetKeyResponse],
    tags=["Widget Keys"],
)
async def list_widget_keys_endpoint(
    kb_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all widget keys for an owned KB. Raw keys are never returned."""
    kb = _get_owned_kb_or_404(kb_id, current_user, db)
    keys = crud.list_widget_keys_for_kb(db, kb.id)
    return [
        WidgetKeyResponse(
            id=wk.id,
            kb_id=wk.kb_id,
            key_prefix=wk.key_prefix,
            label=wk.label,
            allowed_origins=wk.get_allowed_origins(),
            created_at=wk.created_at,
            revoked_at=wk.revoked_at,
        )
        for wk in keys
    ]


@app.post(
    "/knowledge-bases/{kb_id}/widget-keys/{key_id}/revoke",
    status_code=204,
    tags=["Widget Keys"],
)
async def revoke_widget_key_endpoint(
    kb_id: str,
    key_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke a widget key. Immediately stops all chat requests using that key."""
    kb = _get_owned_kb_or_404(kb_id, current_user, db)
    wk = crud.revoke_widget_key(db, key_id, kb.id)
    if not wk:
        raise HTTPException(status_code=404, detail="Widget key not found.")
    crud.write_audit(
        db, "KEY_REVOKE",
        user_id=current_user.id,
        kb_id=kb.id,
        ip_addr=_client_ip(request),
        extra={"key_id": key_id},
    )


# ===========================================================================
# HEALTH
# ===========================================================================

@app.get("/cache/stats", tags=["System"])
async def cache_stats(current_user: User = Depends(get_current_user)):
    """Return semantic cache hit/miss counters (authenticated users only)."""
    return get_cache_stats()


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    """
    Public health check. Returns only status and version.
    Does NOT expose collection names or counts to unauthenticated callers.
    """
    return HealthResponse(status="healthy", version=settings.APP_VERSION)


# ===========================================================================
# STATIC FILES & SPA SHELL
# ===========================================================================

# Serve built React app at /app (all routes resolve to index.html for client-side routing)
_frontend_dist = Path(__file__).parent.parent / "frontend" / "dist"
if _frontend_dist.exists():
    app.mount("/app/assets", StaticFiles(directory=str(_frontend_dist / "assets")), name="app_assets")
    app.mount("/assets", StaticFiles(directory=str(_frontend_dist / "assets")), name="assets")

    @app.get("/app/{full_path:path}", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/app", response_class=HTMLResponse, include_in_schema=False)
    async def serve_spa(full_path: str = ""):
        """Serve the React SPA shell for all /app/* routes."""
        index = _frontend_dist / "index.html"
        if not index.exists():
            raise HTTPException(status_code=503, detail="Frontend not built.")
        return HTMLResponse(content=index.read_text(encoding="utf-8"))

    @app.get("/", include_in_schema=False)
    async def root_redirect():
        return RedirectResponse(url="/app/admin")

    @app.get("/admin", include_in_schema=False)
    async def admin_redirect():
        return RedirectResponse(url="/app/admin")

    @app.get("/chat-page", include_in_schema=False)
    async def chat_page_redirect():
        return RedirectResponse(url="/app/chat")

# Serve static widget.js
_static_dir = Path(__file__).parent.parent / "static"
if _static_dir.exists():
    @app.get("/widget.js", tags=["Widget"], include_in_schema=False)
    async def serve_widget():
        wp = _static_dir / "widget.js"
        if not wp.exists():
            raise HTTPException(status_code=404, detail="Widget not found.")
        return FileResponse(
            str(wp),
            media_type="application/javascript",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )