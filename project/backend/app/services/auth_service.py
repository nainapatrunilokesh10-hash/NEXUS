"""Authentication and user management service."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import hash_password, verify_password
from app.models.user import User
from app.schemas.auth import UserRegisterRequest


def normalize_email(email: str) -> str:
    """Normalize email addresses consistently for case-insensitive uniqueness."""
    return email.strip().lower()


def get_user_by_id(db: Session, user_id: int) -> User | None:
    """Fetch a user record by primary key."""
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> User | None:
    """Fetch a user record by normalized email address."""
    stmt = select(User).where(User.email == normalize_email(email))
    return db.execute(stmt).scalar_one_or_none()


def register_user(db: Session, payload: UserRegisterRequest) -> User:
    """Create a new researcher account, rejecting duplicate email addresses."""
    normalized = normalize_email(payload.email)
    existing = get_user_by_email(db, normalized)
    if existing is not None:
        raise ConflictError(
            message="An account with this email address already exists.",
            details={"field": "email"},
        )

    user = User(
        email=normalized,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        institution=payload.institution.strip() if payload.institution else None,
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            message="An account with this email address already exists.",
            details={"field": "email"},
        ) from exc
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    """Validate credentials and return the active user or raise AuthenticationError."""
    user = get_user_by_email(db, email)
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("Invalid email address or password.")
    if not user.is_active:
        raise AuthenticationError("This account is currently disabled.")
    return user
