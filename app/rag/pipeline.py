"""
RAG (Retrieval-Augmented Generation) pipeline module.
Orchestrates embedding, retrieval, and LLM answer generation.
Supports user-specified knowledge base / collection querying.
"""

from __future__ import annotations
import logging
import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from app.core.config import settings
from app.rag.embeddings import embed_text
from app.rag.vector_store import COMMON_QUERY_STOP_WORDS, search
from app.services.cache import get_cached_answer, set_cached_answer

if TYPE_CHECKING:
    from groq import Groq

logger = logging.getLogger(__name__)

# Singleton Groq client
_groq_client: Optional[Groq] = None


def get_groq_client() -> Groq:
    """Get or initialize the Groq client."""
    global _groq_client
    if _groq_client is None:
        from groq import Groq

        _groq_client = Groq(api_key=settings.GROQ_API_KEY)
    return _groq_client


# System prompt that enforces grounded, clean answers without source citations
SYSTEM_PROMPT = """You are a helpful assistant that answers questions based ONLY on the provided context.

RULES:
1. Answer ONLY using information from the context provided below.
2. If the context does not contain enough information to answer the question, respond with:
   "I don't have enough information in my knowledge base to answer this question."
3. Provide clear answer to the user. Do NOT mention or include source citations, file names, document titles, or source bracket tags (such as [Source: ...] or 【Source...】) anywhere in your response.
4. Be concise, accurate, and professional.
5. Do NOT make up information or use external knowledge.
6. Use prior conversation messages only to understand what product, item, or topic a follow-up question refers to. When answering about a specific item (directly or via a follow-up like "this" or "it"), include details and links ONLY for that item and do NOT mix in unrelated items from other context chunks.
"""

_QUERY_REWRITE_PROMPT = """Rewrite the user's latest question into a standalone search query for retrieving relevant documents.

RULES:
1. If the latest question uses pronouns or implicit references (e.g., "this", "it", "that", "they", "how can I buy this", "what is the price", "side effects?"), resolve them using the exact product, medication, or topic from the conversation history.
2. If the latest question already names a specific product or topic, keep ONLY that new subject and do NOT mix in older topics.
3. Output ONLY the standalone search query as a single concise line with no quotes or explanation."""

_MAX_HISTORY_MESSAGES = 6
_MAX_HISTORY_MSG_CHARS = 500
_ANAPHORIC_RE = re.compile(
    r"\b(this|it|that|these|those|them|they|its|their|same|one)\b",
    re.I,
)


def _normalize_history(
    history: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, str]]:
    """Sanitize and bound conversation history to recent user/assistant turns."""
    if not history:
        return []
    cleaned: List[Dict[str, str]] = []
    for item in history:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if role == "bot":
            role = "assistant"
        if role not in ("user", "assistant"):
            continue
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        if len(content) > _MAX_HISTORY_MSG_CHARS:
            content = content[:_MAX_HISTORY_MSG_CHARS].rstrip() + "..."
        cleaned.append({"role": role, "content": content})
    return cleaned[-_MAX_HISTORY_MESSAGES:]


def _fallback_contextualize_query(
    query: str,
    recent_history: List[Dict[str, str]],
) -> str:
    """Deterministic subject carry-over when LLM query rewrite is unavailable."""
    if not recent_history:
        return query

    from app.rag.vector_store import _extract_query_keywords

    query_kws = _extract_query_keywords(query)
    if not _ANAPHORIC_RE.search(query) and len(query_kws) > 1:
        return query

    # Prefer the most recent assistant header/entity (handles voice typos in user turn),
    # then fall back to the most recent user turn.
    for msg in reversed(recent_history):
        text = msg["content"]
        first_line = text.splitlines()[0].strip()
        # Strip trailing overview/dash suffixes such as "Janumet XR® – Overview ..."
        subject = re.split(r"\s+[–—-]\s+", first_line, maxsplit=1)[0].strip()
        subject = subject.replace("®", "").replace("™", "").strip(" .,:;")
        if msg["role"] == "assistant" and 2 <= len(subject) <= 80:
            return f"{query} ({subject})"
        kws = _extract_query_keywords(text)
        if kws:
            return f"{query} {' '.join(kws[:4])}"
    return query


def _contextualize_query(
    query: str,
    recent_history: List[Dict[str, str]],
) -> str:
    """Rewrite a follow-up query into a standalone retrieval query using conversation history."""
    if not recent_history:
        return query

    history_lines = [
        f"{'User' if m['role'] == 'user' else 'Assistant'}: {m['content']}"
        for m in recent_history
    ]
    prompt = (
        "Conversation history:\n"
        + "\n".join(history_lines)
        + f"\n\nLatest user question: {query}"
    )

    try:
        client = get_groq_client()
        resp = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {"role": "system", "content": _QUERY_REWRITE_PROMPT},
                {"role": "user", "content": prompt},
            ],
            max_tokens=96,
            temperature=0.0,
        )
        rewritten = (resp.choices[0].message.content or "").strip()
        rewritten = rewritten.strip("\"'` \n")
        if rewritten and len(rewritten) <= 300:
            logger.info("Contextualized follow-up query '%s' -> '%s'", query[:60], rewritten[:80])
            return rewritten
    except Exception as exc:
        logger.warning("Query contextualization failed, using deterministic fallback: %s", exc)

    fallback = _fallback_contextualize_query(query, recent_history)
    logger.info("Fallback contextualized query '%s' -> '%s'", query[:60], fallback[:80])
    return fallback


