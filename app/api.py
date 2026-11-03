"""
FastAPI REST API module.
Exposes the chatbot as a REST API with authentication, CORS, file upload,
dynamic knowledge base selection, and serves the embeddable widget and hosted chat page.
"""

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Security, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.ingestion import ingest_file
from app.rag import chat
from app.vector_store import (
    delete_collection,
    ensure_collection,
    get_collection_info,
    list_collections,
)
from config import settings

logger = logging.getLogger(__name__)

# --- FastAPI App ---
app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description="Production-ready RAG Chatbot with REST API, dynamic user-chosen knowledge bases, and embeddable widget.",
)

# --- CORS Configuration ---
origins = [
    origin.strip()
    for origin in settings.ALLOWED_ORIGINS.split(",")
    if origin.strip()
]

# If "*" is present, allow all origins.
# NOTE: allow_credentials=True is incompatible with allow_origins=["*"] per the
# CORS spec (browsers reject such responses). When all origins are permitted we
# drop credentials support so the header combination is valid.
allow_all = "*" in origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all else origins,
    allow_credentials=not allow_all,  # credentials require an explicit origin list
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- API Key Authentication ---
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(
    header_key: Optional[str] = Security(api_key_header),
) -> str:
    """
    Validate the API key from the X-API-Key request header.

    The query-parameter fallback (?api_key=) has been intentionally removed:
    query parameters are recorded in server access logs, browser history, and
    HTTP Referer headers, all of which would leak the secret.

    Raises:
        HTTPException: If the key is missing or invalid.
    """
    if not header_key or header_key != settings.API_KEY:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key. Provide the key in the 'X-API-Key' header.",
        )
    return header_key


# --- Request/Response Models ---
class ChatRequest(BaseModel):
    """Request body for the /chat endpoint."""
    query: str = Field(..., min_length=1, max_length=2000, description="User question")
    top_k: Optional[int] = Field(None, ge=1, le=20, description="Number of results to retrieve")
    source_filter: Optional[str] = Field(None, description="Filter by source file name")
    knowledge_base: Optional[str] = Field(None, description="Target knowledge base / collection name")
    collection: Optional[str] = Field(None, description="Alias for knowledge_base")

    @property
    def target_knowledge_base(self) -> Optional[str]:
        return self.knowledge_base or self.collection


class SourceInfo(BaseModel):
    """Source citation information."""
    file: str
    type: str
    location: Dict[str, Any]
    relevance_score: float


class ChatResponse(BaseModel):
    """Response body for the /chat endpoint."""
    answer: str
    sources: List[SourceInfo]
    query: str
    knowledge_base: Optional[str] = None


class IngestionResponse(BaseModel):
    """Response body for file upload/ingestion."""
    file: str
    chunks: int
    status: str
    knowledge_base: Optional[str] = None


class KnowledgeBaseInfo(BaseModel):
    """Information about a knowledge base collection."""
    name: str
    points_count: int = 0


class CreateKnowledgeBaseRequest(BaseModel):
    """Request body to create a new knowledge base collection."""
    name: str = Field(..., min_length=1, max_length=64, description="Knowledge base name")


class HealthResponse(BaseModel):
    """Response body for health check."""
    status: str
    version: str
    collection: Dict[str, Any]


# --- Startup Event ---
@app.on_event("startup")
async def startup_event():
    """Initialize the default vector store collection on application startup."""
    logger.info("Starting GlobalChatbot API...")
    try:
        ensure_collection()
        logger.info("Default vector store collection initialized.")
    except Exception as e:
        logger.warning(f"Could not connect to vector store at startup (will retry on requests): {e}")


