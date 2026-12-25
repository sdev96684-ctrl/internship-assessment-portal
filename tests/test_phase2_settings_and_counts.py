"""Phase 2 tests: runtime settings, audit trail, flexible counts (10, 12, 15), and session freezing."""

from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.app_setting import SettingAuditLog
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.track_scope import TrackScope
from app.services.coding_service import assign_coding_problems, seed_coding_bank
from app.services.grader import grade_mcq_session
from app.services.question_selector import prepare_candidate_mcqs, seed_mcq_bank
from app.services.runtime_settings import (
    get_all_runtime_settings,
    get_runtime_setting,
    invalidate_settings_cache,
    seed_runtime_settings,
    update_runtime_settings,
)
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import get_track_exam_blueprint, seed_track_scopes


def _make_db(tmp_path: Path):
    db_file = tmp_path / "phase2.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    seed_runtime_settings(db)
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    seed_mcq_bank(db)
    seed_coding_bank(db)
    return db


def test_runtime_settings_update_audit_and_validation(tmp_path: Path) -> None:
    db = _make_db(tmp_path)
    invalidate_settings_cache()

    changed = update_runtime_settings(
        db,
        {"mcq_resume_ratio": 0.5, "mcq_minutes_per_question": 1.5, "integrity_low_max": 5.0},
        admin_username="admin_test",
    )
    assert "mcq_minutes_per_question" in changed
    assert "integrity_low_max" in changed
    assert get_runtime_setting(db, "mcq_minutes_per_question") == 1.5
    assert get_runtime_setting(db, "integrity_low_max") == 5.0

    logs = db.query(SettingAuditLog).all()
    assert len(logs) >= 2
    assert any(l.setting_key == "mcq_minutes_per_question" and l.changed_by == "admin_test" for l in logs)

    # Validation bounds enforced
    try:
        update_runtime_settings(db, {"adaptive_start_level": 99}, admin_username="admin_test")
        raised = False
    except ValueError:
        raised = True
    assert raised
    db.close()


def test_flexible_mcq_counts_10_12_15_across_tracks(tmp_path: Path) -> None:
    db = _make_db(tmp_path)
    update_runtime_settings(db, {"exam_mode": "fixed_all_visible"}, admin_username="admin_test")
    expected_splits = {
        10: (5, 5),
        12: (6, 6),
        15: (7, 8),
    }

    with patch("app.services.question_selector.EmbeddingDeduplicator.is_duplicate_and_add", return_value=False):
        for idx, count in enumerate((10, 12, 15)):
            track = ("python", "data_analyst", "ai_data_science")[idx]
            scope = db.query(TrackScope).filter(TrackScope.track == track).first()
            assert scope is not None
            scope.mcq_count = count
            scope.coding_count = 2 + idx  # 2, 3, 4
            db.commit()

            cand = Candidate(
                full_name=f"Cand {count}",
                email=f"cand_{count}_{track}@example.com",
                phone=f"987654321{idx}",
                college="Test College",
                degree="B.Tech CS",
                graduation_year=2026,
                cgpa_or_percentage="8.5",
                consent_given=True,
                track=track,
                resume_status="NO_RESUME",
                exam_status="READY",
            )
            db.add(cand)
            db.commit()
            db.refresh(cand)

            assigned_count = prepare_candidate_mcqs(db, cand)
            assert assigned_count == count
            coding_rows = assign_coding_problems(db, cand)
            assert len(coding_rows) == 2 + idx

            session = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
            assert session is not None
            assert session.mcq_target_count == count
            assert session.coding_target_count == 2 + idx

            # Changing track scope AFTER session creation must NOT affect the frozen session
            scope.mcq_count = 12
            db.commit()
            mcq_c, _, coding_c, _ = get_track_exam_blueprint(db, track, candidate_id=cand.id)
            assert mcq_c == count
            assert coding_c == 2 + idx

            # Check split denominator after grading
            grade_mcq_session(db, cand, session)
            db.refresh(session)
            assert session.mcq_total_questions == count
            exp_res, exp_bank = expected_splits[count]
            assert exp_res + exp_bank == count
            assert session.mcq_resume_total + session.mcq_bank_total == count

    db.close()


def test_random_mcq_count_mode(tmp_path: Path) -> None:
    db = _make_db(tmp_path)
    update_runtime_settings(
        db,
        {"mcq_count_mode": "random", "mcq_random_min": 10, "mcq_random_max": 15},
        admin_username="admin_test",
    )
    all_cfg = get_all_runtime_settings(db)
    assert all_cfg["mcq_count_mode"] == "random"

    for _ in range(10):
        cnt, mins, c_cnt, c_mins = get_track_exam_blueprint(db, "python")
        assert 10 <= cnt <= 15
        assert mins >= 5
        assert 2 <= c_cnt <= 4
        assert c_mins >= 10
    db.close()
