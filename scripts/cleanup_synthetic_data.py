"""Dry-run and cascade cleanup of synthetic candidates + times_served recomputation."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import func, or_

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion


def _synthetic_filter():
    return or_(
        Candidate.is_synthetic.is_(True),
        Candidate.email.like("%@t.com"),
        Candidate.email.like("%@example.com"),
        Candidate.full_name.like("S\\_%"),
    )


def recompute_times_served(db) -> dict[str, int]:
    """Recompute times_served on MCQ, Theory, and Coding banks from non-synthetic candidates only."""
    real_cids = [cid for (cid,) in db.query(Candidate.id).filter(Candidate.is_synthetic.is_(False)).all()]

    mcq_counts = dict(
        db.query(CandidateMCQ.question_id, func.count(CandidateMCQ.id))
        .filter(CandidateMCQ.candidate_id.in_(real_cids) if real_cids else False)
        .group_by(CandidateMCQ.question_id)
        .all()
    ) if real_cids else {}
    for q in db.query(MCQQuestion).all():
        q.times_served = int(mcq_counts.get(q.id, 0))

    th_counts = dict(
        db.query(CandidateTheoryAnswer.question_id, func.count(CandidateTheoryAnswer.id))
        .filter(CandidateTheoryAnswer.candidate_id.in_(real_cids) if real_cids else False)
        .group_by(CandidateTheoryAnswer.question_id)
        .all()
    ) if real_cids else {}
    for tq in db.query(TheoryQuestion).all():
        tq.times_served = int(th_counts.get(tq.id, 0))

    code_counts = dict(
        db.query(CandidateCodingProblem.problem_id, func.count(CandidateCodingProblem.id))
        .filter(CandidateCodingProblem.candidate_id.in_(real_cids) if real_cids else False)
        .group_by(CandidateCodingProblem.problem_id)
        .all()
    ) if real_cids else {}
    for cp in db.query(CodingProblem).all():
        cp.times_served = int(code_counts.get(cp.id, 0))

    db.commit()
    return {
        "mcq_total_served": sum(mcq_counts.values()),
        "theory_total_served": sum(th_counts.values()),
        "coding_total_served": sum(code_counts.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect or remove synthetic candidate rows safely")
    parser.add_argument("--execute", action="store_true", help="Actually delete synthetic rows (default is dry-run)")
    parser.add_argument("--yes", action="store_true", help="Confirm deletion when --execute is set")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        synth_cands = db.query(Candidate).filter(_synthetic_filter()).all()
        synth_ids = [c.id for c in synth_cands]
        sess_cnt = db.query(ExamSession).filter(ExamSession.candidate_id.in_(synth_ids)).count() if synth_ids else 0
        mcq_cnt = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id.in_(synth_ids)).count() if synth_ids else 0
        th_cnt = db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id.in_(synth_ids)).count() if synth_ids else 0
        code_cnt = db.query(CandidateCodingProblem).filter(CandidateCodingProblem.candidate_id.in_(synth_ids)).count() if synth_ids else 0
        files_cnt = sum(1 for c in synth_cands if c.resume_path and Path(c.resume_path).exists())

        print("=== SYNTHETIC DATA DRY-RUN REPORT ===")
        print(f"Synthetic candidates : {len(synth_ids)}")
        print(f"Exam sessions        : {sess_cnt}")
        print(f"MCQ answers          : {mcq_cnt}")
        print(f"Theory answers       : {th_cnt}")
        print(f"Coding assignments   : {code_cnt}")
        print(f"Uploaded resume files: {files_cnt}")

        if not args.execute:
            print("Dry-run only. No rows were deleted.")
            return 0
        if not args.yes:
            print("Refusing to delete without --yes confirmation.")
            return 1

        backup_path = BASE_DIR / "portal.db.bak.before-cleanup"
        shutil.copy2(BASE_DIR / "portal.db", backup_path)
        print(f"Backed up portal.db to {backup_path}")

        for c in synth_cands:
            if c.resume_path and Path(c.resume_path).exists():
                Path(c.resume_path).unlink(missing_ok=True)
            db.delete(c)
        db.commit()
        served_after = recompute_times_served(db)
        print("Deleted synthetic candidates and recomputed times_served:", served_after)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
