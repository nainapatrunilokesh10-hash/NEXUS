"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
import logging
import secrets
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Resolved relative to backend/ so launching from repo root or backend/ uses the same data dir
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ENV_CANDIDATES = (".env", "../.env")


class Settings(BaseSettings):
    """Typed runtime settings validated at startup."""

    model_config = SettingsConfigDict(
        env_file=_ENV_CANDIDATES,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "NEXUS Research Intelligence Platform"
    APP_ENV: str = "development"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Server
    BACKEND_HOST: str = "127.0.0.1"
    BACKEND_PORT: int = 8000

    # Security — never hardcoded; generated ephemerally if unset in dev
    JWT_SECRET_KEY: str = Field(default="")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Database
    DATABASE_URL: str = "sqlite:///./data/nexus.db"

    # Storage & upload guardrails
    UPLOAD_DIR: str = "./data/uploads"
    MAX_UPLOAD_SIZE_MB: int = 25
    MAX_FILES_PER_BATCH: int = 20

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Optional LLM configuration
    LLM_PROVIDER: str = "none"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = ""
    LLM_BASE_URL: str = ""
    LLM_TIMEOUT_SECONDS: int = 60

    # Optional dedicated Gemini & SciSpace API integrations for automatic & latest-paper comparison
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    SCISPACE_API_KEY: str = ""
    SCISPACE_API_BASE_URL: str = "https://api.scispace.com/v1"
    SCISPACE_TIMEOUT_SECONDS: int = 25
    ENABLE_EXTERNAL_FALLBACK_APIS: bool = True
    AUTO_COMPARE_ON_UPLOAD: bool = True
    RECENT_PAPERS_WINDOW_DAYS: int = 60

    # Optional analysis settings
    ENABLE_OCR_FALLBACK: bool = True
    MIN_TEXT_CHARS_PER_PAGE: int = 40
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"

    @field_validator("RECENT_PAPERS_WINDOW_DAYS")
    @classmethod
    def validate_recent_window(cls, value: int) -> int:
        if value < 1 or value > 60:
            raise ValueError("RECENT_PAPERS_WINDOW_DAYS must be between 1 and 60 (maximum 2 months).")
        return value

    @field_validator("MAX_UPLOAD_SIZE_MB")
    @classmethod
    def validate_upload_size(cls, value: int) -> int:
        if value < 1 or value > 200:
            raise ValueError("MAX_UPLOAD_SIZE_MB must be between 1 and 200.")
        return value

    @field_validator("ACCESS_TOKEN_EXPIRE_MINUTES")
    @classmethod
    def validate_token_expiry(cls, value: int) -> int:
        if value < 5 or value > 10080:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be between 5 and 10080.")
        return value

    def resolve_jwt_secret(self) -> str:
        """Return configured JWT secret or generate an ephemeral process secret."""
        if self.JWT_SECRET_KEY.strip():
            return self.JWT_SECRET_KEY.strip()
        if self.APP_ENV.lower() == "production":
            raise RuntimeError(
                "JWT_SECRET_KEY must be set via environment variable in production."
            )
        ephemeral = secrets.token_urlsafe(48)
        self.JWT_SECRET_KEY = ephemeral
        logger.warning(
            "JWT_SECRET_KEY is not set; generated an ephemeral key for this session. "
            "Set JWT_SECRET_KEY in .env for persistent tokens."
        )
        return ephemeral

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        """Resolved absolute path for storing uploaded PDFs safely."""
        candidate = Path(self.UPLOAD_DIR)
        if not candidate.is_absolute():
            candidate = _BACKEND_DIR / candidate
        return candidate.resolve()

    @property
    def resolved_database_url(self) -> str:
        """Return DATABASE_URL with relative SQLite file paths anchored to backend/."""
        if self.is_sqlite and self.DATABASE_URL.startswith("sqlite:///"):
            raw_path = self.DATABASE_URL.replace("sqlite:///", "", 1)
            if raw_path and raw_path != ":memory:":
                db_path = Path(raw_path)
                if not db_path.is_absolute():
                    db_path = (_BACKEND_DIR / db_path).resolve()
                    return f"sqlite:///{db_path.as_posix()}"
        return self.DATABASE_URL

    @property
    def max_upload_bytes(self) -> int:
        """Maximum allowed upload file size in bytes."""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def llm_configured(self) -> bool:
        """True only when an external LLM provider and API key are configured."""
        return self.LLM_PROVIDER.lower() not in ("", "none") and bool(self.LLM_API_KEY.strip())

    @property
    def resolved_gemini_api_key(self) -> str:
        """Return dedicated GEMINI_API_KEY, falling back to LLM_API_KEY when LLM_PROVIDER=gemini."""
        if self.GEMINI_API_KEY.strip():
            return self.GEMINI_API_KEY.strip()
        if self.LLM_PROVIDER.strip().lower() == "gemini" and self.LLM_API_KEY.strip():
            return self.LLM_API_KEY.strip()
        return ""

    @property
    def gemini_configured(self) -> bool:
        """True when a Gemini API key is available."""
        return bool(self.resolved_gemini_api_key)

    @property
    def scispace_configured(self) -> bool:
        """True when a SciSpace API key is configured."""
        return bool(self.SCISPACE_API_KEY.strip())

    @property
    def is_sqlite(self) -> bool:
        """Return True when DATABASE_URL targets SQLite."""
        return self.DATABASE_URL.startswith("sqlite")

    def ensure_directories(self) -> None:
        """Ensure upload and SQLite parent directories exist."""
        self.upload_path.mkdir(parents=True, exist_ok=True)
        resolved_url = self.resolved_database_url
        if resolved_url.startswith("sqlite:///"):
            raw_path = resolved_url.replace("sqlite:///", "", 1)
            if raw_path and raw_path != ":memory:":
                db_path = Path(raw_path).resolve()
                db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    settings = Settings()
    settings.resolve_jwt_secret()
    return settings
