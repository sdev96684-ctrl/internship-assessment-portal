"""Phase 4 contract & capability tests: Sections Registry (takehome hook) and Execution Capabilities."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.execution import UnsupportedProblemTypeError, get_execution_mode, validate_problem_type_for_track
from app.main import app
from app.models.candidate import Candidate
from app.models.coding import CodingProblem
from app.models.exam import ExamSession
from app.sections import SectionSpec, register_section, unregister_section
from app.services.coding_service import run_sample_cases, seed_coding_bank
from app.services.section_service import (
    compute_weighted_total,
    get_next_section_url,
    get_track_sections_config,
)
from app.services.track_guard import check_coding_rules_and_keywords


def test_takehome_section_contract():
    """Registering a non-timed takehome section preserves weighted_total and routes after coding."""
    spec = SectionSpec(
        key="takehome_demo",
        label="Take-Home Project",
        url="/exam/takehome/takehome_demo",
        kind="takehome",
        weight_key=None,
        default_weight=0.0,
        in_weighted_total=False,
        default_count=1,
        default_minutes_per_question=0.0,
        order=5,
        min_count=1,
        max_count=1,
    )
    register_section(spec)
    try:
        db = SessionLocal()
        try:
            cand = Candidate(
                full_name="Takehome Cand", email="takehome@example.com", phone="9876500001",
                college="Test Univ", degree="BTech", graduation_year=2026, cgpa_or_percentage="8.5",
                consent_given=True, track="python", exam_status="CODING_IN_PROGRESS",
                session_token="tok_takehome_1", is_synthetic=True,
            )
            db.add(cand)
            db.commit()
            db.refresh(cand)
            sess = ExamSession(
                candidate_id=cand.id,
                aptitude_score=5, aptitude_total=5,
                theory_score=20.0, theory_max_score=25.0, theory_grading_status="graded",
                mcq_total_score=10, mcq_total_questions=12,
                coding_score_percent=80.0,
            )
            db.add(sess)
            db.commit()

            secs = get_track_sections_config(db, "python")
            th_sec = next(s for s in secs if s["key"] == "takehome_demo")
            assert th_sec["time_limit_minutes"] == 0
            assert th_sec["kind"] == "takehome"

            next_url = get_next_section_url(db, cand, sess, "coding")
            assert next_url == "/exam/takehome/takehome_demo"

            scores = compute_weighted_total(db, sess)
            assert "takehome_demo" not in scores["weights"]
            assert scores["weighted_total"] > 0
        finally:
            db.close()

        with TestClient(app) as client:
            client.cookies.set("candidate_session", "tok_takehome_1")
            r = client.get("/exam/takehome/takehome_demo")
            assert r.status_code == 200
            assert "Take-Home Project" in r.text
            assert "Untimed" in r.text
    finally:
        unregister_section("takehome_demo")


def test_execution_capabilities_reject_unsupported_problem_types(tmp_path: Path):
    """Unsupported problem_types are rejected at load, guard, and runtime (never treated as Python)."""
    with pytest.raises(UnsupportedProblemTypeError):
        validate_problem_type_for_track("java", "python")
    with pytest.raises(UnsupportedProblemTypeError):
        validate_problem_type_for_track("sql", "python")
    with pytest.raises(UnsupportedProblemTypeError):
        get_execution_mode("javascript")

    db = SessionLocal()
    try:
        # 1. Track guard rejects unsupported problem_type
        g_res = check_coding_rules_and_keywords(
            db, track="python", problem_type="java", category="coding",
            concept_tag="java_test", primary_skill="Python", title="Java Test",
            statement="Solve", starter_code="class A {}", reference_solution="class A { int x; }",
        )
        assert not g_res.passed
        assert any("Unsupported problem_type" in r for r in g_res.reasons)

        # 2. Seeder rejects unsupported problem_type at load time
        bad_seed = [
            {
                "track": "python", "category": "coding", "problem_type": "ruby",
                "concept_tag": "ruby_test", "primary_skill": "Python", "difficulty_level": 1,
                "title": "Ruby Bad", "statement": "Solve", "input_format": "in", "output_format": "out",
                "constraints": "none", "starter_code": "def f; end", "reference_solution": "def f; 1; end",
                "sample_cases": [{"input": "1", "output": "1"}], "hidden_cases": [{"input": "1", "output": "1"}],
            }
        ]
        bad_file = tmp_path / "bad_coding.json"
        bad_file.write_text(json.dumps(bad_seed), encoding="utf-8")
        with pytest.raises(UnsupportedProblemTypeError):
            seed_coding_bank(db, seed_path=bad_file)

        # 3. Runtime never treats unknown problem_type as Python; returns safe generic message
        bad_prob = CodingProblem(
            track="python", category="coding", problem_type="go", concept_tag="go_test",
            primary_skill="Python", difficulty_level=1, title="Go Bad", statement="Solve",
            input_format="in", output_format="out", constraints="none",
            starter_code="func main(){}", reference_solution="",
            sample_cases_json=json.dumps([{"input": "1", "output": "1"}]),
            hidden_cases_json=json.dumps([]),
        )
        status, results = run_sample_cases(bad_prob, "print(1)")
        assert status == "UNSUPPORTED_TYPE"
        assert "contact the administrator" in results[0].error
        assert "go" not in results[0].error.lower()
    finally:
        db.close()
