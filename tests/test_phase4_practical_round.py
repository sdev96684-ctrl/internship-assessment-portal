"""Phase 4 tests: Take-home Practical round lifecycle, upload security, admin review, and retention."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import get_settings
from app.database import SessionLocal
from app.models.app_setting import AdminAuditLog
from app.models.candidate import Candidate
from app.models.practical import (
    PracticalInvite,
    PracticalReview,
    PracticalSubmission,
    PracticalTask,
)
from app.services.practical_service import create_or_reissue_invite, seed_practical_tasks
from app.services.retention import purge_expired_candidates
from app.services.runtime_settings import update_runtime_settings
from tests.conftest import get_csrf_headers


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _admin_login(client) -> dict[str, str]:
    settings = get_settings()
    headers = get_csrf_headers(client)
    resp = client.post(
        "/admin/login",
        data={"username": settings.admin_username, "password": settings.admin_password},
        headers=headers,
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    return headers


def test_practical_full_flow_and_security(client) -> None:
    with SessionLocal() as db:
        seed_practical_tasks(db)
        task = db.query(PracticalTask).filter(PracticalTask.track == "salesforce_developer").first()
        assert task is not None
        assert len(json.loads(task.requirements_json)) == 9

        cand = Candidate(
            full_name="Practical Candidate",
            email="prac_cand@example.com",
            phone="9876501234",
            college="NIT",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.9",
            consent_given=True,
            track="salesforce_developer",
            exam_status="COMPLETED",
        )
        db.add(cand)
        db.commit()
        cand_id = cand.id

    # Uninvited / bogus token -> 403
    assert client.get("/practical/invalid-bogus-token-12345").status_code == 403

    # Admin invites candidate
    headers = _admin_login(client)
    inv_resp = client.post(
        f"/admin/candidates/{cand_id}/practical/invite",
        headers=headers,
        follow_redirects=False,
    )
    assert inv_resp.status_code == 303
    loc = inv_resp.headers["location"]
    assert "practical_link=" in loc
    from urllib.parse import parse_qs, urlparse
    raw_link = parse_qs(urlparse(loc).query)["practical_link"][0]
    raw_token = raw_link.split("/practical/")[1]

    # Candidate opens /practical/{token} -> never sees rubric weights or verdict
    page = client.get(f"/practical/{raw_token}")
    assert page.status_code == 200
    assert "Practical Candidate" in page.text
    assert "app_creation" not in page.text
    assert "Save Practical Review" not in page.text

    # Brief PDF download
    pdf_resp = client.get(f"/practical/{raw_token}/brief.pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")

    # Candidate starts practical
    start_resp = client.post(f"/practical/{raw_token}/start", headers=headers, follow_redirects=False)
    assert start_resp.status_code == 303

    # Security 1: renamed .exe as .zip rejected
    r_exe = client.post(
        f"/practical/{raw_token}/submit",
        files={"source_zip": ("evil.zip", b"MZ\x90\x00fake-exe", "application/zip")},
        headers=headers,
        follow_redirects=False,
    )
    assert r_exe.status_code == 303
    assert "err=" in r_exe.headers["location"]

    # Security 2: zip path traversal rejected
    trav_zip = _make_zip_bytes({"../../etc/passwd": b"root:x:0:0"})
    r_trav = client.post(
        f"/practical/{raw_token}/submit",
        files={"source_zip": ("trav.zip", trav_zip, "application/zip")},
        headers=headers,
        follow_redirects=False,
    )
    assert r_trav.status_code == 303
    assert "err=" in r_trav.headers["location"]

    # Security 3: zip bomb (exceeds max entries) rejected
    with SessionLocal() as db:
        update_runtime_settings(db, {"practical_zip_max_entries": 10}, admin_username="test_admin")
    bomb_zip = _make_zip_bytes({f"f_{i}.txt": b"x" for i in range(15)})
    r_bomb = client.post(
        f"/practical/{raw_token}/submit",
        files={"source_zip": ("bomb.zip", bomb_zip, "application/zip")},
        headers=headers,
        follow_redirects=False,
    )
    assert r_bomb.status_code == 303
    assert "err=" in r_bomb.headers["location"]

    # Security 4: oversize zip rejected
    with SessionLocal() as db:
        update_runtime_settings(db, {"practical_max_zip_mb": 1}, admin_username="test_admin")
    big_zip = b"PK\x03\x04" + (b"0" * (1024 * 1024 + 100))
    r_big = client.post(
        f"/practical/{raw_token}/submit",
        files={"source_zip": ("big.zip", big_zip, "application/zip")},
        headers=headers,
        follow_redirects=False,
    )
    assert r_big.status_code == 303
    assert "err=" in r_big.headers["location"]

    # Security 5: renamed text as .mp4 rejected
    r_vid = client.post(
        f"/practical/{raw_token}/submit",
        files={"recording_file": ("fake.mp4", b"not a real mp4 video", "video/mp4")},
        headers=headers,
        follow_redirects=False,
    )
    assert r_vid.status_code == 303
    assert "err=" in r_vid.headers["location"]

    # Valid submission v1
    good_zip = _make_zip_bytes({"force-app/main/default/classes/LeadHandler.cls": b"public with sharing class LeadHandler {}"})
    good_mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    r_ok1 = client.post(
        f"/practical/{raw_token}/submit",
        files={
            "source_zip": ("solution.zip", good_zip, "application/zip"),
            "readme_file": ("README.md", b"# Practical Solution\nSetup steps.", "text/markdown"),
            "recording_file": ("demo.mp4", good_mp4, "video/mp4"),
        },
        data={"package_url": "https://login.salesforce.com/packaging/installPackage.apexp?p0=04t000000000001", "notes": "v1 notes"},
        headers=headers,
        follow_redirects=False,
    )
    assert r_ok1.status_code == 303
    assert "msg=" in r_ok1.headers["location"]

    # Resubmission v2
    r_ok2 = client.post(
        f"/practical/{raw_token}/submit",
        files={"readme_file": ("README.md", b"# Updated v2 README", "text/markdown")},
        data={"notes": "v2 notes"},
        headers=headers,
        follow_redirects=False,
    )
    assert r_ok2.status_code == 303
    assert "v2" in r_ok2.headers["location"]

    with SessionLocal() as db:
        subs = db.query(PracticalSubmission).filter(PracticalSubmission.candidate_id == cand_id).order_by(PracticalSubmission.version.asc()).all()
        assert len(subs) == 2
        sub1_id = subs[0].id

    # Admin download requires admin login
    client.cookies.clear()
    unauth_dl = client.get(f"/admin/practical/files/{sub1_id}/source_zip", follow_redirects=False)
    assert unauth_dl.status_code == 303
    assert "/admin/login" in unauth_dl.headers["location"]

    # Re-login as admin -> download succeeds as attachment + queue & detail render + save review
    headers = _admin_login(client)
    auth_dl = client.get(f"/admin/practical/files/{sub1_id}/source_zip")
    assert auth_dl.status_code == 200
    assert "attachment" in auth_dl.headers.get("content-disposition", "").lower()

    q_resp = client.get("/admin/practical")
    assert q_resp.status_code == 200
    assert "Practical Candidate" in q_resp.text

    rev_resp = client.post(
        f"/admin/candidates/{cand_id}/practical/review",
        data={
            "score_app_creation": "5",
            "score_duplicate_prevention": "4",
            "score_assignment_notification": "5",
            "score_custom_lead_ui": "4",
            "score_record_level_access": "5",
            "score_secure_pdf_upload": "5",
            "score_rest_api": "4",
            "score_packaging": "5",
            "score_best_practices": "4",
            "deliv_source_code": "1",
            "deliv_readme": "1",
            "verdict": "pass",
            "review_notes": "Solid implementation",
        },
        headers=headers,
        follow_redirects=False,
    )
    assert rev_resp.status_code == 303

    with SessionLocal() as db:
        rev = db.query(PracticalReview).filter(PracticalReview.candidate_id == cand_id).first()
        assert rev is not None
        assert rev.verdict == "pass"
        assert rev.total_percent > 80.0
        assert db.query(AdminAuditLog).filter(AdminAuditLog.action_type == "practical_review", AdminAuditLog.target_id == cand_id).count() == 1

    # Revoked token -> 403
    r_rev = client.post(f"/admin/candidates/{cand_id}/practical/revoke", headers=headers, follow_redirects=False)
    assert r_rev.status_code == 303
    assert client.get(f"/practical/{raw_token}").status_code == 403

    # Expired token -> 403
    with SessionLocal() as db:
        inv, new_tok = create_or_reissue_invite(db, cand_id, "admin", days=1)
        inv.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
    assert client.get(f"/practical/{new_tok}").status_code == 403


def test_practical_retention_deletes_files_and_respects_legal_hold(client) -> None:
    with SessionLocal() as db:
        seed_practical_tasks(db)
        old_ts = datetime.now(timezone.utc) - timedelta(days=120)

        c_purge = Candidate(
            full_name="Purge Me",
            email="purge_prac@example.com",
            phone="9876500011",
            college="NIT",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.0",
            consent_given=True,
            track="salesforce_developer",
            created_at=old_ts,
            legal_hold=False,
        )
        c_hold = Candidate(
            full_name="Hold Me",
            email="hold_prac@example.com",
            phone="9876500012",
            college="NIT",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.0",
            consent_given=True,
            track="salesforce_developer",
            created_at=old_ts,
            legal_hold=True,
        )
        db.add_all([c_purge, c_hold])
        db.commit()
        purge_id, hold_id = c_purge.id, c_hold.id

        inv_p, tok_p = create_or_reissue_invite(db, purge_id, "admin")
        inv_h, tok_h = create_or_reissue_invite(db, hold_id, "admin")

    headers = get_csrf_headers(client)
    good_zip = _make_zip_bytes({"a.txt": b"hello"})
    client.post(f"/practical/{tok_p}/submit", files={"source_zip": ("a.zip", good_zip, "application/zip")}, headers=headers)
    client.post(f"/practical/{tok_h}/submit", files={"source_zip": ("b.zip", good_zip, "application/zip")}, headers=headers)

    settings = get_settings()
    purge_dir = settings.resolved_upload_dir / "practical" / str(purge_id)
    hold_dir = settings.resolved_upload_dir / "practical" / str(hold_id)
    assert purge_dir.exists()
    assert hold_dir.exists()

    with SessionLocal() as db:
        purge_expired_candidates(db, retention_days=90, dry_run=False)
        assert db.query(PracticalInvite).filter(PracticalInvite.candidate_id == purge_id).count() == 0
        assert db.query(PracticalInvite).filter(PracticalInvite.candidate_id == hold_id).count() == 1

    assert not purge_dir.exists()
    assert hold_dir.exists()
