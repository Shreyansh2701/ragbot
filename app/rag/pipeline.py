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
"""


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
) -> Dict[str, Any]:
    """
    Process a user query through the full RAG pipeline against a target knowledge base.
    
    Steps:
        1. Embed the query
        2. Retrieve top-k relevant chunks from the target Qdrant collection
        3. Build a grounded prompt with context
        4. Generate an answer via Groq LLM
        5. Return the answer with source citations and active knowledge base
    
    Args:
        query: The user's question.
        top_k: Number of chunks to retrieve (defaults to settings.TOP_K).
        source_filter: Optional filter by source file name.
        collection_name: Optional target knowledge base / collection name.
        
    Returns:
        Dict with keys: answer, sources, query, knowledge_base.
    """
    # Conservative token budget: Groq free tier allows 8,000 TPM.
    # We reserve 500 for the system prompt and 400 for the answer, leaving
    # ~7,100 characters of context (1 token ≈ 4 chars is a safe approximation).
    _MAX_CONTEXT_CHARS = 7_000

    active_kb = collection_name or settings.QDRANT_COLLECTION
    logger.info(f"Processing query on knowledge base '{active_kb}': {query[:80]}...")

    # Step 1: Embed the query (needed for both cache Level 2 and Qdrant search)
    query_embedding = embed_text(query)

    # ----- Semantic Cache Check (before Qdrant / LLM) -----
    cached = get_cached_answer(
        query=query,
        query_embedding=query_embedding,
        kb_id=active_kb,
    )
    if cached is not None:
        logger.info("Returning cached answer for kb=%s", active_kb)
        return cached
    # -------------------------------------------------------

    # Detect queries asking for exhaustive results (all, every, total, count, list all).
    # Exhaustive queries use a larger top_k but only for CSV-style KBs; for document KBs
    # a smaller top_k (10) is sufficient and avoids blowing the token budget.
    is_exhaustive = bool(
        re.search(r"\b(all|every|list all|all of|total|how many|count)\b", query, re.I)
    )
    effective_top_k = top_k or (35 if is_exhaustive else settings.TOP_K)

    # Step 2: Retrieve relevant chunks using hybrid retrieval
    results = search(
        query_embedding=query_embedding,
        top_k=effective_top_k,
        source_filter=source_filter,
        collection_name=collection_name,
        query_text=query,
    )

    if not results:
        return {
            "answer": "I don't have enough information in my knowledge base to answer this question.",
            "sources": [],
            "query": query,
            "knowledge_base": active_kb,
        }

    # Step 3: Build context-augmented prompt
    context = build_context_prompt(results)

    # -------------------------------------------------------------------------
    # Layer 1 — Keyword compaction (for large contexts from wide CSV/tabular data).
    # Extracts only lines that contain query-relevant keywords.
    # -------------------------------------------------------------------------
    if len(context) > _MAX_CONTEXT_CHARS:
        stop_words = COMMON_QUERY_STOP_WORDS | {
            "transaction", "transactions", "id", "record", "records", "row", "rows",
            "column", "columns", "data", "file", "item", "items", "me", "out",
            "approx", "amount", "approximate",
        }
        kw_candidates = [
            w.lower()
            for w in re.findall(r"\b[a-zA-Z0-9_\-]{3,}\b", query)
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
    # Regardless of content type, never send more than _MAX_CONTEXT_CHARS to
    # the LLM.  Truncate at a newline boundary to avoid cutting mid-row.
    # -------------------------------------------------------------------------
    if len(context) > _MAX_CONTEXT_CHARS:
        truncated = context[:_MAX_CONTEXT_CHARS]
        # Walk back to the last newline so we don't cut mid-sentence/mid-row
        last_nl = truncated.rfind("\n")
        if last_nl > _MAX_CONTEXT_CHARS // 2:
            truncated = truncated[:last_nl]
        context = truncated
        logger.warning(
            "Context truncated to %d chars to stay within token budget", len(context)
        )

    user_message = f"Context:\n{context}\n\nQuestion: {query}"

    # -------------------------------------------------------------------------
    # Step 4: Generate answer via Groq.
    # Layer 3 — 413 retry: if the request is still too large (e.g. the model's
    # tokenizer encodes densely), halve the context and retry once.
    # -------------------------------------------------------------------------
    client = get_groq_client()

    def _call_groq(msg: str) -> str:
        """Call Groq and return the answer text."""
        resp = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": msg},
            ],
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

    # Step 5: Extract source citations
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

    # ----- Write to Semantic Cache (only valid, substantive answers) -----
    set_cached_answer(
        query=query,
        query_embedding=query_embedding,
        kb_id=active_kb,
        answer=answer,
        sources=sources,
    )
    # -------------------------------------------------------------------

    return {
        "answer": answer,
        "sources": sources,
        "query": query,
        "knowledge_base": active_kb,
    }
