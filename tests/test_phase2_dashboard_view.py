"""Phase 2 tests: DashboardView aggregates, round_half_up, edge states, and JSON endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.services.dashboard_view import build_dashboard_view, invalidate_dashboard_cache
from app.services.section_service import round_half_up
from app.tracks import TrackSpec, register_track, unregister_track
from tests.conftest import get_csrf_headers


def test_round_half_up_fixes_91_05():
    assert round_half_up(91.05, 1) == 91.1
    assert round_half_up(91.04, 1) == 91.0


def test_dashboard_view_empty_incomplete_synthetic_and_dummy_track():
    invalidate_dashboard_cache()
    db = SessionLocal()
    try:
        # 1. Empty DB
        empty_view = build_dashboard_view(db, period_days=30, use_cache=False)
        assert empty_view.kpis.total_candidates == 0
        assert empty_view.kpis.completed_assessments == 0
        assert all(not sa.has_data for sa in empty_view.section_averages)
        assert "Nothing waiting" in empty_view.attention.cta_message

        # 2. Synthetic candidate must be excluded
        now = datetime.now(timezone.utc)
        synth = Candidate(
            full_name="Synthetic Ignored",
            email=f"synth_{uuid.uuid4().hex[:6]}@t.com",
            phone="9876543210",
            college="Synth",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="9.0",
            track="python",
            exam_status="COMPLETED",
            admin_status="SHORTLISTED",
            is_synthetic=True,
        )
        db.add(synth)

        # 3. Incomplete real candidate
        real_inc = Candidate(
            full_name="Incomplete Real",
            email=f"inc_{uuid.uuid4().hex[:6]}@example.com",
            phone="9876543211",
            college="Real College",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.0",
            track="python",
            exam_status="READY",
            admin_status="PENDING",
            is_synthetic=False,
            created_at=now,
        )
        db.add(real_inc)
        db.commit()

        v_inc = build_dashboard_view(db, period_days=30, use_cache=False)
        assert v_inc.kpis.total_candidates == 1
        assert v_inc.kpis.total_delta_label == "New"
        assert v_inc.kpis.completed_assessments == 0
        assert v_inc.kpis.completion_rate_pct == 0.0

        # 4. Register a dummy_track dynamically -> must appear in track_counts
        register_track(
            TrackSpec(
                key="dummy_dash_track",
                title="Dummy Dash Track",
                subtitle="Test",
                description="Test",
                order=99,
                coding_capabilities=("python",),
                coding_rules={},
                scope_defaults={"allowed_topics": ["python_core"]},
                taxonomy=[("Python", "Core")],
                topic_aliases={},
                resume_hint_keywords=("python",),
                skill_keyword_fallback={"python": "Python"},
                resume_question_guidance="Test",
                aptitude_mix={"logical_reasoning": 1.0},
            )
        )
        try:
            v_dum = build_dashboard_view(db, period_days=30, use_cache=False)
            assert any(tc.track_key == "dummy_dash_track" for tc in v_dum.track_counts)
        finally:
            unregister_track("dummy_dash_track")
    finally:
        db.close()


def test_dashboard_and_search_api_require_admin_and_return_data(client):
    invalidate_dashboard_cache()
    assert client.get("/admin/api/dashboard").status_code == 401
    assert client.get("/admin/api/search?q=dev").status_code == 401

    db = SessionLocal()
    try:
        uid = uuid.uuid4().hex[:6]
        c = Candidate(
            full_name="Searchable Candidate",
            email=f"search_{uid}@example.com",
            phone="9988776655",
            college="Test",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            track="python",
            exam_status="COMPLETED",
            admin_status="SHORTLISTED",
            is_synthetic=False,
        )
        db.add(c)
        db.flush()
        db.add(
            ExamSession(
                candidate_id=c.id,
                aptitude_score=3,
                aptitude_total=5,
                theory_score=16.75,
                theory_max_score=25.0,
                theory_grading_status="graded",
                mcq_total_score=12,
                mcq_total_questions=12,
                coding_score_percent=100.0,
            )
        )
        db.commit()
    finally:
        db.close()

    headers = get_csrf_headers(client)
    assert (
        client.post(
            "/admin/login",
            data={"username": "admin", "password": "admin12345"},
            headers=headers,
            follow_redirects=False,
        ).status_code
        == 303
    )

    r_dash = client.get("/admin/api/dashboard?period=30&track=python")
    assert r_dash.status_code == 200
    payload = r_dash.json()
    assert payload["kpis"]["total_candidates"] >= 1
    assert payload["kpis"]["avg_weighted_score"] == 91.1

    r_search = client.get("/admin/api/search?q=Searchable")
    assert r_search.status_code == 200
    assert any(it["full_name"] == "Searchable Candidate" for it in r_search.json()["results"])
