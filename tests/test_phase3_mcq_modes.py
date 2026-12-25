"""Phase 3 tests: multistage_adaptive, fixed_all_visible, fully_adaptive, stage security, and tracking."""

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import create_app
from app.models.adaptive import CandidateSkillState
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ
from app.services.coding_service import seed_coding_bank
from app.services.question_selector import prepare_candidate_mcqs, seed_mcq_bank
from app.services.runtime_settings import invalidate_settings_cache, seed_runtime_settings, update_runtime_settings
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import seed_track_scopes


def _setup_client_and_db(tmp_path: Path):
    db_file = tmp_path / "phase3.db"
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


def _create_ready_candidate(db, email: str, token: str, track: str = "python") -> Candidate:
    cand = Candidate(
        full_name="Stage Tester",
        email=email,
        phone="9876500001",
        college="Test Univ",
        degree="B.Tech CS",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        consent_given=True,
        track=track,
        resume_status="NO_RESUME",
        exam_status="READY",
        session_token=token,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)
    return cand


def test_multistage_adaptive_flow_security_and_tracking(tmp_path: Path) -> None:
    client, db = _setup_client_and_db(tmp_path)
    update_runtime_settings(db, {"exam_mode": "multistage_adaptive", "mcq_stage_count": 3}, admin_username="admin")

    with patch("app.services.question_selector.EmbeddingDeduplicator.is_duplicate_and_add", return_value=False):
        cand_strong = _create_ready_candidate(db, "strong@example.com", "tok_strong")
        prepare_candidate_mcqs(db, cand_strong)

    client.cookies.set("candidate_session", "tok_strong")
    r_start = client.post("/exam/mcq/start", follow_redirects=False)
    assert r_start.status_code == 303

    # Future stage cannot be fetched early
    r_future = client.get("/api/mcq/state?stage=2")
    assert r_future.status_code == 403

    r_s1 = client.get("/api/mcq/state")
    assert r_s1.status_code == 200
    s1 = r_s1.json()
    assert s1["exam_mode"] == "multistage_adaptive"
    assert s1["current_stage"] == 1
    assert s1["total_stages"] == 3
    assert s1["total_questions"] == 12
    assert len(s1["questions"]) == 4

    # Never leak answers or admin-only telemetry
    raw_s1 = r_s1.text
    assert "correct_index" not in raw_s1
    assert "explanation" not in raw_s1
    assert "active_view_ms" not in raw_s1
    assert "answer_change_count" not in raw_s1

    # Free navigation: answer last question first, change it, mark for review, log view time
    q_last = s1["questions"][-1]
    q_db = db.query(CandidateMCQ).filter(CandidateMCQ.id == q_last["assignment_id"]).first()
    assert q_db is not None
    wrong_opt = (q_db.correct_index + 1) % 4
    assert client.post("/api/mcq/answer", json={"assignment_id": q_last["assignment_id"], "selected_index": wrong_opt}).status_code == 200
    assert client.post("/api/mcq/answer", json={"assignment_id": q_last["assignment_id"], "selected_index": q_db.correct_index}).status_code == 200
    assert client.post("/api/mcq/mark-review", json={"assignment_id": q_last["assignment_id"], "marked_for_review": True}).status_code == 200
    assert client.post("/api/mcq/view-time", json={"assignment_id": q_last["assignment_id"], "view_delta_ms": 4200}).status_code == 200

    db.refresh(q_db)
    assert q_db.answer_change_count == 1
    assert q_db.marked_for_review is True
    assert q_db.active_view_ms == 4200

    # Answer all remaining Stage 1 questions RIGHT
    for q in s1["questions"][:-1]:
        row = db.query(CandidateMCQ).filter(CandidateMCQ.id == q["assignment_id"]).first()
        assert row is not None
        assert client.post("/api/mcq/answer", json={"assignment_id": q["assignment_id"], "selected_index": row.correct_index}).status_code == 200

    # Lock Stage 1 -> advances to Stage 2
    r_lock1 = client.post("/api/mcq/lock-stage")
    assert r_lock1.status_code == 200
    lock1 = r_lock1.json()
    assert lock1["completed"] is False
    assert lock1["current_stage"] == 2

    # Cannot modify Stage 1 after locking
    assert client.post("/api/mcq/answer", json={"assignment_id": q_last["assignment_id"], "selected_index": 0}).status_code == 403

    r_s2 = client.get("/api/mcq/state")
    assert r_s2.status_code == 200
    s2 = r_s2.json()
    assert s2["current_stage"] == 2
    assert len(s2["questions"]) == 4

    # Strong candidate's skill levels after Stage 1 should be raised (>= 4)
    strong_levels = [s.current_level for s in db.query(CandidateSkillState).filter(CandidateSkillState.candidate_id == cand_strong.id).all()]
    assert any(lvl >= 4 for lvl in strong_levels)

    # Lock Stage 2 -> Stage 3, then Lock Stage 3 -> completes Round 1
    r_lock2 = client.post("/api/mcq/lock-stage")
    assert r_lock2.status_code == 200
    assert r_lock2.json()["current_stage"] == 3

    r_lock3 = client.post("/api/mcq/lock-stage")
    assert r_lock3.status_code == 200
    lock3 = r_lock3.json()
    assert lock3["completed"] is True
    assert lock3["next_url"] == "/exam/coding"

    # Zero duplicate question IDs
    all_qids = [r.question_id for r in db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand_strong.id).all()]
    assert len(all_qids) == 12
    assert len(set(all_qids)) == 12

    # Compare with weak candidate who answers Stage 1 all WRONG
    with patch("app.services.question_selector.EmbeddingDeduplicator.is_duplicate_and_add", return_value=False):
        cand_weak = _create_ready_candidate(db, "weak@example.com", "tok_weak")
        prepare_candidate_mcqs(db, cand_weak)

    client.cookies.set("candidate_session", "tok_weak")
    client.post("/exam/mcq/start", follow_redirects=False)
    w_s1 = client.get("/api/mcq/state").json()
    for q in w_s1["questions"]:
        row = db.query(CandidateMCQ).filter(CandidateMCQ.id == q["assignment_id"]).first()
        assert row is not None
        client.post("/api/mcq/answer", json={"assignment_id": q["assignment_id"], "selected_index": (row.correct_index + 1) % 4})
    client.post("/api/mcq/lock-stage")
    w_s2 = client.get("/api/mcq/state").json()
    weak_levels = [s.current_level for s in db.query(CandidateSkillState).filter(CandidateSkillState.candidate_id == cand_weak.id).all()]
    assert any(lvl <= 2 for lvl in weak_levels)
    assert [q["assignment_id"] for q in w_s2["questions"]] != [q["assignment_id"] for q in s2["questions"]]
    db.close()


