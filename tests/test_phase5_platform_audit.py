"""Phase 5 tests: platform audit zero-findings gate and reversible migrations on a DB copy."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from app.config import BASE_DIR
from app.database import SessionLocal
from app.services.runtime_settings import seed_runtime_settings
from scripts.platform_audit import run_audit


def test_platform_audit_zero_unallowlisted_findings():
    """scripts/platform_audit.py must report zero non-allowlisted findings on the isolated test DB."""
    db = SessionLocal()
    try:
        seed_runtime_settings(db)
    finally:
        db.close()
    from tests.conftest import TEST_DB_PATH

    test_db = TEST_DB_PATH
    allowlist = BASE_DIR / "data" / "platform_audit_allowlist.json"
    findings, _ = run_audit(test_db, allowlist)
    assert not findings, "Platform audit findings:\n" + "\n".join(
        f"{f.check} | {f.location} | {f.detail}" for f in findings
    )


def test_migrations_up_and_down_on_portal_db_copy(tmp_path: Path):
    """Run alembic downgrade to pre-sections and upgrade back to head on a copy of portal.db."""
    src = BASE_DIR / "portal.db"
    if not src.exists():
        return
    copy_db = tmp_path / "portal_copy.db"
    shutil.copy2(src, copy_db)
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{copy_db.as_posix()}"}

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "a1b2c3d4e5f6"],
        cwd=str(BASE_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr

    up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BASE_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up.returncode == 0, up.stderr
