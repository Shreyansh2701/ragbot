"""
Super Admin configuration module.
Strictly isolated from customer JWT secrets and customer auth defaults.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv

ADMIN_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ADMIN_ROOT.parent

# Ensure repository root is importable for shared ORM models & vector/cache clients
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Load root .env (without overriding already-set env) for DATABASE_URL / QDRANT / REDIS,
# then load admin/.env for admin-specific overrides.
_root_env = REPO_ROOT / ".env"
if _root_env.exists():
    load_dotenv(dotenv_path=_root_env, override=False)

_admin_env = ADMIN_ROOT / ".env"
if _admin_env.exists():
    load_dotenv(dotenv_path=_admin_env, override=False)


_ALLOWED_JWT_ALGORITHMS = {"HS256", "HS384", "HS512"}
_PLACEHOLDER_MARKERS = ("change-me", "your_", "example")


class AdminSettings:
    """Configuration for the isolated Super Admin application."""

    APP_TITLE: str = os.getenv("ADMIN_APP_TITLE", "GlobalChatbot Super Admin")
    APP_VERSION: str = os.getenv("ADMIN_APP_VERSION", "1.0.0")

    HOST: str = os.getenv("ADMIN_HOST", "0.0.0.0")
    PORT: int = int(os.getenv("ADMIN_PORT", "8002"))
    ENVIRONMENT: str = os.getenv("ADMIN_ENVIRONMENT", os.getenv("ENVIRONMENT", "development"))
    FORCE_HTTPS: bool = os.getenv("ADMIN_FORCE_HTTPS", "false").lower() == "true"

    ALLOWED_ORIGINS: str = os.getenv(
        "ADMIN_ALLOWED_ORIGINS",
        "http://localhost:5174,http://127.0.0.1:5174,http://localhost:8002,http://127.0.0.1:8002",
    )

    # Separate JWT signing secret — NEVER falls back to customer JWT_SECRET_KEY
    JWT_SECRET_KEY: str = os.getenv("ADMIN_JWT_SECRET_KEY", "")
    JWT_ALGORITHM: str = os.getenv("ADMIN_JWT_ALGORITHM", "HS256")
    JWT_ISSUER: str = "globalchatbot-admin"
    JWT_AUDIENCE: str = "super-admin"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ADMIN_ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
    SESSION_ABSOLUTE_HOURS: int = int(os.getenv("ADMIN_SESSION_ABSOLUTE_HOURS", "8"))
    SESSION_IDLE_MINUTES: int = int(os.getenv("ADMIN_SESSION_IDLE_MINUTES", "30"))
    STEP_UP_TTL_MINUTES: int = int(os.getenv("ADMIN_STEP_UP_TTL_MINUTES", "5"))
    COOKIE_SECURE: bool = os.getenv("ADMIN_COOKIE_SECURE", "false").lower() == "true"

    # Dedicated encryption key for TOTP secrets at rest
    ENCRYPTION_KEY: str = os.getenv("ADMIN_ENCRYPTION_KEY", "")

    # IP allowlist (empty in dev permits loopback/testclient; production should set explicit CIDRs)
    IP_ALLOWLIST: str = os.getenv("ADMIN_IP_ALLOWLIST", "")

    # Shared application database URL (uses isolated pool in database.py)
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{REPO_ROOT / 'globalchatbot.db'}")

    # Dedicated WORM audit storage directory (separate from application DB)
    WORM_AUDIT_DIR: str = os.getenv(
        "ADMIN_WORM_AUDIT_DIR",
        str(REPO_ROOT / "logs" / "admin_worm"),
    )
    AUDIT_RETENTION_DAYS: int = int(os.getenv("ADMIN_AUDIT_RETENTION_DAYS", "2555"))

    # Governance thresholds
    REINDEX_COST_APPROVAL_THRESHOLD: float = float(
        os.getenv("ADMIN_REINDEX_COST_APPROVAL_THRESHOLD", "25.0")
    )
    DEFAULT_DELETION_GRACE_DAYS: int = int(os.getenv("ADMIN_DEFAULT_DELETION_GRACE_DAYS", "30"))
    # Total persons required for critical-action quorum (2 = requester + 1 peer; 0/1 = single-person immediate; 3 = requester + 2 peers)
    REQUIRED_APPROVAL_PERSONS: int = max(0, int(os.getenv("ADMIN_REQUIRED_APPROVAL_PERSONS", "2")))
    # Owners must follow two-person approval by default unless explicitly opted out
    OWNER_BYPASS_APPROVAL: bool = os.getenv("ADMIN_OWNER_BYPASS_APPROVAL", "false").lower() == "true"

    # Trusted reverse proxies (comma-separated IPs/CIDRs). Empty = never trust X-Forwarded-For.
    TRUSTED_PROXIES: str = os.getenv("ADMIN_TRUSTED_PROXIES", "")

    # Auth brute-force lockout policy
    AUTH_MAX_FAILED_ATTEMPTS: int = max(1, int(os.getenv("ADMIN_AUTH_MAX_FAILED_ATTEMPTS", "5")))
    AUTH_LOCKOUT_MINUTES: int = max(1, int(os.getenv("ADMIN_AUTH_LOCKOUT_MINUTES", "15")))

    # External KMS & export artifact storage
    KMS_ENDPOINT: str = os.getenv("ADMIN_KMS_ENDPOINT", "").strip()
    KMS_API_KEY: str = os.getenv("ADMIN_KMS_API_KEY", "").strip()
    EXPORT_DIR: str = os.getenv(
        "ADMIN_EXPORT_DIR",
        str(REPO_ROOT / "data" / "admin_exports"),
    )

    # Bootstrap Owner staff account (optional in dev; password never hardcoded in prod)
    OWNER_EMAIL: str = os.getenv("ADMIN_OWNER_EMAIL", "superadmin@globalchatbot.com")
    OWNER_NAME: str = os.getenv("ADMIN_OWNER_NAME", "Platform Owner")
    OWNER_PASSWORD: str = os.getenv("ADMIN_OWNER_PASSWORD", "")

    # Public URL of the Super Admin UI (used in staff invite & password reset email links)
    PANEL_URL: str = os.getenv("ADMIN_PANEL_URL", "http://localhost:8002").rstrip("/")
    STAFF_INVITE_TTL_HOURS: int = max(1, int(os.getenv("ADMIN_STAFF_INVITE_TTL_HOURS", "72")))
    PASSWORD_RESET_TTL_MINUTES: int = max(5, int(os.getenv("ADMIN_PASSWORD_RESET_TTL_MINUTES", "30")))

    # Outbound SMTP configuration for staff invitation emails
    SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "465"))
    SMTP_USERNAME: str = os.getenv("SMTP_USERNAME", "").strip()
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM_EMAIL: str = os.getenv("SMTP_FROM_EMAIL", "").strip()
    SMTP_FROM_NAME: str = os.getenv("SMTP_FROM_NAME", "GlobalChatbot Super Admin").strip()
    SMTP_USE_TLS: bool = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
    SMTP_USE_SSL: bool = os.getenv("SMTP_USE_SSL", "false").lower() == "true"

    RATE_LIMIT_AUTH: str = os.getenv("ADMIN_RATE_LIMIT_AUTH", "10/minute")
    RATE_LIMIT_API: str = os.getenv("ADMIN_RATE_LIMIT_API", "120/minute")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() in {"prod", "production"}

    @property
    def required_peer_approvals(self) -> int:
        return max(0, self.REQUIRED_APPROVAL_PERSONS - 1)

    @property
    def effective_cookie_secure(self) -> bool:
        return self.COOKIE_SECURE or self.is_production

    @property
    def https_redirect_enabled(self) -> bool:
        return self.is_production or self.FORCE_HTTPS

    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip() and o.strip() != "*"]

    def ip_allowlist_entries(self) -> list[str]:
        return [x.strip() for x in self.IP_ALLOWLIST.split(",") if x.strip()]

    def trusted_proxy_entries(self) -> list[str]:
        return [x.strip() for x in self.TRUSTED_PROXIES.split(",") if x.strip()]

    def fernet_key_bytes(self) -> bytes:
        if self.ENCRYPTION_KEY.strip():
            raw = self.ENCRYPTION_KEY.strip().encode("utf-8")
            try:
                decoded = base64.urlsafe_b64decode(raw)
                if len(decoded) == 32:
                    return raw
            except Exception:
                pass
            digest = hashlib.sha256(raw).digest()
            return base64.urlsafe_b64encode(digest)
        digest = hashlib.sha256(f"totp-key::{self.JWT_SECRET_KEY}".encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)


admin_settings = AdminSettings()


def validate_admin_settings(cfg: AdminSettings) -> list[str]:
    """Validate security-critical admin settings; returns fatal errors."""
    errors: list[str] = []
    if cfg.JWT_ALGORITHM not in _ALLOWED_JWT_ALGORITHMS:
        errors.append(
            f"Unsupported ADMIN_JWT_ALGORITHM '{cfg.JWT_ALGORITHM}'. Allowed: {sorted(_ALLOWED_JWT_ALGORITHMS)}"
        )

    customer_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    admin_secret = cfg.JWT_SECRET_KEY.strip()
    if not admin_secret:
        if cfg.is_production:
            errors.append("ADMIN_JWT_SECRET_KEY must be explicitly set in production.")
        else:
            cfg.JWT_SECRET_KEY = secrets.token_hex(32)
            print(
                "WARNING (Admin): ADMIN_JWT_SECRET_KEY is not set. A random key was generated "
                "for this process only — restarts will invalidate all admin sessions and any "
                "TOTP MFA secrets encrypted without ADMIN_ENCRYPTION_KEY. Set persistent "
                "ADMIN_JWT_SECRET_KEY and ADMIN_ENCRYPTION_KEY in admin/.env.",
                file=sys.stderr,
            )
    elif len(admin_secret) < 32:
        errors.append("ADMIN_JWT_SECRET_KEY is too short (minimum 32 characters).")
    elif cfg.is_production and any(m in admin_secret.lower() for m in _PLACEHOLDER_MARKERS):
        errors.append("ADMIN_JWT_SECRET_KEY must not use a placeholder value in production.")

    if customer_secret and cfg.JWT_SECRET_KEY.strip() == customer_secret:
        errors.append("ADMIN_JWT_SECRET_KEY must never equal customer JWT_SECRET_KEY.")

    if cfg.is_production:
        if "*" in [o.strip() for o in cfg.ALLOWED_ORIGINS.split(",")]:
            errors.append("ADMIN_ALLOWED_ORIGINS must not contain wildcard '*' in production.")
        if not cfg.ip_allowlist_entries():
            errors.append("ADMIN_IP_ALLOWLIST must be configured in production.")

    return errors


_admin_errors = validate_admin_settings(admin_settings)
if _admin_errors:
    for err in _admin_errors:
        print(f"FATAL (Admin): {err}", file=sys.stderr)
    sys.exit(1)
