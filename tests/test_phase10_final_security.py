"""Phase 10 final security checklist: zero leakage, security headers, and zero-emoji check."""

import re
from pathlib import Path

from app.config import BASE_DIR
from app.database import SessionLocal
from app.models import Candidate, CandidateMCQ
from app.services.question_selector import prepare_candidate_mcqs
from tests.conftest import get_csrf_headers

FORBIDDEN_CANDIDATE_KEYS = (
    "correct_index",
    "correct_option",
    "explanation",
    "difficulty_level",
    "primary_skill",
    "secondary_skill",
    "hidden_cases",
    "score_percent",
    "skill_scores",
    "weak_topics",
    "estimated_ability",
    "adaptive_audit",
)


def test_all_candidate_endpoints_never_leak_sensitive_fields(client, monkeypatch):
    """Verify no candidate API or page ever exposes answers, difficulty, skills, or scores."""
    from app.services.llm_client import OllamaError
    monkeypatch.setattr("app.services.llm_client.OllamaClient.generate_json", lambda *_a, **_kw: (_ for _ in ()).throw(OllamaError("offline")))
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Zero Leak",
            email="zeroleak@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            resume_status="FALLBACK",
            track="python",
            session_token="tok_zleak",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        prepare_candidate_mcqs(db, cand)
    finally:
        db.close()

    client.cookies.set("candidate_session", "tok_zleak")
    headers = get_csrf_headers(client)

    r_status = client.get("/api/candidate/status")
    assert r_status.status_code == 200
    for key in FORBIDDEN_CANDIDATE_KEYS:
        assert key not in r_status.text

    client.post("/exam/mcq/start", headers=headers, follow_redirects=False)
    r_mcq_state = client.get("/api/mcq/state")
    assert r_mcq_state.status_code == 200
    for key in FORBIDDEN_CANDIDATE_KEYS:
        assert key not in r_mcq_state.text

    aid = r_mcq_state.json()["questions"][0]["assignment_id"]
    r_ans = client.post("/api/mcq/answer", json={"assignment_id": aid, "selected_index": 0}, headers=headers)
    assert r_ans.status_code == 200
    assert r_ans.json() == {"status": "saved", "assignment_id": aid}

    r_mcq_sub = client.post("/api/mcq/submit", headers=headers)
    assert r_mcq_sub.status_code == 200
    assert r_mcq_sub.json() == {"status": "submitted", "next_url": "/exam/coding"}

    client.get("/exam/coding")
    r_code_state = client.get("/api/coding/state")
    assert r_code_state.status_code == 200
    for key in FORBIDDEN_CANDIDATE_KEYS:
        assert key not in r_code_state.text

    r_fin = client.post("/api/coding/finish", headers=headers)
    assert r_fin.status_code == 200
    # Wait briefly for the background skill_report job to finish before DB teardown
    import time
    from app.models import BackgroundJob
    db = SessionLocal()
    try:
        for _ in range(30):
            job = db.query(BackgroundJob).order_by(BackgroundJob.id.desc()).first()
            if job and job.status in ("SUCCEEDED", "FAILED"):
                break
            db.expire_all()
            time.sleep(0.05)
    finally:
        db.close()

    r_comp = client.get("/complete")
    assert r_comp.status_code == 200
    for key in FORBIDDEN_CANDIDATE_KEYS:
        assert key not in r_comp.text


def test_security_headers_present_on_responses(client):
    """Verify defensive HTTP security headers are attached to responses."""
    r = client.get("/health")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_zero_emojis_in_codebase_and_docs():
    """Ensure no emojis appear anywhere in app/, data/, tests/, or README.md."""
    emoji_pattern = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    targets = [BASE_DIR / "README.md"]
    for folder in ("app", "data", "tests"):
        targets.extend((BASE_DIR / folder).rglob("*"))

    for path in targets:
        if path.is_file() and path.suffix in (".py", ".html", ".css", ".js", ".json", ".md"):
            content = path.read_text(encoding="utf-8", errors="ignore")
            assert not emoji_pattern.search(content), f"Emoji found in {path}"
