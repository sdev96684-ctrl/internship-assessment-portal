"""Tests for Phase 5 track-aligned, detail-grounded resume MCQ generation."""

from app.database import SessionLocal, init_db
from app.schemas.resume import EducationItem, ParsedResume, ProjectItem
from app.services.llm_client import OllamaError
from app.services.mcq_generator import generate_resume_mcqs, map_to_track_skill, references_resume_detail
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import seed_track_scopes


def _setup_db():
    init_db()
    db = SessionLocal()
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    return db


def test_resume_detail_and_skill_mapping_helpers():
    assert references_resume_detail("Why did your ChurnPredictor project use SMOTE?", {"churnpredictor", "smote"})
    assert not references_resume_detail("What is a variable in Python?", {"churnpredictor", "smote"})

    mapped = map_to_track_skill("scikit-learn", ["Python", "Machine Learning Fundamentals"], "ai_data_science")
    assert mapped == "Machine Learning Fundamentals"
    assert map_to_track_skill("Kubernetes", ["Python", "Data Structures"], "python") is None


def test_generate_resume_mcqs_rejects_off_track_and_generic_then_accepts_valid():
    db = _setup_db()
    parsed = ParsedResume(
        skills=["Python", "Flask", "Scikit-learn"],
        projects=[
            ProjectItem(
                name="Flask Blog",
                description="Built a blog with Flask routing and HTML templates",
                technologies_used=["Flask", "HTML"],
                candidate_role="Backend",
            ),
            ProjectItem(
                name="Flask Admin",
                description="Built a Flask admin dashboard with Jinja templates",
                technologies_used=["Flask", "Jinja2"],
                candidate_role="Backend",
            ),
            ProjectItem(
                name="ChurnPredictor",
                description="Trained logistic regression on imbalanced telecom data with SMOTE and F1 evaluation",
                technologies_used=["Python", "Scikit-learn", "SMOTE"],
                candidate_role="ML Intern",
            ),
        ],
        education=[EducationItem(degree="B.Tech CS")],
    )

    class SequenceMockLLM:
        def __init__(self):
            self.calls = 0

        def embed(self, text: str) -> list[float]:
            raise OllamaError("mock offline")

        def generate_json(self, prompt: str, system=None):
            # 2nd-pass verifier or Track Guard LLM classification prompt
            if "Classify the following intern-level MCQ" in prompt:
                return {"best_track": "ai_data_science", "best_skill": "Machine Learning Fundamentals", "reason": "ML evaluation"}
            if "Solve the multiple-choice question" in prompt or "Choose the single best option index" in prompt:
                return {"selected_index": 0, "is_ambiguous": False, "supported_by_reference": True, "reasoning": "Valid"}

            self.calls += 1
            if self.calls == 1:
                # Generic question with no resume detail -> must be rejected
                return {
                    "question_text": "What does the len() function return in general?",
                    "options": ["Length", "Sum", "Max", "Min"],
                    "correct_index": 0,
                    "topic": "resume_project",
                    "difficulty": "medium",
                    "primary_skill": "Machine Learning Fundamentals",
                    "difficulty_level": 2,
                    "explanation": "len returns length",
                }
            if self.calls == 2:
                # Off-track Flask question -> must be rejected by Track Guard
                return {
                    "question_text": "In ChurnPredictor, which Flask decorator defines a URL route?",
                    "options": ["@app.route", "@app.get", "@app.url", "@app.path"],
                    "correct_index": 0,
                    "topic": "resume_project",
                    "difficulty": "medium",
                    "primary_skill": "Machine Learning Fundamentals",
                    "difficulty_level": 2,
                    "explanation": "Flask uses @app.route",
                }
            # Valid, track-aligned, detail-grounded MCQ referencing ChurnPredictor + SMOTE + F1
            return {
                "question_text": "In your ChurnPredictor project using SMOTE, why is F1-score preferred over raw accuracy on imbalanced telecom data?",
                "options": [
                    "Accuracy can look high by predicting only the majority class, whereas F1 balances precision and recall",
                    "F1-score ignores false negatives completely",
                    "Accuracy cannot be computed for binary targets",
                    "SMOTE removes all negative samples permanently",
                ],
                "correct_index": 0,
                "topic": "resume_project",
                "difficulty": "medium",
                "primary_skill": "Machine Learning Fundamentals",
                "difficulty_level": 3,
                "explanation": "F1-score captures minority class precision and recall.",
            }

    try:
        mcqs = generate_resume_mcqs(
            parsed_resume=parsed,
            track="ai_data_science",
            target_count=1,
            client=SequenceMockLLM(),
            db=db,
        )
        assert len(mcqs) == 1
        assert "ChurnPredictor" in mcqs[0].question_text
        assert mcqs[0].primary_skill == "Machine Learning Fundamentals"
    finally:
        db.close()


