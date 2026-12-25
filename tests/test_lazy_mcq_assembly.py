"""Tests for lazy technical MCQ assembly and non-blocking background resume generation."""

from __future__ import annotations

import json
import uuid

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.question_selector import prepare_candidate_mcqs
from tests.conftest import get_csrf_headers


def _create_ready_candidate(track: str = "python") -> int:
    db = SessionLocal()
    try:
        uid = uuid.uuid4().hex[:8]
        cand = Candidate(
            full_name=f"Lazy Test {uid}",
            email=f"lazy_{uid}@example.com",
            phone="9876543210",
            college="Test Institute",
            degree="B.Tech CSE",
            graduation_year=2026,
            cgpa_or_percentage="8.5 CGPA",
            resume_status="READY",
            resume_needs_review=False,
            exam_status="REGISTERED",
            track=track,
            parsed_resume_json=json.dumps(
                {
                    "skills": ["Python", "FastAPI", "SQL", "Pytest"],
                    "projects": [
                        {
                            "name": "OrderFlow API",
                            "description": "Built async REST API with FastAPI and SQLAlchemy.",
                            "technologies_used": ["Python", "FastAPI", "SQLAlchemy"],
                            "candidate_role": "Backend Developer",
                        }
                    ],
                    "education": [],
                    "experience_years": 0.5,
                }
            ),
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        return cand.id
    finally:
        db.close()


def test_track_selection_starts_exam_immediately_at_aptitude(client, monkeypatch):
    """Submitting track must mark candidate READY immediately and route Start Exam to Aptitude."""
    enqueued: list[tuple] = []
    monkeypatch.setattr(
        "app.routers.candidate.enqueue_job",
        lambda db, job_type, fn_path, *args: enqueued.append((job_type, fn_path, args)),
    )

    headers = get_csrf_headers(client)
    uid = uuid.uuid4().hex[:8]
    reg_res = client.post(
        "/register",
        data={
            "full_name": "Lazy Test Candidate",
            "email": f"lazy_{uid}@example.com",
            "phone": "9876543210",
            "college": "Test Institute",
            "degree": "B.Tech CSE",
            "graduation_year": "2026",
            "cgpa_or_percentage": "8.5 CGPA",
            "consent_given": "on",
        },
        headers=headers,
        follow_redirects=False,
    )
    assert reg_res.status_code == 303
    db = SessionLocal()
    try:
        cand = db.query(Candidate).filter(Candidate.email == f"lazy_{uid}@example.com").first()
        cid = cand.id
        cand.resume_status = "READY"
        cand.resume_needs_review = False
        cand.parsed_resume_json = json.dumps(
            {
                "skills": ["Python", "FastAPI", "SQL", "Pytest"],
                "projects": [
                    {
                        "name": "OrderFlow API",
                        "description": "Built async REST API with FastAPI and SQLAlchemy.",
                        "technologies_used": ["Python", "FastAPI", "SQLAlchemy"],
                        "candidate_role": "Backend Developer",
                    }
                ],
                "education": [],
                "experience_years": 0.5,
            }
        )
        db.commit()
    finally:
        db.close()

    res_track = client.post("/track", data={"track": "python"}, headers=headers, follow_redirects=False)
    assert res_track.status_code == 303
    assert res_track.headers["location"] == "/instructions"
    assert len(enqueued) == 1
    assert enqueued[0][1] == "app.services.question_selector.generate_resume_mcqs_background"

    db = SessionLocal()
    try:
        cand = db.query(Candidate).filter(Candidate.id == cid).first()
        assert cand.exam_status == "READY"
        assert db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cid).count() == 0
    finally:
        db.close()

    res_start = client.post("/exam/start", headers=headers, follow_redirects=False)
    assert res_start.status_code == 303
    assert res_start.headers["location"] == "/exam/aptitude"


