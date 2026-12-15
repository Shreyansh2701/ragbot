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

