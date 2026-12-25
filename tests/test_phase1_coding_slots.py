"""Phase 1 (.NET & 2-slot coding) tests: execution types, slot settings, shared SQL + track_code assignment, slot weights, and admin badges."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.config import get_settings
from app.database import SessionLocal
from app.execution import SUPPORTED_PROBLEM_TYPES, get_execution_mode, is_supported_problem_type
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.services.coding_service import assign_coding_problems, compute_slot_weighted_coding_score
from app.services.runtime_settings import get_runtime_setting, update_runtime_settings
from tests.conftest import get_csrf_headers


def test_execution_registry_supports_csharp_and_apex() -> None:
    for pt in ("python", "sql", "csharp", "apex"):
        assert is_supported_problem_type(pt)
    assert get_execution_mode("csharp") == "csharp"
    assert get_execution_mode("apex") == "static_review"
    assert SUPPORTED_PROBLEM_TYPES["csharp"]["executable"] is True
    assert SUPPORTED_PROBLEM_TYPES["apex"]["executable"] is False


def test_coding_slot_settings_validation() -> None:
    with SessionLocal() as db:
        assert int(get_runtime_setting(db, "coding_shared_timer_minutes", 0)) == 30
        assert int(get_runtime_setting(db, "coding_slot_sql_weight", 0)) == 50
        assert int(get_runtime_setting(db, "coding_slot_track_code_weight", 0)) == 50
        assert int(get_runtime_setting(db, "coding_sql_pool_min", 0)) == 14
        assert int(get_runtime_setting(db, "coding_track_code_pool_min", 0)) == 12
        assert bool(get_runtime_setting(db, "dotnet_allow_unreviewed", True)) is False

        with pytest.raises(ValueError):
            update_runtime_settings(db, {"coding_shared_timer_minutes": 20}, admin_username="test")
        with pytest.raises(ValueError):
            update_runtime_settings(db, {"coding_shared_timer_minutes": 45}, admin_username="test")


def test_two_slot_assignment_shared_sql_and_weighted_score(client) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        sql_p = CodingProblem(
            track="data_analyst",
            category="data_analysis",
            problem_type="sql",
            slot="sql",
            language="sqlite_sql",
            estimated_minutes=12,
            concept_tag="window_ranking_ties",
            concept_tags_json=json.dumps(["sql_window", "ranking"]),
            difficulty="hard",
            difficulty_level=4,
            title="Shared SQL Slot Test Problem",
            statement="Using SQLite, rank top customers per region with ties.",
            input_format="SQLite schema",
            output_format="region,customer_id,total",
            constraints="Single SELECT/WITH query",
            starter_code="",
            reference_solution="SELECT 1;",
            sample_cases_json="[]",
            hidden_cases_json="[]",
            is_active=True,
            review_status="approved",
            guard_status="passed",
        )
        py_p = CodingProblem(
            track="python",
            category="coding",
            problem_type="python",
            slot="track_code",
            language="python",
            estimated_minutes=18,
            concept_tag="lru_cache_commands",
            concept_tags_json=json.dumps(["caching", "data_structures"]),
            difficulty="hard",
            difficulty_level=4,
            title="Python Track Code Slot Problem",
            statement="Write an LRU cache from scratch.",
            input_format="Commands on stdin",
            output_format="Values on stdout",
            constraints="O(1) get/put",
            starter_code="",
            reference_solution="pass",
            sample_cases_json="[]",
            hidden_cases_json="[]",
            is_active=True,
            review_status="approved",
            guard_status="passed",
        )
        db.add_all([sql_p, py_p])
        cand = Candidate(
            full_name="Slot Candidate",
            email="slotcand@example.com",
            phone="9990008888",
            college="Test Univ",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="python",
            exam_status="CODING_IN_PROGRESS",
            session_token="slot-cand-tok",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.flush()
        db.add(ExamSession(candidate_id=cand.id))
        db.commit()

        assigned = assign_coding_problems(db, cand)
        assert len(assigned) == 2
        assert [a.slot for a in assigned] == ["sql", "track_code"]
        a_sql_prob = db.query(CodingProblem).filter(CodingProblem.id == assigned[0].problem_id).first()
        a_code_prob = db.query(CodingProblem).filter(CodingProblem.id == assigned[1].problem_id).first()
        assert a_sql_prob is not None and a_sql_prob.problem_type == "sql" and a_sql_prob.slot == "sql"
        assert a_code_prob is not None and a_code_prob.track == "python" and a_code_prob.slot == "track_code"
        assert a_sql_prob.concept_tag != a_code_prob.concept_tag

        # Weighted slot scoring: 50/50 default
        assigned[0].score_percent = 80.0
        assigned[1].score_percent = 40.0
        db.commit()
        assert compute_slot_weighted_coding_score(db, cand.id, assigned) == 60.0

        # Custom 70/30 weights
        update_runtime_settings(
            db,
            {"coding_slot_sql_weight": 70, "coding_slot_track_code_weight": 30},
            admin_username="test",
        )
        assert compute_slot_weighted_coding_score(db, cand.id, assigned) == 68.0
        cid = cand.id

    settings = get_settings()
    headers = get_csrf_headers(client)
    lr = client.post("/admin/login", data={"username": settings.admin_username, "password": settings.admin_password}, headers=headers)
    assert lr.status_code in (200, 303)
    code_page = client.get(f"/admin/candidates/{cid}/code")
    assert code_page.status_code == 200
    assert "SQL Slot" in code_page.text
    assert "Track Code Slot" in code_page.text
    assert "sqlite_sql" in code_page.text
