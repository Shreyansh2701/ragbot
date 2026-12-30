"""
Semantic cache module for the RAG pipeline.

Two-level caching strategy:
  Level 1: SHA-256 exact match on normalized query (O(1) Redis HGETALL)
  Level 2: Cosine similarity scan over cached embeddings (O(n) app-side)

All entries are scoped by (kb_id, prompt_version, model_version) to prevent
cross-tenant leakage and stale-answer serving after config changes.

If Redis is unavailable, the cache degrades gracefully — the RAG pipeline
runs normally without caching (no errors surfaced to the user).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import struct
import time
import unicodedata
from typing import Any, Dict, List, Optional

import numpy as np
import redis

from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Prefix for all cache keys — ensures we never collide with non-cache data
_PREFIX = "semcache"

# Version of the system prompt — bump this when you change SYSTEM_PROMPT in rag.py
# to automatically invalidate all cached answers from the old prompt.
_PROMPT_VERSION = hashlib.sha256(
    os.getenv("PROMPT_VERSION", "v4").encode()
).hexdigest()[:12]

# Intent/facet groups used to prevent Level 2 semantic cache collisions between
# distinct intents on the same entity (e.g., "details about Zifi 200" vs
# "want to buy Zifi 200").
_INTENT_GROUPS: Dict[str, set] = {
    "purchase": {
        "buy", "buying", "purchase", "purchasing", "order", "ordering",
        "link", "links", "url", "urls", "website", "shop", "store",
        "cart", "checkout", "available", "availability",
    },
    "pricing": {
        "price", "cost", "mrp", "discount", "rate", "fee", "cheap", "expensive",
    },
    "safety": {
        "side", "effect", "effects", "adverse", "warning", "warnings",
        "precaution", "precautions", "contraindication", "interaction",
        "interactions", "allergy", "safe", "safety", "pregnant", "pregnancy",
        "alcohol", "overdose",
    },
    "dosage": {
        "dose", "dosage", "usage", "use", "uses", "take", "taking", "timing",
        "frequency", "schedule", "duration", "missed",
    },
    "composition": {
        "composition", "ingredient", "ingredients", "salt", "generic",
    },
    "substitutes": {
        "substitute", "substitutes", "alternative", "alternatives",
    },
    "manufacturer": {
        "manufacturer", "maker", "company", "brand",
    },
    "pack": {
        "pack", "size", "quantity", "strip",
    },
    "overview": {
        "detail", "details", "overview", "info", "information", "about",
        "describe", "explain",
    },
}

# Patterns indicating the answer should NOT be cached
_REFUSAL_PATTERNS = [
    "i don't have enough information",
    "i couldn't find this in your documents",
    "i cannot answer",
    "chat processing error",
]

# Patterns indicating potential prompt-injection or unsafe output that should never be cached
_UNSAFE_CACHE_PATTERNS = [
    "<retrieved_context",
    "</retrieved_context",
    "javascript:",
    "data:text/html",
]

_MAX_QUERY_LEN = 2000
_MAX_ANSWER_LEN = 50_000

# ---------------------------------------------------------------------------
# Connection Pool (singleton)
# ---------------------------------------------------------------------------

_pool: Optional[redis.ConnectionPool] = None


def _get_pool() -> redis.ConnectionPool:
    """
    Lazy-initialize a connection pool.

    Why a pool: redis-py's ConnectionPool multiplexes connections across
    async requests.  Creating a new TCP connection per request adds ~0.5 ms
    latency and risks exhausting file descriptors under load.
    """
    global _pool
    if _pool is None:
        kwargs: Dict[str, Any] = {
            "max_connections": 20,
            "socket_timeout": 2,          # Read/write timeout (seconds)
            "socket_connect_timeout": 2,  # TCP connect timeout
            "retry_on_timeout": True,
            "decode_responses": False,    # We store binary embeddings
        }
        if settings.REDIS_PASSWORD:
            kwargs["password"] = settings.REDIS_PASSWORD
        _pool = redis.ConnectionPool.from_url(
            settings.REDIS_URL, **kwargs
        )
    return _pool


def _get_client() -> redis.Redis:
    """Get a Redis client from the connection pool."""
    return redis.Redis(connection_pool=_get_pool())


# ---------------------------------------------------------------------------
# Normalization & Hashing
# ---------------------------------------------------------------------------

def normalize_query(query: str) -> str:
    """
    Deterministic text normalization for cache key generation.

    Intentionally minimal — we do NOT stem or lemmatize because that
    would cause semantically different queries to share exact-match keys.
    """
    text = unicodedata.normalize("NFC", query)
    text = text.strip().lower()
    text = re.sub(r"\s+", " ", text)
    text = text.rstrip("?!.")
    return text


def _extract_query_intents(normalized_query: str) -> set:
    """Return the set of explicit intent/facet categories present in a query."""
    tokens = set(re.findall(r"[a-z]+", normalized_query.lower()))
    matched = {
        intent
        for intent, keywords in _INTENT_GROUPS.items()
        if tokens & keywords
    }
    return matched or {"overview"}


def _is_semantically_compatible(query_a: str, query_b: str) -> bool:
    """
    Ensure two queries with high embedding similarity do not collide across
    different user intents (e.g. 'details' vs 'buy') or different numeric specs
    (e.g. 'Zifi 200' vs 'Zifi 500').
    """
    nums_a = set(re.findall(r"\b\d+(?:\.\d+)?\b", query_a))
    nums_b = set(re.findall(r"\b\d+(?:\.\d+)?\b", query_b))
    if nums_a != nums_b:
        return False
    return _extract_query_intents(query_a) == _extract_query_intents(query_b)


def _cache_key(
    normalized_query: str,
    kb_id: str,
    tenant_id: Optional[str] = None,
    model_name: Optional[str] = None,
) -> str:
    """
    SHA-256 hash scoped to (tenant_id, query, kb_id, prompt_version, model_version).
    Returns the full Redis key string.
    """
    effective_model = (model_name or settings.GROQ_MODEL).strip() or settings.GROQ_MODEL
    scope = f"{tenant_id}:{kb_id}" if tenant_id else kb_id
    composite = f"{scope}:{_PROMPT_VERSION}:{effective_model}:{normalized_query}"
    h = hashlib.sha256(composite.encode("utf-8")).hexdigest()
    if tenant_id:
        return f"{_PREFIX}:exact:{tenant_id}:{kb_id}:{h}"
    return f"{_PREFIX}:exact:{kb_id}:{h}"


def _index_key(kb_id: str, tenant_id: Optional[str] = None) -> str:
    """Redis Set key that tracks all cache entry keys for a given (tenant, KB)."""
    if tenant_id:
        return f"{_PREFIX}:index:{tenant_id}:{kb_id}"
    return f"{_PREFIX}:index:{kb_id}"


def _hits_key() -> str:
    return f"{_PREFIX}:stats:hits"


def _misses_key() -> str:
    return f"{_PREFIX}:stats:misses"


# ---------------------------------------------------------------------------
# Embedding Serialization
# ---------------------------------------------------------------------------

def _embedding_to_bytes(embedding: List[float]) -> bytes:
    """Pack float32 list to compact binary.  384 dims × 4 bytes = 1536 bytes."""
    return struct.pack(f"{len(embedding)}f", *embedding)


def _bytes_to_embedding(data: bytes) -> np.ndarray:
    """Unpack binary back to NumPy float32 array."""
    count = len(data) // 4
    return np.array(struct.unpack(f"{count}f", data), dtype=np.float32)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _is_cacheable(query: str, answer: str) -> bool:
    """
    Gate function: should this answer be written to the cache?

    Rejects:
    - Oversized queries/answers
    - LLM refusals and error messages
    - Very short answers (likely incomplete)
    """
    if len(query) > _MAX_QUERY_LEN or len(answer) > _MAX_ANSWER_LEN:
        return False
    if not answer or len(answer.strip()) < 20:
        return False
    answer_lower = answer.lower()
    if any(pat in answer_lower for pat in _REFUSAL_PATTERNS):
        return False
    if any(pat in answer_lower for pat in _UNSAFE_CACHE_PATTERNS):
        return False
    return True


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_cached_answer(
    query: str,
    query_embedding: List[float],
    kb_id: str,
    tenant_id: Optional[str] = None,
    model_name: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Look up a cached answer using the two-level strategy.

    Level 1: Exact SHA-256 match on normalized query.
    Level 2: Cosine similarity scan over cached embeddings for this (tenant, KB).

    Returns:
        Dict with keys (answer, sources, query, knowledge_base, cache_hit_type)
        or None if no cache hit.
    """
    if not settings.SEMANTIC_CACHE_ENABLED:
        return None

    effective_model = (model_name or settings.GROQ_MODEL).strip() or settings.GROQ_MODEL
    try:
        r = _get_client()
        norm = normalize_query(query)
        exact_key = _cache_key(norm, kb_id, tenant_id=tenant_id, model_name=effective_model)

        # --- Level 1: Exact Match ---
        data = r.hgetall(exact_key)
        if data and b"answer" in data:
            r.incr(_hits_key())
            logger.info("Cache HIT (exact) for kb=%s query=%s", kb_id, norm[:60])
            return _deserialize_entry(data, hit_type="exact")

        # --- Level 2: Semantic Similarity Scan ---
        index_key = _index_key(kb_id, tenant_id=tenant_id)
        cached_keys = r.smembers(index_key)
        if not cached_keys:
            r.incr(_misses_key())
            return None

        # Limit scan size to prevent latency spikes
        keys_to_scan = list(cached_keys)[: settings.SEMANTIC_CACHE_MAX_SCAN]

        # Pipeline: fetch embeddings, version metadata, and normalized query in one round-trip
        pipe = r.pipeline(transaction=False)
        for k in keys_to_scan:
            pipe.hmget(k, ["embedding", "prompt_version", "model_version", "query_normalized"])
        raw_rows = pipe.execute()

        query_vec = np.array(query_embedding, dtype=np.float32)
        query_norm = np.linalg.norm(query_vec)
        if query_norm == 0:
            r.incr(_misses_key())
            return None

        best_score = -1.0
        best_key = None
        expired_keys = []
        expected_prompt_ver = _PROMPT_VERSION.encode("utf-8")
        expected_model_ver = effective_model.encode("utf-8")

        for key, row in zip(keys_to_scan, raw_rows):
            if not row:
                expired_keys.append(key)
                continue
            raw_emb = row[0] if len(row) > 0 else None
            row_prompt_ver = row[1] if len(row) > 1 else None
            row_model_ver = row[2] if len(row) > 2 else None
            raw_cached_query = row[3] if len(row) > 3 else None
            if not raw_emb:
                expired_keys.append(key)
                continue
            if row_prompt_ver != expected_prompt_ver or row_model_ver != expected_model_ver:
                continue
            if raw_cached_query:
                cached_query = raw_cached_query.decode("utf-8", "ignore")
                if not _is_semantically_compatible(norm, cached_query):
                    continue
            cached_vec = _bytes_to_embedding(raw_emb)
            cached_norm = np.linalg.norm(cached_vec)
            if cached_norm == 0:
                continue
            score = float(np.dot(query_vec, cached_vec) / (query_norm * cached_norm))
            if score > best_score:
                best_score = score
                best_key = key

        if expired_keys:
            try:
                r.srem(index_key, *expired_keys)
            except redis.RedisError:
                pass

        if best_score >= settings.SEMANTIC_CACHE_THRESHOLD and best_key is not None:
            data = r.hgetall(best_key)
            if data and b"answer" in data:
                r.incr(_hits_key())
                logger.info(
                    "Cache HIT (semantic, score=%.4f) for kb=%s query=%s",
                    best_score, kb_id, norm[:60],
                )
                return _deserialize_entry(data, hit_type="semantic", score=best_score)

        r.incr(_misses_key())
        return None

    except redis.RedisError as exc:
        # Redis is down or unreachable — degrade gracefully
        logger.warning("Redis cache read failed (falling back to pipeline): %s", exc)
        return None
    except Exception as exc:
        logger.warning("Unexpected cache read error: %s", exc)
        return None