def build_context_prompt(results: List[Dict[str, Any]]) -> str:
    """
    Build a formatted context string from search results.
    
    Args:
        results: List of search result dicts from vector_store.search().
        
    Returns:
        Formatted context string with source annotations.
    """
    context_parts = []
    for i, result in enumerate(results, 1):
        metadata = result.get("metadata", {})
        source = metadata.get("source_file", "unknown")
        
        # Build location string based on source type
        location_parts = []
        if "page" in metadata:
            location_parts.append(f"page {metadata['page']}")
        if "rows" in metadata:
            location_parts.append(f"rows {metadata['rows']}")
        if "chunk_index" in metadata:
            location_parts.append(f"chunk {metadata['chunk_index']}")
        
        location = ", ".join(location_parts) if location_parts else "N/A"
        
        context_parts.append(
            f"[Source {i}: {source} ({location})]\n{result['text']}\n"
        )
    
    return "\n".join(context_parts)


def chat(
    query: str,
    top_k: Optional[int] = None,
    source_filter: Optional[str] = None,
    collection_name: Optional[str] = None,
    history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Process a user query through the full RAG pipeline against a target knowledge base.
    
    Steps:
        1. Contextualize follow-up queries using recent conversation history (when present)
        2. Embed the retrieval query
        3. Retrieve top-k relevant chunks from the target Qdrant collection
        4. Build a grounded prompt with context and recent history
        5. Generate an answer via Groq LLM
        6. Return the answer with source citations and active knowledge base
    
    Args:
        query: The user's question.
        top_k: Number of chunks to retrieve (defaults to settings.TOP_K).
        source_filter: Optional filter by source file name.
        collection_name: Optional target knowledge base / collection name.
        history: Optional list of prior conversation turns (role/content dicts).
        
    Returns:
        Dict with keys: answer, sources, query, knowledge_base.
    """
    # Conservative token budget: Groq free tier allows 8,000 TPM.
    # We reserve 500 for the system prompt and 400 for the answer, leaving
    # ~4,500 characters for context + any conversation history.
    _BASE_MAX_CONTEXT_CHARS = 4_500

    active_kb = collection_name or settings.QDRANT_COLLECTION
    recent_history = _normalize_history(history)
    history_chars = sum(len(m["content"]) for m in recent_history)
    max_context_chars = max(3_500, _BASE_MAX_CONTEXT_CHARS - min(history_chars, 2_500))

    logger.info(
        "Processing query on knowledge base '%s' (history_turns=%d): %s...",
        active_kb,
        len(recent_history),
        query[:80],
    )

    # Step 1: Contextualize follow-up queries before retrieval
    retrieval_query = _contextualize_query(query, recent_history) if recent_history else query

    # Step 2: Embed the retrieval query (needed for both cache Level 2 and Qdrant search)
    query_embedding = embed_text(retrieval_query)

    # ----- Semantic Cache Check -----
    # Key semantic cache on the contextualized standalone retrieval_query so
    # follow-up turns still benefit from Redis while avoiding cross-topic
    # collisions (e.g. "how can I buy this" -> "How can I buy Janumet XR?").
    # Only skip cache if a follow-up still contains an unresolved pronoun.
    is_ambiguous_unresolved = bool(
        recent_history
        and retrieval_query.strip().lower() == query.strip().lower()
        and _ANAPHORIC_RE.search(query)
    )
    if not is_ambiguous_unresolved:
        cached = get_cached_answer(
            query=retrieval_query,
            query_embedding=query_embedding,
            kb_id=active_kb,
        )
        if cached is not None:
            logger.info("Returning cached answer for kb=%s", active_kb)
            return cached
    # --------------------------------

    # Detect queries asking for exhaustive results (all, every, total, count, list all).
    # Exhaustive queries use a larger top_k but only for CSV-style KBs; for document KBs
    # a smaller top_k (10) is sufficient and avoids blowing the token budget.
    is_exhaustive = bool(
        re.search(r"\b(all|every|list all|all of|total|how many|count)\b", retrieval_query, re.I)
    )
    effective_top_k = top_k or (35 if is_exhaustive else settings.TOP_K)

    # Step 3: Retrieve relevant chunks using hybrid retrieval
    results = search(
        query_embedding=query_embedding,
        top_k=effective_top_k,
        source_filter=source_filter,
        collection_name=collection_name,
        query_text=retrieval_query,
    )

    if not results:
        return {
            "answer": "I don't have enough information in my knowledge base to answer this question.",
            "sources": [],
            "query": query,
            "knowledge_base": active_kb,
        }

    # Step 4: Build context-augmented prompt
    context = build_context_prompt(results)

    # -------------------------------------------------------------------------
    # Layer 1 — Keyword compaction (for large contexts from wide CSV/tabular data).
    # Extracts only lines that contain query-relevant keywords.
    # -------------------------------------------------------------------------
    if len(context) > max_context_chars:
        stop_words = COMMON_QUERY_STOP_WORDS | {
            "transaction", "transactions", "id", "record", "records", "row", "rows",
            "column", "columns", "data", "file", "item", "items", "me", "out",
            "approx", "amount", "approximate",
        }
        kw_candidates = [
            w.lower()
            for w in re.findall(r"\b[a-zA-Z0-9_\-]{3,}\b", retrieval_query)
            if w.lower() not in stop_words
        ]
        # Include morphological stem variants
        expanded_kws = []
        for kw in kw_candidates:
            expanded_kws.append(kw)
            if kw.endswith("ed") and len(kw) > 4:
                expanded_kws.append(kw[:-2])
                expanded_kws.append(kw[:-1])
            elif kw.endswith("ing") and len(kw) > 5:
                expanded_kws.append(kw[:-3])
            elif kw.endswith("s") and len(kw) > 3:
                expanded_kws.append(kw[:-1])
        expanded_kws = list(dict.fromkeys(expanded_kws))

        if expanded_kws:
            kw_regex = re.compile("|".join(re.escape(k) for k in expanded_kws), re.I)
            compacted_parts = []
            for i, res in enumerate(results, 1):
                lines = res["text"].split("\n")
                matching_lines = [line for line in lines if kw_regex.search(line)]
                if matching_lines:
                    compacted_parts.append(f"[Source {i}]\n" + "\n".join(matching_lines))
            if compacted_parts:
                context = "\n\n".join(compacted_parts)

    # -------------------------------------------------------------------------
    # Layer 2 — Hard character cap.
    # Regardless of content type, never send more than max_context_chars to
    # the LLM.  Truncate at a newline boundary to avoid cutting mid-row.
    # -------------------------------------------------------------------------
    if len(context) > max_context_chars:
        truncated = context[:max_context_chars]
        # Walk back to the last newline so we don't cut mid-sentence/mid-row
        last_nl = truncated.rfind("\n")
        if last_nl > max_context_chars // 2:
            truncated = truncated[:last_nl]
        context = truncated
        logger.warning(
            "Context truncated to %d chars to stay within token budget", len(context)
        )

    user_message = f"Context:\n{context}\n\nQuestion: {query}"

    # -------------------------------------------------------------------------
    # Step 5: Generate answer via Groq.
    # Layer 3 — 413 retry: if the request is still too large (e.g. the model's
    # tokenizer encodes densely), halve the context and retry once.
    # -------------------------------------------------------------------------
    client = get_groq_client()

    def _call_groq(msg: str) -> str:
        """Call Groq and return the answer text."""
        groq_messages: List[Dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *recent_history,
            {"role": "user", "content": msg},
        ]
        resp = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=groq_messages,
            max_tokens=settings.GROQ_MAX_TOKENS,
            temperature=settings.GROQ_TEMPERATURE,
        )
        return resp.choices[0].message.content or ""

    try:
        answer = _call_groq(user_message)
    except Exception as groq_exc:
        # Check for a 413 / token-limit error and retry with half the context
        exc_str = str(groq_exc)
        if "413" in exc_str or "too large" in exc_str.lower() or "rate_limit" in exc_str.lower():
            logger.warning(
                "Groq 413 on first attempt — retrying with halved context. Error: %s",
                exc_str[:200],
            )
            half = len(context) // 2
            last_nl = context[:half].rfind("\n")
            short_ctx = context[: last_nl if last_nl > half // 2 else half]
            short_msg = f"Context:\n{short_ctx}\n\nQuestion: {query}"
            answer = _call_groq(short_msg)  # let this bubble up if it fails again
        else:
            raise

    # Strip any stray bracketed source references if present
    answer = re.sub(r"[\[【]Source[^\]】]*[\]】]", "", answer).strip()
    # Clean up double spaces or dangling punctuation from stripped tags
    answer = re.sub(r"\s+", " ", answer).strip()

    # Step 6: Extract source citations
    sources = []
    for result in results:
        meta = result.get("metadata", {})
        sources.append({
            "file": meta.get("source_file", "unknown"),
            "type": meta.get("source_type", ""),
            "location": {k: v for k, v in meta.items()
                        if k not in ("source_file", "source_type")},
            "relevance_score": round(result.get("score", 0), 4),
        })

    # ----- Write to Semantic Cache -----
    if not is_ambiguous_unresolved:
        set_cached_answer(
            query=retrieval_query,
            query_embedding=query_embedding,
            kb_id=active_kb,
            answer=answer,
            sources=sources,
        )
    # -----------------------------------

    return {
        "answer": answer,
        "sources": sources,
        "query": query,
        "knowledge_base": active_kb,
    }
