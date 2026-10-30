"""
Application configuration module.
Loads all settings from environment variables and .env file with sensible defaults.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Find and load .env file from project root or parent
env_path = Path(__file__).resolve().parent / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()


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
    TOP_K: int = int(os.getenv("TOP_K", "5"))

    # --- API Configuration ---
    API_KEY: str = os.getenv("API_KEY", "globalchatbot-default-key-change-me")
    ALLOWED_ORIGINS: str = os.getenv("ALLOWED_ORIGINS", "*")
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))

    # --- App Metadata ---
    APP_TITLE: str = os.getenv("APP_TITLE", "GlobalChatbot")
    APP_VERSION: str = os.getenv("APP_VERSION", "1.0.0")


# Singleton settings instance
settings = Settings()
