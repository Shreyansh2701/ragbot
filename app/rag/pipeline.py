"""
RAG (Retrieval-Augmented Generation) pipeline module.
Orchestrates embedding, retrieval, and LLM answer generation.
Supports user-specified knowledge base / collection querying.
"""

from __future__ import annotations
import logging
import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple
from app.core.config import settings
from app.rag.embeddings import embed_text
from app.rag.vector_store import (
    COMMON_QUERY_STOP_WORDS,
    _score_text_against_keywords,
    _find_fuzzy_keyword_matches,
    search,
)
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
7. When answering about a product, medication, or item—especially when the user asks for details or how/where to buy, order, or get a link—always include the exact purchase/product URL from the context for that item if one is present. If the user asks to buy or order an item and no URL is present in the context for it, explicitly state that no buying link is available in the knowledge base.
7. If a product, medication, or entity name in the question has a minor spelling variation or typo (e.g., "ziffi" for "Zifi") that clearly matches an item in the provided context, answer using that matching item from the context and note the exact name from the context.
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
_REFUSAL_SUBSTRINGS = (
    "i don't have enough information",
    "i cannot answer",
    "chat processing error",
)


def _normalize_history(
    history: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, str]]:
    """Sanitize and bound conversation history to recent non-refusal user/assistant turns."""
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
        if role == "assistant" and any(p in content.lower() for p in _REFUSAL_SUBSTRINGS):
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


def _format_source_header(index: int, metadata: Dict[str, Any]) -> str:
    """Format a source annotation header for a retrieved chunk."""
    source = metadata.get("source_file", "unknown")
_TABULAR_SOURCE_TYPES = {"csv", "docx_table"}


def _format_source_block(index: int, result: Dict[str, Any]) -> str:
    """Format a single retrieved chunk with its source location header."""
    metadata = result.get("metadata", {})
    source = metadata.get("source_file", "unknown")

    location_parts = []
    if "page" in metadata:
        location_parts.append(f"page {metadata['page']}")
    if "rows" in metadata:
        location_parts.append(f"rows {metadata['rows']}")
    if "chunk_index" in metadata:
        location_parts.append(f"chunk {metadata['chunk_index']}")
    location = ", ".join(location_parts) if location_parts else "N/A"
    return f"[Source {index}: {source} ({location})]"

    location = ", ".join(location_parts) if location_parts else "N/A"
    return f"[Source {index}: {source} ({location})]\n{result['text']}\n"


def _compact_context_by_keywords(
    results: List[Dict[str, Any]],
    retrieval_query: str,
) -> Optional[str]:
    """
    Compact oversized contexts by filtering row-level lines in tabular sources
    while keeping prose chunks intact so multi-line sections are never stripped.
    """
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
    expanded_kws: List[str] = []
    for kw in kw_candidates:
        expanded_kws.append(kw)
        if kw.endswith("ed") and len(kw) > 4:
            expanded_kws.append(kw[:-2])
            expanded_kws.append(kw[:-1])
        elif kw.endswith("ing") and len(kw) > 5:
            expanded_kws.append(kw[:-3])
        elif kw.endswith("s") and len(kw) > 3:
            expanded_kws.append(kw[:-1])

    tabular_texts = [
        res["text"] for res in results
        if res.get("metadata", {}).get("source_type", "") in _TABULAR_SOURCE_TYPES
    ]
    if tabular_texts:
        joined_tabular = "\n".join(tabular_texts).lower()
        missing_tabular_kws = [kw for kw in kw_candidates if kw not in joined_tabular]
        if missing_tabular_kws:
            expanded_kws.extend(
                _find_fuzzy_keyword_matches(missing_tabular_kws, tabular_texts)
            )

    expanded_kws = list(dict.fromkeys(expanded_kws))
    if not expanded_kws:
        return None

    kw_regex = re.compile("|".join(re.escape(k) for k in expanded_kws), re.I)
    compacted_parts: List[str] = []
    for i, res in enumerate(results, 1):
        source_type = res.get("metadata", {}).get("source_type", "")
        if source_type in _TABULAR_SOURCE_TYPES:
            lines = res["text"].split("\n")
            matching_lines = [
                line for line in lines
                if line.startswith("[Table]") or kw_regex.search(line)
            ]
            if matching_lines:
                compacted_parts.append(f"[Source {i}]\n" + "\n".join(matching_lines))
        else:
            compacted_parts.append(_format_source_block(i, res).rstrip())

    return "\n\n".join(compacted_parts) if compacted_parts else None


