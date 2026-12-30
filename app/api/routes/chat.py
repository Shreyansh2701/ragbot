"""Chat and feedback endpoints."""

import logging
import uuid
from typing import Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import get_client_ip, get_owned_kb_or_404, get_workspace_owner_id
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import get_current_user, get_current_user_or_widget
from app.db.session import get_db
from app.rag.pipeline import chat as rag_chat
from app.schemas import ChatRequest, ChatResponse, FeedbackRequest, FeedbackResponse, SourceInfo
from app.services.admin_controls import (
    check_blocklists,
    check_maintenance_mode,
    check_tenant_access,
    check_tenant_budget,
    is_feature_enabled,
    record_usage_and_cost_event,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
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
      - Widget key         → kb_id must match key's bound KB (or omitted), and environment must match
    """
    user, widget_key = auth

    if widget_key:
        if body.kb_id and body.kb_id != widget_key.kb_id:
            raise HTTPException(
                status_code=403,
                detail="Widget key is not authorized for the requested knowledge base.",
            )
        kb = crud.get_kb_by_id(db, widget_key.kb_id)
        if not kb:
            raise HTTPException(status_code=404, detail="Knowledge base not found.")
        if (widget_key.environment or "test") != (kb.environment or "test"):
            raise HTTPException(
                status_code=403,
                detail="Widget key environment does not match knowledge base environment.",
            )
    else:
        if not body.kb_id:
            raise HTTPException(status_code=400, detail="kb_id is required.")
        kb = get_owned_kb_or_404(body.kb_id, user, db)

    # Widget callers are unauthenticated public clients: never trust client-supplied assistant turns
    history_payload = [
        {
            "role": "assistant" if item.role == "bot" else item.role,
            "content": item.content,
        }
        for item in body.history
        if item.content.strip() and (user is not None or item.role == "user")
    ]

    deleting_sources = crud.get_deleting_filenames(db, kb.id)
    kb_id, owner_id, collection = kb.id, kb.owner_id, kb.qdrant_col
    kb_env = kb.environment or "test"

    # Enforce admin controls: tenant status, maintenance mode, IP blocklist, budget cap, feature flags
    tenant_row = check_tenant_access(db, owner_id, allow_soft_suspended=False)
    tenant_region = tenant_row.get("region") if tenant_row else None
    check_maintenance_mode(db, is_write=False, region=tenant_region)
    client_ip = get_client_ip(request)
    check_blocklists(db, ip=client_ip)
    fallback_model = check_tenant_budget(db, owner_id)

    use_cache = is_feature_enabled(
        db,
        "semantic_cache_v2",
        tenant_id=tenant_row["id"] if tenant_row else owner_id,
        region=tenant_region,
        default=True,
    )
    kill_preview_models = is_feature_enabled(
        db,
        "kill_switch_new_models",
        tenant_id=tenant_row["id"] if tenant_row else owner_id,
        region=tenant_region,
        default=False,
    )

    pipeline_cfg = kb.get_pipeline_settings()
    effective_top_k = body.top_k or pipeline_cfg.get("top_k")
    effective_model = fallback_model or pipeline_cfg.get("llm_model") or settings.GROQ_MODEL
    if kill_preview_models and ("preview" in effective_model.lower()):
        effective_model = "llama-3.1-8b-instant"

    user_id = user.id if user else None
    widget_key_id = widget_key.id if widget_key else None
    source_filter = body.source_filter if user else None

    try:
        rag_kwargs = {
            "query": body.query,
            "top_k": effective_top_k,
            "source_filter": source_filter,
            "collection_name": collection,
            "history": history_payload,
            "tenant_id": owner_id,
            "use_cache": use_cache,
            "model_override": effective_model,
        }
        if deleting_sources:
            rag_kwargs["exclude_sources"] = deleting_sources
        result = await run_in_threadpool(rag_chat, **rag_kwargs)
    except Exception as exc:
        logger.error("Chat error for KB %s: %s", kb_id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Chat processing error.")

    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    sources_raw = result.get("sources", [])
    chunk_ids = [
        str(s.get("chunk_id") or f"{s.get('file', 'unknown')}#{idx}")
        for idx, s in enumerate(sources_raw)
    ]
    config_version = f"{effective_model}:top_k={effective_top_k or settings.TOP_K}"

    try:
        crud.create_chat_trace(
            db,
            trace_id=trace_id,
            kb_id=kb_id,
            owner_id=owner_id,
            query=body.query,
            answer=result["answer"],
            retrieved_chunk_ids=chunk_ids,
            config_version=config_version,
        )
    except Exception as exc:
        logger.warning("Could not persist chat trace %s: %s", trace_id, exc)

    usage = result.get("usage") or {}
    in_tok = int(usage.get("input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    if in_tok == 0 and out_tok == 0 and not usage.get("cached"):
        in_tok = max(1, len(body.query) // 4)
        out_tok = max(1, len(result.get("answer") or "") // 4)
    record_usage_and_cost_event(
        db,
        owner_id=owner_id,
        kb_id=kb_id,
        event_type="query",
        model_id=str(usage.get("model") or effective_model),
        input_tokens=in_tok,
        output_tokens=out_tok,
        api_key_id=widget_key_id,
        user_id=user_id,
        trace_id=trace_id,
        environment=kb_env,
    )

    if user_id:
        crud.mark_onboarding_step(db, owner_id, "chat_tested", True)

    crud.write_audit(
        db,
        "CHAT",
        user_id=user_id,
        widget_key_id=widget_key_id,
        kb_id=kb_id,
        ip_addr=client_ip,
        extra={"trace_id": trace_id},
    )

    # Do not expose internal filenames or raw chunk excerpts to public widget-key callers
    response_sources = [SourceInfo(**s) for s in sources_raw] if user is not None else []
    return ChatResponse(
        answer=result["answer"],
        sources=response_sources,
        query=body.query,
        kb_id=kb_id,
        trace_id=trace_id,
        grounded=bool(result.get("grounded", bool(sources_raw))),
    )


@router.post("/feedback", response_model=FeedbackResponse, status_code=201)
async def submit_feedback(
    request: Request,
    body: FeedbackRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Record thumbs up/down feedback with optional reason code and comment
    for a trace owned by the caller's tenant.
    """
    trace = crud.get_owned_chat_trace(db, body.trace_id, get_workspace_owner_id(current_user))
    if not trace:
        raise HTTPException(status_code=404, detail="Chat trace not found.")

    fb = crud.create_feedback(
        db,
        trace=trace,
        user_id=current_user.id,
        rating=body.rating,
        reason_code=body.reason_code,
        comment=body.comment,
    )
    crud.write_audit(
        db,
        "FEEDBACK",
        user_id=current_user.id,
        kb_id=trace.kb_id,
        ip_addr=get_client_ip(request),
        extra={"trace_id": trace.id, "rating": body.rating, "reason_code": body.reason_code},
    )
    return FeedbackResponse(
        id=fb.id,
        trace_id=fb.trace_id,
        rating=fb.rating,
        reason_code=fb.reason_code,
    )
