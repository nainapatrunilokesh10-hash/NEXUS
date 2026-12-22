"""Authentication endpoints: registration, login (JSON + OAuth2 form), and current user."""

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.auth_service import authenticate_user, register_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _issue_token_response(user: User) -> TokenResponse:
    settings = get_settings()
    token = create_access_token(subject=str(user.id), extra_claims={"email": user.email})
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new researcher account",
)
def register(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Create a user account and return an initial JWT access token."""
    user = register_user(db, payload)
    return _issue_token_response(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate with email and password (JSON)",
)
def login(
    payload: UserLoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Verify credentials and return a signed JWT bearer token."""
    user = authenticate_user(db, payload.email, payload.password)
    return _issue_token_response(user)


@router.post(
    "/token",
    response_model=TokenResponse,
    summary="Authenticate via OAuth2 form (Swagger Authorize button)",
)
def login_oauth2_form(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """OAuth2-compatible login endpoint allowing Swagger UI Authorize to work."""
    user = authenticate_user(db, form_data.username, form_data.password)
    return _issue_token_response(user)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Return the currently authenticated user profile",
)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return profile details for the authenticated researcher."""
    return UserResponse.model_validate(current_user)
