"""
Vector store module.
Handles all interactions with the Qdrant vector database:
collection management, upserting, similarity search, and collection listing.
Supports dynamic, user-selected knowledge bases / collections.
"""

from __future__ import annotations

import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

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

        logger.info(f"Connecting to Qdrant at {settings.QDRANT_URL}")
        kwargs = {"url": settings.QDRANT_URL}
        if settings.QDRANT_API_KEY:
            kwargs["api_key"] = settings.QDRANT_API_KEY
            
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
        if hasattr(client, "collection_exists"):
            exists = client.collection_exists(target)
        else:
            collections = [c.name for c in client.get_collections().collections]
            exists = target in collections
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
    for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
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
    
    # Upsert in batches of 100
    batch_size = 100
    for start in range(0, len(points), batch_size):
        batch = points[start : start + batch_size]
        client.upsert(
            collection_name=target,
            points=batch,
        )
        logger.info(f"Upserted batch {start // batch_size + 1} ({len(batch)} points) into '{target}'")
    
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


def _score_text_against_keywords(text: str, keywords: List[str]) -> Tuple[float, int, int]:
    """
    Score how well a chunk matches extracted query keywords, supporting fuzzy
    matching for misspelled alphabetic terms and weighting alphabetic entity
    matches higher than bare numeric tokens.

    Returns:
        Tuple of (total_score, alpha_matches, numeric_matches).
    """
    if not text or not keywords:
        return 0.0, 0, 0

    t_lower = text.lower()
    text_tokens = set(re.findall(r"[a-z0-9]{2,}", t_lower))

    alpha_kws = [kw for kw in keywords if re.search(r"[a-zA-Z]", kw)]
    num_kws = [kw for kw in keywords if not re.search(r"[a-zA-Z]", kw)]

    total_score = 0.0
    alpha_matches = 0
    num_matches = 0

    for kw in alpha_kws:
        kw_low = kw.lower()
        if kw_low in t_lower:
            total_score += 1.0
            alpha_matches += 1
        elif len(kw_low) >= 4:
            # Fuzzy fallback for minor spelling variations (e.g., "ziffi" vs "zifi")
            best_ratio = 0.0
            for tok in text_tokens:
                if abs(len(tok) - len(kw_low)) > 2:
                    continue
                if tok[0] != kw_low[0] and len(kw_low) >= 5:
                    continue
                ratio = SequenceMatcher(None, kw_low, tok).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
            if best_ratio >= 0.78:
                total_score += 0.75 * best_ratio
                alpha_matches += 1

    for kw in num_kws:
        if re.search(rf"\b{re.escape(kw)}\b", t_lower):
            total_score += 0.35
            num_matches += 1

    return total_score, alpha_matches, num_matches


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
    from qdrant_client.models import FieldCondition, Filter, MatchText, MatchValue

    target = sanitize_collection_name(collection_name)
    client = get_client()
    
    # Check if collection exists first to prevent 404 errors on fresh/empty KBs
    try:
        exists = False
        if hasattr(client, "collection_exists"):
            exists = client.collection_exists(target)
        else:
            collections = [c.name for c in client.get_collections().collections]
            exists = target in collections
        if not exists:
            logger.warning(f"Collection '{target}' does not exist in vector store.")
            return []
    except Exception as e:
        logger.warning(f"Error checking existence for collection '{target}': {e}")

    k = top_k or settings.TOP_K
    # Widen dense candidate pool so relevant semantic hits aren't edged out before fusion
    candidate_k = min(max(k * 3, 15), 50)
    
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
    # 1. Semantic vector search
    try:
        if hasattr(client, "query_points"):
            res = client.query_points(
                collection_name=target,
                query=query_embedding,
                limit=candidate_k,
                query_filter=query_filter,
                with_payload=True,
            )
            hits = res.points
        else:
            hits = client.search(
                collection_name=target,
                query_vector=query_embedding,
                limit=candidate_k,
                query_filter=query_filter,
            )
    except Exception as e:
        logger.error(f"Search failed in collection '{target}': {e}")
        return []
        
    for hit in hits:
        payload = hit.payload or {}
        parsed.append({
            "text": payload.get("text", ""),
            "score": hit.score,
            "metadata": {
                key: val for key, val in payload.items() if key != "text"
            },
        })

    # 2. Hybrid Lexical Search + Fuzzy Keyword Reranking
    if query_text:
        keywords = _extract_query_keywords(query_text)
        alpha_kws_present = any(re.search(r"[a-zA-Z]", kw) for kw in keywords)
        lexical_hits: List[Dict[str, Any]] = []
        scroll_limit_per_kw = min(max(k * 4, 20), 40)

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

        if keywords:
            # Run the keyword lookups (top 5) in parallel; map() keeps keyword order
            with ThreadPoolExecutor(max_workers=5) as pool:
                for pts in pool.map(_scroll, keywords[:5]):
                    for pt in pts:
                        p_payload = pt.payload or {}
                        lexical_hits.append({
                            "text": p_payload.get("text", ""),
                            "score": 1.0,
                            "metadata": {
                                key: val for key, val in p_payload.items() if key != "text"
                            },
                        })

        if not keywords:
            return parsed[:k]

        if lexical_hits or parsed:
            # Reciprocal Rank Fusion (RRF) between Dense Semantic and Ranked Lexical hits.
            # Sorting lexical hits by keyword match strength prevents arbitrary Qdrant scroll()
            # order on common tokens (e.g. "200") from burying actual entity matches.
            rrf_scores: Dict[str, float] = {}
            docs_by_text: Dict[str, Dict[str, Any]] = {}

            # Score dense semantic results
            for rank, item in enumerate(parsed, 1):
                t = item["text"].strip()
                if not t:
                    continue
                docs_by_text[t] = item
                rrf_scores[t] = rrf_scores.get(t, 0.0) + (1.0 / (60.0 + rank))

            # Deduplicate and rank lexical hits by keyword match strength before RRF
            if lexical_hits:
                unique_lexical: Dict[str, Dict[str, Any]] = {}
                for item in lexical_hits:
                    t = item["text"].strip()
                    if t and t not in unique_lexical:
                        unique_lexical[t] = item

                scored_lexical = []
                for t, item in unique_lexical.items():
                    kw_score, alpha_m, num_m = _score_text_against_keywords(t, keywords)
                    scored_lexical.append((kw_score, alpha_m, num_m, t, item))
                scored_lexical.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)

                for rank, (kw_score, alpha_m, _num_m, t, item) in enumerate(scored_lexical, 1):
                    if t not in docs_by_text:
                        docs_by_text[t] = item
                    # Reduce RRF boost if query has alphabetic terms and hit only matched numbers
                    weight = 0.4 if (alpha_kws_present and alpha_m == 0) else 1.2
                    rrf_scores[t] = rrf_scores.get(t, 0.0) + (weight / (60.0 + rank))

            # Bonus for exact/fuzzy keyword matches across all candidates
            for t in docs_by_text:
                kw_score, _alpha_m, _num_m = _score_text_against_keywords(t, keywords)
                if kw_score > 0:
                    rrf_scores[t] += 0.08 * kw_score

            # Sort strictly by fused RRF score descending
            sorted_texts = sorted(rrf_scores.keys(), key=lambda txt: rrf_scores[txt], reverse=True)
            fused = []
            for t in sorted_texts[:k]:  # Strictly respect limit k!
                doc = docs_by_text[t]
                doc["score"] = round(rrf_scores[t], 4)
                fused.append(doc)

            parsed = fused
    else:
        parsed = parsed[:k]
    
    return parsed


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