def set_cached_answer(
    query: str,
    query_embedding: List[float],
    kb_id: str,
    answer: str,
    sources: List[Dict[str, Any]],
    doc_version: Optional[str] = None,
    tenant_id: Optional[str] = None,
    model_name: Optional[str] = None,
) -> bool:
    """
    Write a new answer to the cache.

    Only caches valid, substantive answers (not refusals or errors).
    Sets a TTL on both the hash and the index set membership.

    Returns True if cached successfully, False otherwise.
    """
    if not settings.SEMANTIC_CACHE_ENABLED:
        return False
    if not _is_cacheable(query, answer):
        return False

    effective_model = (model_name or settings.GROQ_MODEL).strip() or settings.GROQ_MODEL
    try:
        r = _get_client()
        norm = normalize_query(query)
        exact_key = _cache_key(norm, kb_id, tenant_id=tenant_id, model_name=effective_model)
        index_key = _index_key(kb_id, tenant_id=tenant_id)

        entry: Dict[str, bytes] = {
            "answer": answer.encode("utf-8"),
            "sources": json.dumps(sources).encode("utf-8"),
            "embedding": _embedding_to_bytes(query_embedding),
            "query_normalized": norm.encode("utf-8"),
            "kb_id": kb_id.encode("utf-8"),
            "model_version": effective_model.encode("utf-8"),
            "prompt_version": _PROMPT_VERSION.encode("utf-8"),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ").encode("utf-8"),
        }
        if tenant_id:
            entry["tenant_id"] = tenant_id.encode("utf-8")
        if doc_version:
            entry["doc_version"] = doc_version.encode("utf-8")

        pipe = r.pipeline(transaction=True)
        pipe.hset(exact_key, mapping=entry)
        pipe.expire(exact_key, settings.SEMANTIC_CACHE_TTL)
        pipe.sadd(index_key, exact_key)
        pipe.expire(index_key, settings.SEMANTIC_CACHE_TTL * 2)  # Index lives longer
        pipe.execute()

        logger.info("Cache WRITE for kb=%s query=%s", kb_id, norm[:60])
        return True

    except redis.RedisError as exc:
        logger.warning("Redis cache write failed: %s", exc)
        return False
    except Exception as exc:
        logger.warning("Unexpected cache write error: %s", exc)
        return False


