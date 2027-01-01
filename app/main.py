"""
FastAPI application factory and Uvicorn runner.

Auth model:
  - POST /auth/*          – registration, login, token refresh, logout
  - Authorization: Bearer  – all user-facing protected endpoints
  - X-Widget-Key           – POST /chat only (widget embeds)
  - X-API-Key              – legacy, accepted only for POST /chat during deprecation window

Multi-tenant isolation:
  - Every KB operation resolves ownership via get_owned_kb_or_404()
  - Qdrant collection names are never accepted from or returned to clients
  - GET /knowledge-bases filters by owner_id — never calls Qdrant global list
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from multiprocessing import util as mp_util
from typing import TYPE_CHECKING, Optional

from app.core.config import PROJECT_ROOT, settings

if TYPE_CHECKING:
    from fastapi import FastAPI

logger = logging.getLogger(__name__)

_app: Optional[FastAPI] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize schema and optional seed admin account on startup."""
    import app.db.crud as crud
    from app.db.models import User
    from app.db.session import Base, engine, ensure_schema_compatible, get_db

    logger.info("GlobalChatbot API starting…")
    try:
        Base.metadata.create_all(bind=engine)
        ensure_schema_compatible(engine)
    except Exception as exc:
        logger.warning("Base.metadata.create_all: %s", exc)

    db = next(get_db())
    try:
        user_count = db.query(User).count()
        if user_count == 0 and settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD:
            try:
                admin = crud.create_user(db, settings.ADMIN_EMAIL, settings.ADMIN_PASSWORD)
                logger.info("Seed admin account created: %s", admin.email)
                crud.write_audit(db, "REGISTER", user_id=admin.id, extra={"note": "seed admin"})
            except ValueError:
                pass  # already exists
    finally:
        db.close()

    # Warm up the embedding model in a background thread so startup is non-blocking
    def _warm_up_embeddings() -> None:
        try:
            from app.rag.embeddings import embed_text

            embed_text("warm up")
        except Exception as exc:
            logger.warning("Embedding warm-up failed: %s", exc)

    threading.Thread(
        target=_warm_up_embeddings,
        name="embedding-warmup",
        daemon=True,
    ).start()

    logger.info("Startup complete.")
    yield
    mp_util._run_finalizers(0)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    from fastapi import FastAPI, Request
    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded

    from app.api.dependencies import get_client_ip
    from app.api.middleware import configure_middleware
    from app.api.routes import api_router
    from app.api.routes.system import mount_static_assets
    from app.core.rate_limit import limiter

    async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
        logger.warning(
            "Rate limit exceeded on %s %s from %s (%s)",
            request.method,
            request.url.path,
            get_client_ip(request),
            exc.detail,
        )
        return _rate_limit_exceeded_handler(request, exc)

    application = FastAPI(
        title=settings.APP_TITLE,
        version=settings.APP_VERSION,
        description="Production-ready multi-tenant RAG Chatbot.",
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None if settings.is_production else "/api/redoc",
        openapi_url=None if settings.is_production else "/api/openapi.json",
        lifespan=lifespan,
    )
    application.state.limiter = limiter
    application.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

    configure_middleware(application)
    mount_static_assets(application)
    application.include_router(api_router)
    return application


def get_app() -> FastAPI:
    """Return the singleton FastAPI application, creating it on first access."""
    global _app
    if _app is None:
        _app = create_app()
    return _app


def __getattr__(name: str):
    """Lazily construct `app` so importing `app.main:main` does not load routes in the reloader parent."""
    if name == "app":
        return get_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main() -> None:
    """Start the FastAPI server with Uvicorn."""
    import uvicorn

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=not settings.is_production,
        reload_dirs=[str(PROJECT_ROOT / "app")] if not settings.is_production else None,
        log_level="info",
    )


if __name__ == "__main__":
    main()