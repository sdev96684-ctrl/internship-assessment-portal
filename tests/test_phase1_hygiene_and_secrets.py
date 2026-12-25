"""Phase 1 tests: database isolation guard, synthetic flagging, secrets guard, and clean export."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from app.config import BASE_DIR, Settings
from app.database import SessionLocal, assert_safe_database
from app.main import validate_startup_secrets
from app.models.candidate import Candidate
from app.routers.admin import _build_candidate_rows
from app.services.analytics import compute_portal_analytics


def test_assert_safe_database_blocks_portal_db():
    """assert_safe_database refuses portal.db and non-temp SQLite files."""
    with pytest.raises(RuntimeError, match="Refusing to run against real database"):
        assert_safe_database(f"sqlite:///{(BASE_DIR / 'portal.db').as_posix()}")

    with pytest.raises(RuntimeError, match="Refusing to run against non-temporary"):
        assert_safe_database(f"sqlite:///{(BASE_DIR / 'custom_prod.db').as_posix()}")


def test_script_aborts_when_pointed_at_portal_db():
    """Pointing smoke_test.py at portal.db via --db must abort immediately."""
    res = subprocess.run(
        [sys.executable, "scripts/smoke_test.py", "--db", str(BASE_DIR / "portal.db")],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    assert "Refusing to run against real database" in (res.stderr + res.stdout)


def test_synthetic_candidates_excluded_from_admin_and_analytics_by_default():
    """Synthetic rows are hidden from default admin rows and analytics, but visible when toggled."""
    db = SessionLocal()
    try:
        real_c = Candidate(
            full_name="Real Candidate",
            email="real_cand@domain.org",
            phone="9876543210",
            college="State Univ",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            is_synthetic=False,
            session_token="tok_real_1",
        )
        synth_c = Candidate(
            full_name="S_1_python_0",
            email="s_1_python_0@t.com",
            phone="9999999999",
            college="Synth Univ",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            is_synthetic=True,
            session_token="tok_synth_1",
        )
        db.add_all([real_c, synth_c])
        db.commit()

        default_rows = _build_candidate_rows(db)
        assert [r["candidate"].email for r in default_rows] == ["real_cand@domain.org"]

        all_rows = _build_candidate_rows(db, show_synthetic=True)
        assert {r["candidate"].email for r in all_rows} == {"real_cand@domain.org", "s_1_python_0@t.com"}

        analytics = compute_portal_analytics(db)
        assert analytics["funnel"]["registered"] == 1
    finally:
        db.close()


def test_non_dev_startup_refuses_default_secrets():
    """Non-development environments refuse default secret_key or admin_password."""
    prod_bad_key = Settings(environment="production", secret_key="change-me-in-production", admin_password="strong-password-123")
    with pytest.raises(RuntimeError, match="default SECRET_KEY or ADMIN_PASSWORD"):
        validate_startup_secrets(prod_bad_key)

    prod_bad_pw = Settings(environment="production", secret_key="a-real-random-secret-key", admin_password="admin12345")
    with pytest.raises(RuntimeError, match="default SECRET_KEY or ADMIN_PASSWORD"):
        validate_startup_secrets(prod_bad_pw)

    prod_ok = Settings(environment="production", secret_key="a-real-random-secret-key", admin_password="strong-password-123")
    validate_startup_secrets(prod_ok)


def test_export_project_excludes_secrets_and_databases(tmp_path: Path):
    """scripts/export_project.py produces a clean zip without .env, portal.db, uploads, or chroma_db."""
    from scripts.export_project import build_shareable_zip

    out_zip = tmp_path / "shareable.zip"
    _, count = build_shareable_zip(out_zip)
    assert count > 20
    with zipfile.ZipFile(out_zip, "r") as zf:
        names = zf.namelist()
    assert ".env" not in names
    assert not any(n.startswith("portal.db") for n in names)
    assert not any(n.startswith("uploads/") for n in names)
    assert not any("chroma_db" in n for n in names)
    assert ".env.example" in names
