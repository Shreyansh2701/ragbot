"""
Ingestion pipeline module.
Provides a high-level interface for ingesting documents into the vector store.
Supports user-specified knowledge base / collection names.
Can be used programmatically, via REST API, or via the CLI.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.embeddings import embed_texts
from app.parsers import parse_file
from app.vector_store import ensure_collection, upsert_chunks
from config import settings

logger = logging.getLogger(__name__)


def ingest_file(
    file_path: str,
    collection_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Ingest a single file into the vector store.
    
    Parses the file, generates embeddings, and upserts into the target Qdrant collection.
    
    Args:
        file_path: Path to the file to ingest (.csv, .pdf, .docx, .txt, etc.).
        collection_name: Optional target collection/knowledge base name.
        
    Returns:
        Summary dict with ingestion results including target collection.
    """
    target = ensure_collection(collection_name)
    logger.info(f"Starting ingestion into collection '{target}': {file_path}")
    
    # Parse file into chunks
    chunks = parse_file(file_path)
    
    if not chunks:
        logger.warning(f"No chunks extracted from {file_path}")
        return {
            "file": Path(file_path).name,
            "chunks": 0,
            "status": "empty",
            "collection": target,
        }
    
    # Generate embeddings for all chunk texts
    texts = [chunk["text"] for chunk in chunks]
    embeddings = embed_texts(texts)
    
    # Upsert into Qdrant target collection
    count = upsert_chunks(chunks, embeddings, collection_name=target)
    
    result = {
        "file": Path(file_path).name,
        "chunks": count,
        "status": "success",
        "collection": target,
    }
    logger.info(f"Ingestion complete: {result}")
    return result


def ingest_directory(
    dir_path: str,
    collection_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Ingest all supported files from a directory into the target collection.
    
    Args:
        dir_path: Path to the directory containing files.
        collection_name: Optional target collection/knowledge base name.
        
    Returns:
        List of ingestion result summaries.
    """
    supported_extensions = {".csv", ".pdf", ".docx", ".txt", ".md", ".json"}
    directory = Path(dir_path)
    
    if not directory.is_dir():
        raise ValueError(f"Not a valid directory: {dir_path}")
    
    results = []
    files = [
        f for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in supported_extensions
    ]
    
    if not files:
        logger.warning(f"No supported files found in {dir_path}")
        return results
    
    target = collection_name or settings.QDRANT_COLLECTION
    logger.info(f"Found {len(files)} supported files in {dir_path} for collection '{target}'")
    
    for file_path in sorted(files):
        try:
            result = ingest_file(str(file_path), collection_name=collection_name)
            results.append(result)
        except Exception as e:
            logger.error(f"Failed to ingest {file_path}: {e}")
            results.append({
                "file": file_path.name,
                "chunks": 0,
                "status": f"error: {str(e)}",
                "collection": target,
            })
    
    return results
