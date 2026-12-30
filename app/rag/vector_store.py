"""
Vector store module.
Handles all interactions with the Qdrant vector database:
collection management, upserting, similarity search, and collection listing.
Supports dynamic, user-selected knowledge bases / collections.
"""

from __future__ import annotations

import difflib
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from app.core.config import settings

if TYPE_CHECKING:
    from qdrant_client import QdrantClient

logger = logging.getLogger(__name__)

# Singleton Qdrant client
_client: Optional[QdrantClient] = None


def get_client() -> QdrantClient:
    """
    Get or lazily initialize the Qdrant client.
    
    Returns:
        QdrantClient: Connected Qdrant client instance.
    """
    global _client
    if _client is None:
        from qdrant_client import QdrantClient

        logger.info(f"Connecting to Qdrant at {settings.QDRANT_URL} (timeout={settings.QDRANT_TIMEOUT}s)")
        kwargs = {
            "url": settings.QDRANT_URL,
            "timeout": settings.QDRANT_TIMEOUT,
        }
        if settings.QDRANT_API_KEY:
            kwargs["api_key"] = settings.QDRANT_API_KEY

        # import httpx
        # kwargs["transport"] = httpx.HTTPTransport(local_address="0.0.0.0")
        _client = QdrantClient(**kwargs)
        logger.info("Qdrant client connected successfully.")
    return _client


def sanitize_collection_name(name: Optional[str]) -> str:
    """
    Sanitize collection / knowledge base name for Qdrant compatibility.
    Qdrant collections must be non-empty strings of valid characters (alphanumeric, _, -).
    
    Args:
        name: Desired collection or knowledge base name.
        
    Returns:
        Sanitized collection name, falling back to settings.QDRANT_COLLECTION if empty.
    """
    if not name or not str(name).strip():
        return settings.QDRANT_COLLECTION
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(name).strip()).strip("_")
    return cleaned if cleaned else settings.QDRANT_COLLECTION


def _collection_exists(client: QdrantClient, target: str) -> bool:
    """Check whether `target` exists using modern or legacy Qdrant client APIs."""
    if hasattr(client, "collection_exists"):
        return client.collection_exists(target)
    collections = [c.name for c in client.get_collections().collections]
    return target in collections


