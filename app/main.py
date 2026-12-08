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

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

import app.db.crud as crud
from app.api.middleware import configure_middleware
from app.api.routes import api_router
from app.api.routes.system import mount_static_assets
from app.core.config import settings
from app.core.rate_limit import limiter
from app.db.models import User
from app.db.session import Base, engine, get_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize schema and optional seed admin account on startup."""
    logger.info("GlobalChatbot API starting…")
    try:
        Base.metadata.create_all(bind=engine)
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

    logger.info("Startup complete.")
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    application = FastAPI(
        title=settings.APP_TITLE,
        version=settings.APP_VERSION,
        description="Production-ready multi-tenant RAG Chatbot.",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    application.state.limiter = limiter
    application.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    configure_middleware(application)
    mount_static_assets(application)
    application.include_router(api_router)
    return application


app = create_app()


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
        reload=True,
        log_level="info",
    )


if __name__ == "__main__":
    main()
