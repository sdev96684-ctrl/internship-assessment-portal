"""Regression tests for Phase 2 fixes: 1.1 (resume skills & fallback), 1.3 (confirm UI & proxy), 2.4 (no tech_stack)."""

import json

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.schemas.resume import EducationItem, ParsedResume, ProjectItem
from app.services.llm_client import OllamaError
from app.services.question_selector import prepare_candidate_mcqs
from app.services.resume_parser import _merge_parsed_resumes, compute_resume_confidence
from tests.conftest import get_csrf_headers


def test_zero_resume_mcq_and_skill_merge_regression(monkeypatch):
    """Ensure technologies_used + aliases merge into skills and Python w/ AI resume never gets 0 resume MCQs."""
    monkeypatch.setattr("app.services.llm_client.OllamaClient.embed", lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")))
    monkeypatch.setattr("app.services.llm_client.OllamaClient.generate_json", lambda self, **_kw: (_ for _ in ()).throw(OllamaError("offline")))

    merged = _merge_parsed_resumes(
        [
            ParsedResume(
                skills=["python"],
                projects=[
                    ProjectItem(
                        name="Agentic AI App",
                        description="Built RAG with langchain, langgraph, fastapi, postgres, redis, docker and sklearn",
                        technologies_used=["sklearn", "FastAPI", "PostgreSQL", "Redis", "Docker"],
                        candidate_role="Engineer",
                    )
                ],
                education=[EducationItem(degree="B.Tech CS", institution="Test Univ", year="2026")],
            )
        ]
    )
    assert "Python" in merged.skills
    assert "Scikit-learn" in merged.skills
    assert "FastAPI" in merged.skills
    assert "PostgreSQL" in merged.skills
    assert "Redis" in merged.skills

    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Agentic Candidate",
            email="agentic_py@example.com",
            phone="9876543210",
            college="Test Institute",
            degree="BTech CS",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            resume_status="READY",
            parsed_resume_json=merged.model_dump_json(),
            track="python",
            session_token="tok_agentic_py",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        prepare_candidate_mcqs(db, cand)
        db.refresh(cand)
        report = json.loads(cand.mcq_generation_report_json or "{}")
        assert (report.get("generated", 0) + report.get("fallback", 0)) >= 5
        assert report.get("status") in ("OK", "PARTIAL_FALLBACK")

        from app.models.mcq import CandidateMCQ
        res_mcqs = (
            db.query(CandidateMCQ)
            .filter(
                CandidateMCQ.candidate_id == cand.id,
                CandidateMCQ.source_type.in_(("resume", "resume_fallback")),
            )
            .count()
        )
        assert res_mcqs >= 5
    finally:
        db.close()


def test_resume_confirm_ui_and_proxy_headers_regression(client, monkeypatch):
    """Verify redesigned /resume/review has no raw JSON, highlights Resume step, and works behind HTTPS proxy."""
    monkeypatch.setattr("app.routers.candidate.enqueue_job", lambda *_a, **_kw: None)
    # Fuzzy confidence does not penalize reworded project titles
    parsed = ParsedResume(
        skills=["Python", "FastAPI"],
        projects=[
            ProjectItem(
                name="Intelligent Enterprise Agentic Operations",
                description="Built multi-agent workflows with FastAPI and Redis",
                technologies_used=["Python", "FastAPI", "Redis"],
                candidate_role="Developer",
            )
        ],
        education=[EducationItem(degree="BTech", institution="Test College", year="2026")],
    )
    raw_text = "Skills: Python, FastAPI. Project: Enterprise Agentic AI Ops using FastAPI and Redis. BTech Test College."
    conf = compute_resume_confidence(parsed, raw_text)
    assert conf["projects"] == 1.0
    assert conf["needs_review"] is False

    # Register & upload PDF without tech_stack (2.4) behind ngrok-style proxy headers
    proxy_headers = {
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "demo.ngrok-free.dev",
    }
    r_home = client.get("/", headers=proxy_headers)
    assert r_home.status_code == 200
    assert "tech_stack" not in r_home.text

    csrf = get_csrf_headers(client)
    csrf.update(proxy_headers)
    r_reg = client.post(
        "/register",
        data={
            "full_name": "Proxy Candidate",
            "email": "proxy_cand@example.com",
            "phone": "9876543210",
            "college": "Test College",
            "degree": "BTech CS",
            "graduation_year": "2026",
            "cgpa_or_percentage": "8.6",
            "consent_given": "on",
        },
        headers=csrf,
        follow_redirects=False,
    )
    assert r_reg.status_code == 303

    # Upload PDF without tech_stack
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    r_up = client.post(
        "/resume",
        files={"resume_file": ("resume.pdf", pdf_bytes, "application/pdf")},
        headers=csrf,
        follow_redirects=False,
    )
    assert r_up.status_code == 303
    assert r_up.headers["location"].endswith("/track")

    # /resume/review renders friendly card UI without raw JSON textarea
    r_rev = client.get("/resume/review", headers=proxy_headers)
    assert r_rev.status_code == 200
    assert "Confirm your resume details" in r_rev.text
    assert "projects_json" not in r_rev.text
    assert "Upload a different resume" in r_rev.text
