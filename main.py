#!/usr/bin/env python3
"""
GlobalChatbot — Root entry point.
Starts the FastAPI server with Uvicorn via app.main.
"""

from app.main import app, main

__all__ = ["app", "main"]

if __name__ == "__main__":
    main()
