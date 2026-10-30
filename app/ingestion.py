"""
Ingestion pipeline module.
Provides a high-level interface for ingesting documents into the vector store.
Can be used programmatically or via the CLI.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List

from app.embeddings import embed_texts
from app.parsers import parse_file
from app.vector_store import ensure_collection, upsert_chunks

logger = logging.getLogger(__name__)


def ingest_file(file_path: str) -> Dict[str, Any]:
    """
    Ingest a single file into the vector store.
    
    Parses the file, generates embeddings, and upserts into Qdrant.
    
    Args:
        file_path: Path to the file to ingest (.csv, .pdf, .docx, .txt, etc.).
        
    Returns:
        Summary dict with ingestion results.
    """
    logger.info(f"Starting ingestion: {file_path}")
    
    # Ensure collection exists
    ensure_collection()
    
    # Parse file into chunks
    chunks = parse_file(file_path)
    
    if not chunks:
        logger.warning(f"No chunks extracted from {file_path}")
        return {
            "file": file_path,
            "chunks": 0,
            "status": "empty",
        }
    
    # Generate embeddings for all chunk texts
    texts = [chunk["text"] for chunk in chunks]
    embeddings = embed_texts(texts)
    
    # Upsert into Qdrant
    count = upsert_chunks(chunks, embeddings)
    
    result = {
        "file": Path(file_path).name,
        "chunks": count,
        "status": "success",
    }
    logger.info(f"Ingestion complete: {result}")
    return result


def ingest_directory(dir_path: str) -> List[Dict[str, Any]]:
    """
    Ingest all supported files from a directory.
    
    Args:
        dir_path: Path to the directory containing files.
        
    Returns:
        List of ingestion result summaries.
    """
    supported_extensions = {".csv", ".pdf", ".docx", ".txt", ".md"}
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
    
    logger.info(f"Found {len(files)} supported files in {dir_path}")
    
    for file_path in sorted(files):
        try:
            result = ingest_file(str(file_path))
            results.append(result)
        except Exception as e:
            logger.error(f"Failed to ingest {file_path}: {e}")
            results.append({
                "file": file_path.name,
                "chunks": 0,
                "status": f"error: {str(e)}",
            })
    
    return results
