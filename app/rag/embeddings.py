"""
Embedding service module.
Provides a singleton SentenceTransformer model for generating text embeddings.
Gracefully handles both online and air-gapped/offline environments.
"""

from __future__ import annotations
import logging
from typing import TYPE_CHECKING, List, Optional
from app.core.config import settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# Singleton model instance — loaded lazily
_model: Optional[SentenceTransformer] = None


def get_model() -> SentenceTransformer:
    """
    Get or lazily initialize the SentenceTransformer embedding model.
    Falls back to local_files_only if network is unavailable.
    
    Returns:
        SentenceTransformer: The loaded embedding model.
    """
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        logger.info(f"Loading embedding model: {settings.EMBEDDING_MODEL}")
        try:
            # First attempt standard load
            _model = SentenceTransformer(settings.EMBEDDING_MODEL)
        except Exception as e:
            logger.info(f"Online model fetch not available ({e}). Loading from local cache...")
            _model = SentenceTransformer(settings.EMBEDDING_MODEL, local_files_only=True)
        logger.info("Embedding model loaded successfully.")
    return _model


def embed_text(text: str) -> List[float]:
    """
    Generate an embedding vector for a single text string.
    
    Args:
        text: The input text to embed.
        
    Returns:
        A list of floats representing the embedding vector.
    """
    model = get_model()
    embedding = model.encode(text)
    return embedding.tolist()


def embed_texts(texts: List[str]) -> List[List[float]]:
    """
    Generate embedding vectors for a batch of text strings.
    
    Args:
        texts: List of input texts to embed.
        
    Returns:
        A list of embedding vectors (each a list of floats).
    """
    model = get_model()
    embeddings = model.encode(texts, show_progress_bar=False)
    return [e.tolist() for e in embeddings]
