"""Regression tests for Admin Code tab revision history diff & expected_output/actual_output rendering."""

from __future__ import annotations

import json

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.services.code_history import record_code_snapshot
from tests.conftest import get_csrf_headers


def test_admin_code_tab_renders_revision_diffs_and_expected_actual_outputs(client) -> None:
    with SessionLocal() as db:
        cand = Candidate(
            full_name="Diff Viewer",
            email="diff.viewer@example.com",
            phone="+919999900011",
            college="Test College",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage=8.5,
            track="python",
            session_token="diff-viewer-tok",
            exam_status="COMPLETED",
        )
        db.add(cand)
        db.flush()
        db.add(ExamSession(candidate_id=cand.id, coding_target_count=1))
        prob = CodingProblem(
            track="python",
            category="algorithms",
            problem_type="python",
            slot="track_code",
            language="python",
            concept_tag="diff_test_unique",
            difficulty="medium",
            difficulty_level=4,
            title="Diff Regression Problem",
            statement="Return sum.",
            input_format="int",
            output_format="int",
            constraints="none",
            starter_code="",
            reference_solution="print(42)",
            sample_cases_json=json.dumps([{"input": "1", "output": "42"}]),
            hidden_cases_json=json.dumps([{"input": "2", "output": "42"}]),
            is_active=True,
            review_status="approved",
            guard_status="passed",
        )
        db.add(prob)
        db.flush()
        assign = CandidateCodingProblem(
            candidate_id=cand.id,
            problem_id=prob.id,
            order_index=1,
            slot="track_code",
            submitted_code="x = 40\nprint(x + 2)\n",
            is_submitted=True,
            hidden_passed=0,
            hidden_total=1,
            score_percent=0.0,
            test_results_json=json.dumps([
                {
                    "case_number": 1,
                    "visibility": "sample",
                    "input": "1",
                    "expected_output": "EXPECTED_MARKER_42",
                    "actual_output": "ACTUAL_MARKER_41",
                    "status": "fail",
                    "error_message": "ERROR_DETAIL_SAMPLE",
                }
            ]),
        )
        db.add(assign)
        db.commit()
        db.refresh(cand)
        db.refresh(prob)
        db.refresh(assign)

        record_code_snapshot(
            db,
            cand,
            assign,
            prob,
            code="x = 40\nprint(x + 1)\n",
            trigger="run",
            seconds_since_open=30,
        )
        record_code_snapshot(
            db,
            cand,
            assign,
            prob,
            code="x = 40\nprint(x + 2)\n",
            trigger="submit",
            seconds_since_open=90,
        )
        cid = cand.id

    settings = get_settings()
    lr = client.post(
        "/admin/login",
        data={"username": settings.admin_username, "password": settings.admin_password},
        headers=get_csrf_headers(client),
    )
    assert lr.status_code in (200, 303)

    resp = client.get(f"/admin/candidates/{cid}/code")
    assert resp.status_code == 200
    html = resp.text

    # Revision history renders actual versions, diff, and both snapshots (not dict keys!)
    assert "Revision History &mdash; 2 versions" in html
    assert "Changes from previous version (diff)" in html
    assert "-print(x + 1)" in html
    assert "+print(x + 2)" in html
    assert "Full snapshot v1" in html
    assert "Full snapshot v2" in html

    # Test case breakdown renders real expected_output / actual_output / error_message
    assert "EXPECTED_MARKER_42" in html
    assert "ACTUAL_MARKER_41" in html
    assert "ERROR_DETAIL_SAMPLE" in html
    assert "Not stored" not in html
