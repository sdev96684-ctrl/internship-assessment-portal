"""Shared pytest fixtures using an isolated SQLite test database."""

import os
import tempfile
from pathlib import Path
import pytest

# Point DATABASE_URL to a unique temporary test database per pytest process before importing app modules.
TEST_DB_PATH = Path(tempfile.gettempdir()) / f"portal_test_{os.getpid()}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["RETENTION_SCHEDULER_ENABLED"] = "false"
os.environ["ADMIN_PASSWORD"] = "admin12345"
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest"

from fastapi.testclient import TestClient  # noqa: E402
from app.database import Base, SessionLocal, assert_safe_database, engine, init_db  # noqa: E402

assert_safe_database()
from app.main import app  # noqa: E402
from app.services.admin_auth import seed_default_admin  # noqa: E402
from app.services.coding_service import seed_coding_bank  # noqa: E402
from app.services.question_selector import seed_mcq_bank  # noqa: E402
from app.services.rate_limiter import reset_in_memory_rate_limits  # noqa: E402
from app.services.runtime_settings import invalidate_settings_cache  # noqa: E402
from app.services.skill_service import seed_skill_taxonomy  # noqa: E402


def get_csrf_headers(client: TestClient) -> dict[str, str]:
    """Fetch a GET page so the client has a valid csrf_token cookie and return header."""
    client.get("/health")
    token = client.cookies.get("csrf_token", "")
    return {"X-CSRF-Token": token}


@pytest.fixture(autouse=True)
def reset_database():
    """Recreate a clean database schema and seed banks before each test."""
    reset_in_memory_rate_limits()
    invalidate_settings_cache()
    if TEST_DB_PATH.exists():
        import gc, time
        engine.dispose()
        gc.collect()
        for _ in range(10):
            try:
                TEST_DB_PATH.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.05)
    if TEST_DB_PATH.exists():
        Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    try:
        seed_default_admin(db)
        seed_skill_taxonomy(db)
        seed_mcq_bank(db)
        seed_coding_bank(db)
    finally:
        db.close()
    yield
    engine.dispose()
    if TEST_DB_PATH.exists():
        import gc, time
        gc.collect()
        for _ in range(5):
            try:
                TEST_DB_PATH.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.05)


@pytest.fixture()
def client():
    """Return a FastAPI TestClient."""
    with TestClient(app) as tc:
        yield tc