def test_fixed_all_visible_mode(tmp_path: Path) -> None:
    client, db = _setup_client_and_db(tmp_path)
    update_runtime_settings(db, {"exam_mode": "fixed_all_visible"}, admin_username="admin")

    with patch("app.services.question_selector.EmbeddingDeduplicator.is_duplicate_and_add", return_value=False):
        cand = _create_ready_candidate(db, "fixed@example.com", "tok_fixed")
        prepare_candidate_mcqs(db, cand)

    client.cookies.set("candidate_session", "tok_fixed")
    client.post("/exam/mcq/start", follow_redirects=False)
    st = client.get("/api/mcq/state").json()
    assert st["exam_mode"] == "fixed_all_visible"
    assert st["current_stage"] == 1
    assert st["total_stages"] == 1
    assert len(st["questions"]) == 12

    res = client.post("/api/mcq/lock-stage").json()
    assert res["completed"] is True
    assert res["next_url"] == "/exam/coding"
    db.close()


def test_fixed_all_visible_renders_all_n_questions_on_one_page(tmp_path: Path) -> None:
    """Verify fixed_all_visible exposes all N questions with 4 options each and zero answer leaks."""
    client, db = _setup_client_and_db(tmp_path)
    update_runtime_settings(db, {"exam_mode": "fixed_all_visible"}, admin_username="admin")

    with patch("app.services.question_selector.EmbeddingDeduplicator.is_duplicate_and_add", return_value=False):
        cand = _create_ready_candidate(db, "onepage@example.com", "tok_onepage")
        prepare_candidate_mcqs(db, cand)

    client.cookies.set("candidate_session", "tok_onepage")
    client.post("/exam/mcq/start", follow_redirects=False)

    html_resp = client.get("/exam/mcq")
    assert html_resp.status_code == 200
    assert 'id="all-questions-view"' in html_resp.text
    assert 'id="all-questions-list"' in html_resp.text
    assert "correct_index" not in html_resp.text

    st = client.get("/api/mcq/state").json()
    assert st["exam_mode"] == "fixed_all_visible"
    n_total = st["total_questions"]
    assert n_total == 12
    assert len(st["questions"]) == n_total
    for q in st["questions"]:
        assert len(q["options"]) == 4
        assert "correct_index" not in q
        assert "explanation" not in q
        assert "difficulty" not in q
        assert "difficulty_level" not in q
    db.close()
