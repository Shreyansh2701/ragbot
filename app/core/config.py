"""
Application configuration module.
Loads all settings from environment variables and .env file with sensible defaults.
"""

from __future__ import annotations

import os
import secrets
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv

# Resolve repository root (<root>/app/core/config.py -> parents[2])
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Find and load .env file from project root
env_path = PROJECT_ROOT / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path, override=False)
else:
    load_dotenv(override=False)


class Settings:
    """Global application settings loaded from environment variables."""

    # --- Groq LLM Configuration ---
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    GROQ_MAX_TOKENS: int = int(os.getenv("GROQ_MAX_TOKENS", "1024"))
    GROQ_TEMPERATURE: float = float(os.getenv("GROQ_TEMPERATURE", "0.0"))

    # --- Qdrant Configuration ---
    QDRANT_URL: str = os.getenv("QDRANT_URL", "http://localhost:6333")
    QDRANT_API_KEY: str = os.getenv("QDRANT_API_KEY", "")
    QDRANT_COLLECTION: str = os.getenv("QDRANT_COLLECTION", "company_docs")
    QDRANT_TIMEOUT: int = int(os.getenv("QDRANT_TIMEOUT", "60"))

    # --- Embedding Configuration ---
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    EMBEDDING_DIMENSION: int = int(os.getenv("EMBEDDING_DIMENSION", "384"))

    # --- Retrieval Configuration ---
    TOP_K: int = int(os.getenv("TOP_K", "10"))

    # --- CORS ---
    ALLOWED_ORIGINS: str = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:8000")

    # --- Server & Public URLs ---
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    FORCE_HTTPS: bool = os.getenv("FORCE_HTTPS", "false").lower() == "true"
    WIDGET_CDN_URL: str = os.getenv("WIDGET_CDN_URL", "")
    PUBLIC_API_URL: str = os.getenv("PUBLIC_API_URL", "")
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    PASSWORD_RESET_TTL_MINUTES: int = max(5, int(os.getenv("PASSWORD_RESET_TTL_MINUTES", "30")))

    # --- Outbound SMTP Email (password resets) ---
    SMTP_HOST: str = os.getenv("SMTP_HOST", "").strip()
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME: str = os.getenv("SMTP_USERNAME", "").strip()
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM_EMAIL: str = os.getenv("SMTP_FROM_EMAIL", "").strip()
    SMTP_FROM_NAME: str = os.getenv("SMTP_FROM_NAME", "GlobalChatbot").strip()
    SMTP_USE_TLS: bool = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
    SMTP_USE_SSL: bool = os.getenv("SMTP_USE_SSL", "false").lower() == "true"

    # --- App Metadata ---
    APP_TITLE: str = os.getenv("APP_TITLE", "GlobalChatbot")
    APP_VERSION: str = os.getenv("APP_VERSION", "2.0.0")

    # --- JWT ---
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "")
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
    REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))

    # --- Cookies ---
    # Set to False in development (HTTP), True in production (HTTPS)
    COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "false").lower() == "true"

    # --- Database ---
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./globalchatbot.db")

    # --- Seed Admin (created on first run if no users exist) ---
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")

    # --- Upload & Storage Safety Limits ---
    QUOTA_MAX_UPLOAD_MB: int = int(os.getenv("QUOTA_MAX_UPLOAD_MB", "100"))
    QUOTA_MAX_STORAGE_MB: int = int(os.getenv("QUOTA_MAX_STORAGE_MB", "500"))
    QUOTA_DEFAULT_MAX_DOCS_PER_KB: int = max(1, int(os.getenv("QUOTA_DEFAULT_MAX_DOCS_PER_KB", "3")))
    CHAT_TRACE_RETENTION_DAYS: int = max(1, int(os.getenv("CHAT_TRACE_RETENTION_DAYS", "90")))

    # --- File Storage (transient staging outside repo; purged immediately after indexing) ---
    UPLOAD_STORAGE_DIR: str = os.getenv(
        "UPLOAD_STORAGE_DIR",
        os.path.join(tempfile.gettempdir(), "ragbot_uploads"),
    )
    UPLOAD_STAGING_TTL_SECONDS: int = int(os.getenv("UPLOAD_STAGING_TTL_SECONDS", "3600"))

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() in {"prod", "production"}

    @property
    def effective_cookie_secure(self) -> bool:
        """Always enforce Secure cookies in production even if COOKIE_SECURE is unset."""
        return self.COOKIE_SECURE or self.is_production

    @property
    def https_redirect_enabled(self) -> bool:
        return self.is_production or self.FORCE_HTTPS

    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    def resolve_public_api_url(self, fallback_origin: str = "") -> str:
        raw = (self.PUBLIC_API_URL or fallback_origin or "").strip().rstrip("/")
        if self.is_production and raw.startswith("http://"):
            raw = "https://" + raw[len("http://"):]
        return raw

    def resolve_widget_cdn_url(self, fallback_origin: str = "") -> str:
        raw = (self.WIDGET_CDN_URL or self.PUBLIC_API_URL or fallback_origin or "").strip().rstrip("/")
        if self.is_production and raw.startswith("http://"):
            raw = "https://" + raw[len("http://"):]
        return raw

    # --- Rate Limiting (slowapi / limits format) ---
    RATE_LIMIT_AUTH: str = os.getenv("RATE_LIMIT_AUTH", "10/minute")
    RATE_LIMIT_API: str = os.getenv("RATE_LIMIT_API", "60/minute")

    # --- Semantic Cache (Redis) ---
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    REDIS_PASSWORD: str = os.getenv("REDIS_PASSWORD", "")
    SEMANTIC_CACHE_ENABLED: bool = os.getenv("SEMANTIC_CACHE_ENABLED", "false").lower() == "true"
    SEMANTIC_CACHE_TTL: int = int(os.getenv("SEMANTIC_CACHE_TTL", "3600"))
    SEMANTIC_CACHE_THRESHOLD: float = float(os.getenv("SEMANTIC_CACHE_THRESHOLD", "0.95"))
    SEMANTIC_CACHE_MAX_SCAN: int = int(os.getenv("SEMANTIC_CACHE_MAX_SCAN", "5000"))


