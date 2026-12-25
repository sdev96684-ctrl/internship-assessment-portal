"""Phase 3 tests: /admin/candidates list, filters, pagination, bulk actions, and CSV reconciliation."""

from __future__ import annotations

import csv
import io
import re

from app.database import SessionLocal
from app.models.app_setting import AdminAuditLog
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.services.runtime_settings import update_runtime_settings
from tests.conftest import get_csrf_headers


def _seed_candidates(db) -> tuple[int, int, int]:
    c1 = Candidate(
        full_name="Alice Runner",
        email="alice.p3@example.com",
        phone="9111111111",
        college="IIT",
        degree="BTech",
        graduation_year=2026,
        cgpa_or_percentage="9.0",
        consent_given=True,
        track="python",
        exam_status="COMPLETED",
        admin_status="PENDING",
        session_token="tok_p3_1",
    )
    c2 = Candidate(
        full_name="Bob Analyst",
        email="bob.p3@example.com",
        phone="9222222222",
        college="NIT",
        degree="BSc",
        graduation_year=2026,
        cgpa_or_percentage="8.2",
        consent_given=True,
        track="data_analyst",
        exam_status="COMPLETED",
        admin_status="SHORTLISTED",
        session_token="tok_p3_2",
    )
    c3 = Candidate(
        full_name="Synth Ghost",
        email="synth.p3@t.com",
        phone="9333333333",
        college="Test",
        degree="BTech",
        graduation_year=2026,
        cgpa_or_percentage="7.0",
        consent_given=True,
        track="python",
        exam_status="COMPLETED",
        admin_status="PENDING",
        is_synthetic=True,
        session_token="tok_p3_3",
    )
    db.add_all([c1, c2, c3])
    db.commit()
    db.refresh(c1)
    db.refresh(c2)
    db.refresh(c3)

    s1 = ExamSession(
        candidate_id=c1.id,
        aptitude_score=4,
        aptitude_total=5,
        mcq_total_score=8,
        mcq_total_questions=10,
        coding_score_percent=90.0,
        theory_score=18.0,
        theory_max_score=25.0,
        theory_grading_status="graded",
    )
    s2 = ExamSession(
        candidate_id=c2.id,
        aptitude_score=2,
        aptitude_total=5,
        mcq_total_score=5,
        mcq_total_questions=10,
        coding_score_percent=50.0,
        theory_score=10.0,
        theory_max_score=25.0,
        theory_grading_status="pending",
    )
    db.add_all([s1, s2])
    db.commit()
    return c1.id, c2.id, c3.id


