"""Phase 7 stress tests: 50 sample exams per track + starter-code & answer-exposure checks."""

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.coding_service import assign_coding_problems
from app.services.llm_client import OllamaError
from app.services.question_selector import prepare_candidate_mcqs
from app.services.track_guard import (
    check_coding_rules_and_keywords,
    check_mcq_rules_and_keywords,
    validate_coding_exam_assembly,
    validate_mcq_exam_assembly,
)
from tests.conftest import get_csrf_headers


def test_50_sample_exams_per_track_blueprint_and_guard(monkeypatch):
    """Build 50 exams for each track (150 total) and assert zero guard, share, duplicate, or starter-leak failures."""
    settings = get_settings()
    monkeypatch.setattr(settings, "exam_mode", "fixed")
    # Keep test fast and deterministic by avoiding live Ollama embedding calls
    monkeypatch.setattr("app.services.llm_client.OllamaClient.embed", lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")))

    db = SessionLocal()
    try:
        # Approve all 15 coding problems per track so full 15-problem pool is exercised
        db.query(CodingProblem).update({"review_status": "approved"})
        db.commit()

        failures: list[str] = []
        for track in ("python", "data_analyst", "ai_data_science"):
            for i in range(50):
                cand = Candidate(
                    full_name=f"Stress {track} {i}",
                    email=f"stress_{track}_{i}@example.com",
                    phone="9999999999",
                    college="Test Institute",
                    degree="BTech",
                    graduation_year=2026,
                    cgpa_or_percentage="8.5",
                    consent_given=True,
                    resume_status="FALLBACK",
                    track=track,
                    session_token=f"tok_{track}_{i}",
                )
                db.add(cand)
                db.commit()
                db.refresh(cand)

                mcq_count = prepare_candidate_mcqs(db, cand)
                if mcq_count != 12:
                    failures.append(f"{track}#{i}: expected 12 MCQs, got {mcq_count}")
                    continue

                mcq_rows = (
                    db.query(CandidateMCQ, MCQQuestion)
                    .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
                    .filter(CandidateMCQ.candidate_id == cand.id)
                    .all()
                )
                mcqs = [q for _a, q in mcq_rows]
                for q in mcqs:
                    import json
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
                        failures.append(f"{track}#{i} MCQ id={q.id}: {res.reasons}")

                mcq_guard = validate_mcq_exam_assembly(
                    db,
                    track=track,
                    selected_mcqs=mcqs,
                    check_topic_shares=True,
                )
                if not mcq_guard.passed:
                    failures.append(f"{track}#{i} MCQ assembly: {mcq_guard.reasons}")

                coding_assigns = assign_coding_problems(db, cand)
                if len(coding_assigns) != 3:
                    failures.append(f"{track}#{i}: expected 3 coding problems, got {len(coding_assigns)}")
                    continue

                coding_probs = [
                    db.query(CodingProblem).filter(CodingProblem.id == a.problem_id).first()
                    for a in coding_assigns
                ]
                for prob in coding_probs:
                    import json
                    if prob.reference_solution and prob.reference_solution.strip() in prob.starter_code:
                        failures.append(f"{track}#{i} coding id={prob.id}: starter_code leaks reference_solution")
                    c_res = check_coding_rules_and_keywords(
                        db,
                        track=prob.track,
                        problem_type=prob.problem_type,
                        category=prob.category,
                        concept_tag=prob.concept_tag,
                        primary_skill=prob.primary_skill,
                        title=prob.title,
                        statement=prob.statement,
                        starter_code=prob.starter_code,
                        reference_solution=prob.reference_solution,
                        difficulty_level=prob.difficulty_level,
                        hidden_cases_count=len(json.loads(prob.hidden_cases_json)),
                    )
                    if not c_res.passed:
                        failures.append(f"{track}#{i} coding id={prob.id}: {c_res.reasons}")

                coding_guard = validate_coding_exam_assembly(db, track=track, selected_problems=coding_probs)
                if not coding_guard.passed:
                    failures.append(f"{track}#{i} coding assembly: {coding_guard.reasons}")

        assert not failures, "Phase 7 stress failures:\n" + "\n".join(failures[:20])
    finally:
        db.close()


def test_candidate_responses_never_expose_answers_and_admin_guard_protected(client):
    """Verify candidate MCQ/coding APIs never leak solutions/keys and /admin/guard is admin-only."""
    # /admin/guard redirects unauthenticated users
    r_unauth = client.get("/admin/guard", follow_redirects=False)
    assert r_unauth.status_code == 303
    assert "/admin/login" in r_unauth.headers["location"]

    # Register candidate & skip resume upload via DB fallback for fast API check
    client.get("/")
    res = client.post(
        "/register",
        data={
            "full_name": "Audit Candidate",
            "email": "audit@example.com",
            "phone": "9876543210",
            "college": "Test College",
            "degree": "BTech CS",
            "graduation_year": "2026",
            "cgpa_or_percentage": "8.7",
            "consent_given": "on",
        },
        headers=get_csrf_headers(client),
        follow_redirects=False,
    )
    assert res.status_code == 303

    db = SessionLocal()
    try:
        cand = db.query(Candidate).filter(Candidate.email == "audit@example.com").first()
        cand.resume_status = "FALLBACK"
        cand.track = "data_analyst"
        db.commit()
        prepare_candidate_mcqs(db, cand)
    finally:
        db.close()

    # Start exam & inspect MCQ state API
    client.post("/exam/mcq/start", headers=get_csrf_headers(client), follow_redirects=False)
    mcq_state = client.get("/api/mcq/state")
    assert mcq_state.status_code == 200
    mcq_text = mcq_state.text
    for forbidden_key in ("correct_index", "explanation", "difficulty_level", "primary_skill", "reference_solution"):
        assert forbidden_key not in mcq_text

    # Submit MCQ and inspect Coding state API
    client.post("/api/mcq/submit", headers=get_csrf_headers(client))
    client.get("/exam/coding")
    coding_state = client.get("/api/coding/state")
    assert coding_state.status_code == 200
    coding_text = coding_state.text
    for forbidden_key in ("hidden_cases", "reference_solution", "score_percent", "hidden_passed"):
        assert forbidden_key not in coding_text
