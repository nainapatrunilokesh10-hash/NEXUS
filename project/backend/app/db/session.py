"""Database engine management, session dependency, and schema initializer."""

import logging
from typing import Generator

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base import Base

logger = logging.getLogger(__name__)


def _enable_sqlite_foreign_keys(dbapi_connection: object, _connection_record: object) -> None:
    """Enforce foreign-key constraints on every SQLite connection."""
    cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy Engine supporting SQLite and PostgreSQL."""
    settings = get_settings()
    url = database_url or settings.resolved_database_url
    is_sqlite = url.startswith("sqlite")

    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=not is_sqlite,
        future=True,
    )
    if is_sqlite:
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


engine: Engine = create_db_engine()
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db(target_engine: Engine | None = None) -> None:
    """Ensure storage directories exist and create all registered ORM tables."""
    # Import models package so Base.metadata registers every table before create_all
    import app.models  # noqa: F401

    settings = get_settings()
    settings.ensure_directories()

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)
    logger.info(
        "Database initialized using dialect '%s'.",
        active_engine.dialect.name,
    )


def check_db_connection(target_engine: Engine | None = None) -> bool:
    """Return True if a lightweight SELECT 1 succeeds against the database."""
    active_engine = target_engine or engine
    try:
        with active_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)
        return False
