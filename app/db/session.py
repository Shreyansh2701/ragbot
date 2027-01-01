"""
Database module.
Sets up SQLAlchemy engine, session factory, and declarative Base.
Supports MySQL, PostgreSQL, and SQLite via DATABASE_URL.
"""

from __future__ import annotations

import importlib
import logging

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings

logger = logging.getLogger(__name__)


def _is_module_available(module_name: str) -> bool:
    """Return True if an optional database driver can be imported."""
    try:
        importlib.import_module(module_name)
        return True
    except ImportError:
        return False


def normalize_database_url(url: str | None) -> str:
    """
    Normalize DATABASE_URL for transparent compatibility across database drivers and dialects.

    Handles:
      - postgres:// or postgresql:// -> ensures compatible PostgreSQL dialect and installed driver
        (prefers modern psycopg v3, falls back to psycopg2 if psycopg is unavailable)
      - mysql:// -> defaults to mysql+pymysql:// for portable, pure-Python MySQL support
      - mariadb:// -> mariadb+pymysql://
      - sqlite:// -> preserves SQLite URL
    """
    if not url:
        return "sqlite:///./globalchatbot.db"

    clean_url = url.strip()

    # Normalize legacy Heroku/Render postgres:// scheme to postgresql://
    if clean_url.startswith("postgres://"):
        clean_url = "postgresql://" + clean_url[len("postgres://"):]

    # For postgresql:// without an explicit driver (+psycopg or +psycopg2)
    if clean_url.startswith("postgresql://"):
        # SQLAlchemy 2.0+ default for postgresql:// is psycopg (v3)
        if not _is_module_available("psycopg") and _is_module_available("psycopg2"):
            clean_url = "postgresql+psycopg2://" + clean_url[len("postgresql://"):]

    # For mysql:// without an explicit driver (+pymysql or +mysqldb)
    elif clean_url.startswith("mysql://"):
        if _is_module_available("pymysql"):
            # Default to pymysql for pure-Python portability across platforms
            clean_url = "mysql+pymysql://" + clean_url[len("mysql://"):]

    # For mariadb:// without an explicit driver
    elif clean_url.startswith("mariadb://"):
        if _is_module_available("pymysql"):
            clean_url = "mariadb+pymysql://" + clean_url[len("mariadb://"):]

    return clean_url


def create_app_engine(database_url: str | None = None, echo: bool = False) -> Engine:
    """
    Create a SQLAlchemy engine tailored for SQLite, MySQL, or PostgreSQL.

    Configures:
      - SQLite: connect_args={"check_same_thread": False}
      - MySQL & PostgreSQL:
          * pool_pre_ping=True: checks connections before checkout, preventing
            stale disconnects ("MySQL server has gone away", closed socket).
          * pool_recycle=3600: re-establishes connections before server timeouts.
          * pool_size=10, max_overflow=20: connection pool limits.
      - MySQL with PyMySQL: connect_args={"charset": "utf8mb4"} for full Unicode/emoji support.
    """
    raw_url = database_url or settings.DATABASE_URL
    url = normalize_database_url(raw_url)

    connect_args: dict = {}
    engine_kwargs: dict = {
        "echo": echo,
    }

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        # Client-server databases (MySQL, PostgreSQL, MariaDB)
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_recycle"] = 3600
        engine_kwargs["pool_size"] = 10
        engine_kwargs["max_overflow"] = 20

        if "mysql" in url or "mariadb" in url:
            if "pymysql" in url:
                connect_args["charset"] = "utf8mb4"

    return create_engine(url, connect_args=connect_args, **engine_kwargs)