def _truncate_context_to_budget(context: str, max_chars: int) -> str:
    """Truncate context to `max_chars` at a clean line or word boundary."""
    if len(context) <= max_chars:
        return context

    truncated = context[:max_chars]
    last_nl = truncated.rfind("\n")
    last_space = truncated.rfind(" ")

    # Prefer a newline near the budget limit; avoid dropping large single-line chunks
    if last_nl >= max_chars - 400 and last_nl > 0:
        truncated = truncated[:last_nl]
    elif last_space > max_chars // 2:
        truncated = truncated[:last_space]

    # Never leave a dangling [Source N: ...] header with no body text
    return re.sub(r"\n*\[Source [^\]]+\]\s*$", "", truncated).rstrip()


def build_context_prompt(results: List[Dict[str, Any]]) -> str:
    """
    Build a formatted context string from search results.
    
    Args:
        results: List of search result dicts from vector_store.search().
        
    Returns:
        Formatted context string with source annotations.
    """
    context_parts = [
        f"{_format_source_header(i, result.get('metadata', {}))}\n{result['text']}\n"
        for i, result in enumerate(results, 1)
    ]
    return "\n".join(context_parts)
    return "\n".join(_format_source_block(i, result) for i, result in enumerate(results, 1))


_DOMAIN_ATTRIBUTE_WORDS = {
    "use", "uses", "used", "using",
    "ingredient", "ingredients", "contain", "contains", "containing",
}

_KV_FIELD_RE = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_ ./\-]{0,60}):\s*(.*)$", re.S)
_JS_NOISE_RE = re.compile(
    r"\b(?:var\s+\w+\s*=|document\.getElementById|window\.Sentry|sentryScript)\b"
)
_EMPTY_KV_VALUES = {"", "n/a", "na", "none", "null", "nan", "-"}


def _extract_compaction_keywords(query: str) -> List[str]:
    """Extract distinctive query keywords and stems for line/field-level compaction."""
    stop_words = (COMMON_QUERY_STOP_WORDS - _DOMAIN_ATTRIBUTE_WORDS) | {
        "transaction", "transactions", "id", "record", "records", "row", "rows",
        "column", "columns", "data", "file", "item", "items", "me", "out",
        "approx", "amount", "approximate",
    }
    kw_candidates = [
        w.lower()
        for w in re.findall(r"\b[a-zA-Z0-9_\-]{3,}\b", query)
        if w.lower() not in stop_words
    ]
    expanded: List[str] = []
    for kw in kw_candidates:
        expanded.append(kw)
        if kw.endswith("ies") and len(kw) > 4:
            expanded.append(kw[:-3] + "y")
        elif kw.endswith("ed") and len(kw) > 4:
            expanded.append(kw[:-2])
            expanded.append(kw[:-1])
        elif kw.endswith("ing") and len(kw) > 5:
            expanded.append(kw[:-3])
        elif kw.endswith("s") and len(kw) > 3:
            expanded.append(kw[:-1])
    return list(dict.fromkeys(expanded))


def _split_pipe_kv_fields(line: str) -> Optional[List[str]]:
    """
    Split a pipe-delimited `Key: Value | Key2: Value2` record into individual fields.

    Returns None if the line does not look like a structured key-value record.
    Segments without a leading `Key:` (e.g. `"Title | 1mg"`) stay attached to the
    preceding field.
    """
    if line.count(" | ") < 2 or line.lstrip().startswith("[Table]"):
        return None
    raw_parts = [part.strip() for part in line.split(" | ") if part.strip()]
    fields: List[str] = []
    kv_count = 0
    for part in raw_parts:
        if _KV_FIELD_RE.match(part):
            fields.append(part)
            kv_count += 1
        elif fields:
            fields[-1] = f"{fields[-1]} | {part}"
        else:
            fields.append(part)
    if kv_count < 2:
        return None
    return fields


def _field_relevance_key(
    field: str,
    idx: int,
    compaction_kws: List[str],
    kw_regex: Optional[re.Pattern],
) -> Optional[Tuple[int, int, float, int]]:
    """
    Score a `Key: Value` field for compaction priority; returns None to drop noise.

    Higher-priority tuples sort earlier:
      - identifying first field is always placed first
      - column-name matches outrank value-only matches
      - N/A placeholders and scraped JS snippets are dropped
    """
    m = _KV_FIELD_RE.match(field)
    if m:
        key, val = m.group(1).strip(), m.group(2).strip()
        if idx > 0 and (val.lower() in _EMPTY_KV_VALUES or _JS_NOISE_RE.search(val)):
            return None
        key_norm = key.replace("_", " ").replace("-", " ").lower()
        key_hits = 0
        for kw in compaction_kws:
            if re.search(rf"\b{re.escape(kw)}\b", key_norm) or (len(kw) >= 4 and kw in key_norm):
                key_hits += 1
        val_hits = _score_text_against_keywords(val, compaction_kws)[0] if compaction_kws else 0.0
        if idx == 0:
            return (3, 1, val_hits, -idx)
        if key_hits > 0:
            return (2, key_hits, val_hits, -idx)
        if val_hits > 0 or (kw_regex is not None and kw_regex.search(field)):
            return (1, 0, val_hits, -idx)
        return (0, 0, 0.0, -idx)

    if idx == 0:
        return (3, 1, 0.0, -idx)
    if _JS_NOISE_RE.search(field):
        return None
    val_hits = _score_text_against_keywords(field, compaction_kws)[0] if compaction_kws else 0.0
    if val_hits > 0 or (kw_regex is not None and kw_regex.search(field)):
        return (1, 0, val_hits, -idx)
    return (0, 0, 0.0, -idx)


