"""Tests for Phase 8: deterministic skill gap scoring, resume signals, fallback narrative, and admin filters."""

import json
from app.database import SessionLocal
from app.models import Candidate, CandidateCodingProblem, CandidateMCQ, CodingProblem, MCQQuestion, SkillReport
from app.services.llm_client import OllamaError
from app.services.skill_gap import compute_candidate_skill_scores, generate_and_store_skill_report
from tests.conftest import get_csrf_headers


def test_deterministic_skill_scoring_and_insufficient_evidence():
    """Verify per-skill weighted scoring, min-evidence guard, and resume comparison signals."""
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Skill Tester",
            email="skill@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            parsed_resume_json=json.dumps({"skills": ["SQL"], "projects": [], "education": []}),
            exam_status="COMPLETED",
            session_token="tok_sk_1",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        py_qs = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.primary_skill == "Python").limit(2).all()
        # 2 correct Python MCQs -> strong (100%)
        for idx, py_q in enumerate(py_qs, start=1):
            db.add(
                CandidateMCQ(
                    candidate_id=cand.id,
                    question_id=py_q.id,
                    order_index=idx,
                    shuffled_options_json=py_q.options_json,
                    correct_index=0,
                    source_type="bank",
                    selected_index=0,
                    is_correct=True,
                )
            )
        # 1 SQL coding problem with 0% -> needs_improvement (5 hidden cases = 5 evidence)
        sql_prob = db.query(CodingProblem).filter(CodingProblem.track == "data_analyst", CodingProblem.problem_type == "sql").first()
        db.add(
            CandidateCodingProblem(
                candidate_id=cand.id,
                problem_id=sql_prob.id,
                order_index=1,
                submitted_code="SELECT 1;",
                is_submitted=True,
                hidden_passed=0,
                hidden_total=5,
                score_percent=0.0,
            )
        )
        db.commit()

        scores, signals = compute_candidate_skill_scores(db, cand)
        by_name = {s.skill_name: s for s in scores}

        assert by_name["Python"].percentage == 100.0
        assert by_name["Python"].classification == "strong"
        assert by_name["SQL"].percentage == 0.0
        assert by_name["SQL"].classification == "needs_improvement"
        # Algorithms had 0 evidence -> insufficient_evidence with percentage=None
        assert by_name["Algorithms"].classification == "insufficient_evidence"
        assert by_name["Algorithms"].percentage is None

        assert "SQL" in signals.claimed_not_demonstrated
        assert "Python" in signals.demonstrated_not_claimed
    finally:
        db.close()


def test_skill_report_fallback_narrative_and_admin_skill_filter(client):
    """Verify SkillReport stores deterministic fallback when Ollama is offline and admin skill filter works."""
    class OfflineLLM:
        def generate_json(self, prompt, system=None):
            raise OllamaError("offline")

    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Filter Candidate",
            email="filter@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            exam_status="COMPLETED",
            session_token="tok_sk_2",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        py_qs = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.primary_skill == "Python").limit(2).all()
        for idx, py_q in enumerate(py_qs, start=1):
            db.add(
                CandidateMCQ(
                    candidate_id=cand.id,
                    question_id=py_q.id,
                    order_index=idx,
                    shuffled_options_json=py_q.options_json,
                    correct_index=0,
                    source_type="bank",
                    selected_index=0,
                    is_correct=True,
                )
            )
        db.commit()

        rep = generate_and_store_skill_report(db, cand, client=OfflineLLM())
        assert rep.model_name == "deterministic-template"
        assert rep.report_version == "2.0"
        cid = cand.id
    finally:
        db.close()

    # Candidate completion page must NEVER leak skill report or scores
    client.cookies.set("candidate_session", "tok_sk_2")
    r_comp = client.get("/complete")
    assert r_comp.status_code == 200
    assert "Skill Profile" not in r_comp.text and "100.0%" not in r_comp.text

    # Admin skill filter + detail page
    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)
    r_filt = client.get("/admin?skill=Python&min_skill_pct=70")
    assert r_filt.status_code == 200
    assert "Filter Candidate" in r_filt.text
    assert "Cohort Skill Comparison by Track" in r_filt.text

    r_det = client.get(f"/admin/candidates/{cid}/skills")
    assert r_det.status_code == 200
    assert "Skill Profile and AI Gap Analysis" in r_det.text
    assert "deterministic-template" in r_det.text
