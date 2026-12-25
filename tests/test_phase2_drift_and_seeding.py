"""Phase 2 tests: settings JSON drift repair and hash-idempotent MCQ/Coding seeders."""

from __future__ import annotations

import json
from pathlib import Path

from app.database import SessionLocal
from app.models.app_setting import AppSetting, SettingAuditLog
from app.models.coding import CodingProblem
from app.models.mcq import MCQQuestion
from app.services.coding_service import seed_coding_bank
from app.services.question_selector import seed_mcq_bank
from app.services.runtime_settings import (
    get_runtime_setting,
    get_settings_with_sources,
    seed_runtime_settings,
)


def test_merge_missing_json_keys_repairs_deleted_track_entry():
    """Deleting a track key from aptitude_track_mix and exam_sections_config is repaired on restart."""
    db = SessionLocal()
    try:
        seed_runtime_settings(db)
        for key in ("aptitude_track_mix", "exam_sections_config"):
            row = db.query(AppSetting).filter(AppSetting.key == key).first()
            obj = json.loads(row.value_json)
            obj.pop("python", None)
            row.value_json = json.dumps(obj)
        db.commit()

        seed_runtime_settings(db)
        repaired_mix = get_runtime_setting(db, "aptitude_track_mix")
        repaired_sec = get_runtime_setting(db, "exam_sections_config")
        assert "python" in repaired_mix
        assert "python" in repaired_sec

        repairs = (
            db.query(SettingAuditLog)
            .filter(SettingAuditLog.setting_key.in_(["aptitude_track_mix.repair", "exam_sections_config.repair"]))
            .all()
        )
        assert len(repairs) == 2

        sources = get_settings_with_sources(db)
        assert any(s["key"] == "aptitude_track_mix" and s["source"] == "database" for s in sources)
    finally:
        db.close()


def test_idempotent_mcq_and_coding_seeders_load_new_items_into_populated_db(tmp_path: Path):
    """Running seeders twice inserts 0; adding a new item to a temp seed file loads into populated DB."""
    db = SessionLocal()
    try:
        assert seed_mcq_bank(db) == 0
        assert seed_coding_bank(db) == 0

        initial_mcq = db.query(MCQQuestion).filter(MCQQuestion.section_type == "technical_mcq").count()
        initial_coding = db.query(CodingProblem).count()

        extra_mcq = [
            {
                "track": "python",
                "topic": "core_syntax",
                "difficulty": "easy",
                "primary_skill": "python",
                "difficulty_level": 1,
                "question_text": "What does len({'a': 1, 'b': 2}) return in Python?",
                "options": ["1", "2", "3", "4"],
                "correct_index": 1,
                "explanation": "The dictionary has 2 keys.",
            }
        ]
        mcq_file = tmp_path / "extra_mcq.json"
        mcq_file.write_text(json.dumps(extra_mcq), encoding="utf-8")

        assert seed_mcq_bank(db, seed_path=mcq_file) == 1
        assert seed_mcq_bank(db, seed_path=mcq_file) == 0
        assert db.query(MCQQuestion).filter(MCQQuestion.section_type == "technical_mcq").count() == initial_mcq + 1

        extra_coding = [
            {
                "track": "python",
                "category": "coding",
                "problem_type": "python",
                "concept_tag": "phase2_test_sum",
                "primary_skill": "python",
                "difficulty_level": 1,
                "title": "Phase 2 Unique Sum Check",
                "statement": "Return a + b.",
                "input_format": "Two ints",
                "output_format": "One int",
                "constraints": "1 <= a,b <= 100",
                "starter_code": "def solve(a, b):\n    pass\n",
                "reference_solution": "def solve(a, b):\n    return a + b\n",
                "sample_cases": [{"input": "1 2", "expected_output": "3"}],
                "hidden_cases": [{"input": "5 6", "expected_output": "11"}],
            }
        ]
        coding_file = tmp_path / "extra_coding.json"
        coding_file.write_text(json.dumps(extra_coding), encoding="utf-8")

        assert seed_coding_bank(db, seed_path=coding_file) == 1
        assert seed_coding_bank(db, seed_path=coding_file) == 0
        assert db.query(CodingProblem).count() == initial_coding + 1
    finally:
        db.close()
