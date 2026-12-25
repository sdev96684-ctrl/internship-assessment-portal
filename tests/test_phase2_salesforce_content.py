"""Phase 2 tests: Salesforce Developer content validation, seeding, unreviewed gating, and leak checks."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models.candidate import Candidate
from app.models.coding import CodingProblem
from app.models.exam import ExamSession
from app.models.mcq import MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.services.coding_service import seed_coding_bank
from app.services.question_selector import EmbeddingDeduplicator, _select_balanced_bank_questions, seed_mcq_bank
from app.services.runtime_settings import update_runtime_settings
from app.services.theory_service import prepare_candidate_theory, seed_theory_questions
from app.services.track_scope_service import seed_track_scopes
from scripts.validate_salesforce_content import validate_all


def test_salesforce_content_validator_clean() -> None:
    errors = validate_all(use_docker=False, random_oracle_count=200)
    assert errors == [], f"Validator errors: {errors}"
    assert Path("reports/salesforce_question_review.csv").exists()


def test_salesforce_seeding_preserves_existing_tracks_and_loads_salesforce() -> None:
    with SessionLocal() as db:
        seed_mcq_bank(db)
        seed_coding_bank(db)
        seed_theory_questions(db)

        # Existing tracks unchanged
        assert db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.section_type == "technical_mcq").count() == 60
        assert db.query(MCQQuestion).filter(MCQQuestion.track == "data_analyst", MCQQuestion.section_type == "technical_mcq").count() == 60
        assert db.query(MCQQuestion).filter(MCQQuestion.track == "ai_data_science", MCQQuestion.section_type == "technical_mcq").count() == 116
        assert db.query(CodingProblem).filter(CodingProblem.track != "salesforce_developer").count() == 61
        assert db.query(TheoryQuestion).filter(TheoryQuestion.track != "salesforce_developer").count() == 90

        # Salesforce seeded
        sf_mcqs = db.query(MCQQuestion).filter(MCQQuestion.track == "salesforce_developer").all()
        assert len(sf_mcqs) == 93
        assert sum(1 for q in sf_mcqs if q.review_status == "approved") == 66
        assert sum(1 for q in sf_mcqs if q.review_status == "pending") == 27

        sf_coding = db.query(CodingProblem).filter(CodingProblem.track == "salesforce_developer").all()
        assert len(sf_coding) == 14
        assert sum(1 for c in sf_coding if c.problem_type == "sql") == 2
        assert sum(1 for c in sf_coding if c.problem_type == "python") == 12

        sf_theory = db.query(TheoryQuestion).filter(TheoryQuestion.track == "salesforce_developer").all()
        assert len(sf_theory) == 32
        assert sum(1 for t in sf_theory if t.is_scored) == 30
        assert sum(1 for t in sf_theory if not t.is_scored) == 2
        assert sum(1 for t in sf_theory if t.answer_type == "code") >= 4


def test_pending_external_mcqs_excluded_until_approved_or_setting_enabled() -> None:
    with SessionLocal() as db:
        seed_track_scopes(db)
        seed_mcq_bank(db)

        # Default salesforce_allow_unreviewed = False -> never selects pending
        update_runtime_settings(db, {"salesforce_allow_unreviewed": False}, admin_username="test_admin")
        for _ in range(10):
            dedup = EmbeddingDeduplicator(ephemeral=True)
            dedup._embeddings_available = False
            chosen = _select_balanced_bank_questions(db, "salesforce_developer", needed=10, dedup=dedup)
            assert len(chosen) == 10
            assert all(q.review_status == "approved" for q in chosen)

        # When enabled, pending questions become eligible
        update_runtime_settings(db, {"salesforce_allow_unreviewed": True}, admin_username="test_admin")
        # Mark all approved as inactive so only pending remain in pool
        db.query(MCQQuestion).filter(
            MCQQuestion.track == "salesforce_developer",
            MCQQuestion.review_status == "approved",
        ).update({"is_active": False})
        db.commit()
        dedup2 = EmbeddingDeduplicator(ephemeral=True)
        dedup2._embeddings_available = False
        chosen_pending = _select_balanced_bank_questions(db, "salesforce_developer", needed=10, dedup=dedup2)
        assert len(chosen_pending) == 10
        assert all(q.review_status == "pending" for q in chosen_pending)


def test_theory_code_max_chars_and_unscored_profile_and_no_leaks(client) -> None:
    from datetime import datetime, timedelta, timezone

    with SessionLocal() as db:
        seed_theory_questions(db)
        seed_coding_bank(db)

        now = datetime.now(timezone.utc)
        cand = Candidate(
            full_name="SF Candidate",
            email="sf_cand@example.com",
            phone="9999999999",
            college="Test Univ",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="salesforce_developer",
            exam_status="THEORY_IN_PROGRESS",
            session_token="sf-test-token-phase2",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.flush()

        exam_session = ExamSession(
            candidate_id=cand.id,
            theory_started_at=now,
            theory_deadline_at=now + timedelta(minutes=15),
            theory_target_count=5,
            theory_time_limit_minutes=15,
        )
        db.add(exam_session)
        db.commit()

        # Ensure code-type theory question is selected
        code_q = db.query(TheoryQuestion).filter(
            TheoryQuestion.track == "salesforce_developer",
            TheoryQuestion.answer_type == "code",
        ).first()
        assert code_q is not None
        assert code_q.max_chars == 2000

        total_prepared = prepare_candidate_theory(db, cand)
        assert total_prepared == 5
        answers = (
            db.query(CandidateTheoryAnswer)
            .filter(CandidateTheoryAnswer.candidate_id == cand.id)
            .all()
        )
        # D5: Only scored questions are served inside the scored Theory section (never unscored profile_note rows)
        scored_ans = [a for a in answers if a.max_score > 0]
        unscored_ans = [a for a in answers if a.max_score == 0]
        assert len(scored_ans) == 5
        assert len(unscored_ans) == 0
        db.refresh(exam_session)
        assert exam_session.theory_max_score == float(len(scored_ans))

    # Check /api/theory/state never leaks model_answer or key_points
    client.cookies.set("candidate_session", "sf-test-token-phase2")
    resp = client.get("/api/theory/state")
    assert resp.status_code == 200
    body_text = resp.text
    assert "model_answer" not in body_text
    assert "key_points" not in body_text
    assert "common_misconceptions" not in body_text
    data = resp.json()
    assert len(data["questions"]) == 5
    assert all(q["answer_type"] != "profile_note" for q in data["questions"])
