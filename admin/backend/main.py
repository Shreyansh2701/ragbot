"""
Standalone FastAPI server for the GlobalChatbot Super Admin Panel.
Runs independently from the customer-facing API (default port 8002).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from admin.backend.config import ADMIN_ROOT, admin_settings

logger = logging.getLogger(__name__)

_ADMIN_DIST = ADMIN_ROOT / "frontend" / "dist"
_admin_app: Optional[FastAPI] = None


def create_admin_app() -> FastAPI:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
    from admin.backend.database import AdminSessionLocal, admin_engine, ensure_admin_schema
    from admin.backend.middleware import configure_admin_middleware
    from admin.backend.routes import admin_api_router
    from admin.backend.seed import seed_baseline_data

    @asynccontextmanager
    async def admin_lifespan(app: FastAPI):
        logger.info("GlobalChatbot Super Admin API starting on %s:%s", admin_settings.HOST, admin_settings.PORT)
        ensure_admin_schema(admin_engine)
        with AdminSessionLocal() as db:
            seed_baseline_data(db)
        yield
        logger.info("GlobalChatbot Super Admin API shutting down.")

    limiter = Limiter(key_func=get_remote_address)

    application = FastAPI(
        title=admin_settings.APP_TITLE,
        version=admin_settings.APP_VERSION,
        description="Isolated platform-owner Super Admin API for GlobalChatbot.",
        docs_url=None if admin_settings.is_production else "/admin/docs",
        redoc_url=None if admin_settings.is_production else "/admin/redoc",
        openapi_url=None if admin_settings.is_production else "/admin/openapi.json",
        lifespan=admin_lifespan,
    )
    application.state.limiter = limiter
    application.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    configure_admin_middleware(application)
    application.include_router(admin_api_router)

    if _ADMIN_DIST.exists():
        assets_dir = _ADMIN_DIST / "assets"
        if assets_dir.exists():
            application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="admin_assets")

        @application.get("/{full_path:path}", response_class=HTMLResponse, include_in_schema=False)
        async def serve_admin_spa(request: Request, full_path: str = ""):
            if full_path.startswith("admin/"):
                raise HTTPException(status_code=404, detail="Admin API endpoint not found.")
            index_file = _ADMIN_DIST / "index.html"
            if not index_file.exists():
                raise HTTPException(status_code=503, detail="Super Admin frontend not built.")
            return HTMLResponse(content=index_file.read_text(encoding="utf-8"))

    return application


def get_admin_app() -> FastAPI:
    global _admin_app
    if _admin_app is None:
        _admin_app = create_admin_app()
    return _admin_app


def __getattr__(name: str):
    if name == "app":
        return get_admin_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main() -> None:
    import argparse
    import socket
    import sys
    import uvicorn

    parser = argparse.ArgumentParser(description="Run GlobalChatbot Super Admin API server.")
    parser.add_argument("--host", default=admin_settings.HOST, help="Bind host")
    parser.add_argument("--port", type=int, default=admin_settings.PORT, help="Bind port")
    parser.add_argument("--no-reload", action="store_true", help="Disable auto-reloader")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    try:
        addr_info = socket.getaddrinfo(args.host, args.port, type=socket.SOCK_STREAM)
        family, socktype, proto, _, sockaddr = addr_info[0]
        with socket.socket(family, socktype, proto) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(sockaddr)
    except OSError as exc:
        print(
            f"ERROR: Cannot bind {args.host}:{args.port} ({exc}). "
            f"Run with --port <free_port> or set ADMIN_PORT=<free_port>.",
            file=sys.stderr,
        )
        sys.exit(1)

    use_reload = (not admin_settings.is_production) and (not args.no_reload)
    uvicorn.run(
        "admin.backend.main:app",
        host=args.host,
        port=args.port,
        reload=use_reload,
        reload_dirs=[str(ADMIN_ROOT / "backend")] if use_reload else None,
        log_level="info",
    )


if __name__ == "__main__":
    main()
