"""
Vector store module.
Handles all interactions with the Qdrant vector database:
collection management, upserting, similarity search, and collection listing.
Supports dynamic, user-selected knowledge bases / collections.
"""

import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchText,
    MatchValue,
    PointStruct,
    TextIndexParams,
    TokenizerType,
    VectorParams,
)

from config import settings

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


def _extract_query_keywords(query: str) -> List[str]:
    """Extract significant keywords and their morphological variants from user query."""
    stop_words = {
        "give", "list", "whose", "with", "from", "have", "that", "this",
        "what", "when", "where", "which", "tell", "show", "find", "these",
        "those", "they", "them", "their", "been", "being", "were", "will",
        "would", "should", "could", "about", "into", "over", "after", "the",
        "all", "ids", "are", "and", "for", "any", "can", "you", "please",
    }
    raw_words = [
        w.lower()
        for w in re.findall(r"\b[a-zA-Z]{3,}\b", query)
        if w.lower() not in stop_words
    ]
    variants: List[str] = []
    for w in raw_words:
        variants.append(w)
        if w.endswith("ed") and len(w) > 4:
            variants.append(w[:-2])
            variants.append(w[:-1])
        elif w.endswith("ing") and len(w) > 5:
            variants.append(w[:-3])
        elif w.endswith("es") and len(w) > 4:
            variants.append(w[:-2])
        elif w.endswith("s") and len(w) > 3:
            variants.append(w[:-1])
    return list(dict.fromkeys(variants))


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
                limit=k,
                query_filter=query_filter,
                with_payload=True,
            )
            hits = res.points
        else:
            hits = client.search(
                collection_name=target,
                query_vector=query_embedding,
                limit=k,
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

    # 2. Hybrid Lexical Search: if query_text has distinct keywords, fetch exact text matches
    if query_text:
        keywords = _extract_query_keywords(query_text)
        lexical_hits: List[Dict[str, Any]] = []
        for kw in keywords:
            try:
                kw_filter_conditions = [FieldCondition(key="text", match=MatchText(text=kw))]
                if source_filter:
                    kw_filter_conditions.append(
                        FieldCondition(key="source_file", match=MatchValue(value=source_filter))
                    )
                pts, _ = client.scroll(
                    collection_name=target,
                    scroll_filter=Filter(must=kw_filter_conditions),
                    limit=max(k, 50),
                    with_payload=True,
                )
                for pt in pts:
                    p_payload = pt.payload or {}
                    lexical_hits.append({
                        "text": p_payload.get("text", ""),
                        "score": 1.0,
                        "metadata": {
                            key: val for key, val in p_payload.items() if key != "text"
                        },
                    })
            except Exception as exc:
                logger.debug(f"Lexical scroll for '{kw}' on '{target}' failed: {exc}")
                break

        if lexical_hits:
            # Merge and deduplicate, prioritizing chunks containing keyword matches
            seen_texts = set()
            merged = []
            for item in lexical_hits + parsed:
                t = item["text"].strip()
                if t and t not in seen_texts:
                    seen_texts.add(t)
                    merged.append(item)
            parsed = merged[: max(k, len(lexical_hits))]
    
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
