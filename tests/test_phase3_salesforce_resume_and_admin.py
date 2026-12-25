"""Phase 3 tests: Salesforce candidate admin detail, skill profile, CSV export, and resume parser aliases."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.services.aptitude_service import prepare_candidate_aptitude
from app.services.coding_service import assign_coding_problems, seed_coding_bank
from app.services.question_selector import prepare_candidate_mcqs, seed_mcq_bank
from app.services.resume_parser import extract_known_skills_from_text
from app.services.theory_service import prepare_candidate_theory, seed_theory_questions
from app.tracks import get_track
from tests.conftest import get_csrf_headers


def test_salesforce_resume_parser_extracts_salesforce_skills() -> None:
    text = (
        "Aarav Mehta\n"
        "Skills: Apex, SOQL, SOSL, Lightning Web Components, Flow, SFDX, @RestResource, Git\n"
        "Built a bulkified Contact trigger and an LWC datatable with REST API integration."
    )
    skills = extract_known_skills_from_text(text)
    skills_lower = {s.lower() for s in skills}
    assert "apex" in skills_lower or "soql" in skills_lower
    assert any("lwc" in s or "lightning" in s for s in skills_lower)


def test_salesforce_admin_candidate_pages_skill_profile_and_csv(client) -> None:
    settings = get_settings()
    with SessionLocal() as db:
        seed_mcq_bank(db)
        seed_coding_bank(db)
        seed_theory_questions(db)

        now = datetime.now(timezone.utc)
        cand = Candidate(
            full_name="SF Admin View Candidate",
            email="sf_admin_view@example.com",
            phone="9876543210",
            college="State Tech",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.8",
            consent_given=True,
            track="salesforce_developer",
            exam_status="COMPLETED",
            admin_status="PENDING",
            session_token="sf-admin-view-token",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.flush()

        exam_session = ExamSession(
            candidate_id=cand.id,
            aptitude_submitted_at=now,
            aptitude_score=4,
            aptitude_total=5,
            theory_submitted_at=now,
            theory_score=18.0,
            theory_max_score=25.0,
            mcq_submitted_at=now,
            mcq_total_score=10,
            mcq_total_questions=12,
            coding_submitted_at=now,
            coding_score_percent=80.0,
        )
        db.add(exam_session)
        db.commit()

        prepare_candidate_aptitude(db, cand)
        prepare_candidate_theory(db, cand)
        prepare_candidate_mcqs(db, cand)
        assign_coding_problems(db, cand)
        cand_id = cand.id

    # Log in as admin with CSRF headers
    headers = get_csrf_headers(client)
    login_resp = client.post(
        "/admin/login",
        data={"username": settings.admin_username, "password": settings.admin_password},
        headers=headers,
        follow_redirects=False,
    )
    assert login_resp.status_code in (302, 303)

    track_title = get_track("salesforce_developer").title
    for tab in ("overview", "scores", "skills", "code", "resume"):
        r = client.get(f"/admin/candidates/{cand_id}/{tab}")
        assert r.status_code == 200, f"Tab {tab} failed: {r.status_code}"
        assert "SF Admin View Candidate" in r.text
        assert track_title in r.text

    # CSV export includes Salesforce Developer display name and candidate row
    csv_resp = client.get("/admin/export.csv")
    assert csv_resp.status_code == 200
    assert "sf_admin_view@example.com" in csv_resp.text
    assert track_title in csv_resp.text
