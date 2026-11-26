"""
Application configuration module.
Loads all settings from environment variables and .env file with sensible defaults.
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv

# Find and load .env file from project root or parent
env_path = Path(__file__).resolve().parent / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path, override=True)
else:
    load_dotenv(override=True)

_DEFAULT_SENTINEL = "globalchatbot-default-key-change-me"


class Settings:
    """Global application settings loaded from environment variables."""

    # --- Groq LLM Configuration ---
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    GROQ_MAX_TOKENS: int = int(os.getenv("GROQ_MAX_TOKENS", "1024"))
    GROQ_TEMPERATURE: float = float(os.getenv("GROQ_TEMPERATURE", "0.2"))

    # --- Qdrant Configuration ---
    QDRANT_URL: str = os.getenv("QDRANT_URL", "http://localhost:6333")
    QDRANT_API_KEY: str = os.getenv("QDRANT_API_KEY", "")
    QDRANT_COLLECTION: str = os.getenv("QDRANT_COLLECTION", "company_docs")

    # --- Embedding Configuration ---
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    EMBEDDING_DIMENSION: int = int(os.getenv("EMBEDDING_DIMENSION", "384"))

    # --- Retrieval Configuration ---
    TOP_K: int = int(os.getenv("TOP_K", "10"))

    # --- CORS ---
    ALLOWED_ORIGINS: str = os.getenv("ALLOWED_ORIGINS", "*")

    # --- Server ---
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))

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

    # --- Per-user Quotas ---
    QUOTA_MAX_KBS: int = int(os.getenv("QUOTA_MAX_KBS", "10"))
    QUOTA_MAX_UPLOAD_MB: int = int(os.getenv("QUOTA_MAX_UPLOAD_MB", "100"))

    # --- Rate Limiting (slowapi / limits format) ---
    RATE_LIMIT_AUTH: str = os.getenv("RATE_LIMIT_AUTH", "10/minute")
    RATE_LIMIT_API: str = os.getenv("RATE_LIMIT_API", "60/minute")

    # --- Logging Configuration ---
    LOG_DIR: str = os.getenv("LOG_DIR", "logs")
    ERROR_LOG_FILE: str = os.getenv("ERROR_LOG_FILE", "logs/error.log")
    APP_LOG_FILE: str = os.getenv("APP_LOG_FILE", "logs/app.log")
    LOG_MAX_BYTES: int = int(os.getenv("LOG_MAX_BYTES", str(10 * 1024 * 1024)))  # 10 MB
    LOG_BACKUP_COUNT: int = int(os.getenv("LOG_BACKUP_COUNT", "5"))

    # --- Semantic Cache (Redis) ---
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    REDIS_PASSWORD: str = os.getenv("REDIS_PASSWORD", "")
    SEMANTIC_CACHE_ENABLED: bool = os.getenv("SEMANTIC_CACHE_ENABLED", "false").lower() == "true"
    SEMANTIC_CACHE_TTL: int = int(os.getenv("SEMANTIC_CACHE_TTL", "3600"))
    SEMANTIC_CACHE_THRESHOLD: float = float(os.getenv("SEMANTIC_CACHE_THRESHOLD", "0.95"))
    SEMANTIC_CACHE_MAX_SCAN: int = int(os.getenv("SEMANTIC_CACHE_MAX_SCAN", "5000"))

    # --- Legacy API key (deprecated, accepted only for widget widget-key chat calls) ---
    # Remove after deprecation window expires.
    API_KEY: str = os.getenv("API_KEY", _DEFAULT_SENTINEL)


# Singleton settings instance
settings = Settings()

# ---------------------------------------------------------------------------
# Startup validation
# ---------------------------------------------------------------------------

_errors: list[str] = []

# JWT secret must be explicitly set and sufficiently strong
_jwt = settings.JWT_SECRET_KEY.strip()
if not _jwt:
    # Auto-generate a random key so the server can start in dev mode,
    # but warn loudly — restarts will invalidate all tokens.
    settings.JWT_SECRET_KEY = secrets.token_hex(32)
    print(
        "WARNING: JWT_SECRET_KEY is not set. A random key was generated for this "
        "process only — all tokens will be invalidated on restart. "
        "Set JWT_SECRET_KEY in your .env file for production.",
        file=sys.stderr,
    )
elif len(_jwt) < 32:
    _errors.append("JWT_SECRET_KEY is too short (minimum 32 characters).")

if _errors:
    for err in _errors:
        print(f"FATAL: {err}", file=sys.stderr)
    sys.exit(1)
