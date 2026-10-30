"""
Vector store module.
Handles all interactions with the Qdrant vector database:
collection management, upserting, and similarity search.
Supports both cloud-hosted and local/in-memory Qdrant instances.
"""

import logging
import uuid
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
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


def ensure_collection() -> None:
    """
    Create the Qdrant collection if it doesn't already exist.
    Uses settings for collection name, embedding dimension, and distance metric.
    """
    client = get_client()
    exists = False
    try:
        if hasattr(client, "collection_exists"):
            exists = client.collection_exists(settings.QDRANT_COLLECTION)
        else:
            collections = [c.name for c in client.get_collections().collections]
            exists = settings.QDRANT_COLLECTION in collections
    except Exception as e:
        logger.warning(f"Error checking if collection exists: {e}")
        exists = False
    
    if not exists:
        logger.info(f"Creating collection: {settings.QDRANT_COLLECTION}")
        client.create_collection(
            collection_name=settings.QDRANT_COLLECTION,
            vectors_config=VectorParams(
                size=settings.EMBEDDING_DIMENSION,
                distance=Distance.COSINE,
            ),
        )
        logger.info(f"Collection '{settings.QDRANT_COLLECTION}' created.")
    else:
        logger.info(f"Collection '{settings.QDRANT_COLLECTION}' already exists.")


def upsert_chunks(
    chunks: List[Dict[str, Any]],
    embeddings: List[List[float]],
) -> int:
    """
    Upsert text chunks with their embeddings into the Qdrant collection.
    
    Each chunk dict should contain:
        - "text": str — the chunk text
        - "metadata": dict — arbitrary metadata (source_file, page, chunk_index, etc.)
    
    Args:
        chunks: List of chunk dictionaries.
        embeddings: Corresponding embedding vectors.
        
    Returns:
        Number of points upserted.
    """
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
            collection_name=settings.QDRANT_COLLECTION,
            points=batch,
        )
        logger.info(f"Upserted batch {start // batch_size + 1} ({len(batch)} points)")
    
    logger.info(f"Total points upserted: {len(points)}")
    return len(points)


def search(
    query_embedding: List[float],
    top_k: Optional[int] = None,
    source_filter: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Search the Qdrant collection for chunks most similar to the query.
    
    Args:
        query_embedding: The embedding vector of the user's query.
        top_k: Number of results to return (defaults to settings.TOP_K).
        source_filter: Optional source_file value to filter results.
        
    Returns:
        List of result dicts with keys: text, score, metadata.
    """
    client = get_client()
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
    # Use modern query_points if available, fallback to legacy search
    if hasattr(client, "query_points"):
        res = client.query_points(
            collection_name=settings.QDRANT_COLLECTION,
            query=query_embedding,
            limit=k,
            query_filter=query_filter,
            with_payload=True,
        )
        hits = res.points
    else:
        hits = client.search(
            collection_name=settings.QDRANT_COLLECTION,
            query_vector=query_embedding,
            limit=k,
            query_filter=query_filter,
        )
        
    for hit in hits:
        payload = hit.payload or {}
        parsed.append({
            "text": payload.get("text", ""),
            "score": hit.score,
            "metadata": {
                k: v for k, v in payload.items() if k != "text"
            },
        })
    
    return parsed


def get_collection_info() -> Dict[str, Any]:
    """
    Get information about the current collection.
    
    Returns:
        Dictionary with collection statistics.
    """
    client = get_client()
    try:
        info = client.get_collection(settings.QDRANT_COLLECTION)
        return {
            "name": settings.QDRANT_COLLECTION,
            "vectors_count": getattr(info, "vectors_count", getattr(info, "points_count", 0)),
            "points_count": getattr(info, "points_count", 0),
            "status": info.status.value if hasattr(info.status, "value") else str(info.status),
        }
    except Exception as e:
        return {"name": settings.QDRANT_COLLECTION, "error": str(e)}
