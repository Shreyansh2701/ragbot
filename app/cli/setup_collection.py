#!/usr/bin/env python3
"""
Collection setup script.
Creates the Qdrant collection with configurable parameters.

Usage:
    python setup_collection.py
    python setup_collection.py --collection my_docs --dimension 384
"""

from __future__ import annotations
import argparse
import logging
from typing import Optional
from app.core.config import settings
from app.rag.vector_store import get_client
from qdrant_client.models import VectorParams, Distance

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def setup_collection(
    collection_name: Optional[str] = None,
    dimension: Optional[int] = None,
    recreate: bool = False,
) -> None:
    """
    Create a Qdrant collection with the specified configuration.
    
    Args:
        collection_name: Name for the collection (defaults to settings).
        dimension: Embedding vector dimension (defaults to settings).
        recreate: If True, delete and recreate the collection.
    """
    name = collection_name or settings.QDRANT_COLLECTION
    dim = dimension or settings.EMBEDDING_DIMENSION
    
    client = get_client()
    existing = [c.name for c in client.get_collections().collections]
    
    if name in existing:
        if recreate:
            logger.info(f"Deleting existing collection: {name}")
            client.delete_collection(name)
        else:
            info = client.get_collection(name)
            logger.info(
                f"Collection '{name}' already exists with "
                f"{getattr(info, 'points_count', 0)} points. Use --recreate to reset."
            )
            return
    
    logger.info(f"Creating collection '{name}' with dimension={dim}, distance=COSINE")
    client.create_collection(
        collection_name=name,
        vectors_config=VectorParams(
            size=dim,
            distance=Distance.COSINE,
        ),
    )
    logger.info(f"Collection '{name}' created successfully! ✅")


def main():
    parser = argparse.ArgumentParser(description="Setup Qdrant collection")
    parser.add_argument(
        "--collection", default=None, help="Collection name (default from .env)"
    )
    parser.add_argument(
        "--dimension", type=int, default=None, help="Vector dimension (default: 384)"
    )
    parser.add_argument(
        "--recreate", action="store_true", help="Delete and recreate the collection"
    )
    args = parser.parse_args()
    
    setup_collection(
        collection_name=args.collection,
        dimension=args.dimension,
        recreate=args.recreate,
    )


if __name__ == "__main__":
    main()
