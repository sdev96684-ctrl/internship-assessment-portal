"""Tests for Phase 9: analytics, human reviewer feedback, integrity indicator, and extra-time accommodations."""

from datetime import datetime, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models import Candidate, CandidateMCQ, ExamSession, ReviewerFeedback, TabSwitchEvent
from app.services.integrity import compute_integrity_indicator
from app.services.question_selector import prepare_candidate_mcqs
from tests.conftest import get_csrf_headers


def test_admin_analytics_and_reviewer_feedback_and_extra_time(client):
    """Verify /admin/analytics, human rubric feedback, and extra-time accommodations."""
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Analytics Candidate",
            email="ana@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            exam_status="COMPLETED",
            session_token="tok_ana_1",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        db.add(
            ExamSession(
                candidate_id=cand.id,
                mcq_total_score=10,
                mcq_total_questions=12,
                mcq_submitted_at=datetime.now(timezone.utc),
                coding_score_percent=80.0,
                coding_submitted_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        cid = cand.id
    finally:
        db.close()

    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)

    r_ana = client.get("/admin/analytics")
    assert r_ana.status_code == 200
    assert "MCQ Score Distribution" in r_ana.text

    # Save human rubric feedback
    r_fb = client.post(
        f"/admin/candidates/{cid}/feedback",
        data={
            "correctness_score": 5,
            "readability_score": 4,
            "approach_score": 5,
            "comments": "Clean O(n) hash map solution.",
        },
        headers=headers,
        follow_redirects=False,
    )
    assert r_fb.status_code == 303

    # Set 15 minutes extra time accommodation
    r_et = client.post(
        f"/admin/candidates/{cid}/extra-time",
        data={"extra_time_minutes": 15},
        headers=headers,
        follow_redirects=False,
    )
    assert r_et.status_code == 303

    db = SessionLocal()
    try:
        fb = db.query(ReviewerFeedback).filter(ReviewerFeedback.candidate_id == cid).first()
        assert fb is not None and fb.correctness_score == 5 and "Clean O(n)" in fb.comments
        c_row = db.query(Candidate).filter(Candidate.id == cid).first()
        assert c_row.extra_time_minutes == 15
    finally:
        db.close()


def test_extra_time_extends_mcq_deadline_and_integrity_signals_logged(client):
    """Verify extra_time_minutes extends server deadline and rapid/IP-change signals are recorded."""
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Accommodated User",
            email="extra@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            resume_status="FALLBACK",
            track="python",
            extra_time_minutes=10,
            session_token="tok_extra_1",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        prepare_candidate_mcqs(db, cand)
        cid = cand.id
    finally:
        db.close()

    client.cookies.set("candidate_session", "tok_extra_1")
    headers = get_csrf_headers(client)
    client.post("/exam/mcq/start", headers=headers, follow_redirects=False)

    state = client.get("/api/mcq/state").json()
    expected_min_sec = (get_settings().mcq_time_limit_minutes + 10) * 60 - 30
    assert state["remaining_seconds"] >= expected_min_sec

    # Ensure Question 1 has a >=60-char stem so rapid_answer triggers deterministically
    aid = state["questions"][0]["assignment_id"]
    db = SessionLocal()
    try:
        from app.models.mcq import CandidateMCQ, MCQQuestion
        a_row = db.query(CandidateMCQ).filter(CandidateMCQ.id == aid).first()
        q_row = db.query(MCQQuestion).filter(MCQQuestion.id == a_row.question_id).first()
        if len((q_row.question_text or "").strip()) < 60:
            q_row.question_text = (q_row.question_text or "") + " (Please evaluate the exact Python behaviour carefully.)"
            db.commit()
    finally:
        db.close()

    # Answer immediately -> triggers rapid_answer; simulate IP change -> triggers ip_change
    client.post(
        "/api/mcq/answer",
        json={"assignment_id": aid, "selected_index": 0},
        headers={**headers, "X-Forwarded-For": "203.0.113.55"},
    )

    db = SessionLocal()
    try:
        integrity = compute_integrity_indicator(db, cid)
        assert "rapid_answer" in integrity["counts"]
        assert "ip_change" in integrity["counts"]
        assert "never causes automatic rejection" in integrity["note"]
        c_row = db.query(Candidate).filter(Candidate.id == cid).first()
        assert c_row.admin_status == "PENDING"
    finally:
        db.close()
