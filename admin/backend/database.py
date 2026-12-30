"""
Dedicated database engine, session factory, and schema compatibility helpers
for the Super Admin application. Uses bounded connection pool limits so the
admin console stays responsive during tenant-facing traffic spikes.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from admin.backend.config import REPO_ROOT, admin_settings
from app.db.session import Base as AppBase, ensure_schema_compatible, normalize_database_url

logger = logging.getLogger(__name__)


class AdminBase(DeclarativeBase):
    """Declarative metadata for Super Admin domain tables."""


def create_admin_engine(database_url: str | None = None, echo: bool = False) -> Engine:
    raw_url = database_url or admin_settings.DATABASE_URL
    url = normalize_database_url(raw_url)
    connect_args: dict = {}
    engine_kwargs: dict = {"echo": echo}

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_recycle"] = 1800
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 10
        if ("mysql" in url or "mariadb" in url) and "pymysql" in url:
            connect_args["charset"] = "utf8mb4"

    return create_engine(url, connect_args=connect_args, **engine_kwargs)


ADMIN_DATABASE_URL = normalize_database_url(admin_settings.DATABASE_URL)
admin_engine = create_admin_engine(ADMIN_DATABASE_URL)
AdminSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=admin_engine)


def ensure_admin_schema(target_engine: Engine | None = None) -> None:
    """Apply Alembic migrations for persistent DBs; use create_all only for in-memory SQLite tests."""
    import app.db.models  # noqa: F401
    import admin.backend.models  # noqa: F401

    eng = target_engine or admin_engine
    url_str = str(eng.url)
    if url_str.startswith("sqlite") and (":memory:" in url_str or url_str == "sqlite://"):
        AppBase.metadata.create_all(bind=eng)
        ensure_schema_compatible(eng)
        AdminBase.metadata.create_all(bind=eng)
        return

    alembic_ini = REPO_ROOT / "alembic.ini"
    if alembic_ini.exists():
        try:
            from alembic import command
            from alembic.config import Config

            cfg = Config(str(alembic_ini))
            cfg.set_main_option("sqlalchemy.url", url_str)
            command.upgrade(cfg, "head")
            return
        except Exception as exc:
            logger.warning("Alembic upgrade failed (%s); falling back to metadata sync.", exc)

    AppBase.metadata.create_all(bind=eng)
    ensure_schema_compatible(eng)
    AdminBase.metadata.create_all(bind=eng)


def iso_or_none(dt: datetime | None, fallback: datetime | None = None) -> str | None:
    """Safely serialize nullable ORM datetimes (e.g. migrated MySQL columns)."""
    target = dt if dt is not None else fallback
    return target.isoformat() if target is not None else None


def safe_json_loads(raw: str | None, default: Any) -> Any:
    """Decode optional JSON text columns without failing on null or malformed values."""
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection in exported CSV text cells."""
    if not isinstance(value, str):
        return value
    if value and value.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + value
    return value


def get_admin_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding an isolated DB session."""
    db = AdminSessionLocal()
    try:
        yield db
    finally:
        db.close()
