"""
Ingestion pipeline module.
Provides a high-level interface for ingesting documents into the vector store.
Supports user-specified knowledge base / collection names.
Can be used programmatically, via REST API, or via the CLI.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.rag.embeddings import embed_texts
from app.rag.parsers import parse_file
from app.rag.vector_store import ensure_collection, upsert_chunks
from app.services.cache import invalidate_kb_cache

logger = logging.getLogger(__name__)

EMBED_BATCH_SIZE = 64
SUPPORTED_EXTENSIONS = {".csv", ".pdf", ".docx", ".txt", ".md", ".json"}


class IngestionError(ValueError):
    """
    Raised for problems whose message is safe to show to the end user
    (e.g. "PDF is password protected"). Any other exception is treated as
    internal and is never shown to the client.

    Subclasses ValueError so existing `except ValueError` code keeps working.
    """


def _embed_in_batches(texts: List[str], batch_size: int = EMBED_BATCH_SIZE) -> List[Any]:
    """Embed texts in batches to avoid memory / request-size / rate limits."""
    embeddings: List[Any] = []
    for i in range(0, len(texts), batch_size):
        embeddings.extend(embed_texts(texts[i : i + batch_size]))
    return embeddings


def ingest_file(
    file_path: str,
    collection_name: Optional[str] = None,
    source_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Ingest a single file into the vector store.

    Parses the file, generates embeddings, and upserts into the target Qdrant collection.

    Args:
        file_path: Path to the file to ingest (.csv, .pdf, .docx, .txt, etc.).
        collection_name: Optional target collection/knowledge base name.
        source_name: Optional display name stored as the chunk source
            (use the original filename when file_path is a temp file).

    Returns:
        Summary dict with ingestion results including target collection.
    """
    display_name = source_name or Path(file_path).name
    logger.info("Starting ingestion of '%s' into collection '%s'", display_name, collection_name)

    # Parse first, so a file that fails to parse never creates an empty collection
    chunks = parse_file(file_path)

    if not chunks:
        logger.warning("No chunks extracted from %s", display_name)
        return {
            "file": display_name,
            "chunks": 0,
            "status": "empty",
            "collection": collection_name or settings.QDRANT_COLLECTION,
        }

    # Label chunks with the real filename instead of the temp path.
    # NOTE: adjust the key/location to match the chunk structure parse_file returns.
    for chunk in chunks:
        chunk.setdefault("metadata", {})["source"] = display_name
        chunk["metadata"]["source_file"] = display_name

    target = ensure_collection(collection_name)

    # Generate embeddings for all chunk texts (batched)
    texts = [chunk["text"] for chunk in chunks]
    embeddings = _embed_in_batches(texts)

    # Upsert into Qdrant target collection
    count = upsert_chunks(chunks, embeddings, collection_name=target)

    if count > 0:
        invalidate_kb_cache(target)

    result = {
        "file": display_name,
        "chunks": count,
        "status": "success",
        "collection": target,
    }
    logger.info("Ingestion complete: %s", result)
    return result


def ingest_directory(
    dir_path: str,
    collection_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Ingest all supported files from a directory into the target collection.

    Intended for CLI / internal use only: error strings in the result are not
    sanitized, so don't return this directly from a public API endpoint.

    Args:
        dir_path: Path to the directory containing files.
        collection_name: Optional target collection/knowledge base name.

    Returns:
        List of ingestion result summaries.
    """
    directory = Path(dir_path)

    if not directory.is_dir():
        raise ValueError(f"Not a valid directory: {dir_path}")

    results: List[Dict[str, Any]] = []
    files = [
        f for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not files:
        logger.warning("No supported files found in %s", dir_path)
        return results

    target = collection_name or settings.QDRANT_COLLECTION
    logger.info("Found %d supported files in %s for collection '%s'", len(files), dir_path, target)

    for file_path in sorted(files):
        try:
            results.append(ingest_file(str(file_path), collection_name=collection_name))
        except Exception as e:
            logger.error("Failed to ingest %s: %s", file_path, e, exc_info=True)
            results.append({
                "file": file_path.name,
                "chunks": 0,
                "status": f"error: {e}",
                "collection": target,
            })

    return results