# --- API Endpoints ---
@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint — returns app status and collection info."""
    collection = get_collection_info()
    return HealthResponse(
        status="healthy",
        version=settings.APP_VERSION,
        collection=collection,
    )


@app.post("/chat", response_model=ChatResponse, tags=["Chat"])
async def chat_endpoint(
    request: ChatRequest,
    _api_key: str = Depends(verify_api_key),
):
    """
    Main chat endpoint — send a query and get a grounded answer from the user-selected knowledge base.
    
    Requires API key authentication via the X-API-Key header or query parameter.
    """
    try:
        result = chat(
            query=request.query,
            top_k=request.top_k,
            source_filter=request.source_filter,
            collection_name=request.target_knowledge_base,
        )
        return ChatResponse(**result)
    except Exception as e:
        logger.error(f"Chat error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Chat processing error: {str(e)}")


@app.post("/upload", response_model=IngestionResponse, tags=["Ingestion"])
async def upload_file(
    file: UploadFile = File(...),
    knowledge_base: Optional[str] = Form(None),
    collection: Optional[str] = Form(None),
    _api_key: str = Depends(verify_api_key),
):
    """
    Upload and ingest a knowledge base file into the target knowledge base decided by the user.
    
    Supported formats: .csv, .pdf, .docx, .txt, .md
    Requires API key authentication.
    """
    suffix = Path(file.filename).suffix.lower()
    allowed_extensions = {".csv", ".pdf", ".docx", ".txt", ".md"}
    if suffix not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format: '{suffix}'. Allowed: {', '.join(allowed_extensions)}",
        )
    
    target_kb = knowledge_base or collection
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
        
        result = ingest_file(tmp_path, collection_name=target_kb)
        result["file"] = file.filename
        result["knowledge_base"] = result.get("collection", target_kb or settings.QDRANT_COLLECTION)
        return IngestionResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Upload error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Ingestion error: {str(e)}")
    finally:
        if tmp_path and Path(tmp_path).exists():
            Path(tmp_path).unlink(missing_ok=True)


@app.get("/knowledge-bases", response_model=List[KnowledgeBaseInfo], tags=["Knowledge Base"])
@app.get("/collections", response_model=List[KnowledgeBaseInfo], tags=["Knowledge Base"])
async def list_available_knowledge_bases(_api_key: str = Depends(verify_api_key)):
    """List all available knowledge bases / collections in the vector store."""
    try:
        return list_collections()
    except Exception as e:
        logger.error(f"Error listing knowledge bases: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error listing knowledge bases: {str(e)}")


@app.post("/knowledge-bases", tags=["Knowledge Base"])
@app.post("/collections", tags=["Knowledge Base"])
async def create_knowledge_base_endpoint(
    request: CreateKnowledgeBaseRequest,
    _api_key: str = Depends(verify_api_key),
):
    """Create a new knowledge base collection."""
    try:
        kb_name = ensure_collection(request.name)
        return {"status": "created", "knowledge_base": kb_name}
    except Exception as e:
        logger.error(f"Error creating knowledge base: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error creating knowledge base: {str(e)}")


@app.delete("/knowledge-bases/{name}", tags=["Knowledge Base"])
@app.delete("/collections/{name}", tags=["Knowledge Base"])
async def delete_knowledge_base_endpoint(
    name: str,
    _api_key: str = Depends(verify_api_key),
):
    """Delete a knowledge base collection."""
    try:
        success = delete_collection(name)
        if not success:
            raise HTTPException(status_code=400, detail=f"Could not delete knowledge base '{name}'")
        return {"status": "deleted", "knowledge_base": name}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting knowledge base: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error deleting knowledge base: {str(e)}")


# --- Static Files & Widget ---
static_dir = Path(__file__).parent.parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/widget.js", tags=["Widget"])
async def serve_widget():
    """Serve the embeddable chat widget JavaScript."""
    widget_path = static_dir / "widget.js"
    if not widget_path.exists():
        raise HTTPException(status_code=404, detail="Widget not found")
    return FileResponse(str(widget_path), media_type="application/javascript")


@app.get("/chat-page", response_class=HTMLResponse, tags=["Widget"])
async def chat_page():
    """Serve the hosted, shareable chat page (iframe-friendly) with KB selector and file upload."""
    chat_html = static_dir / "chat.html"
    if not chat_html.exists():
        raise HTTPException(status_code=404, detail="Chat page not found")
    return HTMLResponse(content=chat_html.read_text(encoding="utf-8"))


@app.get("/demo", response_class=HTMLResponse, tags=["Widget"])
async def demo_page():
    """Serve the interactive HTML demo website with widget embedded."""
    demo_html = Path(__file__).parent.parent / "examples" / "html_integration.html"
    if not demo_html.exists():
        raise HTTPException(status_code=404, detail="Demo page not found")
    return HTMLResponse(content=demo_html.read_text(encoding="utf-8"))


@app.get("/admin", response_class=HTMLResponse, tags=["Admin"])
async def admin_page():
    """
    Serve the Admin Panel for managing knowledge bases.

    Provides a full UI for:
      - Listing all knowledge bases
      - Creating / deleting collections
      - Uploading documents into any knowledge base
      - Viewing ingestion logs and file counts
      - Copying ready-made API integration snippets (cURL, Python, JS, Widget)
    """
    admin_html = static_dir / "admin.html"
    if not admin_html.exists():
        raise HTTPException(status_code=404, detail="Admin panel not found")
    return HTMLResponse(content=admin_html.read_text(encoding="utf-8"))