def _compact_structured_record(
    fields: List[str],
    compaction_kws: List[str],
    kw_regex: Optional[re.Pattern],
) -> str:
    """Reorder clean key-value fields so entity name and query-relevant columns come first."""
    scored: List[Tuple[Tuple[int, int, float, int], str]] = []
    for idx, field in enumerate(fields):
        rank = _field_relevance_key(field, idx, compaction_kws, kw_regex)
        if rank is not None:
            scored.append((rank, field))
    if not scored:
        return "\n".join(fields)
    scored.sort(key=lambda item: item[0], reverse=True)
    return "\n".join(field for _, field in scored)


def _compact_chunk_body(
    text: str,
    metadata: Dict[str, Any],
    compaction_kws: List[str],
    kw_regex: Optional[re.Pattern],
) -> str:
    """
    Compact a single retrieved chunk so query-relevant fields/lines appear first.

    Handles both single-line pipe-delimited CSV/table chunks (legacy/multi-row) and
    multi-line CSV key-value or prose chunks.
    """
    lines = [line for line in text.split("\n") if line.strip()]
    if not lines:
        return text

    # Case 1: Single-line pipe-delimited CSV/table record
    if len(lines) == 1:
        pipe_fields = _split_pipe_kv_fields(lines[0])
        if pipe_fields is not None:
            return _compact_structured_record(pipe_fields, compaction_kws, kw_regex)
        return text

    # Case 2: Multi-line single CSV record (each line is a `Column: Value` field)
    source_type = str(metadata.get("source_type") or "").lower()
    source_file = str(metadata.get("source_file") or "").lower()
    is_csv = source_type == "csv" or source_file.endswith(".csv")
    kv_line_count = sum(1 for line in lines if _KV_FIELD_RE.match(line))
    if is_csv and len(lines) >= 3 and kv_line_count >= max(3, len(lines) // 2) and all(
        line.count(" | ") < 2 for line in lines[:3]
    ):
        return _compact_structured_record(lines, compaction_kws, kw_regex)

    # Case 3: Multi-line prose or multi-row table chunk
    if kw_regex is not None:
        matching_lines = [
            line for line in lines
            if kw_regex.search(line) or _score_text_against_keywords(line, compaction_kws)[0] > 0
        ]
        if matching_lines:
            compacted_lines = []
            for line in matching_lines:
                pipe_fields = _split_pipe_kv_fields(line)
                if pipe_fields is not None:
                    compacted_lines.append(
                        _compact_structured_record(pipe_fields, compaction_kws, kw_regex)
                    )
                else:
                    compacted_lines.append(line)
            return "\n".join(compacted_lines)
    return text


def _truncate_text_cleanly(text: str, limit: int) -> str:
    """Truncate text to at most `limit` chars at a newline or word boundary."""
    if len(text) <= limit:
        return text
    if limit <= 0:
        return ""
    sliced = text[:limit]
    last_nl = sliced.rfind("\n")
    if last_nl > limit // 2:
        return sliced[:last_nl].rstrip()
    last_space = sliced.rfind(" ")
    if last_space > limit // 2:
        return sliced[:last_space].rstrip()
    return sliced.rstrip()


