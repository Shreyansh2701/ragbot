#!/usr/bin/env python3
"""
GlobalChatbot — Root entry point.
Starts the FastAPI server with Uvicorn via app.main.
"""

from app.main import create_app, main

__all__ = ["app", "create_app", "main"]


def __getattr__(name: str):
    """Lazily resolve `app` so `python main.py` avoids importing it in the reloader parent."""
    if name == "app":
        from app.main import app as _app

        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    main()
