"""Chat endpoint."""

import logging
from typing import Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

import app.db.crud as crud
from app.api.dependencies import get_client_ip, get_owned_kb_or_404
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import get_current_user_or_widget
from app.db.session import get_db
from app.rag.pipeline import chat as rag_chat
from app.schemas import ChatRequest, ChatResponse, SourceInfo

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
        kb = get_owned_kb_or_404(body.kb_id, user, db)

    history_payload = [
        {
            "role": "assistant" if item.role == "bot" else item.role,
            "content": item.content,
        }
        for item in body.history
        if item.content.strip()
    ]

    # Read what we need, then free the DB connection during the slow RAG call
    kb_id, collection = kb.id, kb.qdrant_col
    user_id = user.id if user else None
    widget_key_id = widget_key.id if widget_key else None
    source_filter = body.source_filter if user else None
    db.close()

    try:
        # rag_chat is blocking, so run it in a worker thread
        result = await run_in_threadpool(
            rag_chat,
            query=body.query,
            top_k=body.top_k,
            # source_filter is applied only within the resolved owned collection
            source_filter=source_filter,
            collection_name=collection,   # internal name — never from client
            history=history_payload,
        )
    except Exception as exc:
        logger.error("Chat error for KB %s: %s", kb_id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Chat processing error.")

    crud.write_audit(
        db,
        "CHAT",
        user_id=user_id,
        widget_key_id=widget_key_id,
        kb_id=kb_id,
        ip_addr=get_client_ip(request),
    )

    return ChatResponse(
        answer=result["answer"],
        sources=[SourceInfo(**s) for s in result.get("sources", [])],
        query=body.query,
        kb_id=kb_id,
    )