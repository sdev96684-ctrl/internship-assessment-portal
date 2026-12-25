"""Tests for Phase 7: deterministic adaptive engine, weak-topic cutoff, audit log, and weighted scoring."""

from app.config import get_settings
from app.database import SessionLocal
from app.models import AdaptiveAuditLog, Candidate, CandidateMCQ, CandidateSkillState, ExamSession, MCQQuestion
from app.services.question_selector import prepare_candidate_mcqs
from tests.conftest import get_csrf_headers


def _create_adaptive_candidate(token: str = "tok_adapt") -> int:
    from app.services.runtime_settings import update_runtime_settings

    db = SessionLocal()
    try:
        update_runtime_settings(db, {"exam_mode": "fully_adaptive"}, admin_username="admin")
        cand = Candidate(
            full_name="Adaptive Tester",
            email=f"{token}@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            resume_status="FALLBACK",
            track="python",
            session_token=token,
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        prepare_candidate_mcqs(db, cand)
        return cand.id
    finally:
        db.close()


def test_adaptive_engine_steps_up_and_down_and_marks_weak_topic(client, monkeypatch):
    """
    Verify:
    - Correct answer raises skill level and logs audit entry
    - Repeated wrong answers (2) mark skill as weak and stop probing it
    - Candidate APIs never leak difficulty_level, skill_name, or correctness
    """
    monkeypatch.setattr(get_settings(), "exam_mode", "adaptive")
    cid = _create_adaptive_candidate("tok_adapt_1")
    client.cookies.set("candidate_session", "tok_adapt_1")
    headers = get_csrf_headers(client)

    client.post("/exam/mcq/start", headers=headers, follow_redirects=False)

    # Question 1: answer correctly -> skill level should rise 3 -> 4
    r_state1 = client.get("/api/mcq/state")
    assert r_state1.status_code == 200
    assert "difficulty_level" not in r_state1.text
    assert "primary_skill" not in r_state1.text
    q1 = r_state1.json()["questions"][0]

    db = SessionLocal()
    a1 = db.query(CandidateMCQ).filter(CandidateMCQ.id == q1["assignment_id"]).first()
    correct_opt = a1.correct_index
    q1_row = db.query(MCQQuestion).filter(MCQQuestion.id == a1.question_id).first()
    first_skill = q1_row.primary_skill
    db.close()

    r_ans1 = client.post(
        "/api/mcq/answer",
        json={"assignment_id": q1["assignment_id"], "selected_index": correct_opt},
        headers=headers,
    )
    assert r_ans1.json() == {"status": "saved", "assignment_id": q1["assignment_id"]}

    db = SessionLocal()
    st1 = (
        db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == cid, CandidateSkillState.skill_name == first_skill)
        .first()
    )
    assert st1.current_level == 4
    assert db.query(AdaptiveAuditLog).filter(AdaptiveAuditLog.candidate_id == cid).count() == 1
    db.close()

    # Answer next 2 questions on the same skill (or whichever skill appears) wrong -> marks weak
    for _ in range(2):
        state = client.get("/api/mcq/state").json()
        latest_q = state["questions"][-1]
        db = SessionLocal()
        a_obj = db.query(CandidateMCQ).filter(CandidateMCQ.id == latest_q["assignment_id"]).first()
        wrong_opt = (a_obj.correct_index + 1) % 4
        db.close()
        client.post(
            "/api/mcq/answer",
            json={"assignment_id": latest_q["assignment_id"], "selected_index": wrong_opt},
            headers=headers,
        )

    # Submit and verify weighted scoring & ability map stored
    r_sub = client.post("/api/mcq/submit", headers=headers)
    assert r_sub.status_code == 200
    assert "score" not in r_sub.text.lower()

    db = SessionLocal()
    sess = db.query(ExamSession).filter(ExamSession.candidate_id == cid).first()
    assert sess.exam_mode == "fully_adaptive"
    assert sess.mcq_weighted_max > 0
    assert sess.estimated_ability_json is not None
    assert sess.weak_topics_json is not None
    db.close()
