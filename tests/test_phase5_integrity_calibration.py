"""Phase 5 tests: integrity calibration, fast_correct_hard length & repeat rules, PrintScreen dedup, and labels."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.models.candidate import Candidate
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.admin_auth import seed_default_admin
from app.services.coding_service import seed_coding_bank
from app.services.integrity import compute_integrity_indicator
from app.services.question_selector import seed_mcq_bank
from app.services.runtime_settings import invalidate_settings_cache, seed_runtime_settings
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import seed_track_scopes


def _setup(tmp_path: Path):
    db_file = tmp_path / "phase5.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    db = TestingSession()
    seed_default_admin(db)
    seed_runtime_settings(db)
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    seed_mcq_bank(db)
    seed_coding_bank(db)
    invalidate_settings_cache()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    client.get("/health")
    csrf = client.cookies.get("csrf_token", "")
    if csrf:
        client.headers.update({"X-CSRF-Token": csrf})
    return client, db


def test_normal_paced_vs_single_vs_repeated_fast_correct_hard(tmp_path: Path) -> None:
    client, db = _setup(tmp_path)
    q_hard = (
        db.query(MCQQuestion)
        .filter(MCQQuestion.track == "python", MCQQuestion.difficulty_level >= 4)
        .first()
    )
    if not q_hard:
        q_hard = db.query(MCQQuestion).filter(MCQQuestion.track == "python").first()
        assert q_hard is not None
        q_hard.difficulty_level = 4
        db.commit()

    # Candidate A: normal-paced (12s view time) -> zero fast_correct_hard
    now = datetime.now(timezone.utc)
    cand_a = Candidate(
        full_name="Normal Pace",
        email="normal_pace@example.com",
        phone="9876522221",
        college="Test Univ",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        consent_given=True,
        track="python",
        resume_status="NO_RESUME",
        exam_status="MCQ_IN_PROGRESS",
        session_token="tok_pace_a",
    )
    db.add(cand_a)
    db.commit()
    db.refresh(cand_a)
    db.add(
        ExamSession(
            candidate_id=cand_a.id,
            exam_mode="multistage_adaptive",
            mcq_started_at=now - timedelta(seconds=20),
            mcq_deadline_at=now + timedelta(minutes=15),
        )
    )
    assign_a = CandidateMCQ(
        candidate_id=cand_a.id,
        question_id=q_hard.id,
        order_index=1,
        stage_number=1,
        shuffled_options_json=q_hard.options_json,
        correct_index=q_hard.correct_index,
        source_type="bank",
        active_view_ms=12000,
    )
    db.add(assign_a)
    db.commit()
    db.refresh(assign_a)

    client.cookies.set("candidate_session", "tok_pace_a")
    assert client.post("/api/mcq/answer", json={"assignment_id": assign_a.id, "selected_index": assign_a.correct_index}).status_code == 200
    assert db.query(TabSwitchEvent).filter(TabSwitchEvent.candidate_id == cand_a.id, TabSwitchEvent.event_type == "fast_correct_hard").count() == 0

    # Candidate B: 1 fast correct hard (1.5s) -> low single weight (0.5) & expected/actual in details
    cand_b = Candidate(
        full_name="Single Fast",
        email="single_fast@example.com",
        phone="9876522222",
        college="Test Univ",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        consent_given=True,
        track="python",
        resume_status="NO_RESUME",
        exam_status="MCQ_IN_PROGRESS",
        session_token="tok_pace_b",
    )
    db.add(cand_b)
    db.commit()
    db.refresh(cand_b)
    db.add(
        ExamSession(
            candidate_id=cand_b.id,
            exam_mode="multistage_adaptive",
            mcq_started_at=now - timedelta(seconds=2),
            mcq_deadline_at=now + timedelta(minutes=15),
        )
    )
    assign_b = CandidateMCQ(
        candidate_id=cand_b.id,
        question_id=q_hard.id,
        order_index=1,
        stage_number=1,
        shuffled_options_json=q_hard.options_json,
        correct_index=q_hard.correct_index,
        source_type="bank",
        active_view_ms=1500,
    )
    db.add(assign_b)
    db.commit()
    db.refresh(assign_b)

    client.cookies.set("candidate_session", "tok_pace_b")
    assert client.post("/api/mcq/answer", json={"assignment_id": assign_b.id, "selected_index": assign_b.correct_index}).status_code == 200
    fch_ev = db.query(TabSwitchEvent).filter(TabSwitchEvent.candidate_id == cand_b.id, TabSwitchEvent.event_type == "fast_correct_hard").first()
    assert fch_ev is not None
    assert "expected" in (fch_ev.details or "") and "actual" in (fch_ev.details or "")

    ind_single = compute_integrity_indicator(db, cand_b.id)
    assert ind_single["weight_by_type"]["fast_correct_hard"] == 0.5
    assert ind_single["level"] == "Low"

    # Add 2 more fast_correct_hard (total 3 -> repeat pattern -> 3.0 each = 9.0)
    db.add(TabSwitchEvent(candidate_id=cand_b.id, round_name="mcq", event_type="fast_correct_hard", duration_ms=1800, details="L4 correct"))
    db.add(TabSwitchEvent(candidate_id=cand_b.id, round_name="mcq", event_type="fast_correct_hard", duration_ms=1900, details="L4 correct"))
    db.commit()
    ind_repeat = compute_integrity_indicator(db, cand_b.id)
    assert ind_repeat["weight_by_type"]["fast_correct_hard"] == 9.0
    assert ind_repeat["level"] == "Moderate"
    db.close()


def test_screenshot_focus_dedup_and_admin_labels(tmp_path: Path) -> None:
    client, db = _setup(tmp_path)
    cand = Candidate(
        full_name="Dedup Tester",
        email="dedup_test@example.com",
        phone="9876522223",
        college="Test Univ",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        consent_given=True,
        track="python",
        resume_status="NO_RESUME",
        exam_status="COMPLETED",
        session_token="tok_dedup",
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    t0 = datetime.now(timezone.utc)
    db.add(TabSwitchEvent(candidate_id=cand.id, round_name="mcq", event_type="screenshot_attempt", details="Key: PrintScreen", occurred_at=t0))
    db.add(TabSwitchEvent(candidate_id=cand.id, round_name="mcq", event_type="focus_lost", duration_ms=541, details="Duration: 0.54s", occurred_at=t0 + timedelta(milliseconds=200)))
    db.commit()

    ind = compute_integrity_indicator(db, cand.id)
    # One action must never create two signals
    assert ind["total_events"] == 1
    assert ind["score"] == 2.0
    assert ind["total_focus_lost_sec"] == 0.0
    assert "High starts above" in ind["score_label"]

    s = get_settings()
    client.post("/admin/login", data={"username": s.admin_username, "password": s.admin_password}, follow_redirects=False)
    r_adm = client.get(f"/admin/candidates/{cand.id}/integrity")
    assert r_adm.status_code == 200
    assert "s away" not in r_adm.text
    assert "Focus lost:" in r_adm.text
    assert "How this score is calculated" in r_adm.text
    db.close()