# Singleton settings instance
settings = Settings()

# ---------------------------------------------------------------------------
# Startup validation
# ---------------------------------------------------------------------------

_ALLOWED_JWT_ALGORITHMS = {"HS256", "HS384", "HS512"}
_PLACEHOLDER_MARKERS = ("change-me", "your_", "example")


def validate_runtime_settings(cfg: Settings) -> list[str]:
    """Validate security-critical settings; returns fatal error messages."""
    errors: list[str] = []

    if cfg.JWT_ALGORITHM not in _ALLOWED_JWT_ALGORITHMS:
        errors.append(
            f"Unsupported JWT_ALGORITHM '{cfg.JWT_ALGORITHM}'. Allowed: {sorted(_ALLOWED_JWT_ALGORITHMS)}"
        )

    jwt_val = cfg.JWT_SECRET_KEY.strip()
    if not jwt_val:
        if cfg.is_production:
            errors.append("JWT_SECRET_KEY must be explicitly set in production.")
        else:
            # Auto-generate a random key so the server can start in dev mode,
            # but warn loudly — restarts will invalidate all tokens.
            cfg.JWT_SECRET_KEY = secrets.token_hex(32)
            print(
                "WARNING: JWT_SECRET_KEY is not set. A random key was generated for this "
                "process only — all tokens will be invalidated on restart. "
                "Set JWT_SECRET_KEY in your .env file for production.",
                file=sys.stderr,
            )
    elif len(jwt_val) < 32:
        errors.append("JWT_SECRET_KEY is too short (minimum 32 characters).")
    elif any(m in jwt_val.lower() for m in _PLACEHOLDER_MARKERS):
        errors.append("JWT_SECRET_KEY must not use a placeholder value.")

    if cfg.is_production:
        admin_pw = cfg.ADMIN_PASSWORD.strip()
        if admin_pw and any(m in admin_pw.lower() for m in _PLACEHOLDER_MARKERS):
            errors.append("ADMIN_PASSWORD must not use a placeholder value in production.")
        if "*" in cfg.allowed_origins_list():
            errors.append("ALLOWED_ORIGINS must not contain wildcard '*' in production.")

    return errors


_errors = validate_runtime_settings(settings)

if _errors:
    for err in _errors:
        print(f"FATAL: {err}", file=sys.stderr)
    sys.exit(1)
