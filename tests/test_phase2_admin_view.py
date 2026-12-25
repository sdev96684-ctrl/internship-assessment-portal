"""Phase 2 tests: Single Source of Truth CandidateDetailView, labels, reconciliation, and formatting."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.labels import (
    ADMIN_STATUS_LABELS,
    format_duration_seconds,
    format_timestamp,
    get_track_label,
    humanize_enum,
)
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.admin_view import build_candidate_detail_view, build_candidate_list_row_view
from tests.conftest import get_csrf_headers


def test_label_registry_and_formatting_helpers(caplog):
    assert humanize_enum(ADMIN_STATUS_LABELS, "PENDING") == "Pending Review"
    fallback = humanize_enum(ADMIN_STATUS_LABELS, "SOME_UNKNOWN_CODE", kind="admin_status")
    assert fallback == "Some Unknown Code"
    assert "Unknown admin_status" in caplog.text

    assert get_track_label("python") == "Python Developer"
    assert format_duration_seconds(None) == "Not recorded"
    assert format_duration_seconds(99) == "1 min 39 s"

    disp, utc = format_timestamp("2026-12-17T10:06:34+00:00", "Asia/Kolkata")
    assert disp == "17 Dec 2026, 15:36"
    assert utc == "2026-12-17 10:06:34 UTC"


def test_admin_view_model_reconciliation_honest_labels_and_amber_notice(client):
    db = SessionLocal()
    try:
        uid = uuid.uuid4().hex[:8]
        now = datetime.now(timezone.utc)
        cand = Candidate(
            full_name="Phase Two Candidate",
            email=f"p2_{uid}@example.com",
            phone="9876543210",
            college="Test Institute",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            track="python",
            resume_status="READY",
            exam_status="COMPLETED",
            admin_status="PENDING",
            mcq_generation_report_json=json.dumps(
                {
                    "status": "PARTIAL_FALLBACK",
                    "requested": 6,
                    "generated": 0,
                    "fallback": 5,
                    "rejected": {"guard": 5},
                    "started_at": "2026-12-17T10:06:34+00:00",
                    "finished_at": "2026-12-17T10:07:25+00:00",
                    "duration_ms": 51000,
                }
            ),
        )
        db.add(cand)
        db.flush()

        sess = ExamSession(
            candidate_id=cand.id,
            exam_mode="fixed_all_visible",
            aptitude_started_at=now - timedelta(minutes=20),
            aptitude_submitted_at=now - timedelta(minutes=16, seconds=30),
            aptitude_score=3,
            aptitude_total=5,
            theory_started_at=now - timedelta(minutes=16),
            theory_submitted_at=now - timedelta(minutes=10),
            theory_score=16.75,
            theory_max_score=25.0,
            theory_grading_status="needs_review",
            mcq_started_at=now - timedelta(minutes=10),
            mcq_submitted_at=now - timedelta(minutes=8, seconds=21),
            mcq_resume_score=5,
            mcq_resume_total=5,
            mcq_bank_score=7,
            mcq_bank_total=7,
            mcq_total_score=12,
            mcq_total_questions=12,
            coding_started_at=now - timedelta(minutes=8),
            coding_submitted_at=now - timedelta(minutes=2, seconds=31),
            coding_score_percent=100.0,
        )
        db.add(sess)
        db.flush()

        bank_qs = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.source_type == "bank").limit(12).all()
        mcq_rows = []
        for idx, q in enumerate(bank_qs, start=1):
            st = "resume_fallback" if idx <= 5 else "bank"
            a = CandidateMCQ(
                candidate_id=cand.id,
                question_id=q.id,
                section_type="technical_mcq",
                order_index=idx,
                shuffled_options_json=q.options_json,
                correct_index=q.correct_index,
                selected_index=q.correct_index,
                is_correct=True,
                source_type=st,
            )
            db.add(a)
            mcq_rows.append((a, q))
        db.commit()

        rep = json.loads(cand.mcq_generation_report_json)
        vm = build_candidate_detail_view(
            db,
            cand,
            sess,
            mcq_rows=mcq_rows,
            mcq_gen_report=rep,
            resume_confidence_raw={"overall": 0.9, "skills": 0.9, "projects": 0.85, "education": 0.95},
            job_models={"question_generation": "qwen2.5:3b"},
            ollama_reachable=True,
        )
        list_vm = build_candidate_list_row_view(
            db, cand, sess, integrity_level="Low", integrity_count=0, integrity_score=0.0
        )

        # Single source of truth matches list & detail
        assert vm.scores.weighted_total == list_vm.weighted_total
        assert vm.scores.reconciliation_ok is True
        assert abs(sum(r.contribution for r in vm.scores.weighted_breakdown) - vm.scores.weighted_total) <= 0.1

        # Honest MCQ breakdown & amber notice
        assert vm.scores.resume_ai_count == 0
        assert vm.scores.resume_fallback_count == 5
        assert vm.scores.standard_bank_count == 7
        assert vm.scores.generation_notice_level == "amber"
        assert "5 related bank questions" in (vm.scores.generation_notice_text or "")

        # Durations & human labels
        assert vm.time_taken.mcq == "1 min 39 s"
        assert vm.time_taken.aptitude == "3 min 30 s"
        assert vm.track_label == "Python Developer"
        assert vm.exam_mode_label == "All Questions Visible"
        assert vm.admin_status_label == "Pending Review"
        assert vm.exam_status_label == "Completed"

        # Render via admin route and assert no raw enums/ISO outside #generation-diagnostics
        headers = get_csrf_headers(client)
        r_login = client.post(
            "/admin/login",
            data={"username": "admin", "password": "admin12345"},
            headers=headers,
            follow_redirects=False,
        )
        assert r_login.status_code == 303
        res = client.get(f"/admin/candidates/{cand.id}")
        assert res.status_code == 200
        before_diag = res.text.split('id="generation-diagnostics"')[0]
        assert "PARTIAL_FALLBACK" not in before_diag
        assert "FIXED_ALL_VISIBLE" not in before_diag
        assert "2026-12-17T10:06:34" not in before_diag
        assert "Written from the resume by AI" in before_diag
        assert "Resume-linked from the question bank (fallback)" in before_diag
    finally:
        db.close()
