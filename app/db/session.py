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


def get_db():
    """FastAPI dependency that yields a DB session and closes it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
