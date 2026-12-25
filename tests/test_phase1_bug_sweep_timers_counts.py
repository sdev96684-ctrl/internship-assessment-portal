"""Phase 1 bug-sweep tests: server-side section_guard, timers, sweeper, counts, idempotency, and invariants."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.services.aptitude_service import prepare_candidate_aptitude
from app.services.coding_service import assign_coding_problems, seed_coding_bank
from app.services.question_selector import prepare_candidate_mcqs, seed_mcq_bank
from app.services.section_guard import check_invariants, sweep_expired_sections
from app.services.theory_service import prepare_candidate_theory, seed_theory_questions
from app.services.track_scope_service import seed_track_scopes
from tests.conftest import get_csrf_headers


def _create_candidate_and_session(
    db,
    *,
    token: str,
    track: str = "salesforce_developer",
    extra_time_minutes: int = 0,
) -> tuple[Candidate, ExamSession]:
    now = datetime.now(timezone.utc)
    cand = Candidate(
        full_name=f"Timer Test {token}",
        email=f"{token}@example.com",
        phone="9990001111",
        college="Test Univ",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        consent_given=True,
        track=track,
        exam_status="APTITUDE_IN_PROGRESS",
        extra_time_minutes=extra_time_minutes,
        session_token=token,
        session_expires_at=now + timedelta(hours=3),
    )
    db.add(cand)
    db.flush()
    sess = ExamSession(
        candidate_id=cand.id,
        aptitude_target_count=5,
        aptitude_time_limit_minutes=7,
        theory_target_count=5,
        theory_time_limit_minutes=15,
        mcq_target_count=12,
        mcq_time_limit_minutes=15,
        coding_target_count=3,
        coding_time_limit_minutes=40,
    )
    db.add(sess)
    db.commit()
    db.refresh(cand)
    db.refresh(sess)
    return cand, sess


def test_late_saves_rejected_409_and_not_graded_across_all_sections(client) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        seed_track_scopes(db)
        seed_mcq_bank(db)
        seed_theory_questions(db)
        seed_coding_bank(db)

        cand, sess = _create_candidate_and_session(db, token="late-all-sec")

        # 1. Aptitude: started 10m ago, deadline 10s ago
        prepare_candidate_aptitude(db, cand)
        sess.aptitude_started_at = now - timedelta(minutes=10)
        sess.aptitude_deadline_at = now - timedelta(seconds=10)
        cand.exam_status = "APTITUDE_IN_PROGRESS"
        db.commit()
        apt_row = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "aptitude").first()
        assert apt_row is not None
        apt_id = apt_row.id

    client.cookies.set("candidate_session", "late-all-sec")
    headers = get_csrf_headers(client)
    r_apt = client.post("/api/aptitude/answer", json={"assignment_id": apt_id, "selected_index": 1}, headers=headers)
    assert r_apt.status_code == 409
    d_apt = r_apt.json()
    assert d_apt["code"] == "section_expired"
    assert d_apt["next_url"] == "/exam/theory"

    with SessionLocal() as db:
        apt_after = db.query(CandidateMCQ).filter(CandidateMCQ.id == apt_id).first()
        assert apt_after.selected_index is None
        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        assert sess.aptitude_submitted_at is not None

        # 2. Theory: prepare, save 1 early draft, then expire
        prepare_candidate_theory(db, cand)
        th_rows = db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == cand.id).order_by(CandidateTheoryAnswer.order_index).all()
        assert len(th_rows) == 5
        th_rows[0].answer_text = "Early saved draft before deadline."
        th_rows[0].char_count = len(th_rows[0].answer_text)
        th_rows[1].answer_text = ""
        sess.theory_started_at = now - timedelta(minutes=20)
        sess.theory_deadline_at = now - timedelta(seconds=5)
        cand.exam_status = "THEORY_IN_PROGRESS"
        db.commit()
        th1_id = th_rows[1].id

    r_th_draft = client.post("/api/theory/draft", json={"answer_id": th1_id, "answer_text": "Late text that must NOT be saved"}, headers=headers)
    assert r_th_draft.status_code == 409
    assert r_th_draft.json()["code"] == "section_expired"
    assert r_th_draft.json()["next_url"] == "/exam/mcq"

    r_th_submit = client.post("/api/theory/submit", json={"answers": [{"answer_id": th1_id, "answer_text": "Late submit text"}]}, headers=headers)
    assert r_th_submit.status_code == 409
    assert r_th_submit.json()["code"] == "section_expired"

    with SessionLocal() as db:
        th1_after = db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.id == th1_id).first()
        assert (th1_after.answer_text or "") == ""
        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        assert sess.theory_submitted_at is not None

        # 3. Technical MCQ: prepare, then expire
        prepare_candidate_mcqs(db, cand, use_existing_only=True)
        sess.mcq_started_at = now - timedelta(minutes=20)
        sess.mcq_deadline_at = now - timedelta(seconds=5)
        cand.exam_status = "MCQ_IN_PROGRESS"
        db.commit()
        mcq_row = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "technical_mcq").first()
        assert mcq_row is not None
        mcq_id = mcq_row.id

    r_mcq = client.post("/api/mcq/answer", json={"assignment_id": mcq_id, "selected_index": 2}, headers=headers)
    assert r_mcq.status_code == 409
    assert r_mcq.json()["code"] == "section_expired"
    assert r_mcq.json()["next_url"] == "/exam/coding"

    with SessionLocal() as db:
        cand = db.query(Candidate).filter(Candidate.id == cand.id).first()
        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        mcq_after = db.query(CandidateMCQ).filter(CandidateMCQ.id == mcq_id).first()
        assert mcq_after.selected_index is None

        # 4. Coding: assign, then expire; test run, snapshot, submit-problem, finish
        assign_coding_problems(db, cand, target_count=3)
        sess.coding_started_at = now - timedelta(minutes=45)
        sess.coding_deadline_at = now - timedelta(seconds=5)
        cand.exam_status = "CODING_IN_PROGRESS"
        db.commit()
        cod_row = db.query(CandidateCodingProblem).filter(CandidateCodingProblem.candidate_id == cand.id).first()
        assert cod_row is not None
        cod_id = cod_row.id

    for url, body in [
        ("/api/coding/run", {"assignment_id": cod_id, "code": "def f(): return 1"}),
        ("/api/coding/snapshot", {"assignment_id": cod_id, "code": "def f(): return 1", "trigger": "idle"}),
        ("/api/coding/submit-problem", {"assignment_id": cod_id, "code": "def f(): return 1"}),
        ("/api/coding/finish", {}),
    ]:
        r_cod = client.post(url, json=body, headers=headers)
        assert r_cod.status_code == 409, f"Expected 409 on {url}, got {r_cod.status_code}"
        assert r_cod.json()["code"] == "section_expired"
        assert r_cod.json()["next_url"] == "/complete"

    with SessionLocal() as db:
        late_events = db.query(TabSwitchEvent).filter(
            TabSwitchEvent.candidate_id == cand.id,
            TabSwitchEvent.event_type == "late_attempt",
        ).count()
        assert late_events >= 5


def test_boundary_same_second_extra_time_and_sweeper(client) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        seed_track_scopes(db)
        seed_mcq_bank(db)
        cand, sess = _create_candidate_and_session(db, token="boundary-extra", extra_time_minutes=0)
        prepare_candidate_aptitude(db, cand)
        sess.aptitude_started_at = now - timedelta(minutes=5)
        # Boundary: deadline 2 seconds in future -> allowed
        sess.aptitude_deadline_at = now + timedelta(seconds=2)
        db.commit()
        apt_row = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "aptitude").first()
        apt_id = apt_row.id

    client.cookies.set("candidate_session", "boundary-extra")
    headers = get_csrf_headers(client)
    r_ok = client.post("/api/aptitude/answer", json={"assignment_id": apt_id, "selected_index": 0}, headers=headers)
    assert r_ok.status_code == 200

    # Extra time extends an expired deadline dynamically
    with SessionLocal() as db:
        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        sess.aptitude_deadline_at = now - timedelta(seconds=30)
        cand_db = db.query(Candidate).filter(Candidate.id == cand.id).first()
        cand_db.extra_time_minutes = 5
        db.commit()

    r_extra = client.get("/api/aptitude/state")
    assert r_extra.status_code == 200
    assert r_extra.json()["remaining_seconds"] > 60

    # Sweeper locks expired sections when browser is closed
    with SessionLocal() as db:
        cand_db = db.query(Candidate).filter(Candidate.id == cand.id).first()
        cand_db.extra_time_minutes = 0
        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        sess.aptitude_deadline_at = now - timedelta(seconds=5)
        db.commit()

        locked = sweep_expired_sections(db)
        assert locked == 1
        db.refresh(sess)
        assert sess.aptitude_submitted_at is not None

    # Subsequent read on /api/aptitude/state returns 409 section_expired with next_url (no late_attempt logged)
    r_after = client.get("/api/aptitude/state")
    assert r_after.status_code == 409
    assert r_after.json()["code"] == "section_expired"
    assert r_after.json()["next_url"] == "/exam/theory"
    with SessionLocal() as db:
        assert db.query(TabSwitchEvent).filter(
            TabSwitchEvent.candidate_id == cand.id,
            TabSwitchEvent.event_type == "late_attempt",
        ).count() == 0


def test_idempotent_prepare_unique_constraints_and_admin_health_banner(client) -> None:
    with SessionLocal() as db:
        seed_track_scopes(db)
        seed_mcq_bank(db)
        seed_theory_questions(db)
        seed_coding_bank(db)
        cand, sess = _create_candidate_and_session(db, token="idemp-uniq")

        prepare_candidate_aptitude(db, cand)
        prepare_candidate_aptitude(db, cand)
        assert db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "aptitude").count() == 5

        prepare_candidate_theory(db, cand)
        prepare_candidate_theory(db, cand)
        assert db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == cand.id).count() == 5

        prepare_candidate_mcqs(db, cand, use_existing_only=True)
        prepare_candidate_mcqs(db, cand, use_existing_only=True)
        assert db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "technical_mcq").count() == 12

        assign_coding_problems(db, cand, target_count=3)
        assign_coding_problems(db, cand, target_count=3)
        assert db.query(CandidateCodingProblem).filter(CandidateCodingProblem.candidate_id == cand.id).count() == 3

        # Unique DB constraint prevents duplicate question assignment
        first_th = db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == cand.id).first()
        db.add(CandidateTheoryAnswer(candidate_id=cand.id, question_id=first_th.question_id, order_index=99, max_score=1.0))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Invariant violation shows Exam health banner on admin candidate detail page
        sess.theory_started_at = datetime.now(timezone.utc)
        sess.theory_target_count = 99  # deliberate mismatch
        db.commit()
        violations = check_invariants(db, cand, sess, stage="test")
        assert violations

    settings = get_settings()
    headers = get_csrf_headers(client)
    login_resp = client.post("/admin/login", data={"username": settings.admin_username, "password": settings.admin_password}, headers=headers)
    assert login_resp.status_code in (200, 303)
    page = client.get(f"/admin/candidates/{cand.id}/overview")
    assert page.status_code == 200
    assert "exam-health-banner" in page.text
    assert "Exam health" in page.text
