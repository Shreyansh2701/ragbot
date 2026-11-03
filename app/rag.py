"""
RAG (Retrieval-Augmented Generation) pipeline module.
Orchestrates embedding, retrieval, and LLM answer generation.
Supports user-specified knowledge base / collection querying.
"""

from __future__ import annotations
import logging
import re
from typing import Any, Dict, List, Optional
from groq import Groq
from config import settings
from app.embeddings import embed_text
from app.vector_store import search

logger = logging.getLogger(__name__)

# Singleton Groq client
_groq_client: Optional[Groq] = None


def get_groq_client() -> Groq:
    """Get or initialize the Groq client."""
    global _groq_client
    if _groq_client is None:
        _groq_client = Groq(api_key=settings.GROQ_API_KEY)
    return _groq_client


# System prompt that enforces grounded, clean answers without source citations
SYSTEM_PROMPT = """You are a helpful assistant that answers questions based ONLY on the provided context.

RULES:
1. Answer ONLY using information from the context provided below.
2. If the context does not contain enough information to answer the question, respond with:
   "I don't have enough information in my knowledge base to answer this question."
3. Provide clear answer to the user. Do NOT mention or include source citations, file names, document titles, or source bracket tags (such as [Source: ...] or 【Source...】) anywhere in your response.
4. Be concise, accurate, and professional.
5. Do NOT make up information or use external knowledge.
"""


def build_context_prompt(results: List[Dict[str, Any]]) -> str:
    """
    Build a formatted context string from search results.
    
    Args:
        results: List of search result dicts from vector_store.search().
        
    Returns:
        Formatted context string with source annotations.
    """
    context_parts = []
    for i, result in enumerate(results, 1):
        metadata = result.get("metadata", {})
        source = metadata.get("source_file", "unknown")
        
        # Build location string based on source type
        location_parts = []
        if "page" in metadata:
            location_parts.append(f"page {metadata['page']}")
        if "rows" in metadata:
            location_parts.append(f"rows {metadata['rows']}")
        if "chunk_index" in metadata:
            location_parts.append(f"chunk {metadata['chunk_index']}")
        
        location = ", ".join(location_parts) if location_parts else "N/A"
        
        context_parts.append(
            f"[Source {i}: {source} ({location})]\n{result['text']}\n"
        )
    
    return "\n".join(context_parts)


def chat(
    query: str,
    top_k: Optional[int] = None,
    source_filter: Optional[str] = None,
    collection_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Process a user query through the full RAG pipeline against a target knowledge base.
    
    Steps:
        1. Embed the query
        2. Retrieve top-k relevant chunks from the target Qdrant collection
        3. Build a grounded prompt with context
        4. Generate an answer via Groq LLM
        5. Return the answer with source citations and active knowledge base
    
    Args:
        query: The user's question.
        top_k: Number of chunks to retrieve (defaults to settings.TOP_K).
        source_filter: Optional filter by source file name.
        collection_name: Optional target knowledge base / collection name.
        
    Returns:
        Dict with keys: answer, sources, query, knowledge_base.
    """
    active_kb = collection_name or settings.QDRANT_COLLECTION
    logger.info(f"Processing query on knowledge base '{active_kb}': {query[:80]}...")
    
    # Step 1: Embed the query
    query_embedding = embed_text(query)
    
    # Step 2: Retrieve relevant chunks from the requested knowledge base
    results = search(
        query_embedding=query_embedding,
        top_k=top_k,
        source_filter=source_filter,
        collection_name=collection_name,
    )
    
    if not results:
        return {
            "answer": "I don't have enough information in my knowledge base to answer this question.",
            "sources": [],
            "query": query,
            "knowledge_base": active_kb,
        }
    
    # Step 3: Build context-augmented prompt
    context = build_context_prompt(results)
    user_message = f"Context:\n{context}\n\nQuestion: {query}"
    
    # Step 4: Generate answer via Groq
    client = get_groq_client()
    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        max_tokens=settings.GROQ_MAX_TOKENS,
        temperature=settings.GROQ_TEMPERATURE,
    )
    
    answer = response.choices[0].message.content or ""
    # Strip any stray bracketed source references if present
    answer = re.sub(r"[\[【]Source[^\]】]*[\]】]", "", answer).strip()
    # Clean up double spaces or dangling punctuation from stripped tags
    answer = re.sub(r"\s+", " ", answer).strip()
    
    # Step 5: Extract source citations
    sources = []
    for result in results:
        meta = result.get("metadata", {})
        sources.append({
            "file": meta.get("source_file", "unknown"),
            "type": meta.get("source_type", ""),
            "location": {k: v for k, v in meta.items() 
                        if k not in ("source_file", "source_type")},
            "relevance_score": round(result.get("score", 0), 4),
        })
    
    return {
        "answer": answer,
        "sources": sources,
        "query": query,
        "knowledge_base": active_kb,
    }