def test_lazy_mcq_assembly_consumes_approved_questions_and_flags_early_open(client):
    """Opening /exam/mcq while background generation is RUNNING waits/proceeds, keeps approved rows, and sets flag."""
    headers = get_csrf_headers(client)
    uid = uuid.uuid4().hex[:8]
    reg_res = client.post(
        "/register",
        data={
            "full_name": "Lazy Open Candidate",
            "email": f"lazyopen_{uid}@example.com",
            "phone": "9876543211",
            "college": "Test Institute",
            "degree": "B.Tech CSE",
            "graduation_year": "2026",
            "cgpa_or_percentage": "8.5 CGPA",
            "consent_given": "on",
        },
        headers=headers,
        follow_redirects=False,
    )
    assert reg_res.status_code == 303
    db = SessionLocal()
    try:
        cand = db.query(Candidate).filter(Candidate.email == f"lazyopen_{uid}@example.com").first()
        cid = cand.id
        cand.track = "python"
        cand.resume_status = "READY"
        cand.resume_needs_review = False
        cand.parsed_resume_json = json.dumps(
            {
                "skills": ["Python", "FastAPI", "SQL", "Pytest"],
                "projects": [
                    {
                        "name": "OrderFlow API",
                        "description": "Built async REST API with FastAPI and SQLAlchemy.",
                        "technologies_used": ["Python", "FastAPI", "SQLAlchemy"],
                        "candidate_role": "Backend Developer",
                    }
                ],
                "education": [],
                "experience_years": 0.5,
            }
        )
        cand.exam_status = "THEORY_IN_PROGRESS"
        cand.mcq_generation_report_json = json.dumps(
            {
                "requested": 6,
                "generated": 2,
                "fallback": 0,
                "rejected": {"duplicate": 1},
                "status": "RUNNING",
                "started_at": "2026-12-17T09:00:00+00:00",
                "finished_at": None,
                "duration_ms": 0.0,
                "opened_before_generation_finished": False,
            }
        )
        # Persist 2 already-approved resume_generated MCQs
        for i in range(2):
            db.add(
                MCQQuestion(
                    track="python",
                    topic="python_core",
                    difficulty="medium",
                    primary_skill="Python",
                    secondary_skill="FastAPI",
                    difficulty_level=3,
                    source_type="resume",
                    candidate_id=cid,
                    question_text=f"In OrderFlow API, how does async handler {i} avoid blocking the event loop?",
                    options_json=json.dumps(["Use await on async I/O", "Call time.sleep(5)", "Use global locks", "Spawn OS threads per byte"]),
                    correct_index=0,
                    explanation="Async I/O yields control.",
                    is_active=True,
                    review_status="pending",
                    guard_status="passed",
                    guard_reason="",
                )
            )
        sess = ExamSession(
            candidate_id=cid,
            exam_mode="fixed_all_visible",
            mcq_target_count=12,
            mcq_time_limit_minutes=15,
            coding_target_count=2,
            coding_time_limit_minutes=27,
        )
        db.add(sess)
        db.commit()
    finally:
        db.close()

    # First open without proceed=1 while RUNNING shows the progress screen (20s cap)
    res_wait = client.get("/exam/mcq")
    assert res_wait.status_code == 200
    assert "Preparing Your Technical Questions" in res_wait.text

    # Proceeding after wait cap assembles technical_mcq lazily with the 2 approved resume questions
    res_go = client.get("/exam/mcq?proceed=1")
    assert res_go.status_code == 200
    assert "Technical MCQ" in res_go.text or "mcq" in res_go.text.lower()
    # Candidate HTML must never leak source labels or correct_index
    assert "resume_fallback" not in res_go.text
    assert "correct_index" not in res_go.text

    db = SessionLocal()
    try:
        rows = (
            db.query(CandidateMCQ)
            .filter(CandidateMCQ.candidate_id == cid, CandidateMCQ.section_type == "technical_mcq")
            .all()
        )
        assert len(rows) == 12
        qids = [r.question_id for r in rows]
        assert len(set(qids)) == 12
        resume_rows = [r for r in rows if r.source_type == "resume"]
        fallback_rows = [r for r in rows if r.source_type == "resume_fallback"]
        assert len(resume_rows) == 2
        assert len(fallback_rows) >= 3

        cand = db.query(Candidate).filter(Candidate.id == cid).first()
        rep = json.loads(cand.mcq_generation_report_json)
        assert rep["opened_before_generation_finished"] is True
        assert rep["generated"] == 2
    finally:
        db.close()


def test_lazy_assembly_no_cross_section_duplicates_with_aptitude():
    """Questions assigned in Aptitude must never be reused during lazy Technical MCQ assembly."""
    cid = _create_ready_candidate(track="python")
    db = SessionLocal()
    try:
        cand = db.query(Candidate).filter(Candidate.id == cid).first()
        bank_q = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.source_type == "bank").first()
        assert bank_q is not None
        db.add(
            CandidateMCQ(
                candidate_id=cid,
                question_id=bank_q.id,
                section_type="aptitude",
                order_index=1,
                shuffled_options_json=bank_q.options_json,
                correct_index=bank_q.correct_index,
                source_type="bank",
            )
        )
        db.commit()

        count = prepare_candidate_mcqs(db, cand, use_existing_only=True)
        assert count == 12
        tech_qids = {
            r.question_id
            for r in db.query(CandidateMCQ)
            .filter(CandidateMCQ.candidate_id == cid, CandidateMCQ.section_type == "technical_mcq")
            .all()
        }
        assert bank_q.id not in tech_qids
    finally:
        db.close()
