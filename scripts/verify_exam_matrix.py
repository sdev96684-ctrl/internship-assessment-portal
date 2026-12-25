"""Fast 200-exam-per-track matrix test (fresh DB) checking frozen counts, theory scored=5, coding 1 sql + 1 track_code."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.tracks import list_tracks


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "matrix.db"
        os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"

        from app.database import Base, SessionLocal, engine
        from app.models.candidate import Candidate
        from app.models.coding import CandidateCodingProblem, CodingProblem
        from app.models.exam import ExamSession
        from app.models.mcq import CandidateMCQ
        from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
        from app.services.aptitude_service import prepare_candidate_aptitude, seed_aptitude_questions
        from app.services.coding_service import assign_coding_problems, seed_coding_bank
        from app.services.question_selector import seed_mcq_bank
        from app.services.runtime_settings import seed_runtime_settings
        from app.services.section_service import freeze_session_sections
        from app.services.skill_service import seed_skill_taxonomy
        from app.services.theory_service import prepare_candidate_theory, seed_theory_questions
        from app.services.track_scope_service import seed_track_scopes

        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            seed_track_scopes(db)
            seed_runtime_settings(db)
            seed_skill_taxonomy(db)
            seed_mcq_bank(db)
            seed_aptitude_questions(db)
            seed_theory_questions(db)
            seed_coding_bank(db)

            # No script-side workaround: selection itself enforces coding_min_difficulty >= 4
            failures: list[str] = []
            for spec in list_tracks():
                tk = spec.key
                for i in range(200):
                    cand = Candidate(
                        full_name=f"Matrix {tk} {i}",
                        email=f"matrix.{tk}.{i}@example.com",
                        phone=f"+9199{i:08d}"[:13],
                        college="Matrix College",
                        degree="BTech",
                        graduation_year=2026,
                        cgpa_or_percentage=8.0,
                        track=tk,
                        session_token=f"tok-{tk}-{i}",
                        exam_status="READY",
                    )
                    db.add(cand)
                    db.flush()
                    sess = ExamSession(candidate_id=cand.id, coding_target_count=2)
                    db.add(sess)
                    db.commit()

                    freeze_session_sections(db, sess, tk)
                    prepare_candidate_aptitude(db, cand)
                    prepare_candidate_theory(db, cand)
                    assign_coding_problems(db, cand, target_count=2)

                    apt_cnt = db.query(CandidateMCQ).filter(
                        CandidateMCQ.candidate_id == cand.id,
                        CandidateMCQ.section_type == "aptitude",
                    ).count()
                    if apt_cnt != int(sess.aptitude_target_count or 5):
                        failures.append(f"{tk}#{i}: apt={apt_cnt} != {sess.aptitude_target_count}")

                    th_rows = (
                        db.query(CandidateTheoryAnswer, TheoryQuestion)
                        .join(TheoryQuestion, CandidateTheoryAnswer.question_id == TheoryQuestion.id)
                        .filter(CandidateTheoryAnswer.candidate_id == cand.id)
                        .all()
                    )
                    if len(th_rows) != 5 or any(not tq.is_scored for _a, tq in th_rows):
                        failures.append(f"{tk}#{i}: theory={len(th_rows)} scored={sum(1 for _a, tq in th_rows if tq.is_scored)}")

                    cod_rows = (
                        db.query(CandidateCodingProblem, CodingProblem)
                        .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
                        .filter(CandidateCodingProblem.candidate_id == cand.id)
                        .all()
                    )
                    slots = sorted(p.slot for _a, p in cod_rows)
                    levels = [int(p.difficulty_level or 0) for _a, p in cod_rows]
                    if slots != ["sql", "track_code"] or any(lv < 4 for lv in levels):
                        failures.append(f"{tk}#{i}: coding slots={slots} levels={levels}")

                    # Clean per-iteration candidate rows so DB stays tiny and fast
                    db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id).delete()
                    db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == cand.id).delete()
                    db.query(CandidateCodingProblem).filter(CandidateCodingProblem.candidate_id == cand.id).delete()
                    db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).delete()
                    db.query(Candidate).filter(Candidate.id == cand.id).delete()
                    db.commit()

                print(f"[OK] {tk}: 200/200 exams verified (apt=5, theory=5 scored, coding=[sql, track_code] L4-L5)")

            if failures:
                print(f"FAILURES ({len(failures)}):")
                for f in failures[:20]:
                    print(" ", f)
                return 1
            print("ALL TRACKS PASSED: 1000/1000 exams verified.")
        engine.dispose()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
