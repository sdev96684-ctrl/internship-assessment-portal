"""Phase 4 tests: tabbed candidate detail routes, unique IDs, and cross-surface reconciliation."""

from __future__ import annotations

import csv
import io
import re

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from tests.conftest import get_csrf_headers


def test_candidate_detail_all_tabs_and_reconciliation(client):
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Tab Tester",
            email="tab.tester@example.com",
            phone="9555555555",
            college="IIIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.8",
            consent_given=True,
            track="python",
            exam_status="COMPLETED",
            admin_status="PENDING",
            session_token="tok_p4_tabs",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        sess = ExamSession(
            candidate_id=cand.id,
            aptitude_score=4,
            aptitude_total=5,
            mcq_total_score=9,
            mcq_total_questions=10,
            coding_score_percent=85.0,
            theory_score=20.0,
            theory_max_score=25.0,
            theory_grading_status="graded",
        )
        db.add(sess)
        db.commit()
        cid = cand.id
    finally:
        db.close()

    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)

    tabs = ("overview", "scores", "skills", "code", "integrity", "resume", "notes")
    for tab in tabs:
        r = client.get(f"/admin/candidates/{cid}/{tab}")
        assert r.status_code == 200, f"Tab {tab} failed with {r.status_code}"
        ids = re.findall(r'\bid=["\']([^"\']+)["\']', r.text)
        assert len(ids) == len(set(ids)), f"Duplicate IDs on tab {tab}: {[x for x in ids if ids.count(x) > 1]}"

    # Invalid tab -> 404
    assert client.get(f"/admin/candidates/{cid}/nonexistent_tab").status_code == 404

    # Cross-surface reconciliation: overview == scores == list == csv
    r_csv = client.get("/admin/export.csv?q=Tab+Tester")
    assert r_csv.status_code == 200
    parsed = list(csv.DictReader(io.StringIO(r_csv.text)))
    assert len(parsed) == 1
    expected_total = parsed[0]["Overall Score (%)"]

    r_list = client.get("/admin/candidates?q=Tab+Tester")
    assert f"{expected_total}%" in r_list.text

    r_ov = client.get(f"/admin/candidates/{cid}/overview")
    assert f"{expected_total}%" in r_ov.text

    r_sc = client.get(f"/admin/candidates/{cid}/scores")
    assert f"{expected_total}%" in r_sc.text
