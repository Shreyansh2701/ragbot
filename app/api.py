"""
FastAPI REST API module.
Exposes the chatbot as a REST API with authentication, CORS, file upload,
and serves the embeddable widget and hosted chat page.
"""

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Security, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.ingestion import ingest_file
from app.rag import chat
from app.vector_store import ensure_collection, get_collection_info
from config import settings

logger = logging.getLogger(__name__)

# --- FastAPI App ---
app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description="Production-ready RAG Chatbot with REST API and embeddable widget.",
)

# --- CORS Configuration ---
origins = [
    origin.strip()
    for origin in settings.ALLOWED_ORIGINS.split(",")
    if origin.strip()
]

# If "*" is present, allow all
allow_all = "*" in origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all else origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- API Key Authentication ---
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(
    header_key: Optional[str] = Security(api_key_header),
    query_key: Optional[str] = Query(None, alias="api_key"),
) -> str:
    """
    Validate the API key from either the X-API-Key header or api_key query param.
    
    Raises:
        HTTPException: If the key is missing or invalid.
    """
    key = header_key or query_key
    # If no custom API_KEY configured or user passed correct key
    if not key or key != settings.API_KEY:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key. Include 'X-API-Key' header or '?api_key=' parameter.",
        )
    return key


# --- Request/Response Models ---
class ChatRequest(BaseModel):
    """Request body for the /chat endpoint."""
    query: str = Field(..., min_length=1, max_length=2000, description="User question")
    top_k: Optional[int] = Field(None, ge=1, le=20, description="Number of results to retrieve")
    source_filter: Optional[str] = Field(None, description="Filter by source file name")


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


class IngestionResponse(BaseModel):
    """Response body for file upload/ingestion."""
    file: str
    chunks: int
    status: str


class HealthResponse(BaseModel):
    """Response body for health check."""
    status: str
    version: str
    collection: Dict[str, Any]


# --- Startup Event ---
@app.on_event("startup")
async def startup_event():
    """Initialize the vector store collection on application startup."""
    logger.info("Starting GlobalChatbot API...")
    try:
        ensure_collection()
        logger.info("Vector store initialized.")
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
    Main chat endpoint — send a query and get a grounded answer.
    
    Requires API key authentication via the X-API-Key header.
    """
    try:
        result = chat(
            query=request.query,
            top_k=request.top_k,
            source_filter=request.source_filter,
        )
        return ChatResponse(**result)
    except Exception as e:
        logger.error(f"Chat error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Chat processing error: {str(e)}")


@app.post("/upload", response_model=IngestionResponse, tags=["Ingestion"])
async def upload_file(
    file: UploadFile = File(...),
    _api_key: str = Depends(verify_api_key),
):
    """
    Upload and ingest a knowledge base file.
    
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
    
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
        
        result = ingest_file(tmp_path)
        result["file"] = file.filename
        return IngestionResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Upload error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Ingestion error: {str(e)}")
    finally:
        if tmp_path and Path(tmp_path).exists():
            Path(tmp_path).unlink(missing_ok=True)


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
    """Serve the hosted, shareable chat page (iframe-friendly)."""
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

