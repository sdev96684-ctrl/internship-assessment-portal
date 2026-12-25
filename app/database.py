"""SQLAlchemy database engine, session factory, and declarative base."""

from collections.abc import Generator
from pathlib import Path
import tempfile
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BASE_DIR, get_settings

settings = get_settings()

is_sqlite = settings.database_url.startswith("sqlite")

# SQLite requires check_same_thread=False for FastAPI's threaded request handling.
# PostgreSQL uses pool_pre_ping=True so stale connections are recycled safely.
connect_args = {"check_same_thread": False, "timeout": 15} if is_sqlite else {}
engine_kwargs = {"connect_args": connect_args, "echo": False}
if not is_sqlite:
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20

engine = create_engine(settings.database_url, **engine_kwargs)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:
        cur = dbapi_conn.cursor()
        try:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=15000")
            cur.execute("PRAGMA synchronous=NORMAL")
        finally:
            cur.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and ensure it closes cleanly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all database tables defined on Base metadata."""
    # Import models here so SQLAlchemy registers them before create_all runs.
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def assert_safe_database(db_url: str | None = None, allow_real: bool = False) -> str:
    """Abort if tests or scripts point at the production/real portal.db without explicit permission."""
    url = db_url or get_settings().database_url
    if allow_real or url == "sqlite:///:memory:":
        return url
    lowered = url.lower()
    if lowered.startswith("sqlite:///"):
        raw_path = url[len("sqlite:///"):]
        resolved = Path(raw_path).resolve()
        real_db = (BASE_DIR / "portal.db").resolve()
        if resolved == real_db or resolved.name.lower() == "portal.db":
            raise RuntimeError(f"Refusing to run against real database '{resolved}'. Pass an isolated temp DB (--db).")
        temp_root = Path(tempfile.gettempdir()).resolve()
        in_temp = str(resolved).startswith(str(temp_root))
        is_test_db = resolved.name.lower().startswith("test_") and resolved.parent == BASE_DIR.resolve()
        if not (in_temp or is_test_db):
            raise RuntimeError(
                f"Refusing to run against non-temporary SQLite database '{resolved}'. Use a temp path or test_*.db."
            )
    return url
