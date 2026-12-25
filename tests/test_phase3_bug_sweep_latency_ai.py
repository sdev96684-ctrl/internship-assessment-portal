"""Phase 3 bug-sweep tests: D1 Start Exam unblocked, stepper Overview highlight, priority lanes, and D2 AI score/detail display."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.job_queue import get_executor_for_job_type
from tests.conftest import get_csrf_headers


def test_job_queue_separate_priority_lanes_d1() -> None:
    """D1: resume_parse, generate_resume_mcqs, and grade_theory must use distinct executor lanes."""
    parse_ex = get_executor_for_job_type("resume_parse")
    gen_ex = get_executor_for_job_type("generate_resume_mcqs")
    grade_ex = get_executor_for_job_type("grade_theory")
    default_ex = get_executor_for_job_type("skill_report")

    assert parse_ex is not gen_ex
    assert parse_ex is not grade_ex
    assert gen_ex is not grade_ex
    assert parse_ex is not default_ex


def test_instructions_unblocked_and_stepper_highlights_overview_d1(client) -> None:
    """D1: /instructions highlights 'Overview' (not 'Aptitude') and Start Exam is enabled while resume_status='PARSING'."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        cand = Candidate(
            full_name="Early Start Candidate",
            email="earlystart@example.com",
            phone="9990004444",
            college="Test Univ",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.2",
            consent_given=True,
            track="salesforce_developer",
            resume_status="PARSING",
            exam_status="REGISTERED",
            session_token="early-start-tok",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.commit()

    client.cookies.set("candidate_session", "early-start-tok")
    page = client.get("/instructions")
    assert page.status_code == 200
    html = page.text
    assert "Overview" in html
    assert 'aria-current="step"' in html
    # The active step must be Overview, not Aptitude
    step_idx = html.index('aria-current="step"')
    snippet = html[step_idx : html.index("</div>", step_idx)]
    assert "Overview" in snippet
    assert "Aptitude" not in snippet
    # Start Exam button must NOT carry server-side disabled attribute while PARSING
    btn_idx = html.index('id="start-exam-btn"')
    btn_tag = html[btn_idx : html.index(">", btn_idx) + 1]
    assert "disabled" not in btn_tag

    # POST /exam/start proceeds to first section (does not bounce back to /instructions)
    headers = get_csrf_headers(client)
    resp = client.post("/exam/start", headers=headers, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] != "/instructions"


def test_overview_ai_row_score_and_scores_resume_detail_column_d2(client) -> None:
    """D2: Overview shows AI-written MCQ percentage, and Scores tab shows 'Resume Detail Used' column."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        cand = Candidate(
            full_name="D2 Display Candidate",
            email="d2disp@example.com",
            phone="9990005555",
            college="Test Univ",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.6",
            consent_given=True,
            track="salesforce_developer",
            exam_status="COMPLETED",
            session_token="d2-disp-tok",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.flush()
        q = MCQQuestion(
            track="salesforce_developer",
            section_type="technical_mcq",
            topic="sf_apex",
            primary_skill="Apex and SOQL",
            difficulty_level=2,
            source_type="resume",
            source_fact="Project: Lead Deduplication Trigger",
            question_text="In your Lead Deduplication Trigger, how do you avoid SOQL in loops?",
            options_json='["Collect IDs in a Set and query once","Query inside the for loop","Disable governor limits","Use global static strings"]',
            correct_index=0,
            explanation="Bulkify queries using Sets outside loops.",
            is_active=True,
            review_status="approved",
        )
        db.add(q)
        db.flush()
        db.add(ExamSession(
            candidate_id=cand.id,
            mcq_started_at=now - timedelta(minutes=10),
            mcq_submitted_at=now - timedelta(minutes=5),
            mcq_total_score=1,
            mcq_total_questions=1,
            coding_score_percent=0.0,
        ))
        db.add(CandidateMCQ(
            candidate_id=cand.id,
            question_id=q.id,
            order_index=1,
            section_type="technical_mcq",
            source_type="resume",
            shuffled_options_json=q.options_json,
            selected_index=0,
            correct_index=0,
            is_correct=True,
        ))
        db.commit()
        cid = cand.id

    settings = get_settings()
    headers = get_csrf_headers(client)
    lr = client.post("/admin/login", data={"username": settings.admin_username, "password": settings.admin_password}, headers=headers)
    assert lr.status_code in (200, 303)

    ov = client.get(f"/admin/candidates/{cid}/overview")
    assert ov.status_code == 200
    assert "1 questions (100.0%)" in ov.text

    sc = client.get(f"/admin/candidates/{cid}/scores")
    assert sc.status_code == 200
    assert "Resume Detail Used" in sc.text
    assert "Project: Lead Deduplication Trigger" in sc.text


def test_canary_script_exits_2_when_ollama_unreachable() -> None:
    proc = subprocess.run(
        [sys.executable, "scripts/canary_resume_questions.py", "--ollama-url", "http://127.0.0.1:1"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 2
    assert "UNREACHABLE" in proc.stdout
