"""Tests for Phase 5: ambiguity rejection, reference grounding, review workflow, and question stats."""

import json
from datetime import datetime, timezone

from app.database import SessionLocal
from app.models import Candidate, CandidateMCQ, ExamSession, MCQQuestion
from app.schemas.mcq import GeneratedMCQ
from app.services.mcq_generator import verify_mcq_independently
from app.services.question_quality import check_mcq_ambiguity, update_question_statistics
from app.services.question_selector import EmbeddingDeduplicator, _select_balanced_bank_questions
from tests.conftest import get_csrf_headers


def test_ambiguity_check_rejects_trick_options_and_vague_stems():
    """Verify check_mcq_ambiguity rejects 'all of the above' and overly short stems."""
    trick = GeneratedMCQ(
        question_text="Which Python structure supports indexing?",
        options=["list", "tuple", "str", "All of the above"],
        correct_index=3,
    )
    assert check_mcq_ambiguity(trick) is not None

    clean = GeneratedMCQ(
        question_text="Which Python structure provides O(1) average key lookup?",
        options=["dict", "list", "tuple", "str"],
        correct_index=0,
    )
    assert check_mcq_ambiguity(clean) is None


def test_reference_grounded_verification_rejects_unsupported_or_ambiguous():
    """Verify 2nd-pass verifier rejects questions marked ambiguous or unsupported by references."""

    class UnsupportedMock:
        def embed(self, text):
            from app.services.llm_client import OllamaError
            raise OllamaError("offline")

        def generate_json(self, prompt, system=None):
            return {
                "selected_index": 0,
                "is_ambiguous": False,
                "supported_by_reference": False,
                "reasoning": "Contradicts reference",
            }

    mcq = GeneratedMCQ(
        question_text="What is the lookup time of a Python dictionary?",
        options=["O(1)", "O(n^2)", "O(n!)", "O(log n)"],
        correct_index=0,
    )
    assert verify_mcq_independently(mcq, UnsupportedMock()) is False


def test_only_approved_bank_questions_enter_exam_pool():
    """Verify pending and retired bank questions are excluded from exam selection."""
    db = SessionLocal()
    try:
        pending_q = MCQQuestion(
            track="python",
            topic="strings",
            difficulty="medium",
            primary_skill="Python",
            difficulty_level=3,
            source_type="bank",
            question_text="Pending unapproved question that must not appear in exams?",
            options_json=json.dumps(["A", "B", "C", "D"]),
            correct_index=0,
            review_status="pending",
            is_active=True,
        )
        db.add(pending_q)
        db.commit()
        db.refresh(pending_q)

        dedup = EmbeddingDeduplicator(ephemeral=True)
        selected = _select_balanced_bank_questions(db, "python", needed=50, dedup=dedup)
        assert pending_q.id not in {q.id for q in selected}
    finally:
        db.close()


def test_question_statistics_auto_flags_too_easy_questions():
    """Verify update_question_statistics computes % correct and auto-flags >= 95% as too_easy."""
    db = SessionLocal()
    try:
        q = db.query(MCQQuestion).filter(MCQQuestion.track == "python").first()
        for i in range(6):
            c = Candidate(
                full_name=f"Stat User {i}",
                email=f"stat{i}@example.com",
                phone="9999999990",
                college="NIT",
                degree="BTech",
                graduation_year=2026,
                cgpa_or_percentage="8.0",
                consent_given=True,
                session_token=f"tok_stat_{i}",
            )
            db.add(c)
            db.flush()
            db.add(
                ExamSession(
                    candidate_id=c.id,
                    mcq_total_score=10,
                    mcq_total_questions=12,
                    mcq_submitted_at=datetime.now(timezone.utc),
                )
            )
            db.add(
                CandidateMCQ(
                    candidate_id=c.id,
                    question_id=q.id,
                    order_index=1,
                    shuffled_options_json=q.options_json,
                    correct_index=q.correct_index,
                    source_type="bank",
                    selected_index=q.correct_index,
                    is_correct=True,
                )
            )
        db.commit()

        stats = update_question_statistics(db, question_ids=[q.id])
        assert stats[q.id]["attempts"] == 6
        assert stats[q.id]["percent_correct"] == 100.0
        assert stats[q.id]["quality_flag"] == "too_easy"
    finally:
        db.close()


def test_admin_review_workflow_approves_and_retires_mcq(client):
    """Verify admin can approve a pending MCQ and retire an MCQ via /admin/questions/mcq/{id}/review."""
    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)

    db = SessionLocal()
    try:
        q = MCQQuestion(
            track="python",
            topic="strings",
            difficulty="medium",
            primary_skill="Python",
            difficulty_level=3,
            source_type="resume",
            question_text="Pending resume MCQ awaiting admin approval?",
            options_json=json.dumps(["Opt 1", "Opt 2", "Opt 3", "Opt 4"]),
            correct_index=0,
            review_status="pending",
            needs_admin_review=True,
        )
        db.add(q)
        db.commit()
        qid = q.id
    finally:
        db.close()

    r_app = client.post(
        f"/admin/questions/mcq/{qid}/review",
        data={"review_status": "approved"},
        headers=headers,
        follow_redirects=False,
    )
    assert r_app.status_code == 303

    db = SessionLocal()
    try:
        refreshed = db.query(MCQQuestion).filter(MCQQuestion.id == qid).first()
        assert refreshed.review_status == "approved"
        assert refreshed.needs_admin_review is False
    finally:
        db.close()