def test_resume_mcq_budget_keeps_partial_results_and_stops_within_margin(monkeypatch):
    """Verify budget stops generation within margin, keeps approved partial results, and fills rest as resume_fallback."""
    import time
    from app.config import get_settings
    from app.models.candidate import Candidate
    from app.models.mcq import CandidateMCQ, MCQQuestion
    from app.services.question_selector import prepare_candidate_mcqs, seed_mcq_bank

    db = _setup_db()
    seed_mcq_bank(db)
    monkeypatch.setattr(get_settings(), "resume_mcq_time_budget_seconds", 0.4)

    class SlowStage2MockLLM:
        def __init__(self):
            self.stage_calls = 0

        def embed(self, _text: str) -> list[float]:
            raise OllamaError("offline")

        def embed_batch(self, _texts: list[str]) -> list[list[float]]:
            raise OllamaError("offline")

        def generate_json(self, prompt: str, system=None, response_format=None, temperature=0.1):
            if "Solve each multiple-choice question" in prompt:
                return {"verifications": [{"index": 0, "selected_index": 0, "is_ambiguous": False}]}
            self.stage_calls += 1
            if self.stage_calls == 1:
                return {
                    "questions": [
                        {
                            "question_text": "In your CLI Task Manager project, why use a Python generator for large task streams?",
                            "options": [
                                "Generators yield items lazily without holding the entire list in memory",
                                "Generators sort tasks automatically in O(1)",
                                "Generators compile Python to native C threads",
                                "Generators bypass exception handling",
                            ],
                            "correct_index": 0,
                            "topic": "control_flow_functions",
                            "tested_topic": "control_flow_functions",
                            "tested_skill": "Python",
                            "difficulty": "medium",
                            "primary_skill": "Python",
                            "difficulty_level": 2,
                            "explanation": "Lazy evaluation saves memory.",
                        }
                    ]
                }
            # Simulate slow Stage 2 exceeding remaining budget
            time.sleep(0.5)
            return {"questions": []}

    parsed = ParsedResume(
        skills=["Python"],
        projects=[ProjectItem(name="CLI Task Manager", description="Python CLI tasks", technologies_used=["Python"], candidate_role="Intern")],
        education=[EducationItem(degree="B.Tech")],
    )
    cand = Candidate(
        full_name="Budget Test",
        email="budget_test@example.com",
        phone="9876543210",
        college="Test Univ",
        degree="BTech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        consent_given=True,
        resume_status="READY",
        parsed_resume_json=parsed.model_dump_json(),
        track="python",
        session_token="tok_budget_test",
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    mock_llm = SlowStage2MockLLM()
    monkeypatch.setattr("app.services.mcq_generator.OllamaClient", lambda *a, **kw: mock_llm)
    monkeypatch.setattr("app.services.question_selector.OllamaClient", lambda *a, **kw: mock_llm)

    t0 = time.perf_counter()
    prepare_candidate_mcqs(db, cand)
    elapsed = time.perf_counter() - t0

    assert elapsed < 3.0, f"Exceeded budget margin: {elapsed:.2f}s"
    rows = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id).all()
    gen_count = sum(1 for r in rows if r.source_type == "resume")
    fb_count = sum(1 for r in rows if r.source_type == "resume_fallback")
    assert gen_count == 1
    assert gen_count + fb_count >= 5
    db.close()
