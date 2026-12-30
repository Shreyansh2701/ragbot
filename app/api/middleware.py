"""HTTP middleware and global exception handling."""

import logging
import os

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.dependencies import _ip_in_trusted
from app.core.config import settings

logger = logging.getLogger(__name__)

_LOCAL_DEV_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}
_WIDGET_PUBLIC_PATHS = ("/widget.js", "/widget/config", "/chat")


def _resolved_cors_origins() -> list[str]:
    origins = [o for o in settings.allowed_origins_list() if o != "*"]
    if not origins and not settings.is_production:
        origins = [
            "http://localhost:5173",
            "http://localhost:3000",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]
    return origins


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log all unhandled exceptions and return standard 500 response."""
    if isinstance(exc, HTTPException):
        if exc.status_code in (401, 403):
            logger.warning(
                "HTTP %d on %s %s: %s",
                exc.status_code,
                request.method,
                request.url.path,
                exc.detail,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None) or {},
        )
    logger.error(
        "Unhandled server exception on %s %s: %s",
        request.method,
        request.url.path,
        exc,
        exc_info=True,
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


async def add_security_headers(request: Request, call_next):
    """
    Enforce HTTPS redirection (in production / when FORCE_HTTPS=true) and security headers:
      - Strict-Transport-Security (HSTS) in production or HTTPS requests
      - X-Content-Type-Options: nosniff
      - Referrer-Policy: strict-origin-when-cross-origin
      - Permissions-Policy
      - X-Frame-Options: DENY (for admin / SPA / API routes)
      - Content-Security-Policy with frame-ancestors:
          * Admin, auth, SPA & API routes: frame-ancestors 'none' (prevents clickjacking)
          * Public widget routes: frame-ancestors * (permits embedding where intended)
    """
    peer_ip = request.client.host if request.client else ""
    raw_trusted = os.getenv("TRUSTED_PROXIES", "")
    trusted = [x.strip() for x in raw_trusted.split(",") if x.strip()]
    forwarded_proto = ""
    if trusted and peer_ip and _ip_in_trusted(peer_ip, trusted):
        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if settings.https_redirect_enabled and request.url.path != "/health":
        is_http_forwarded = forwarded_proto == "http"
        is_direct_http_nonlocal = (
            not forwarded_proto
            and request.url.scheme == "http"
            and (request.url.hostname or "") not in _LOCAL_DEV_HOSTS
        )
        if is_http_forwarded or is_direct_http_nonlocal:
            https_url = str(request.url.replace(scheme="https"))
            return RedirectResponse(url=https_url, status_code=308)

    path = request.url.path
    is_widget_public = any(path == p or path.startswith(p + "/") for p in _WIDGET_PUBLIC_PATHS)
    req_origin = request.headers.get("origin", "").strip()
    allowed_origins = set(_resolved_cors_origins())

    if (
        is_widget_public
        and request.method == "OPTIONS"
        and req_origin
        and req_origin not in allowed_origins
    ):
        req_headers = {
            h.strip().lower()
            for h in request.headers.get("access-control-request-headers", "").split(",")
            if h.strip()
        }
        if "authorization" not in req_headers and "cookie" not in req_headers:
            preflight = Response(status_code=204)
            preflight.headers["Access-Control-Allow-Origin"] = "*"
            preflight.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            preflight.headers["Access-Control-Allow-Headers"] = (
                "Content-Type, X-Widget-Key, X-API-Key"
            )
            preflight.headers["Access-Control-Max-Age"] = "600"
            return preflight

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = (
        "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)"
    )

    if settings.is_production or request.url.scheme == "https" or forwarded_proto == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    if is_widget_public:
        if (
            req_origin
            and req_origin not in allowed_origins
            and "authorization" not in request.headers
            and "cookie" not in request.headers
            and "Access-Control-Allow-Origin" not in response.headers
        ):
            response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "frame-ancestors *;"
        )
    else:
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "frame-ancestors 'none';"
        )
    return response


def configure_middleware(app: FastAPI) -> None:
    """Register exception handlers, CORS, and security headers middleware."""
    app.add_exception_handler(Exception, unhandled_exception_handler)

    if "*" in settings.allowed_origins_list():
        logger.warning(
            "Wildcard '*' in ALLOWED_ORIGINS is disallowed for security; ignoring '*'."
        )
    origins = _resolved_cors_origins()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Widget-Key", "X-API-Key", "Accept", "Origin"],
    )
    app.middleware("http")(add_security_headers)