# Initialize singleton engine and session factory
DATABASE_URL = normalize_database_url(settings.DATABASE_URL)
engine = create_app_engine(DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def ensure_schema_compatible(target_engine: Engine | None = None) -> None:
    """Idempotently add/widen columns on pre-existing tables (SQLite/Postgres/MySQL safe)."""
    from sqlalchemy import inspect, text

    eng = target_engine or engine
    dialect = eng.dialect.name
    dt_type = "TIMESTAMP" if dialect == "postgresql" else "DATETIME"
    inspector = inspect(eng)
    existing_tables = set(inspector.get_table_names())

    alter_statements = {
        "users": {
            "workspace_name": "VARCHAR(120)",
            "workspace_owner_id": "VARCHAR(36)",
            "role": "VARCHAR(30) NOT NULL DEFAULT 'owner'",
            "onboarding_progress": "TEXT",
        },
        "knowledge_bases": {
            "environment": "VARCHAR(10) NOT NULL DEFAULT 'test'",
            "pipeline_settings": "TEXT",
            "max_documents": "INTEGER NOT NULL DEFAULT 3",
            "updated_at": dt_type,
        },
        "widget_keys": {
            "environment": "VARCHAR(10) NOT NULL DEFAULT 'test'",
            "scopes": "TEXT",
            "rate_limit": "INTEGER NOT NULL DEFAULT 60",
            "monthly_query_cap": "INTEGER",
            "monthly_queries_used": "INTEGER NOT NULL DEFAULT 0",
            "expires_at": dt_type,
            "last_used_at": dt_type,
            "grace_expires_at": dt_type,
        },
    }

    for table_name, cols in alter_statements.items():
        if table_name not in existing_tables:
            continue
        current_cols = {c["name"] for c in inspector.get_columns(table_name)}
        for col_name, col_def in cols.items():
            if col_name in current_cols:
                continue
            try:
                with eng.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))
            except Exception as exc:
                logger.warning("Schema migration warning (%s.%s): %s", table_name, col_name, exc)

    # Widen widget_keys.key_prefix from VARCHAR(10) -> VARCHAR(24) for wk_test_/wk_live_ prefixes
    if "widget_keys" in existing_tables:
        wk_cols = {c["name"]: c for c in inspector.get_columns("widget_keys")}
        kp_col = wk_cols.get("key_prefix")
        kp_len = getattr(kp_col.get("type"), "length", None) if kp_col else None
        if kp_len is not None and kp_len < 24:
            try:
                with eng.begin() as conn:
                    if dialect in ("mysql", "mariadb"):
                        conn.execute(text("ALTER TABLE widget_keys MODIFY COLUMN key_prefix VARCHAR(24) NOT NULL"))
                    elif dialect == "postgresql":
                        conn.execute(text("ALTER TABLE widget_keys ALTER COLUMN key_prefix TYPE VARCHAR(24)"))
            except Exception as exc:
                logger.warning("Schema migration warning (widget_keys.key_prefix): %s", exc)

    # Migrate legacy uq_kb_owner_name -> uq_kb_owner_name_env when present
    if "knowledge_bases" in existing_tables and dialect in ("mysql", "mariadb", "postgresql"):
        try:
            uqs = {u.get("name") for u in inspector.get_unique_constraints("knowledge_bases")}
            if "uq_kb_owner_name" in uqs and "uq_kb_owner_name_env" not in uqs:
                with eng.begin() as conn:
                    if dialect in ("mysql", "mariadb"):
                        conn.execute(text("ALTER TABLE knowledge_bases DROP INDEX uq_kb_owner_name"))
                    else:
                        conn.execute(text("ALTER TABLE knowledge_bases DROP CONSTRAINT uq_kb_owner_name"))
                    conn.execute(
                        text(
                            "ALTER TABLE knowledge_bases ADD CONSTRAINT uq_kb_owner_name_env "
                            "UNIQUE (owner_id, display_name, environment)"
                        )
                    )
        except Exception as exc:
            logger.warning("Schema migration warning (knowledge_bases unique constraint): %s", exc)

    # Convert legacy VARCHAR users.role column to native ENUM in MySQL/PostgreSQL
    if "users" in existing_tables and dialect in ("mysql", "mariadb", "postgresql"):
        from app.db.models import UserRole

        role_values = [r.value for r in UserRole]
        role_list_sql = ", ".join(f"'{v}'" for v in role_values)
        user_cols = {c["name"]: c for c in inspector.get_columns("users")}

        try:
            with eng.begin() as conn:
                if dialect in ("mysql", "mariadb"):
                    role_type = user_cols.get("role", {}).get("type")
                    if list(getattr(role_type, "enums", [])) != role_values:
                        conn.execute(
                            text(
                                f"UPDATE users SET role = '{UserRole.OWNER.value}' "
                                f"WHERE role IS NULL OR role NOT IN ({role_list_sql})"
                            )
                        )
                        conn.execute(
                            text(
                                f"ALTER TABLE users MODIFY COLUMN role ENUM({role_list_sql}) "
                                f"NOT NULL DEFAULT '{UserRole.OWNER.value}'"
                            )
                        )
                elif dialect == "postgresql":
                    role_type = user_cols.get("role", {}).get("type")
                    if list(getattr(role_type, "enums", [])) != role_values:
                        conn.execute(
                            text(
                                f"DO $$ BEGIN CREATE TYPE user_role AS ENUM ({role_list_sql}); "
                                "EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
                            )
                        )
                        conn.execute(
                            text(
                                f"UPDATE users SET role = '{UserRole.OWNER.value}' "
                                f"WHERE role IS NULL OR role NOT IN ({role_list_sql})"
                            )
                        )
                        conn.execute(text("ALTER TABLE users ALTER COLUMN role DROP DEFAULT"))
                        conn.execute(
                            text("ALTER TABLE users ALTER COLUMN role TYPE user_role USING role::user_role")
                        )
                        conn.execute(
                            text(f"ALTER TABLE users ALTER COLUMN role SET DEFAULT '{UserRole.OWNER.value}'")
                        )
        except Exception as exc:
            logger.warning("Schema migration warning (users role enum): %s", exc)


def get_db():
    """FastAPI dependency that yields a DB session and closes it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