def _fit_context_to_budget(
    results: List[Dict[str, Any]],
    retrieval_query: str,
    max_context_chars: int,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Format retrieved chunks into a prompt context within `max_context_chars`.

    Layer 1 compacts multi-line chunks to query-matching lines without dropping
    semantic hits that lack exact keyword matches. Layer 2 distributes character
    budget fairly across all sources so top-ranked long chunks never starve later
    sources out of the prompt. Returns `(context_text, included_results)`.
    """
    full_context = build_context_prompt(results)
    if len(full_context) <= max_context_chars or not results:
        return full_context, results

    compaction_kws = _extract_compaction_keywords(retrieval_query)
    kw_regex = (
        re.compile("|".join(re.escape(k) for k in compaction_kws), re.I)
        if compaction_kws
        else None
    )

    headers = [
        f"{_format_source_header(i, res.get('metadata', {}))}\n"
        for i, res in enumerate(results, 1)
    ]
    bodies: List[str] = [
        _compact_chunk_body(
            str(res.get("text") or ""),
            res.get("metadata") or {},
            compaction_kws,
            kw_regex,
        )
        for res in results
    ]

    sep = "\n\n"
    active_indices = list(range(len(results)))
    min_body_allowance = 120

    # Ensure headers + separators leave room for at least a snippet of each kept source
    while len(active_indices) > 1:
        overhead = sum(len(headers[i]) for i in active_indices) + len(sep) * (len(active_indices) - 1)
        if overhead + min_body_allowance * len(active_indices) <= max_context_chars:
            break
        active_indices.pop()

    overhead = sum(len(headers[i]) for i in active_indices) + len(sep) * max(0, len(active_indices) - 1)
    body_budget = max(0, max_context_chars - overhead)

    # Water-filling allocation: short chunks keep 100% of their text; longer chunks share the rest
    allocations: Dict[int, int] = {}
    remaining_budget = body_budget
    remaining = list(active_indices)
    while remaining:
        cap = remaining_budget // len(remaining)
        fitted_any = False
        next_remaining = []
        for idx in remaining:
            if len(bodies[idx]) <= cap:
                allocations[idx] = len(bodies[idx])
                remaining_budget -= len(bodies[idx])
                fitted_any = True
            else:
                next_remaining.append(idx)
        if not fitted_any:
            per = remaining_budget // len(next_remaining)
            extra = remaining_budget % len(next_remaining)
            for pos, idx in enumerate(next_remaining):
                allocations[idx] = per + (1 if pos < extra else 0)
            break
        remaining = next_remaining

    blocks = []
    included_results: List[Dict[str, Any]] = []
    for idx in active_indices:
        fitted_body = _truncate_text_cleanly(bodies[idx], allocations.get(idx, 0))
        if not fitted_body and len(active_indices) > 1:
            continue
        blocks.append(f"{headers[idx]}{fitted_body}")
        included_results.append(results[idx])

    context = sep.join(blocks)
    if len(context) > max_context_chars:
        context = _truncate_text_cleanly(context, max_context_chars)

    logger.warning(
        "Context truncated from %d to %d chars across %d/%d sources to stay within token budget",
        len(full_context),
        len(context),
        len(included_results),
        len(results),
    )
    return context, included_results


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
    # Token budget: Groq free tier allows 8,000 TPM (~24,000+ chars total, though
    # Layer 3 also halves & retries automatically on any 413/rate-limit error).
    # Allow enough room so all top-K sources fit without starving lower-ranked hits.
    # Conservative token budget: leave headroom for system prompt, history, and answer,
    # while fitting multi-page documents (~2,000 tokens). Layer 3 halves on 413 if needed.
    _BASE_MAX_CONTEXT_CHARS = 8_000

    active_kb = collection_name or settings.QDRANT_COLLECTION
    recent_history = _normalize_history(history)
    history_chars = sum(len(m["content"]) for m in recent_history)
    max_context_chars = max(5_000, _BASE_MAX_CONTEXT_CHARS - min(history_chars, 2_500))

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

    # Step 4: Build context-augmented prompt within token budget
    context, included_results = _fit_context_to_budget(
        results=results,
        retrieval_query=retrieval_query,
        max_context_chars=max_context_chars,
    )
    # Step 4: Build context-augmented prompt
    context = build_context_prompt(results)

    # -------------------------------------------------------------------------
    # Layer 1 — Keyword compaction (for large contexts from wide CSV/tabular data).
    # Keeps prose chunks intact and filters row-level lines only in tabular data.
    # -------------------------------------------------------------------------
    if len(context) > max_context_chars:
        compacted = _compact_context_by_keywords(results, retrieval_query)
        if compacted:
            context = compacted

    # -------------------------------------------------------------------------
    # Layer 2 — Hard character cap.
    # Never send more than max_context_chars to the LLM.
    # -------------------------------------------------------------------------
    if len(context) > max_context_chars:
        context = _truncate_context_to_budget(context, max_context_chars)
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
            short_ctx = _truncate_context_to_budget(context, max(1, len(context) // 2))
            short_msg = f"Context:\n{short_ctx}\n\nQuestion: {query}"
            answer = _call_groq(short_msg)  # let this bubble up if it fails again
        else:
            raise

    # Strip any stray bracketed source references if present
    answer = re.sub(r"[\[【]Source[^\]】]*[\]】]", "", answer).strip()
    # Clean up horizontal spaces while preserving intentional line breaks
    answer = re.sub(r"[ \t]+", " ", answer)
    answer = re.sub(r" *\n *", "\n", answer)
    answer = re.sub(r"\n{3,}", "\n\n", answer).strip()

    # Step 6: Extract source citations for chunks actually included in context
    sources = []
    for result in included_results:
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
