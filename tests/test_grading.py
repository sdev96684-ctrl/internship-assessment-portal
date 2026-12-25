"""Unit tests for server-side MCQ and coding grading."""

import json
from datetime import datetime, timezone

from app.database import SessionLocal
from app.models import Candidate, CandidateCodingProblem, CandidateMCQ, CodingProblem, ExamSession, MCQQuestion
from app.services.coding_service import assign_coding_problems, evaluate_and_save_submission
from app.services.grader import grade_mcq_session
from app.services.sandbox import ExecutionResult, SandboxRunner


def test_mcq_grading_splits_resume_and_bank_scores():
    """Verify grade_mcq_session accurately separates resume-based and standard-bank scores."""
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Grader Test",
            email="grader@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            session_token="tok_grade_1",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        bank_qs = db.query(MCQQuestion).filter(MCQQuestion.track == "python").limit(2).all()
        bank_q1, bank_q2 = bank_qs[0], bank_qs[1]
        resume_q = MCQQuestion(
            track="python",
            topic="resume_project",
            difficulty="medium",
            source_type="resume",
            candidate_id=cand.id,
            question_text="Why did you use FastAPI in your project?",
            options_json=json.dumps(["Async + Pydantic", "CSS styling", "Kernel driver", "BIOS"]),
            correct_index=0,
            explanation="FastAPI provides async support and Pydantic validation.",
        )
        db.add(resume_q)
        db.commit()
        db.refresh(resume_q)

        # Assign 1 resume question (answered correctly) and 2 bank questions (1 right, 1 wrong)
        db.add(
            CandidateMCQ(
                candidate_id=cand.id,
                question_id=resume_q.id,
                order_index=1,
                shuffled_options_json=resume_q.options_json,
                correct_index=0,
                source_type="resume",
                selected_index=0,
            )
        )
        db.add(
            CandidateMCQ(
                candidate_id=cand.id,
                question_id=bank_q1.id,
                order_index=2,
                shuffled_options_json=bank_q1.options_json,
                correct_index=bank_q1.correct_index,
                source_type="bank",
                selected_index=bank_q1.correct_index,
            )
        )
        db.add(
            CandidateMCQ(
                candidate_id=cand.id,
                question_id=bank_q2.id,
                order_index=3,
                shuffled_options_json=bank_q2.options_json,
                correct_index=bank_q2.correct_index,
                source_type="bank",
                selected_index=(bank_q2.correct_index + 1) % 4,
            )
        )

        sess = ExamSession(candidate_id=cand.id, mcq_started_at=datetime.now(timezone.utc))
        db.add(sess)
        db.commit()

        graded = grade_mcq_session(db, cand, sess)
        assert graded.mcq_resume_score == 1
        assert graded.mcq_resume_total == 1
        assert graded.mcq_bank_score == 1
        assert graded.mcq_bank_total == 2
        assert graded.mcq_total_score == 2
        assert graded.mcq_total_questions == 3
        assert cand.exam_status == "CODING_READY"
    finally:
        db.close()


class PartialPassSandbox(SandboxRunner):
    """Mock sandbox that passes only specific test inputs."""

    def run_python(self, code, stdin_data, time_limit_seconds=5, memory_limit_mb=256):
        if stdin_data.strip() == "leetcode":
            return ExecutionResult(stdout="0", stderr="", exit_code=0, status="OK")
        return ExecutionResult(stdout="WRONG", stderr="", exit_code=0, status="OK")


def test_coding_hidden_test_percentage_grading():
    """Verify hidden test case percentage is computed and stored accurately on the server."""
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Coder Grader",
            email="coder@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            session_token="tok_grade_2",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        db.add(ExamSession(candidate_id=cand.id, coding_started_at=datetime.now(timezone.utc)))
        db.commit()

        assignments = assign_coding_problems(db, cand)
        assert len(assignments) == 3

        target_assign = assignments[0]
        prob = db.query(CodingProblem).filter(CodingProblem.id == target_assign.problem_id).first()
        # Inject predictable hidden cases: 1 of 5 will pass under PartialPassSandbox
        prob.problem_type = "python"
        prob.hidden_cases_json = json.dumps(
            [
                {"input": "leetcode", "output": "0"},
                {"input": "a", "output": "0"},
                {"input": "b", "output": "0"},
                {"input": "c", "output": "0"},
                {"input": "d", "output": "0"},
            ]
        )
        db.commit()

        updated = evaluate_and_save_submission(
            db, cand, target_assign, prob, "print(0)", runner=PartialPassSandbox()
        )
        assert updated.hidden_passed == 1
        assert updated.hidden_total == 5
        assert updated.score_percent == 20.0

        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        assert sess.coding_score_percent == round(20.0 / 3, 2)
    finally:
        db.close()
