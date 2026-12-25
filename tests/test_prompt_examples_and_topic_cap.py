"""Tests for formatted prompt examples, 8-angle assignment, and 500-exam/track first-pass topic-cap rate."""

from __future__ import annotations

import json

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.schemas.resume import ParsedResume, ProjectItem
from app.services.llm_client import OllamaError
from app.services.mcq_generator import _build_batched_project_mcq_prompt, _get_track_skill_names
from app.services.question_selector import prepare_candidate_mcqs
from app.services.runtime_settings import get_runtime_setting, seed_runtime_settings
from app.services.track_guard import validate_mcq_exam_assembly
from app.services.track_scope_service import get_track_scope_dict
from app.tracks import get_valid_track_keys


def test_built_prompts_include_formatted_examples_and_8_angles():
    """Built batched prompt for every registered track includes formatted examples and 8 distinct angles."""
    db = SessionLocal()
    try:
        seed_runtime_settings(db)
        raw_angles = get_runtime_setting(db, "resume_mcq_angles")
        angles = json.loads(raw_angles) if isinstance(raw_angles, str) else raw_angles
        assert isinstance(angles, list) and len(angles) == 8
        proj = [
            ProjectItem(
                name="SampleProject",
                description="Built a pipeline using Python, SQL, and ML.",
                technologies_used=["Python", "SQL"],
                candidate_role="Intern",
            )
        ]
        for track in get_valid_track_keys():
            scope = get_track_scope_dict(db, track) or {}
            allowed_topics = list((scope.get("topic_shares") or {}).keys())
            allowed_skills = _get_track_skill_names(db, track)
            prompt = _build_batched_project_mcq_prompt(
                projects=proj,
                skills=["Python", "SQL"],
                track=track,
                allowed_skills=allowed_skills,
                allowed_topics=allowed_topics,
                forbidden_summary="off-track",
                count=8,
                angles=angles,
            )
            assert "Good examples:" in prompt, f"{track} missing Good examples:"
            assert "tested_topic=" in prompt, f"{track} missing tested_topic="
            assert "tested_skill=" in prompt, f"{track} missing tested_skill="
            for idx, ang in enumerate(angles, start=1):
                assert f"Item {idx}: focus on `{ang}`" in prompt
    finally:
        db.close()


def test_500_exams_per_track_first_assembly_passes_95_percent_without_rebuilding(monkeypatch):
    """At least 95% of 500 exams per track pass assembly guard on the first try without rebuilding."""
    settings = get_settings()
    monkeypatch.setattr(settings, "exam_mode", "fixed")
    monkeypatch.setattr(
        "app.services.llm_client.OllamaClient.embed",
        lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")),
    )

    import app.services.question_selector as qs

    first_pass_results: list[bool] = []
    orig_validate = qs.validate_mcq_exam_assembly

    def _spy_validate(*args, **kwargs):
        res = orig_validate(*args, **kwargs)
        first_pass_results.append(bool(res.passed))
        return res

    monkeypatch.setattr(qs, "validate_mcq_exam_assembly", _spy_validate)

    db = SessionLocal()
    try:
        parsed_sample = ParsedResume(
            skills=["Python", "SQL", "Pandas", "Statistics", "Scikit-learn"],
            projects=[ProjectItem(name="AnalyticsPipeline", description="SQL and Python pipeline", technologies_used=["Python", "SQL", "Pandas"], candidate_role="Intern")],
            experience_summary="Intern",
        ).model_dump_json()

        for track in ("python", "data_analyst", "ai_data_science"):
            first_pass_results.clear()
            for i in range(500):
                cand = Candidate(
                    full_name=f"Cap500 {track} {i}",
                    email=f"cap500_{track}_{i}@example.com",
                    phone=f"97000{i:05d}"[:10],
                    college="Test Univ",
                    degree="BTech",
                    graduation_year=2026,
                    cgpa_or_percentage="8.5",
                    consent_given=True,
                    resume_status="READY",
                    parsed_resume_json=parsed_sample,
                    track=track,
                    exam_status="READY",
                    session_token=f"tok_cap500_{track}_{i}",
                    is_synthetic=True,
                )
                db.add(cand)
                db.commit()
                db.refresh(cand)
                # Skip LLM in this 1500-exam stress test so Stage 3 resume_fallback runs directly
                monkeypatch.setattr(qs, "generate_resume_mcqs", lambda *a, **kw: [])
                cnt = prepare_candidate_mcqs(db, cand)
                assert cnt == 12

            passed_first = sum(1 for ok in first_pass_results if ok)
            rate = passed_first / 500.0
            print(f"[500-exam first-pass rate] track={track}: {passed_first}/500 ({rate * 100:.1f}%)")
            assert rate >= 0.95, f"{track} first-pass rate {rate * 100:.1f}% < 95%"
    finally:
        db.close()
