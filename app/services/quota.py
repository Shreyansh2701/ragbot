"""
Quota enforcement.
Checks per-user limits before allowing resource-creating operations.
All limits are configurable via environment variables.
"""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.crud import count_kbs_for_user


def check_kb_quota(db: Session, owner_id: str) -> None:
    """Raise 429 if the user has reached their KB limit."""
    count = count_kbs_for_user(db, owner_id)
    if count >= settings.QUOTA_MAX_KBS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Knowledge base limit reached ({settings.QUOTA_MAX_KBS}). "
                "Delete an existing KB before creating a new one."
            ),
        )


def check_upload_size(file_size_bytes: int) -> None:
    """Raise 413 if the uploaded file exceeds the per-upload size limit."""
    max_bytes = settings.QUOTA_MAX_UPLOAD_MB * 1024 * 1024
    if file_size_bytes > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.QUOTA_MAX_UPLOAD_MB} MB upload limit.",
        )