def invalidate_kb_cache(kb_id: str, tenant_id: Optional[str] = None) -> int:
    """
    Delete ALL cached entries for a knowledge base.
    Call this when documents in the KB are added, updated, or deleted.

    Returns the number of entries deleted.
    """
    if not settings.SEMANTIC_CACHE_ENABLED:
        return 0
    try:
        r = _get_client()
        index_keys = [_index_key(kb_id, tenant_id=tenant_id)]
        if tenant_id is None and hasattr(r, "scan_iter"):
            try:
                for extra_idx in r.scan_iter(match=f"{_PREFIX}:index:*:{kb_id}"):
                    index_keys.append(extra_idx)
            except Exception:
                pass

        total_deleted = 0
        for index_key in index_keys:
            cached_keys = r.smembers(index_key)
            if not cached_keys:
                continue
            pipe = r.pipeline(transaction=False)
            for k in cached_keys:
                pipe.delete(k)
            pipe.delete(index_key)
            pipe.execute()
            total_deleted += len(cached_keys)

        if total_deleted:
            logger.info("Invalidated %d cache entries for kb=%s", total_deleted, kb_id)
        return total_deleted
    except redis.RedisError as exc:
        logger.warning("Cache invalidation failed for kb=%s: %s", kb_id, exc)
        return 0


