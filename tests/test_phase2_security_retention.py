"""Tests for Phase 2: retention cleanup, legal hold, CSRF, rate limiting, and session hardening."""

from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models import Candidate
from app.services.retention import purge_expired_candidates
from tests.conftest import get_csrf_headers


def test_retention_cleanup_deletes_old_data_and_respects_legal_hold(tmp_path):
    """Prove retention deletes old records + resume files, supports dry-run, and skips legal_hold."""
    old_resume = tmp_path / "old_resume.pdf"
    old_resume.write_bytes(b"%PDF-1.4 old")
    hold_resume = tmp_path / "hold_resume.pdf"
    hold_resume.write_bytes(b"%PDF-1.4 hold")

    now = datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        c_old = Candidate(
            full_name="Old Candidate",
            email="old@example.com",
            phone="9999999991",
            college="NIT",
            degree="BTech",
            graduation_year=2025,
            cgpa_or_percentage="8.0",
            consent_given=True,
            resume_path=str(old_resume),
            legal_hold=False,
            created_at=now - timedelta(days=95),
        )
        c_hold = Candidate(
            full_name="Hold Candidate",
            email="hold@example.com",
            phone="9999999992",
            college="NIT",
            degree="BTech",
            graduation_year=2025,
            cgpa_or_percentage="8.0",
            consent_given=True,
            resume_path=str(hold_resume),
            legal_hold=True,
            created_at=now - timedelta(days=120),
        )
        c_fresh = Candidate(
            full_name="Fresh Candidate",
            email="fresh@example.com",
            phone="9999999993",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            legal_hold=False,
            created_at=now - timedelta(days=5),
        )
        db.add_all([c_old, c_hold, c_fresh])
        db.commit()
        old_id, hold_id, fresh_id = c_old.id, c_hold.id, c_fresh.id

        # Dry-run must preview without deleting anything
        dry_res = purge_expired_candidates(db, retention_days=90, dry_run=True)
        assert dry_res["removed_count"] == 1
        assert dry_res["skipped_legal_hold"] == 1
        assert old_resume.exists()
        assert db.query(Candidate).filter(Candidate.id == old_id).first() is not None

        # Real run deletes c_old + its file, keeps c_hold and c_fresh
        real_res = purge_expired_candidates(db, retention_days=90, dry_run=False)
        assert real_res["removed_count"] == 1
        assert real_res["skipped_legal_hold"] == 1
        assert not old_resume.exists()
        assert hold_resume.exists()
        assert db.query(Candidate).filter(Candidate.id == old_id).first() is None
        assert db.query(Candidate).filter(Candidate.id == hold_id).first() is not None
        assert db.query(Candidate).filter(Candidate.id == fresh_id).first() is not None
    finally:
        db.close()


def test_csrf_blocks_missing_token_and_allows_valid_token(client):
    """Verify state-changing requests require a matching signed CSRF token."""
    r_no_csrf = client.post(
        "/admin/login",
        data={"username": "admin", "password": "admin12345"},
        follow_redirects=False,
    )
    assert r_no_csrf.status_code == 403

    headers = get_csrf_headers(client)
    r_with_csrf = client.post(
        "/admin/login",
        data={"username": "admin", "password": "admin12345"},
        headers=headers,
        follow_redirects=False,
    )
    assert r_with_csrf.status_code == 303


def test_rate_limit_blocks_excessive_login_attempts(client, monkeypatch):
    """Verify repeated login attempts exceed RATE_LIMIT_LOGIN and return HTTP 429."""
    monkeypatch.setattr("app.services.rate_limiter.time.time", lambda: 1700000010.0)
    headers = get_csrf_headers(client)
    limit = get_settings().rate_limit_login
    for _ in range(limit):
        r = client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong"},
            headers=headers,
        )
        assert r.status_code == 401

    r_blocked = client.post(
        "/admin/login",
        data={"username": "admin", "password": "wrong"},
        headers=headers,
    )
    assert r_blocked.status_code == 429
    assert "Retry-After" in r_blocked.headers


def test_admin_login_rotates_token_and_expired_candidate_session_is_rejected(client):
    """Verify admin token rotation on login and candidate session expiry enforcement."""
    headers = get_csrf_headers(client)

    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)
    token1 = client.cookies.get("admin_session")
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)
    token2 = client.cookies.get("admin_session")
    assert token1 and token2 and token1 != token2

    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Expired Session",
            email="exp@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.0",
            consent_given=True,
            session_token="tok_expired_session",
            session_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        db.add(cand)
        db.commit()
    finally:
        db.close()

    client.cookies.set("candidate_session", "tok_expired_session")
    r_res = client.get("/resume", follow_redirects=False)
    assert r_res.status_code == 303 and r_res.headers["location"] == "/"
