"""Regression tests for Phase 3: 1.4 (no repeats, bank audit) and 2.5 (flexible blueprint, coding overview)."""

import json
import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.track_scope import TrackScope
from app.services.coding_service import assign_coding_problems
from app.services.llm_client import OllamaError
from app.services.question_quality import audit_question_banks
from app.services.question_selector import EmbeddingDeduplicator, _select_balanced_bank_questions, normalized_text_hash
from tests.conftest import get_csrf_headers


def test_db_unique_constraints_prevent_duplicate_assignments():
    """CandidateMCQ and CandidateCodingProblem reject duplicate question/problem IDs for one candidate."""
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Unique Check",
            email=f"uniq_{uuid.uuid4().hex[:8]}@example.com",
            phone="9876543210",
            college="Test College",
            degree="B.Tech CS",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            track="python",
            consent_given=True,
            session_token=uuid.uuid4().hex,
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        mcq = db.query(MCQQuestion).filter(MCQQuestion.track == "python").first()
        assert mcq is not None

        db.add(
            CandidateMCQ(
                candidate_id=cand.id,
                question_id=mcq.id,
                order_index=1,
                shuffled_options_json=mcq.options_json,
                correct_index=mcq.correct_index,
                source_type="bank",
            )
        )
        db.commit()

        db.add(
            CandidateMCQ(
                candidate_id=cand.id,
                question_id=mcq.id,
                order_index=2,
                shuffled_options_json=mcq.options_json,
                correct_index=mcq.correct_index,
                source_type="bank",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        probs = assign_coding_problems(db, cand, target_count=2)
        assert len(probs) == 2
        db.add(
            CandidateCodingProblem(
                candidate_id=cand.id,
                problem_id=probs[0].problem_id,
                order_index=3,
                submitted_code="# dup",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_200_exams_per_track_zero_duplicates_and_report_overlap(monkeypatch):
    """Generate 200 exams per track (600 total); assert zero internal duplicates and report overlap."""
    monkeypatch.setattr(
        "app.services.llm_client.OllamaClient.embed",
        lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")),
    )

    db = SessionLocal()
    try:
        for track in ("python", "data_analyst", "ai_data_science"):
            prev_qids: set[int] | None = None
            overlaps: list[float] = []
            for i in range(200):
                dedup = EmbeddingDeduplicator(threshold=0.85)
                mcqs = _select_balanced_bank_questions(
                    db=db,
                    track=track,
                    needed=12,
                    dedup=dedup,
                )
                assert len(mcqs) == 12, f"Track {track} iter {i} returned {len(mcqs)} MCQs"
                qids = [q.id for q in mcqs]
                hashes = [normalized_text_hash(q.question_text) for q in mcqs]
                assert len(set(qids)) == len(qids), f"Duplicate MCQ ID in {track} exam {i}"
                assert len(set(hashes)) == len(hashes), f"Duplicate MCQ text in {track} exam {i}"

                # Simulate times_served increment for realistic rotation
                for q in mcqs:
                    q.times_served += 1

                cur_set = set(qids)
                if prev_qids is not None:
                    overlaps.append(len(cur_set & prev_qids) / 12.0)
                prev_qids = cur_set

            avg_overlap = sum(overlaps) / len(overlaps)
            print(f"[200-EXAM AUDIT] track={track} avg_consecutive_overlap={avg_overlap:.2%}")
            assert avg_overlap < 0.85

            # Also verify 200 coding problem selections have unique IDs and unique concept_tags
            for j in range(50):
                c = Candidate(
                    full_name=f"CodeSim {j}",
                    email=f"codesim_{track}_{j}_{uuid.uuid4().hex[:6]}@example.com",
                    phone="9876543211",
                    college="Test College",
                    degree="B.Tech",
                    graduation_year=2026,
                    cgpa_or_percentage="8.0",
                    track=track,
                    consent_given=True,
                    session_token=uuid.uuid4().hex,
                )
                db.add(c)
                db.flush()
                assigned = assign_coding_problems(db, c, target_count=3)
                pids = [a.problem_id for a in assigned]
                assert len(set(pids)) == len(pids) == 3
                concepts = [
                    p.concept_tag
                    for p in db.query(CodingProblem).filter(CodingProblem.id.in_(pids)).all()
                ]
                assert len(set(concepts)) == len(concepts)
        db.commit()
    finally:
        db.close()


def test_same_email_retake_rotates_away_from_prior_questions(monkeypatch):
    """A second attempt with the same phone/email avoids prior MCQ/coding IDs when alternatives exist."""
    monkeypatch.setattr(
        "app.services.llm_client.OllamaClient.embed",
        lambda self, _t: (_ for _ in ()).throw(OllamaError("offline")),
    )
    from app.services.question_selector import _get_prior_candidate_question_ids

    db = SessionLocal()
    shared_phone = "9988776655"
    try:
        c1 = Candidate(
            full_name="Retaker One",
            email=f"retaker1_{uuid.uuid4().hex[:8]}@example.com",
            phone=shared_phone,
            college="Test College",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.2",
            track="python",
            consent_given=True,
            session_token=uuid.uuid4().hex,
        )
        db.add(c1)
        db.commit()
        db.refresh(c1)

        first_mcqs = _select_balanced_bank_questions(db, "python", 10, EmbeddingDeduplicator(0.85))
        for idx, q in enumerate(first_mcqs, start=1):
            db.add(
                CandidateMCQ(
                    candidate_id=c1.id,
                    question_id=q.id,
                    order_index=idx,
                    shuffled_options_json=q.options_json,
                    correct_index=q.correct_index,
                    source_type="bank",
                )
            )
        first_coding = assign_coding_problems(db, c1, target_count=2)
        db.commit()

        c2 = Candidate(
            full_name="Retaker Two",
            email=f"retaker2_{uuid.uuid4().hex[:8]}@example.com",
            phone=shared_phone,
            college="Test College",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.2",
            track="python",
            consent_given=True,
            session_token=uuid.uuid4().hex,
        )
        db.add(c2)
        db.commit()
        db.refresh(c2)

        prior_qids = _get_prior_candidate_question_ids(db, c2)
        assert prior_qids == {q.id for q in first_mcqs}

        second_mcqs = _select_balanced_bank_questions(
            db, "python", 10, EmbeddingDeduplicator(0.85), prior_qids=prior_qids
        )
        assert not ({q.id for q in second_mcqs} & prior_qids)

        second_coding = assign_coding_problems(db, c2, target_count=2)
        # With 3 problems in python and 2 picked first, at most 1 overlaps when 2 are needed
        assert len({a.problem_id for a in second_coding} - {a.problem_id for a in first_coding}) >= 1
    finally:
        db.close()


def test_flexible_blueprint_snapshot_and_coding_overview_api(client):
    """Track blueprint counts snapshot onto ExamSession; coding state exposes summary+status without difficulty."""
    db = SessionLocal()
    try:
        scope = db.query(TrackScope).filter(TrackScope.track == "python").first()
        assert scope is not None
        scope.mcq_count = 14
        scope.coding_count = 2
        db.commit()

        token = uuid.uuid4().hex
        cand = Candidate(
            full_name="Blueprint Tester",
            email=f"bp_{uuid.uuid4().hex[:8]}@example.com",
            phone="9123456780",
            college="Test College",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.7",
            track="python",
            resume_status="READY",
            exam_status="READY",
            consent_given=True,
            session_token=token,
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)

        client.cookies.set("candidate_session", token)
        resp = client.post("/exam/mcq/start", headers=get_csrf_headers(client), follow_redirects=False)
        assert resp.status_code == 303

        db.expire_all()
        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        assert sess is not None
        assert sess.mcq_target_count == 14
        assert sess.coding_target_count == 2

        # Admin modifies TrackScope AFTER candidate started; candidate's snapshot must not change
        scope.mcq_count = 10
        scope.coding_count = 4
        db.commit()

        db.expire_all()
        sess_after = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        assert sess_after.mcq_target_count == 14
        assert sess_after.coding_target_count == 2

        # Move to coding round and check /api/coding/state
        sess_after.mcq_submitted_at = sess_after.mcq_started_at
        cand.exam_status = "CODING_READY"
        db.commit()

        coding_page = client.get("/exam/coding")
        assert coding_page.status_code == 200
        assert "Coding Problems Overview" in coding_page.text

        state_resp = client.get("/api/coding/state")
        assert state_resp.status_code == 200
        payload = state_resp.json()
        assert len(payload["problems"]) == 2
        for prob in payload["problems"]:
            assert prob["status"] == "not_started"
            assert len(prob["summary"]) > 0
            assert "difficulty" not in prob
            assert "difficulty_level" not in prob
            assert "hidden_cases" not in prob
    finally:
        db.close()


def test_audit_question_banks_report():
    """audit_question_banks returns track summaries and duplicate arrays."""
    db = SessionLocal()
    try:
        report = audit_question_banks(db)
        assert "python" in report["track_summary"]
        assert "data_analyst" in report["track_summary"]
        assert "ai_data_science" in report["track_summary"]
        assert report["track_summary"]["python"]["mcq_pool_total"] >= 40
        assert report["track_summary"]["python"]["coding_pool_total"] >= 3
    finally:
        db.close()
