"""
Logging configuration for GlobalChatbot.
Sets up rotating file handlers for general application logs and dedicated error logs.
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config import settings

_initialized = False


def setup_logging() -> None:
    """
    Initialize logging configuration:
    - Standard stdout console handler (INFO+)
    - Rotating file handler for general logs (logs/app.log, INFO+)
    - Rotating file handler specifically for error logs (logs/error.log, ERROR+)
    """
    global _initialized
    if _initialized:
        return

    # Ensure log directory exists
    log_dir = Path(settings.LOG_DIR)
    log_dir.mkdir(parents=True, exist_ok=True)

    error_log_path = Path(settings.ERROR_LOG_FILE)
    error_log_path.parent.mkdir(parents=True, exist_ok=True)

    app_log_path = Path(settings.APP_LOG_FILE)
    app_log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] [%(name)s:%(lineno)d] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # Clear existing handlers to avoid duplicates
    root_logger.handlers.clear()

    # 1. Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # 2. General app log file handler
    try:
        app_file_handler = RotatingFileHandler(
            str(app_log_path),
            maxBytes=settings.LOG_MAX_BYTES,
            backupCount=settings.LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        app_file_handler.setLevel(logging.INFO)
        app_file_handler.setFormatter(formatter)
        root_logger.addHandler(app_file_handler)
    except Exception as exc:
        print(f"Failed to initialize app log file handler: {exc}", file=sys.stderr)

    # 3. Dedicated error log file handler (ERROR and CRITICAL only)
    try:
        error_file_handler = RotatingFileHandler(
            str(error_log_path),
            maxBytes=settings.LOG_MAX_BYTES,
            backupCount=settings.LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        error_file_handler.setLevel(logging.ERROR)
        error_file_handler.setFormatter(formatter)
        root_logger.addHandler(error_file_handler)
    except Exception as exc:
        print(f"Failed to initialize error log file handler: {exc}", file=sys.stderr)

    _initialized = True
    root_logger.info("Logging initialized. Error logs stored at: %s", error_log_path.resolve())
