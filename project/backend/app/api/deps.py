"""Reusable FastAPI dependencies for authentication and request context."""

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.services.auth_service import get_user_by_id

settings = get_settings()
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/token",
    auto_error=False,
)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Validate Bearer JWT token and return the authenticated active User."""
    if not token:
        raise AuthenticationError("Missing bearer access token.")

    payload = decode_access_token(token)
    raw_sub = payload.get("sub")
    try:
        user_id = int(str(raw_sub))
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Access token subject is invalid.") from exc

    user = get_user_by_id(db, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Authenticated user no longer exists or is inactive.")
    return user