def list_collections() -> List[Dict[str, Any]]:
    """
    List all available collections/knowledge bases in Qdrant with basic statistics.
    
    Returns:
        List of dictionaries with name and points_count for each collection.
    """
    client = get_client()
    try:
        collections_resp = client.get_collections()
        result = []
        for c in collections_resp.collections:
            info = None
            try:
                info = client.get_collection(c.name)
            except Exception:
                pass
            points_count = 0
            if info:
                points_count = getattr(info, "points_count", getattr(info, "vectors_count", 0)) or 0
            result.append({
                "name": c.name,
                "points_count": points_count,
            })
        return result
    except Exception as e:
        logger.error(f"Error listing collections: {e}")
        return [{"name": settings.QDRANT_COLLECTION, "points_count": 0, "error": str(e)}]


def collection_exists(collection_name: str) -> bool:
    """
    Check whether a Qdrant collection exists.

    Args:
        collection_name: Name of the collection to check.

    Returns:
        True if the collection exists in Qdrant, False otherwise.
    """
    target = sanitize_collection_name(collection_name)
    client = get_client()
    try:
        if hasattr(client, "collection_exists"):
            return client.collection_exists(target)
        collections = [c.name for c in client.get_collections().collections]
        return target in collections
    except Exception as e:
        logger.error(f"Error checking if collection '{target}' exists: {e}")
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