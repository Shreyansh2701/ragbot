"""
Super Admin HTTP security middleware:
- Strict CORS (never wildcard with credentials)
- CSP (frame-ancestors 'none', no unsafe-inline script-src)
- X-Frame-Options: DENY, X-Content-Type-Options: nosniff, HSTS, Referrer-Policy
- Per-request request_id assignment
- Safe unhandled exception handler (no stack trace leaks)
"""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from admin.backend.config import admin_settings

logger = logging.getLogger(__name__)

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}


async def admin_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, HTTPException):
        headers = getattr(exc, "headers", None) or {}
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=headers)
    logger.error("Unhandled admin exception on %s %s: %s", request.method, request.url.path, exc, exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "Internal admin server error."})


async def admin_security_headers(request: Request, call_next):
    request.state.request_id = f"adm_{uuid.uuid4().hex[:12]}"

    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if admin_settings.https_redirect_enabled and request.url.path != "/admin/health":
        is_http_fwd = forwarded_proto == "http"
        is_direct_http = (
            not forwarded_proto
            and request.url.scheme == "http"
            and (request.url.hostname or "") not in _LOCAL_HOSTS
        )
        if is_http_fwd or is_direct_http:
            return RedirectResponse(url=str(request.url.replace(scheme="https")), status_code=308)

    response = await call_next(request)
    response.headers["X-Request-Id"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=(), payment=(), usb=(), microphone=()"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/admin") else "no-cache"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none';"
    )
    if admin_settings.is_production or request.url.scheme == "https" or forwarded_proto == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def configure_admin_middleware(app: FastAPI) -> None:
    app.add_exception_handler(Exception, admin_exception_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=admin_settings.allowed_origins_list(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"],
    )
    app.middleware("http")(admin_security_headers)