def test_candidates_list_filters_pagination_and_unique_ids(client):
    db = SessionLocal()
    try:
        c1_id, c2_id, _ = _seed_candidates(db)
        # Add 9 more python candidates so total non-synthetic = 11 and page_size=10 yields 2 pages
        for idx in range(9):
            extra = Candidate(
                full_name=f"Extra Cand {idx}",
                email=f"extra{idx}.p3@example.com",
                phone=f"944444440{idx}",
                college="NIT",
                degree="BTech",
                graduation_year=2026,
                cgpa_or_percentage="7.5",
                consent_given=True,
                track="python",
                exam_status="COMPLETED",
                admin_status="PENDING",
                session_token=f"tok_p3_ex_{idx}",
            )
            db.add(extra)
            db.commit()
            db.refresh(extra)
            db.add(
                ExamSession(
                    candidate_id=extra.id,
                    aptitude_score=2,
                    aptitude_total=5,
                    mcq_total_score=6,
                    mcq_total_questions=10,
                    coding_score_percent=60.0,
                    theory_score=15.0,
                    theory_max_score=25.0,
                    theory_grading_status="graded",
                )
            )
            db.commit()
        update_runtime_settings(db, {"admin_page_size": "10"}, admin_username="test")
    finally:
        db.close()

    # Unauthenticated redirects
    assert client.get("/admin/candidates", follow_redirects=False).status_code == 303

    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)

    # Page 1 with page_size=10, sorted by overall_score desc -> Alice first, Bob (lowest) on page 2, Synth excluded
    r1 = client.get("/admin/candidates?sort_by=overall_score&sort_dir=desc&page=1")
    assert r1.status_code == 200
    assert "Alice Runner" in r1.text
    assert "Bob Analyst" not in r1.text
    assert "Synth Ghost" not in r1.text
    assert "Page 1 of 2" in r1.text

    # Unique HTML IDs check
    ids = re.findall(r'\bid=["\']([^"\']+)["\']', r1.text)
    assert len(ids) == len(set(ids)), f"Duplicate IDs found: {[x for x in ids if ids.count(x) > 1]}"

    # Page 2 -> Bob
    r2 = client.get("/admin/candidates?sort_by=overall_score&sort_dir=desc&page=2")
    assert r2.status_code == 200
    assert "Bob Analyst" in r2.text

    # Quick chip shortlisted -> only Bob
    r_short = client.get("/admin/candidates?quick_chip=shortlisted")
    assert r_short.status_code == 200
    assert "Bob Analyst" in r_short.text
    assert "Alice Runner" not in r_short.text

    # Track filter
    r_py = client.get("/admin/candidates?track=python")
    assert r_py.status_code == 200
    assert "Alice Runner" in r_py.text
    assert "Bob Analyst" not in r_py.text

    # Synthetic toggle
    r_syn = client.get("/admin/candidates?show_synthetic=1&q=Synth")
    assert r_syn.status_code == 200
    assert "Synth Ghost" in r_syn.text


def test_candidates_bulk_actions_audit_and_csv_reconciliation(client):
    db = SessionLocal()
    try:
        c1_id, c2_id, _ = _seed_candidates(db)
    finally:
        db.close()

    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)

    # CSRF required for bulk POST
    r_no_csrf = client.post(
        "/admin/candidates/bulk",
        data={"action": "hold", "candidate_ids": [str(c1_id)]},
        follow_redirects=False,
    )
    assert r_no_csrf.status_code == 403

    # Bulk hold with CSRF
    r_hold = client.post(
        "/admin/candidates/bulk",
        data={
            "action": "hold",
            "candidate_ids": [str(c1_id)],
            "reason": "Waiting for reference check",
        },
        headers=headers,
        follow_redirects=False,
    )
    assert r_hold.status_code == 303

    db = SessionLocal()
    try:
        cand1 = db.query(Candidate).filter(Candidate.id == c1_id).first()
        assert cand1.admin_status == "ON_HOLD"
        log_row = (
            db.query(AdminAuditLog)
            .filter(AdminAuditLog.target_id == c1_id, AdminAuditLog.action_type == "bulk_hold")
            .first()
        )
        assert log_row is not None
        assert "Waiting for reference check" in log_row.reason
    finally:
        db.close()

    # Check UI shows On Hold and CSV matches UI numbers
    r_page = client.get("/admin/candidates?quick_chip=on_hold")
    assert r_page.status_code == 200
    assert "Alice Runner" in r_page.text
    assert "On Hold" in r_page.text

    r_csv = client.get("/admin/export.csv?quick_chip=on_hold")
    assert r_csv.status_code == 200
    parsed = list(csv.DictReader(io.StringIO(r_csv.text)))
    assert len(parsed) == 1
    assert parsed[0]["Full Name"] == "Alice Runner"
    assert parsed[0]["Admin Status"] == "On Hold"
    assert f"{parsed[0]['Overall Score (%)']}%" in r_page.text

    # Bulk export_csv returns selected candidates
    r_bulk_csv = client.post(
        "/admin/candidates/bulk",
        data={"action": "export_csv", "candidate_ids": [str(c1_id), str(c2_id)]},
        headers=headers,
    )
    assert r_bulk_csv.status_code == 200
    parsed_bulk = list(csv.DictReader(io.StringIO(r_bulk_csv.text)))
    assert len(parsed_bulk) == 2
