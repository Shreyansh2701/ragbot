"""
Embedding service module.
Provides a thread-safe singleton SentenceTransformer model for generating text embeddings.
Prefers local cache to avoid network checks on startup, falling back to online fetch if needed.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, List, Optional

from app.core.config import settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# Singleton model instance — loaded lazily with double-checked locking
_model: Optional[SentenceTransformer] = None
_model_lock = threading.Lock()


def get_model() -> SentenceTransformer:
    """
    Get or lazily initialize the SentenceTransformer embedding model.
    Checks local cache first to avoid Hugging Face Hub network round-trips;
    falls back to downloading if not cached yet.
    """
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer

                logger.info("Loading embedding model: %s", settings.EMBEDDING_MODEL)
                try:
                    _model = SentenceTransformer(settings.EMBEDDING_MODEL, local_files_only=True)
                except Exception as e:
                    logger.info("Local model cache miss (%s). Fetching from Hugging Face Hub...", e)
                    _model = SentenceTransformer(settings.EMBEDDING_MODEL)
                logger.info("Embedding model loaded successfully.")
    return _model


def embed_text(text: str) -> List[float]:
    """Generate an embedding vector for a single text string."""
    model = get_model()
    embedding = model.encode(text)
    return embedding.tolist()


def embed_texts(texts: List[str]) -> List[List[float]]:
    """Generate embedding vectors for a batch of text strings."""
    model = get_model()
    embeddings = model.encode(texts, show_progress_bar=False)
    return [e.tolist() for e in embeddings]
