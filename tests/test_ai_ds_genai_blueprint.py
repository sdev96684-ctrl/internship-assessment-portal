"""Step 4 tests: 50 sample AI & Data Science exams with Gen AI topics + float tolerance."""

import json
from collections import Counter
from pathlib import Path

from app.config import BASE_DIR, get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CodingProblem
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.coding_service import _outputs_match, assign_coding_problems
from app.services.llm_client import OllamaError
from app.services.question_selector import prepare_candidate_mcqs
from app.services.track_guard import (
    GEN_AI_TOPICS,
    check_coding_rules_and_keywords,
    check_mcq_rules_and_keywords,
    validate_coding_exam_assembly,
    validate_mcq_exam_assembly,
)
from app.services.track_scope_service import get_track_scope_dict


def test_50_ai_ds_exams_with_genai_approved(monkeypatch):
    """Build 50 AI & Data Science exams with Gen AI items approved and verify shares, guard, uniqueness, and coding mix."""
    settings = get_settings()
    monkeypatch.setattr(settings, "exam_mode", "fixed")
    monkeypatch.setattr("app.services.llm_client.OllamaClient.embed", lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")))

    db = SessionLocal()
    try:
        # Simulate HR approving all queued ai_data_science items
        db.query(MCQQuestion).filter(MCQQuestion.track == "ai_data_science").update({"review_status": "approved"})
        db.query(CodingProblem).filter(CodingProblem.track == "ai_data_science").update({"review_status": "approved"})
        db.commit()

        failures: list[str] = []
        for i in range(50):
            cand = Candidate(
                full_name=f"GenAI Candidate {i}",
                email=f"genai_{i}@example.com",
                phone="9999999999",
                college="Test Institute",
                degree="BTech AI",
                graduation_year=2026,
                cgpa_or_percentage="8.8",
                consent_given=True,
                resume_status="FALLBACK",
                track="ai_data_science",
                session_token=f"tok_genai_{i}",
            )
            db.add(cand)
            db.commit()
            db.refresh(cand)

            mcq_cnt = prepare_candidate_mcqs(db, cand)
            if mcq_cnt != 12:
                failures.append(f"Exam #{i}: expected 12 MCQs, got {mcq_cnt}")
                continue

            mcq_rows = (
                db.query(CandidateMCQ, MCQQuestion)
                .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
                .filter(CandidateMCQ.candidate_id == cand.id)
                .all()
            )
            mcqs = [q for _a, q in mcq_rows]
            for q in mcqs:
                res = check_mcq_rules_and_keywords(
                    db,
                    track=q.track,
                    topic=q.topic,
                    primary_skill=q.primary_skill,
                    question_text=q.question_text,
                    options=json.loads(q.options_json),
                    correct_index=q.correct_index,
                    difficulty_level=q.difficulty_level,
                    explanation=q.explanation,
                    source_type=q.source_type,
                )
                if not res.passed:
                    failures.append(f"Exam #{i} MCQ id={q.id}: {res.reasons}")

            mcq_guard = validate_mcq_exam_assembly(
                db,
                track="ai_data_science",
                selected_mcqs=mcqs,
                check_topic_shares=True,
            )
            if not mcq_guard.passed:
                failures.append(f"Exam #{i} MCQ assembly: {mcq_guard.reasons}")

            genai_count = sum(1 for q in mcqs if q.topic in GEN_AI_TOPICS)
            if not (4 <= genai_count <= 5):
                failures.append(f"Exam #{i}: expected 4-5 Gen AI MCQs (~35-42%), got {genai_count}")

            coding_assigns = assign_coding_problems(db, cand)
            if len(coding_assigns) != 3:
                failures.append(f"Exam #{i}: expected 3 coding problems, got {len(coding_assigns)}")
                continue

            probs = [db.query(CodingProblem).filter(CodingProblem.id == a.problem_id).first() for a in coding_assigns]
            cats = {p.category for p in probs}
            if "data_analysis" not in cats or "gen_ai" not in cats:
                failures.append(f"Exam #{i}: coding categories {cats} missing data_analysis or gen_ai")

            for p in probs:
                if p.reference_solution and p.reference_solution.strip() in p.starter_code:
                    failures.append(f"Exam #{i} coding id={p.id}: starter_code leaks reference_solution")
                c_res = check_coding_rules_and_keywords(
                    db,
                    track=p.track,
                    problem_type=p.problem_type,
                    category=p.category,
                    concept_tag=p.concept_tag,
                    primary_skill=p.primary_skill,
                    title=p.title,
                    statement=p.statement,
                    starter_code=p.starter_code,
                    reference_solution=p.reference_solution,
                    difficulty_level=p.difficulty_level,
                    hidden_cases_count=len(json.loads(p.hidden_cases_json)),
                )
                if not c_res.passed:
                    failures.append(f"Exam #{i} coding id={p.id}: {c_res.reasons}")

            c_guard = validate_coding_exam_assembly(db, track="ai_data_science", selected_problems=probs)
            if not c_guard.passed:
                failures.append(f"Exam #{i} coding assembly: {c_guard.reasons}")

        assert not failures, "AI & DS Gen AI stress failures:\n" + "\n".join(failures[:20])
    finally:
        db.close()


def test_float_tolerance_output_comparison():
    """Verify float tolerance handles minor rounding differences cleanly."""
    assert _outputs_match("0.1429", "0.1428") is True
    assert _outputs_match("1.5000\n1.5000", "1.5\n1.5002") is True
    assert _outputs_match("0.1429", "0.2000") is False
    assert _outputs_match("FLAGGED", "SAFE") is False


def test_python_and_data_analyst_tracks_untouched():
    """Verify Python and Data Analyst seed counts and scopes were not altered."""
    mcqs = json.loads((BASE_DIR / "data" / "seed_mcq.json").read_text(encoding="utf-8"))
    coding = json.loads((BASE_DIR / "data" / "seed_coding.json").read_text(encoding="utf-8"))
    m_counts = Counter(m["track"] for m in mcqs)
    c_counts = Counter(c["track"] for c in coding)
    assert m_counts["python"] == 60
    assert m_counts["data_analyst"] == 60
    assert c_counts["python"] == 15
    assert c_counts["data_analyst"] == 15

    db = SessionLocal()
    try:
        py_scope = get_track_scope_dict(db, "python")
        da_scope = get_track_scope_dict(db, "data_analyst")
        for topic in GEN_AI_TOPICS:
            assert topic not in py_scope["allowed_topics"]
            assert topic not in da_scope["allowed_topics"]
    finally:
        db.close()
