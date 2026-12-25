"""Phase 3 contract tests: adding a 4th track ('dummy_track') via registry + seed data only."""

from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.schemas.candidate import TrackSelectionInput
from app.services.aptitude_service import prepare_candidate_aptitude, seed_aptitude_questions
from app.services.coding_service import assign_coding_problems
from app.services.llm_client import OllamaError
from app.services.mcq_generator import _get_track_skill_names
from app.services.question_selector import prepare_candidate_mcqs
from app.services.runtime_settings import get_runtime_setting, seed_runtime_settings
from app.services.section_service import freeze_session_sections, get_section_pool_warnings
from app.services.skill_service import seed_skill_taxonomy
from app.services.theory_service import prepare_candidate_theory
from app.services.track_guard import check_mcq_rules_and_keywords
from app.services.track_scope_service import seed_track_scopes
from app.tracks import TrackSpec, get_track, register_track, unregister_track


def _dummy_spec() -> TrackSpec:
    return TrackSpec(
        key="dummy_track",
        title="Dummy Track",
        subtitle="Contract test track",
        description="Tests that adding a 4th track requires only registry data and seed files.",
        order=99,
        coding_capabilities=("python",),
        coding_rules={"total": 3, "required_categories": ["coding"], "allow_sql": False, "selection_groups": []},
        scope_defaults={
            "track": "dummy_track",
            "display_name": "Dummy Track",
            "allowed_topics": ["dummy_core", "dummy_adv"],
            "topic_shares": {"dummy_core": 0.5, "dummy_adv": 0.5},
            "forbidden_topics": ["astrology"],
            "forbidden_libraries": ["forbidden_lib"],
            "allowed_libraries": ["python_stdlib"],
            "coding_rules": {"total": 3, "allow_sql": False},
        },
        taxonomy=[("Dummy Skill", "Core dummy skill"), ("Dummy Advanced", "Advanced dummy skill")],
        topic_aliases={"basics": "dummy_core"},
        resume_hint_keywords=("dummy",),
        skill_keyword_fallback={"dummy": "Dummy Skill"},
        resume_question_guidance="Test dummy_core and dummy_adv concepts.",
        aptitude_mix={
            "quantitative": 0.2,
            "logical_reasoning": 0.2,
            "verbal": 0.2,
            "data_interpretation": 0.2,
            "series_patterns": 0.2,
        },
        guard_summary="dummy_core and dummy_adv",
    )


def test_unknown_track_raises_and_never_falls_back_to_python():
    """Unknown tracks must raise ValueError instead of silently falling back to python."""
    with pytest.raises(ValueError, match="Unknown track"):
        get_track("nonexistent_track")
    with pytest.raises(ValueError, match="Unknown track"):
        _get_track_skill_names(None, "nonexistent_track")


