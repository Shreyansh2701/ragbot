"""System, health, SPA shell, and widget static routes."""

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.dependencies import require_workspace_role
from app.core.config import PROJECT_ROOT, settings
from app.core.security import get_current_user
from app.db.models import User
from app.schemas import HealthResponse
from app.services.cache import get_cache_stats

router = APIRouter()

_FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
_STATIC_DIR = PROJECT_ROOT / "static"


@router.get("/cache/stats", tags=["System"])
async def cache_stats(current_user: User = Depends(get_current_user)):
    """Return semantic cache hit/miss counters (workspace owner/admin only)."""
    require_workspace_role(current_user, {"owner", "admin"})
    return get_cache_stats()


@router.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    """
    Public health check. Returns only status and version.
    Does NOT expose collection names or counts to unauthenticated callers.
    """
    return HealthResponse(status="healthy", version=settings.APP_VERSION)


if _FRONTEND_DIST.exists():

    @router.get("/app/{full_path:path}", response_class=HTMLResponse, include_in_schema=False)
    @router.get("/app", response_class=HTMLResponse, include_in_schema=False)
    async def serve_spa(full_path: str = ""):
        """Serve the React SPA shell for all /app/* routes."""
        index = _FRONTEND_DIST / "index.html"
        if not index.exists():
            raise HTTPException(status_code=503, detail="Frontend not built.")
        return HTMLResponse(content=index.read_text(encoding="utf-8"))

    @router.get("/", include_in_schema=False)
    async def root_redirect():
        return RedirectResponse(url="/app/admin")

    @router.get("/admin", include_in_schema=False)
    async def admin_redirect():
        return RedirectResponse(url="/app/admin")

    @router.get("/chat-page", include_in_schema=False)
    async def chat_page_redirect():
        return RedirectResponse(url="/app/chat")


if _STATIC_DIR.exists():

    @router.get("/widget.js", tags=["Widget"], include_in_schema=False)
    async def serve_widget():
        wp = _STATIC_DIR / "widget.js"
        if not wp.exists():
            raise HTTPException(status_code=404, detail="Widget not found.")
        return FileResponse(
            str(wp),
            media_type="application/javascript",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )


def mount_static_assets(app: FastAPI) -> None:
    """Mount built frontend asset directories if the frontend bundle exists."""
    assets_dir = _FRONTEND_DIST / "assets"
    if _FRONTEND_DIST.exists() and assets_dir.exists():
        app.mount("/app/assets", StaticFiles(directory=str(assets_dir)), name="app_assets")
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
