#!/usr/bin/env python3
"""
GlobalChatbot — Entry point.
Starts the FastAPI server with Uvicorn.
"""

import uvicorn
import logging
from config import settings

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

if __name__ == "__main__":
    uvicorn.run(
        "app.api:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,
        log_level="info",
    )
