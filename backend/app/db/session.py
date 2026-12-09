from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

engine = create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=10)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """For workers and scripts: commit on success, roll back on error."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def inserted(db: Session, stmt) -> int:
    """Execute an INSERT ... ON CONFLICT and return 1 if a row was written, else 0.

    ORM-session execution reports rowcount as -1 for these statements, so RETURNING is the reliable signal.
    """
    from sqlalchemy import literal_column

    return 1 if db.execute(stmt.returning(literal_column("1"))).first() is not None else 0
