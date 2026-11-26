#!/usr/bin/env python3
"""
GlobalChatbot — Entry point.
Starts the FastAPI server with Uvicorn.
"""

import uvicorn
from config import settings
from app.logging_config import setup_logging

# Configure logging (console + rotating file logs)
setup_logging()

if __name__ == "__main__":
    uvicorn.run(
        "app.api:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,
        log_level="info",
    )
