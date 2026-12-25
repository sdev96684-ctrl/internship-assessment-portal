"""Security tests: timer enforcement, zero answer/score leakage, and admin protection."""

from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models import Candidate, CandidateMCQ, ExamSession
from app.services.coding_service import assign_coding_problems
from app.services.question_selector import prepare_candidate_mcqs
from tests.conftest import get_csrf_headers


def _create_ready_candidate(track: str = "python", token: str = "tok_sec") -> int:
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Security Tester",
            email=f"{token}@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            resume_status="FALLBACK",
            track=track,
            session_token=token,
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        prepare_candidate_mcqs(db, cand)
        return cand.id
    finally:
        db.close()


def test_correct_answers_and_scores_never_appear_in_candidate_apis(client):
    """Ensure candidate MCQ and coding endpoints never leak answers, hidden cases, or scores."""
    cid = _create_ready_candidate(token="tok_noleak")
    client.cookies.set("candidate_session", "tok_noleak")
    headers = get_csrf_headers(client)

    client.post("/exam/mcq/start", headers=headers, follow_redirects=False)
    r_state = client.get("/api/mcq/state")
    assert r_state.status_code == 200
    assert "correct_index" not in r_state.text
    assert "explanation" not in r_state.text

    db = SessionLocal()
    first_assign = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == cid)
        .order_by(CandidateMCQ.order_index)
        .first()
    )
    aid = first_assign.id
    db.close()

    r_ans = client.post("/api/mcq/answer", json={"assignment_id": aid, "selected_index": 0}, headers=headers)
    assert r_ans.status_code == 200
    assert r_ans.json() == {"status": "saved", "assignment_id": aid}

    r_sub = client.post("/api/mcq/submit", headers=headers)
    assert r_sub.status_code == 200
    assert "score" not in r_sub.text.lower()

    # Enter coding round and verify hidden_cases & score_percent are never leaked
    client.get("/exam/coding")
    r_cstate = client.get("/api/coding/state")
    assert r_cstate.status_code == 200
    assert "hidden_cases" not in r_cstate.text
    assert "score_percent" not in r_cstate.text


def test_server_enforces_mcq_deadline_and_rejects_late_answers(client):
    """Ensure answers submitted after server mcq_deadline_at are rejected with 403."""
    cid = _create_ready_candidate(token="tok_timer")
    client.cookies.set("candidate_session", "tok_timer")
    headers = get_csrf_headers(client)
    client.post("/exam/mcq/start", headers=headers, follow_redirects=False)

    db = SessionLocal()
    sess = db.query(ExamSession).filter(ExamSession.candidate_id == cid).first()
    sess.mcq_deadline_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    assign = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cid).first()
    aid = assign.id
    db.commit()
    db.close()

    r_late = client.post("/api/mcq/answer", json={"assignment_id": aid, "selected_index": 1}, headers=headers)
    assert r_late.status_code == 403


def test_admin_routes_require_authentication(client):
    """Ensure admin dashboard, candidate detail, and CSV export reject unauthenticated requests."""
    assert client.get("/admin", follow_redirects=False).status_code == 303
    assert client.get("/admin/candidates/1", follow_redirects=False).status_code == 303
    assert client.get("/admin/export.csv").status_code == 401
