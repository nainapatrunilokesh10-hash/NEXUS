"""Pydantic v2 schemas for user authentication and profile responses."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegisterRequest(BaseModel):
    """Payload to register a new researcher account."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8, max_length=72)
    institution: str | None = Field(default=None, max_length=200)


class UserLoginRequest(BaseModel):
    """JSON payload for email/password login."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class UserResponse(BaseModel):
    """Public user profile returned by API (never includes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    institution: str | None
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT bearer token response returned on successful login or registration."""

    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserResponse
