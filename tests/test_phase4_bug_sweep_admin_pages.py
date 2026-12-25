"""Phase 4 bug-sweep tests: D7 test results header/rows, D9 revision history, D10 integrity timeline, D11 notes form, D12 wording and alignment."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.skill_report import SkillReport
from app.services.coding_service import seed_coding_bank
from app.services.code_history import record_code_snapshot
from tests.conftest import get_csrf_headers


def _login_admin(client) -> None:
    settings = get_settings()
    headers = get_csrf_headers(client)
    lr = client.post(
        "/admin/login",
        data={"username": settings.admin_username, "password": settings.admin_password},
        headers=headers,
    )
    assert lr.status_code in (200, 303)


def test_phase4_admin_tabs_d7_d9_d10_d11_d12(client) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        seed_coding_bank(db)
        prob = db.query(CodingProblem).first()
        assert prob is not None

        cand = Candidate(
            full_name="Phase4 Defect Candidate",
            email="p4defect@example.com",
            phone="9990006666",
            college="Test Univ",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.7",
            consent_given=True,
            track="salesforce_developer",
            exam_status="COMPLETED",
            session_token="p4-defect-tok",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.flush()
        db.add(ExamSession(
            candidate_id=cand.id,
            aptitude_score=5,
            aptitude_total=5,
            theory_score=4.0,
            theory_max_score=5.0,
            theory_grading_status="graded",
            mcq_total_score=10,
            mcq_total_questions=12,
            coding_score_percent=100.0,
        ))
        assign = CandidateCodingProblem(
            candidate_id=cand.id,
            problem_id=prob.id,
            order_index=1,
            submitted_code="def solve(x): return x",
            is_submitted=True,
            hidden_passed=2,
            hidden_total=2,
            score_percent=100.0,
            # Legacy shape with status="pass" (no "passed" boolean) and empty actual/expected
            test_results_json=json.dumps([
                {"visibility": "sample", "status": "pass", "expected": "42", "actual": "42"},
                {"visibility": "hidden", "status": "pass", "expected": "", "actual": ""},
            ]),
        )
        db.add(assign)
        db.flush()
        record_code_snapshot(db, cand, assign, prob, "def solve(x): pass", trigger="open", seconds_since_open=1)
        record_code_snapshot(db, cand, assign, prob, "def solve(x): return x", trigger="submit", seconds_since_open=45)

        db.add(TabSwitchEvent(
            candidate_id=cand.id,
            round_name="mcq",
            event_type="focus_lost",
            duration_ms=2467,
            occurred_at=now - timedelta(minutes=10),
            details="Tab switched away",
        ))
        db.add(SkillReport(
            candidate_id=cand.id,
            track="salesforce_developer",
            report_version="1.0",
            model_name="qwen2.5:3b-hidden-model",
            skill_scores_json=json.dumps([
                {"skill_name": "Apex and SOQL", "percentage": 80.0, "evidence_count": 4, "assessed": True},
            ]),
            resume_signals_json=json.dumps({}),
            narrative_json=json.dumps({"summary": "Solid Apex fundamentals.", "interview_questions": []}),
        ))
        db.commit()
        cid = cand.id

    _login_admin(client)

    # D12 Overview: no stray "(+ 10.0)%)" and align-items: start
    ov = client.get(f"/admin/candidates/{cid}/overview")
    assert ov.status_code == 200
    assert "align-items: start;" in ov.text
    assert "(+ " not in ov.text
    assert "contributes" in ov.text

    # D12 Skills: no "evidence%", model name hidden inside <details>
    sk = client.get(f"/admin/candidates/{cid}/skills")
    assert sk.status_code == 200
    assert "evidence%" not in sk.text
    assert "based on 4 questions" in sk.text
    assert "qwen2.5:3b-hidden-model" in sk.text
    assert sk.text.index("Technical details") < sk.text.index("qwen2.5:3b-hidden-model")

    # D7 Code: header count matches rows (Pass, not Fail), empty expected/actual say "Not stored"
    code = client.get(f"/admin/candidates/{cid}/code")
    assert code.status_code == 200
    assert "Passed 2 of 2" in code.text
    assert "Not stored" in code.text
    assert ">Pass<" in code.text
    assert ">Fail<" not in code.text
    # D9 Code: revision history visible
    assert "Revision History" in code.text
    assert "v1" in code.text
    assert "v2" in code.text

    # D10 Integrity: Event, Section, Time cells populated (not empty!)
    integ = client.get(f"/admin/candidates/{cid}/integrity")
    assert integ.status_code == 200
    panel_html = integ.text[integ.text.index('id="tab-panel-integrity"') :]
    assert "Focus lost" in panel_html
    assert "Technical MCQ" in panel_html
    assert "2.5s" in panel_html
    assert "Not recorded" not in panel_html

    # D11 Notes: NOT prefilled with 3; placeholder Select 1-5
    notes = client.get(f"/admin/candidates/{cid}/notes")
    assert notes.status_code == 200
    assert 'placeholder="Select 1-5"' in notes.text
    assert 'name="correctness_score" min="1" max="5" placeholder="Select 1-5" value=""' in notes.text