def test_add_a_track_contract_dummy_track(monkeypatch):
    """Registering 'dummy_track' in app/tracks.py makes the entire portal work end-to-end."""
    monkeypatch.setattr("app.services.llm_client.OllamaClient.embed", lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")))
    register_track(_dummy_spec())
    try:
        assert TrackSelectionInput(track="dummy_track").track == "dummy_track"

        db = SessionLocal()
        try:
            seed_track_scopes(db)
            seed_skill_taxonomy(db)
            seed_runtime_settings(db)
            seed_aptitude_questions(db)

            mix = get_runtime_setting(db, "aptitude_track_mix")
            secs = get_runtime_setting(db, "exam_sections_config")
            assert "dummy_track" in mix
            assert "dummy_track" in secs

            # Seed dummy bank items for dummy_track with distinct wording so dedup accepts all 15
            distinct_verbs = [
                "configuring memory buffers", "optimizing network sockets", "validating schema payloads",
                "scheduling worker threads", "parsing binary headers", "caching immutable records",
                "tracing distributed spans", "handling timeout retries", "indexing sorted trees",
                "balancing hash partitions", "serializing typed structs", "streaming chunked responses",
                "isolating sandbox processes", "auditing access tokens", "profiling garbage collection",
            ]
            for i in range(15):
                db.add(
                    MCQQuestion(
                        track="dummy_track",
                        topic="dummy_core" if i % 2 == 0 else "dummy_adv",
                        difficulty="medium",
                        primary_skill="Dummy Skill",
                        difficulty_level=2,
                        source_type="bank",
                        section_type="technical_mcq",
                        question_text=f"Scenario {i}: When {distinct_verbs[i]} in a service, what outcome occurs?",
                        options_json=json.dumps(["Option A", "Option B", "Option C", "Option D"]),
                        correct_index=0,
                        explanation="Option A is correct.",
                        is_active=True,
                        review_status="approved",
                        guard_status="passed",
                    )
                )
            for i in range(6):
                db.add(
                    TheoryQuestion(
                        track="dummy_track",
                        topic="dummy_core",
                        skill="Dummy Skill",
                        question_text=f"Dummy Theory Question #{i}",
                        model_answer="Dummy model answer.",
                        key_points_json=json.dumps([{"text": "k1", "weight": 2.0}, {"text": "k2", "weight": 2.0}, {"text": "k3", "weight": 1.0}]),
                        is_active=True,
                        review_status="approved",
                        guard_status="passed",
                    )
                )
            for i in range(4):
                db.add(
                    CodingProblem(
                        track="dummy_track",
                        category="coding",
                        problem_type="python",
                        concept_tag=f"dummy_concept_{i}",
                        primary_skill="Dummy Skill" if i < 2 else "Dummy Advanced",
                        difficulty_level=1,
                        title=f"Dummy Coding #{i}",
                        statement="Return input.",
                        input_format="int",
                        output_format="int",
                        constraints="1..10",
                        starter_code="def solve(x):\n    pass\n",
                        reference_solution="def solve(x):\n    return x\n",
                        sample_cases_json=json.dumps([{"input": "1", "expected_output": "1"}]),
                        hidden_cases_json=json.dumps([{"input": "2", "expected_output": "2"}]),
                        is_active=True,
                        review_status="approved",
                        guard_status="passed",
                    )
                )
            db.commit()

            # Track guard accepts valid & rejects forbidden
            ok_guard = check_mcq_rules_and_keywords(
                db, track="dummy_track", topic="dummy_core", primary_skill="Dummy Skill",
                question_text="In dummy_core, how do you test Dummy Skill?", options=["A", "B", "C", "D"], correct_index=0,
            )
            assert ok_guard.passed
            bad_guard = check_mcq_rules_and_keywords(
                db, track="dummy_track", topic="dummy_core", primary_skill="Dummy Skill",
                question_text="How does astrology predict forbidden_lib?", options=["A", "B", "C", "D"], correct_index=0,
            )
            assert not bad_guard.passed

            # 200 exams for dummy_track: exact counts, zero duplicates
            for i in range(200):
                c = Candidate(
                    full_name=f"Dummy Cand {i}", email=f"dummy_{i}@example.com", phone=f"98000{i:05d}"[:10],
                    college="Dummy Univ", degree="BTech", graduation_year=2026, cgpa_or_percentage="8.5",
                    consent_given=True, track="dummy_track", resume_status="FALLBACK", exam_status="READY",
                    session_token=f"tok_dummy_{i}", is_synthetic=True,
                )
                db.add(c)
                db.commit()
                db.refresh(c)
                s = ExamSession(candidate_id=c.id)
                db.add(s)
                db.commit()
                freeze_session_sections(db, s, "dummy_track")

                assert prepare_candidate_aptitude(db, c) == 5
                assert prepare_candidate_theory(db, c) == 5
                assert prepare_candidate_mcqs(db, c) == 12
                assert len(assign_coding_problems(db, c)) == 3

                qids = [r.question_id for r in db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == c.id).all()]
                assert len(qids) == 17 and len(set(qids)) == 17

            # Pool warnings work for dummy_track
            warnings = get_section_pool_warnings(db)
            assert any(w["track"] == "dummy_track" for w in warnings)

            # /track page displays Dummy Track
            cand_ui = db.query(Candidate).filter(Candidate.track == "dummy_track").first()
        finally:
            db.close()

        with TestClient(app) as client:
            client.cookies.set("candidate_session", cand_ui.session_token)
            r_track = client.get("/track")
            assert r_track.status_code == 200
            assert "Dummy Track" in r_track.text
    finally:
        unregister_track("dummy_track")
