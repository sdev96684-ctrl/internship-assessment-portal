"""Phase 1 tests: canonical skill normalization, track coverage, resume comparison, and narrative validation."""

from __future__ import annotations

import json
import uuid

import pytest

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.schemas.skill_report import ResumeSignals, SkillNarrativeReport, SkillScoreItem
from app.services.skill_gap import (
    _validate_narrative,
    compute_candidate_skill_scores,
    generate_narrative_with_llm,
)
from app.services.skill_service import canonicalize_skill_name, get_track_assessed_skills


def test_canonicalize_skill_name_normalizes_case_and_aliases():
    db = SessionLocal()
    try:
        assert canonicalize_skill_name("python", "  python  ", db=db) == "Python"
        assert canonicalize_skill_name("python", "oop", db=db) == "OOP and Functions"
        assert canonicalize_skill_name("data_analyst", "data_cleaning", db=db) == "Pandas and Data Cleaning"
        assert canonicalize_skill_name("ai_data_science", "rag", db=db) == "Gen AI and LLMs"
        with pytest.raises(ValueError):
            canonicalize_skill_name("python", "nonexistent_skill_xyz", db=db, strict=True)
    finally:
        db.close()


def test_python_sql_not_assessed_and_aptitude_excluded_from_resume_comparison():
    db = SessionLocal()
    try:
        from app.services.aptitude_service import seed_aptitude_questions
        from app.services.theory_service import seed_theory_questions

        seed_aptitude_questions(db)
        seed_theory_questions(db)
        assessed = get_track_assessed_skills(db, "python")
        assert "SQL" not in assessed
        assert "Python" in assessed

        uid = uuid.uuid4().hex[:8]
        cand = Candidate(
            full_name="Phase One Candidate",
            email=f"p1_{uid}@example.com",
            phone="9876543210",
            college="Test Institute",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            track="python",
            resume_status="READY",
            parsed_resume_json=json.dumps({"skills": ["Python", "SQL", "lists", "FastAPI"], "projects": [], "education": []}),
        )
        db.add(cand)
        db.flush()

        apt_q = db.query(MCQQuestion).filter(MCQQuestion.section_type == "aptitude").first()
        assert apt_q is not None
        db.add(
            CandidateMCQ(
                candidate_id=cand.id,
                question_id=apt_q.id,
                section_type="aptitude",
                order_index=1,
                shuffled_options_json=apt_q.options_json,
                correct_index=apt_q.correct_index,
                selected_index=apt_q.correct_index,
                is_correct=True,
                source_type="bank",
            )
        )
        tq = db.query(TheoryQuestion).filter(TheoryQuestion.track == "python").first()
        assert tq is not None
        db.add(
            CandidateTheoryAnswer(
                candidate_id=cand.id,
                question_id=tq.id,
                order_index=1,
                answer_text="Answer",
                max_score=5.0,
                final_score=4.0,
                status="graded",
            )
        )
        db.commit()

        scores, signals = compute_candidate_skill_scores(db, cand)
        names = [s.skill_name for s in scores]
        # Case-insensitive uniqueness
        assert len([n.lower() for n in names]) == len(set(n.lower() for n in names))
        # SQL is marked not_assessed and excluded from claimed_not_demonstrated
        sql_item = next(s for s in scores if s.skill_name == "SQL")
        assert sql_item.assessed_in_track is False
        assert sql_item.classification == "not_assessed"
        assert "SQL" not in signals.claimed_not_demonstrated
        assert "SQL" in signals.listed_not_assessed
        # Aptitude is never in resume comparison and is marked difficulty-weighted
        apt_item = next(s for s in scores if s.skill_name == "Aptitude")
        assert apt_item.is_difficulty_weighted is True
        assert "Aptitude" not in signals.demonstrated_not_claimed
        assert "Aptitude" not in signals.claimed_not_demonstrated
    finally:
        db.close()


def test_narrative_post_validation_rejects_banned_aptitude_phrases():
    class _BadNarrativeLLM:
        def generate_json(self, **_kwargs):
            return {
                "summary": "The candidate has not demonstrated aptitude skills in their resume.",
                "strengths": ["Python"],
                "weaknesses": ["Aptitude"],
                "recommended_focus_areas": ["Aptitude"],
                "suggested_interview_questions": ["Walk us through a problem you solved using your aptitude skills."],
                "resume_versus_evidence_notes": [],
            }

    scores = [
        SkillScoreItem(skill_name="Python", percentage=90.0, classification="strong", evidence_count=5, assessed_in_track=True),
        SkillScoreItem(skill_name="SQL", percentage=None, classification="not_assessed", evidence_count=0, assessed_in_track=False),
    ]
    signals = ResumeSignals(listed_not_assessed=["SQL"])
    bad = SkillNarrativeReport(**_BadNarrativeLLM().generate_json())
    assert _validate_narrative(bad, scores) is False

    report, model_used = generate_narrative_with_llm(scores, signals, "python", client=_BadNarrativeLLM())
    assert model_used == "deterministic-template"
    assert "aptitude skills" not in report.summary.lower()