def _points_to_docs(
    points: Any,
    fixed_score: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Convert Qdrant scored points or scrolled records into standard search dicts."""
    docs: List[Dict[str, Any]] = []
    for pt in points:
        payload = pt.payload or {}
        docs.append({
            "text": payload.get("text", ""),
            "score": fixed_score if fixed_score is not None else pt.score,
            "metadata": {k: v for k, v in payload.items() if k != "text"},
        })
    return docs


def ensure_collection(collection_name: Optional[str] = None) -> str:
    """
    Create the Qdrant collection if it doesn't already exist.
    Uses settings for embedding dimension and distance metric.
    
    Args:
        collection_name: Target collection / knowledge base name. Defaults to settings.QDRANT_COLLECTION.
        
    Returns:
        The resolved collection name that was ensured.
    """
    from qdrant_client.models import (
        Distance,
        PayloadSchemaType,
        TextIndexParams,
        TokenizerType,
        VectorParams,
    )

    target = sanitize_collection_name(collection_name)
    client = get_client()
    exists = False
    try:
        exists = _collection_exists(client, target)
    except Exception as e:
        logger.warning(f"Error checking if collection '{target}' exists: {e}")
        exists = False
    
    if not exists:
        logger.info(f"Creating collection: {target}")
        client.create_collection(
            collection_name=target,
            vectors_config=VectorParams(
                size=settings.EMBEDDING_DIMENSION,
                distance=Distance.COSINE,
            ),
        )
        logger.info(f"Collection '{target}' created.")
    else:
        logger.info(f"Collection '{target}' already exists.")

    # Ensure full-text payload index exists on 'text' for lexical and hybrid search
    try:
        client.create_payload_index(
            collection_name=target,
            field_name="text",
            field_schema=TextIndexParams(
                type="text",
                tokenizer=TokenizerType.WORD,
                lowercase=True,
            ),
        )
    except Exception:
        # Index already exists or collection is mock in tests
        pass

    # Ensure keyword payload index exists on 'source_file' and 'source' for filtering and deletion
    for field in ("source_file", "source"):
        try:
            client.create_payload_index(
                collection_name=target,
                field_name=field,
                field_schema=PayloadSchemaType.KEYWORD,
            )
        except Exception:
            pass

    return target


def upsert_chunks(
    chunks: List[Dict[str, Any]],
    embeddings: List[List[float]],
    collection_name: Optional[str] = None,
) -> int:
    """
    Upsert text chunks with their embeddings into a user-specified or default Qdrant collection.
    
    Each chunk dict should contain:
        - "text": str — the chunk text
        - "metadata": dict — arbitrary metadata (source_file, page, chunk_index, etc.)
    
    Args:
        chunks: List of chunk dictionaries.
        embeddings: Corresponding embedding vectors.
        collection_name: Target collection name (defaults to settings.QDRANT_COLLECTION).
        
    Returns:
        Number of points upserted.
    """
    from qdrant_client.models import PointStruct

    target = ensure_collection(collection_name)
    client = get_client()
    
    points = []
    for chunk, embedding in zip(chunks, embeddings):
        point_id = str(uuid.uuid4())
        payload = {
            "text": chunk["text"],
            **chunk.get("metadata", {}),
        }
        points.append(PointStruct(
            id=point_id,
            vector=embedding,
            payload=payload,
        ))
    
    # Upsert in batches of 100 with retries on transient write/network timeouts
    batch_size = 100
    max_attempts = 3
    for start in range(0, len(points), batch_size):
        batch = points[start : start + batch_size]
        batch_num = start // batch_size + 1
        for attempt in range(1, max_attempts + 1):
            try:
                client.upsert(
                    collection_name=target,
                    points=batch,
                )
                break
            except Exception as exc:
                is_transient = isinstance(exc, TimeoutError) or type(exc).__name__ in {
                    "WriteTimeout",
                    "ReadTimeout",
                    "ConnectTimeout",
                    "PoolTimeout",
                    "ResponseHandlingException",
                }
                if not is_transient or attempt >= max_attempts:
                    raise
                delay = 2 ** (attempt - 1)
                logger.warning(
                    "Transient Qdrant upsert error on batch %d into '%s' (attempt %d/%d): %s; retrying in %ds",
                    batch_num,
                    target,
                    attempt,
                    max_attempts,
                    exc,
                    delay,
                )
                time.sleep(delay)
        logger.info(f"Upserted batch {batch_num} ({len(batch)} points) into '{target}'")
    
    logger.info(f"Total points upserted to '{target}': {len(points)}")
    return len(points)


COMMON_QUERY_STOP_WORDS = {
    # Pronouns, determiners, question words
    "a", "an", "the", "this", "that", "these", "those", "what", "which", "who", "whom", "whose",
    "where", "when", "how", "why",
    # Auxiliary verbs & forms of to be/do/have
    "is", "am", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "doing", "can", "could", "would", "should", "shall", "will", "may", "might", "must",
    # Common conversational / query action verbs
    "give", "tell", "show", "find", "search", "list", "get", "explain", "describe", "know",
    "check", "need", "want", "please", "help",
    # Prepositions & conjunctions
    "for", "from", "with", "about", "into", "through", "during", "before", "after", "above",
    "below", "to", "at", "by", "of", "off", "over", "under", "in", "out", "on", "and", "or",
    "not", "so", "as", "than", "too", "very", "any", "all", "each", "every", "both", "some",
    # Domain-generic query filler & terms
    "used", "using", "use", "uses", "contain", "contains", "containing", "ingredient",
    "ingredients", "detail", "details", "information", "info", "data", "file", "document",
    "item", "items", "record", "records", "row", "rows", "table", "content", "contents",
    "tablet", "tablets", "related"
}


def _extract_query_keywords(query: str) -> List[str]:
    """Extract significant, distinctive keywords and phrases from user query."""
    # Find words with 3+ characters not in common stop words
    raw_words = [
        w.lower()
        for w in re.findall(r"\b[a-zA-Z0-9_\-]{3,}\b", query)
        if w.lower() not in COMMON_QUERY_STOP_WORDS
    ]
    variants: List[str] = []
    for w in raw_words:
        variants.append(w)
        if w.endswith("ed") and len(w) > 4:
            stem = w[:-2]
            if stem not in COMMON_QUERY_STOP_WORDS:
                variants.append(stem)
        elif w.endswith("ing") and len(w) > 5:
            stem = w[:-3]
            if stem not in COMMON_QUERY_STOP_WORDS:
                variants.append(stem)
        elif w.endswith("es") and len(w) > 4:
            stem = w[:-2]
            if stem not in COMMON_QUERY_STOP_WORDS:
                variants.append(stem)
        elif w.endswith("s") and len(w) > 3:
            stem = w[:-1]
            if stem not in COMMON_QUERY_STOP_WORDS:
                variants.append(stem)

    # Also detect multi-word capitalized phrases (e.g., "Anovate Cream", "Dolo 650")
    phrases = re.findall(r"\b[A-Z][a-zA-Z0-9]*(?:\s+[A-Za-z0-9]+){1,3}\b", query)
    cleaned_phrases = [
        p.strip() for p in phrases
        if not all(pw.lower() in COMMON_QUERY_STOP_WORDS for pw in p.split())
    ]
    
    return list(dict.fromkeys(cleaned_phrases + variants))


def _find_fuzzy_keyword_matches(
    missing_keywords: List[str],
    candidate_texts: List[str],
    max_matches_per_kw: int = 2,
) -> List[str]:
    """
    Find close spelling matches in `candidate_texts` for query keywords that had
    zero exact lexical hits (e.g. 'ziffi' -> 'zifi', 'paracetmol' -> 'paracetamol').
    """
    if not missing_keywords or not candidate_texts:
        return []

    vocab: set[str] = set()
    for txt in candidate_texts:
        for tok in re.findall(r"\b[a-zA-Z][a-zA-Z0-9_\-]{2,}\b", txt):
            low = tok.lower()
            if low not in COMMON_QUERY_STOP_WORDS:
                vocab.add(low)

    if not vocab:
        return []

    discovered: List[str] = []
    for kw in missing_keywords:
        kw_low = kw.lower()
        if not any(ch.isalpha() for ch in kw_low) or len(kw_low) < 4:
            continue
        scored: List[tuple[float, str]] = []

        for cand in vocab:
            if cand == kw_low or abs(len(cand) - len(kw_low)) > 2:
                continue
            if len(kw_low) <= 5 and cand[0] != kw_low[0]:
                continue
            ratio = difflib.SequenceMatcher(None, kw_low, cand).ratio()
            if ratio >= 0.80:
                scored.append((ratio, cand))

        scored.sort(key=lambda item: (-item[0], item[1]))
        for _, cand in scored[:max_matches_per_kw]:
            if cand not in discovered:
                discovered.append(cand)

    return discovered


def search(
    query_embedding: List[float],
    top_k: Optional[int] = None,
    source_filter: Optional[str] = None,
    collection_name: Optional[str] = None,
    query_text: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Search the target Qdrant collection using hybrid retrieval:
    combining dense semantic vector similarity with lexical text matching.
    
    Args:
        query_embedding: The embedding vector of the user's query.
        top_k: Number of results to return (defaults to settings.TOP_K).
        source_filter: Optional source_file value to filter results.
        collection_name: Target collection / knowledge base to search.
        query_text: Optional raw query string for hybrid keyword matching.
        
    Returns:
        List of result dicts with keys: text, score, metadata.
    """
    from qdrant_client.models import FieldCondition, Filter, MatchText, MatchValue, QueryRequest

    target = sanitize_collection_name(collection_name)
    client = get_client()
    
    # Check if collection exists first to prevent 404 errors on fresh/empty KBs
    # try:
    #     if not _collection_exists(client, target):
    #         logger.warning(f"Collection '{target}' does not exist in vector store.")
    #         return []
    # except Exception as e:
    #     logger.warning(f"Error checking existence for collection '{target}': {e}")

    k = top_k or settings.TOP_K
    dense_limit = max(k * 3, 30)
    
    # Build optional metadata filter
    query_filter = None
    if source_filter:
        query_filter = Filter(
            must=[
                FieldCondition(
                    key="source_file",
                    match=MatchValue(value=source_filter),
                )
            ]
        )
    
    parsed = []
    hits = []
    # 1. Semantic vector search (fetch a wider pool before RRF fusion)
    try:
        if hasattr(client, "query_points"):
            res = client.query_points(
                collection_name=target,
                query=query_embedding,
                limit=dense_limit,
                query_filter=query_filter,
                with_payload=True,
            )
            hits = res.points
        else:
            hits = client.search(
                collection_name=target,
                query_vector=query_embedding,
                limit=dense_limit,
                query_filter=query_filter,
            )
    except Exception as e:
        logger.error(f"Search failed in collection '{target}': {e}")
        return []
        
    parsed = _points_to_docs(hits)

    # 2. Hybrid Lexical Search: if query_text has distinct keywords, fetch exact text matches
    if query_text:
        keywords = _extract_query_keywords(query_text)
        if not keywords:
            return parsed[:k]

        lexical_hits: List[Dict[str, Any]] = []
        # Scroll up to min(k, 15) matches per distinct keyword (focus on precision, not flooding)
        scroll_limit_per_kw = min(max(k, 5), 15)
        def _scroll(kw: str):
            conditions = [FieldCondition(key="text", match=MatchText(text=kw))]
            if source_filter:
                conditions.append(
                    FieldCondition(key="source_file", match=MatchValue(value=source_filter))
                )
            try:
                pts, _ = client.scroll(
                    collection_name=target,
                    scroll_filter=Filter(must=conditions),
                    limit=scroll_limit_per_kw,
                    with_payload=True,
                )
                return pts
            except Exception as exc:
                logger.debug(f"Lexical scroll for '{kw}' on '{target}' failed: {exc}")
                return []

        # Run the keyword lookups (top 5) in parallel; map() keeps keyword order
        target_keywords = keywords[:5]
        missing_keywords: List[str] = []
        with ThreadPoolExecutor(max_workers=5) as pool:
            for kw, pts in zip(target_keywords, pool.map(_scroll, target_keywords)):
                if not pts:
                    missing_keywords.append(kw)
                    continue
                lexical_hits.extend(_points_to_docs(pts, fixed_score=1.0))

        # Typo / spelling recovery: if an alphabetic keyword had 0 exact matches
        # (e.g. 'ziffi' instead of 'zifi'), find close spelling matches in the
        # dense/lexical candidate pool (or a bounded sample) and scroll for them.
        effective_keywords = list(keywords)
        seen = " ".join(d["text"] for d in parsed + lexical_hits).lower()
        missing_keywords = [
            kw for kw in missing_keywords
            if " " not in kw and kw.lower() not in seen
        ]
        if missing_keywords:
            candidate_texts = [item["text"] for item in parsed] + [
                item["text"] for item in lexical_hits
            ]
            fuzzy_keywords = _find_fuzzy_keyword_matches(missing_keywords, candidate_texts)
            if not fuzzy_keywords:
                try:
                    sample_pts, _ = client.scroll(
                        collection_name=target,
                        scroll_filter=query_filter,
                        limit=150,
                        with_payload=True,
                    )
                    sample_texts = [
                        (pt.payload or {}).get("text", "") for pt in sample_pts
                    ]
                    fuzzy_keywords = _find_fuzzy_keyword_matches(
                        missing_keywords, sample_texts
                    )
                except Exception as exc:
                    logger.debug(f"Bounded fuzzy sample scroll failed on '{target}': {exc}")

            if fuzzy_keywords:
                logger.info(
                    "Fuzzy keyword recovery for %s -> %s",
                    missing_keywords,
                    fuzzy_keywords,
                )
                with ThreadPoolExecutor(max_workers=min(len(fuzzy_keywords), 5)) as pool:
                    for pts in pool.map(_scroll, fuzzy_keywords):
                        lexical_hits.extend(_points_to_docs(pts, fixed_score=1.0))
                effective_keywords = list(dict.fromkeys(effective_keywords + fuzzy_keywords))

        if lexical_hits:
            # Reciprocal Rank Fusion (RRF) between Dense Semantic and Lexical hits
            # This ensures vector relevance is preserved while rewarding exact/fuzzy entity matches
            rrf_scores: Dict[str, float] = {}
            docs_by_text: Dict[str, Dict[str, Any]] = {}

            # Score dense semantic results
            for rank, item in enumerate(parsed, 1):
                t = item["text"].strip()
                if not t:
                    continue
                docs_by_text[t] = item
                rrf_scores[t] = rrf_scores.get(t, 0.0) + (1.0 / (60.0 + rank))

            # Score lexical keyword hits
            for rank, item in enumerate(lexical_hits, 1):
                t = item["text"].strip()
                if not t:
                    continue
                if t not in docs_by_text:
                    docs_by_text[t] = item
                rrf_scores[t] = rrf_scores.get(t, 0.0) + (1.0 / (60.0 + rank))

            # Bonus for matching keywords, weighting alphabetic entity terms higher
            # than pure numeric qualifiers (e.g. 'zifi' > '200') so generic numbers
            # never crowd out the target entity.
            for t in docs_by_text:
                t_lower = t.lower()
                for kw in effective_keywords:
                    if kw.lower() in t_lower:
                        bonus = 0.06 if any(ch.isalpha() for ch in kw) else 0.02
                        rrf_scores[t] += bonus

            # Sort strictly by fused RRF score descending
            sorted_texts = sorted(rrf_scores.keys(), key=lambda txt: rrf_scores[txt], reverse=True)
            fused = []
            for t in sorted_texts[:k]:  # Strictly respect limit k!
                doc = docs_by_text[t]
                doc["score"] = round(rrf_scores[t], 4)
                fused.append(doc)

            parsed = fused

    return parsed[:k]


def get_collection_info(collection_name: Optional[str] = None) -> Dict[str, Any]:
    """
    Get information about the specified or default collection.
    
    Args:
        collection_name: Target collection name.
        
    Returns:
        Dictionary with collection statistics.
    """
    target = sanitize_collection_name(collection_name)
    client = get_client()
    try:
        info = client.get_collection(target)
        return {
            "name": target,
            "vectors_count": getattr(info, "vectors_count", getattr(info, "points_count", 0)),
            "points_count": getattr(info, "points_count", 0),
            "status": info.status.value if hasattr(info.status, "value") else str(info.status),
        }
    except Exception as e:
        return {"name": target, "error": str(e)}


def collection_exists(collection_name: str, *, raise_on_error: bool = False) -> bool:
    """
    Check whether a Qdrant collection exists.

    Args:
        collection_name: Name of the collection to check.
        raise_on_error: If True, propagate transport/server errors instead of returning False.

    Returns:
        True if the collection exists in Qdrant, False otherwise.
    """
    target = sanitize_collection_name(collection_name)
    client = get_client()
    try:
        return _collection_exists(client, target)
    except Exception as e:
        logger.error(f"Error checking if collection '{target}' exists: {e}")
        if raise_on_error:
            raise
        return False


def delete_collection(collection_name: str) -> bool:
    """
    Delete a collection from Qdrant.
    
    Args:
        collection_name: Name of the collection to delete.
        
    Returns:
        True if deleted successfully, False otherwise.
    """
    target = sanitize_collection_name(collection_name)
    client = get_client()
    try:
        client.delete_collection(target)
        logger.info(f"Collection '{target}' deleted successfully.")
        return True
    except Exception as e:
        logger.error(f"Error deleting collection '{target}': {e}")
        return False


def delete_file_chunks(collection_name: str, filename: str) -> bool:
    """
    Delete all chunks/points belonging to a specific file from a Qdrant collection.

    Args:
        collection_name: Target collection / knowledge base name.
        filename: Name of the file whose chunks should be deleted.

    Returns:
        True if the deletion request succeeded, False otherwise.
    """
    from qdrant_client.models import (
        FieldCondition,
        Filter,
        MatchValue,
        PayloadSchemaType,
        PointIdsList,
    )

    target = sanitize_collection_name(collection_name)
    client = get_client()
    try:
        if not collection_exists(target):
            logger.warning(f"Collection '{target}' does not exist, cannot delete chunks for '{filename}'.")
            return False

        # 1. Ensure keyword payload indexes exist on source_file and source
        for field in ("source_file", "source"):
            try:
                client.create_payload_index(
                    collection_name=target,
                    field_name=field,
                    field_schema=PayloadSchemaType.KEYWORD,
                    wait=True,
                )
            except Exception as idx_err:
                logger.debug(f"Index creation for '{field}' on '{target}': {idx_err}")

        # 2. Try filter-based deletion first
        delete_filter = Filter(
            should=[
                FieldCondition(key="source_file", match=MatchValue(value=filename)),
                FieldCondition(key="source", match=MatchValue(value=filename)),
            ]
        )
        try:
            client.delete(
                collection_name=target,
                points_selector=delete_filter,
                wait=True,
            )
            logger.info(f"Deleted chunks for file '{filename}' from collection '{target}' via filter.")
            return True
        except Exception as filter_err:
            logger.warning(f"Filter deletion failed for '{filename}' in '{target}': {filter_err}. Attempting ID-based deletion fallback.")

        # 3. ID-based deletion fallback: scroll points and delete matching IDs directly
        matching_ids = []
        offset = None
        while True:
            records, next_offset = client.scroll(
                collection_name=target,
                limit=100,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for record in records:
                payload = record.payload or {}
                if payload.get("source_file") == filename or payload.get("source") == filename:
                    matching_ids.append(record.id)
            if next_offset is None or not records:
                break
            offset = next_offset

        if matching_ids:
            client.delete(
                collection_name=target,
                points_selector=PointIdsList(points=matching_ids),
                wait=True,
            )
            logger.info(f"Deleted {len(matching_ids)} points by ID for file '{filename}' in '{target}'.")
        else:
            logger.info(f"No points found matching file '{filename}' in '{target}'.")

        return True
    except Exception as e:
        logger.error(f"Error deleting chunks for '{filename}' in '{target}': {e}")
        return False