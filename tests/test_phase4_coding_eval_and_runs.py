"""Phase 4 tests: admin coding evaluation, starter_unchanged, reference solutions, test table, and run logs."""

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.services.admin_auth import seed_default_admin
from app.services.coding_service import assign_coding_problems, seed_coding_bank
from app.services.question_selector import seed_mcq_bank
from app.services.runtime_settings import invalidate_settings_cache, seed_runtime_settings, update_runtime_settings
from app.services.sandbox import ExecutionResult
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import seed_track_scopes


def _setup(tmp_path: Path):
    db_file = tmp_path / "phase4.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    db = TestingSession()
    seed_default_admin(db)
    seed_runtime_settings(db)
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    seed_mcq_bank(db)
    seed_coding_bank(db)
    invalidate_settings_cache()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    client.get("/health")
    csrf = client.cookies.get("csrf_token", "")
    if csrf:
        client.headers.update({"X-CSRF-Token": csrf})
    return client, db


def _make_coding_candidate(db, email: str, token: str) -> tuple[Candidate, list[CandidateCodingProblem]]:
    cand = Candidate(
        full_name="Coder Test",
        email=email,
        phone="9876511111",
        college="Test Univ",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        consent_given=True,
        track="python",
        resume_status="NO_RESUME",
        exam_status="CODING_READY",
        session_token=token,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    now = datetime.now(timezone.utc)
    sess = ExamSession(
        candidate_id=cand.id,
        exam_mode="multistage_adaptive",
        mcq_target_count=12,
        mcq_time_limit_minutes=15,
        coding_target_count=2,
        coding_time_limit_minutes=40,
        mcq_started_at=now,
        mcq_submitted_at=now,
    )
    db.add(sess)
    db.commit()
    assignments = assign_coding_problems(db, cand, target_count=2)
    return cand, assignments


def test_real_code_runs_test_table_and_no_attempt_label(tmp_path: Path) -> None:
    client, db = _setup(tmp_path)
    cand, assignments = _make_coding_candidate(db, "coder1@example.com", "tok_coder1")
    client.cookies.set("candidate_session", "tok_coder1")

    # Start coding round
    r_page = client.get("/exam/coding")
    assert r_page.status_code == 200
    r_state = client.get("/api/coding/state")
    assert r_state.status_code == 200
    state_json = r_state.json()
    a1 = state_json["problems"][0]
    a2 = state_json["problems"][1]

    # Candidate never sees reference_solution
    p1 = db.query(CodingProblem).join(CandidateCodingProblem).filter(CandidateCodingProblem.id == a1["assignment_id"]).first()
    assert p1 is not None
    if p1.reference_solution:
        assert p1.reference_solution not in r_state.text
        assert p1.reference_solution not in r_page.text
    static_js = (Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "coding_exam.js").read_text(encoding="utf-8")
    assert "reference_solution" not in static_js

    # Mock sandbox: first run fails, second & third runs pass
    run_outputs = [
        ExecutionResult(stdout="wrong", stderr="", exit_code=0, status="OK"),
        ExecutionResult(stdout="wrong", stderr="", exit_code=0, status="OK"),
    ]
    sample_expected = json.loads(p1.sample_cases_json)
    pass_outputs = [ExecutionResult(stdout=c["output"], stderr="", exit_code=0, status="OK") for c in sample_expected]
    hidden_expected = json.loads(p1.hidden_cases_json)
    submit_outputs = pass_outputs + [ExecutionResult(stdout=c["output"], stderr="", exit_code=0, status="OK") for c in hidden_expected]

    code_v1 = "def solve():\n    return 'v1_attempt'\nprint(solve())\n"
    code_v2 = "def solve_real_unique_marker():\n    return 'v2_final'\nprint(solve_real_unique_marker())\n"

    with patch("app.services.coding_service.SandboxRunner.run_python", side_effect=run_outputs):
        r1 = client.post("/api/coding/run", json={"assignment_id": a1["assignment_id"], "code": code_v1})
        assert r1.status_code == 200

    with patch("app.services.coding_service.SandboxRunner.run_python", side_effect=pass_outputs):
        # Run 2: code changed
        r2 = client.post("/api/coding/run", json={"assignment_id": a1["assignment_id"], "code": code_v2})
        assert r2.status_code == 200
    with patch("app.services.coding_service.SandboxRunner.run_python", side_effect=pass_outputs):
        # Run 3: code UNCHANGED
        r3 = client.post("/api/coding/run", json={"assignment_id": a1["assignment_id"], "code": code_v2})
        assert r3.status_code == 200

    # Submit problem 1 with real code
    with patch("app.services.coding_service.SandboxRunner.run_python", side_effect=submit_outputs):
        rs1 = client.post("/api/coding/submit-problem", json={"assignment_id": a1["assignment_id"], "code": code_v2})
        assert rs1.status_code == 200
        assert "reference_solution" not in rs1.text

    # Submit problem 2 with UNCHANGED starter code
    with patch("app.services.coding_service.SandboxRunner.run_python", return_value=ExecutionResult(stdout="", stderr="", exit_code=0, status="OK")):
        rs2 = client.post("/api/coding/submit-problem", json={"assignment_id": a2["assignment_id"], "code": a2["starter_code"]})
        assert rs2.status_code == 200

    # Admin login & inspect candidate detail
    s = get_settings()
    r_adm_login = client.post("/admin/login", data={"username": s.admin_username, "password": s.admin_password}, follow_redirects=False)
    assert r_adm_login.status_code == 303
    r_adm = client.get(f"/admin/candidates/{cand.id}/code")
    assert r_adm.status_code == 200
    html = r_adm.text

    assert "solve_real_unique_marker" in html
    assert "Reference solution (Admin only)" in html
    assert "No attempt (starter code unchanged)" in html
    assert "starter_unchanged" in html
    assert "Runs: <span class=\"mono\">3</span>" in html
    assert "(Changed: <span class=\"mono\">2</span>, Unchanged: <span class=\"mono\">1</span>)" in html
    assert "Test Case Breakdown" in html
    db.close()


def test_run_limits_and_resubmit_policy(tmp_path: Path) -> None:
    client, db = _setup(tmp_path)
    update_runtime_settings(
        db,
        {"coding_max_runs_per_problem": 2, "coding_allow_resubmit": False},
        admin_username="admin",
    )
    cand, assignments = _make_coding_candidate(db, "coder2@example.com", "tok_coder2")
    client.cookies.set("candidate_session", "tok_coder2")
    client.get("/exam/coding")
    a1 = assignments[0]

    with patch("app.services.coding_service.SandboxRunner.run_python", return_value=ExecutionResult(stdout="x", stderr="", exit_code=0, status="OK")):
        assert client.post("/api/coding/run", json={"assignment_id": a1.id, "code": "print(1)"}).status_code == 200
        assert client.post("/api/coding/run", json={"assignment_id": a1.id, "code": "print(2)"}).status_code == 200
        assert client.post("/api/coding/run", json={"assignment_id": a1.id, "code": "print(3)"}).status_code == 429

        assert client.post("/api/coding/submit-problem", json={"assignment_id": a1.id, "code": "print(2)"}).status_code == 200
        assert client.post("/api/coding/submit-problem", json={"assignment_id": a1.id, "code": "print(3)"}).status_code == 409
    db.close()
