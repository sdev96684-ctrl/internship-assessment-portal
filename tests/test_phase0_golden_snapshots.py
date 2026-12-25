"""Golden snapshot tests for the 3 current tracks so Phases 1-4 are proven behaviour-preserving."""

from __future__ import annotations

import json
import random
from pathlib import Path

from app.config import BASE_DIR, get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.services.aptitude_service import prepare_candidate_aptitude, seed_aptitude_questions
from app.services.coding_service import assign_coding_problems, seed_coding_bank
from app.services.llm_client import OllamaError
from app.services.question_selector import prepare_candidate_mcqs, seed_mcq_bank
from app.services.runtime_settings import get_all_runtime_settings, seed_runtime_settings
from app.services.section_service import freeze_session_sections, get_track_sections_config
from app.services.skill_service import seed_skill_taxonomy
from app.services.theory_service import prepare_candidate_theory, seed_theory_questions
from app.services.track_scope_service import seed_track_scopes

GOLDEN_PATH = BASE_DIR / "tests" / "fixtures" / "golden_snapshots.json"


def _compute_snapshot(db) -> dict:
    random.seed(42)
    seed_runtime_settings(db)
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    seed_mcq_bank(db)
    seed_aptitude_questions(db)
    seed_theory_questions(db)
    seed_coding_bank(db)

    seed_counts = {
        "mcq_by_track": {
            t: db.query(MCQQuestion).filter(MCQQuestion.track == t, MCQQuestion.section_type == "technical_mcq").count()
            for t in ("python", "data_analyst", "ai_data_science")
        },
        "aptitude_total": db.query(MCQQuestion).filter(MCQQuestion.section_type == "aptitude").count(),
        "coding_total": db.query(CodingProblem).count(),
        "theory_total": db.query(TheoryQuestion).count(),
    }

    sections_by_track = {
        t: [
            {
                "key": s["key"],
                "question_count": s["question_count"],
                "time_limit_minutes": s["time_limit_minutes"],
                "enabled": s["enabled"],
            }
            for s in get_track_sections_config(db, t)
        ]
        for t in ("python", "data_analyst", "ai_data_science")
    }

    samples: dict[str, list[dict]] = {}
    for track in ("python", "data_analyst", "ai_data_science"):
        track_samples: list[dict] = []
        for i in range(20):
            cand = Candidate(
                full_name=f"Golden {track} {i}",
                email=f"golden_{track}_{i}@example.com",
                phone=f"99887{i:05d}"[:10],
                college="Golden Institute",
                degree="BTech",
                graduation_year=2026,
                cgpa_or_percentage="8.5",
                consent_given=True,
                resume_status="FALLBACK",
                track=track,
                exam_status="READY",
                session_token=f"tok_golden_{track}_{i}",
            )
            db.add(cand)
            db.commit()
            db.refresh(cand)

            sess = ExamSession(candidate_id=cand.id)
            db.add(sess)
            db.commit()
            freeze_session_sections(db, sess, track)

            prepare_candidate_aptitude(db, cand)
            prepare_candidate_theory(db, cand)
            prepare_candidate_mcqs(db, cand)
            assign_coding_problems(db, cand)

            apt_ids = [
                r.question_id
                for r in db.query(CandidateMCQ)
                .filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "aptitude")
                .order_by(CandidateMCQ.order_index.asc())
                .all()
            ]
            tech_ids = [
                r.question_id
                for r in db.query(CandidateMCQ)
                .filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "technical_mcq")
                .order_by(CandidateMCQ.order_index.asc())
                .all()
            ]
            th_ids = [
                r.question_id
                for r in db.query(CandidateTheoryAnswer)
                .filter(CandidateTheoryAnswer.candidate_id == cand.id)
                .order_by(CandidateTheoryAnswer.order_index.asc())
                .all()
            ]
            code_ids = [
                r.problem_id
                for r in db.query(CandidateCodingProblem)
                .filter(CandidateCodingProblem.candidate_id == cand.id)
                .order_by(CandidateCodingProblem.order_index.asc())
                .all()
            ]
            track_samples.append(
                {
                    "aptitude_ids": apt_ids,
                    "theory_ids": th_ids,
                    "technical_mcq_ids": tech_ids,
                    "coding_ids": code_ids,
                }
            )
        samples[track] = track_samples

    rt = get_all_runtime_settings(db)
    return {
        "seed_counts": seed_counts,
        "sections_by_track": sections_by_track,
        "samples": samples,
        "runtime_settings_keys": sorted(rt.keys()),
    }


def test_golden_snapshots_match(monkeypatch):
    """Ensure seed counts, section blueprints, runtime settings, and 20x3 candidate selections match golden."""
    settings = get_settings()
    monkeypatch.setattr(settings, "exam_mode", "fixed")
    monkeypatch.setattr("app.services.llm_client.OllamaClient.embed", lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")))

    db = SessionLocal()
    try:
        current = _compute_snapshot(db)
        if not GOLDEN_PATH.exists():
            GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
            GOLDEN_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")

        golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        assert current["seed_counts"] == golden["seed_counts"]
        assert current["sections_by_track"] == golden["sections_by_track"]
        assert current["runtime_settings_keys"] == golden["runtime_settings_keys"]
        for track in ("python", "data_analyst", "ai_data_science"):
            assert len(current["samples"][track]) == 20
            assert current["samples"][track] == golden["samples"][track]
    finally:
        db.close()
