"""Phase 1 stability tests (P1): Pool Health, track-enable gate, and never-open-empty hold page."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import MCQQuestion
from app.services.pool_health import evaluate_pool_health, is_track_selectable
from app.tracks import list_tracks
from tests.conftest import get_csrf_headers


def test_pool_health_all_tracks_ok_and_critical_when_aptitude_empty() -> None:
    from app.services.aptitude_service import seed_aptitude_questions
    from app.services.theory_service import seed_theory_questions

    with SessionLocal() as db:
        seed_aptitude_questions(db)
        seed_theory_questions(db)
        health = evaluate_pool_health(db)
        assert health["critical_tracks"] == 0
        assert health["shared_sql_count"] >= 14
        for spec in list_tracks():
            assert is_track_selectable(db, spec.key), f"Expected {spec.key} selectable"

        # Disable all aptitude questions -> every track must become critical & unselectable
        db.query(MCQQuestion).filter(MCQQuestion.section_type == "aptitude").update({"is_active": False})
        db.commit()
        health2 = evaluate_pool_health(db)
        assert health2["critical_tracks"] == len(list_tracks())
        for spec in list_tracks():
            assert not is_track_selectable(db, spec.key)


def test_empty_aptitude_renders_hold_page_never_empty_exam(client) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.query(MCQQuestion).filter(MCQQuestion.section_type == "aptitude").update({"is_active": False})
        cand = Candidate(
            full_name="Hold Page Test",
            email="holdpage@example.com",
            phone="9990001234",
            college="T",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.0",
            consent_given=True,
            track="dotnet_developer",
            exam_status="READY",
            session_token="hold-page-tok",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.flush()
        db.add(ExamSession(candidate_id=cand.id, aptitude_target_count=5, aptitude_time_limit_minutes=7))
        db.commit()

    client.cookies.set("candidate_session", "hold-page-tok")
    resp = client.get("/exam/aptitude")
    assert resp.status_code == 503
    assert "Preparing Aptitude" in resp.text
    assert "0 / 5 ready" in resp.text
    assert "Retry Now" in resp.text


def test_admin_pool_health_page_renders(client) -> None:
    settings = get_settings()
    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": settings.admin_username, "password": settings.admin_password}, headers=headers)
    page = client.get("/admin/pool-health")
    assert page.status_code == 200
    assert "Question Pool Health" in page.text
    assert ".NET Developer" in page.text
    assert "Shared SQL" in page.text
