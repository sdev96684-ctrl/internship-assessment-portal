"""Regression test: 200 exams (100 with Ollama available, 100 offline) guarantee >= min_resume and 0 duplicates."""

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ
from app.schemas.mcq import GeneratedMCQ
from app.services.adaptive_engine import lock_stage_and_advance
from app.services.coding_service import seed_coding_bank
from app.services.llm_client import OllamaError
from app.services.question_selector import prepare_candidate_mcqs, seed_mcq_bank
from app.services.runtime_settings import (
    invalidate_settings_cache,
    seed_runtime_settings,
    update_runtime_settings,
)
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import seed_track_scopes


def test_200_exams_resume_minimum_online_and_offline(tmp_path: Path) -> None:
    db_file = tmp_path / "resume_200.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    seed_runtime_settings(db)
    update_runtime_settings(db, {"exam_mode": "multistage_adaptive"}, admin_username="admin")
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    seed_mcq_bank(db)
    seed_coding_bank(db)
    invalidate_settings_cache()

    parsed_json = json.dumps(
        {
            "skills": ["Python", "SQL", "Pandas"],
            "projects": [
                {
                    "name": "LogAnalyzer",
                    "description": "Parsed log files in Python using dictionaries and generators.",
                    "technologies_used": ["Python"],
                    "candidate_role": "Backend Intern",
                }
            ],
            "experience": [],
            "education": [{"degree": "B.Tech CS"}],
        }
    )

    def _mock_generate_online(*_args, **kwargs):
        target = int(kwargs.get("target_count", 6))
        track = kwargs.get("track", "python")
        stats = kwargs.get("stats_out")
        out = [
            GeneratedMCQ(
                question_text=f"In LogAnalyzer ({track}), why use a Python dict for counting unique event key #{k}?",
                options=[f"O(1) lookup {k}", f"Sorts keys {k}", f"Uses disk {k}", f"Runs async {k}"],
                correct_index=0,
                topic="data_structures",
                difficulty="easy",
                primary_skill="Data Structures" if track == "python" else "SQL",
                difficulty_level=2,
                explanation="Dict lookup is O(1) average.",
            )
            for k in range(target)
        ]
        if stats is not None:
            stats.update({"requested": target, "generated": len(out), "rejected": {}})
        return out

    tracks = ("python", "data_analyst", "ai_data_science")

    with patch("app.services.question_selector.EmbeddingDeduplicator.is_duplicate_and_add", return_value=False):
        for i in range(200):
            track = tracks[i % 3]
            online = i < 100
            cand = Candidate(
                full_name=f"Res200 {i}",
                email=f"res200_{i}@example.com",
                phone=f"987650{i:04d}",
                college="Test Univ",
                degree="B.Tech",
                graduation_year=2026,
                cgpa_or_percentage="8.5",
                consent_given=True,
                track=track,
                resume_status="READY",
                parsed_resume_json=parsed_json,
                exam_status="READY",
            )
            db.add(cand)
            db.commit()
            db.refresh(cand)

            if online:
                with patch("app.services.question_selector.generate_resume_mcqs", side_effect=_mock_generate_online):
                    prepare_candidate_mcqs(db, cand)
            else:
                with patch("app.services.llm_client.OllamaClient.generate_json", side_effect=OllamaError("offline")):
                    prepare_candidate_mcqs(db, cand)

            sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
            assert sess is not None
            sess.mcq_started_at = datetime.now(timezone.utc)
            db.commit()

            # Advance through all stages
            for _ in range(int(sess.total_mcq_stages or 1)):
                done, _ = lock_stage_and_advance(db, cand, sess)
                if done:
                    break

            rows = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id).all()
            assert len(rows) == 12, f"Exam {i} ({track}, online={online}) got {len(rows)} MCQs"
            qids = [r.question_id for r in rows]
            assert len(set(qids)) == 12, f"Exam {i} has duplicate question IDs"
            res_cnt = sum(1 for r in rows if r.source_type in ("resume", "resume_fallback"))
            assert res_cnt >= 5, f"Exam {i} ({track}, online={online}) had only {res_cnt} resume-linked MCQs"

    db.close()