def get_cache_stats() -> Dict[str, Any]:
    """Return cache hit/miss counters for monitoring."""
    try:
        r = _get_client()
        hits = int(r.get(_hits_key()) or 0)
        misses = int(r.get(_misses_key()) or 0)
        total = hits + misses
        return {
            "hits": hits,
            "misses": misses,
            "total": total,
            "hit_rate": round(hits / total, 4) if total > 0 else 0.0,
        }
    except redis.RedisError:
        return {"hits": 0, "misses": 0, "total": 0, "hit_rate": 0.0, "error": "redis unavailable"}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _deserialize_entry(
    data: Dict[bytes, bytes],
    hit_type: str,
    score: float = 1.0,
) -> Dict[str, Any]:
    """Deserialize a Redis hash into the standard response dict."""
    answer = data[b"answer"].decode("utf-8")
    sources_raw = data.get(b"sources", b"[]").decode("utf-8")
    try:
        sources = json.loads(sources_raw)
    except json.JSONDecodeError:
        sources = []
    kb_id = data.get(b"kb_id", b"").decode("utf-8")
    return {
        "answer": answer,
        "sources": sources,
        "query": data.get(b"query_normalized", b"").decode("utf-8"),
        "knowledge_base": kb_id,
        "cache_hit_type": hit_type,
        "cache_similarity_score": score,
    }
