"""Pool readiness, track-enable gate, and Admin Pool Health service (P1)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.coding import CodingProblem
from app.models.mcq import MCQQuestion
from app.models.theory import TheoryQuestion
from app.tracks import list_tracks


def _status_for_count(count: int, required: int) -> str:
    if count >= max(1, required * 3):
        return "ok"
    if count >= max(1, required):
        return "warning"
    return "critical"


def evaluate_pool_health(db: Session) -> dict[str, Any]:
    """Return pool counts and ok/warning/critical status for every registered track plus shared SQL slot."""
    apt_rows = (
        db.query(MCQQuestion.tracks_json)
        .filter(MCQQuestion.section_type == "aptitude", MCQQuestion.is_active.is_(True))
        .all()
    )
    apt_parsed: list[list[str]] = []
    for (tj,) in apt_rows:
        try:
            parsed = json.loads(tj) if tj else []
            if isinstance(parsed, list):
                apt_parsed.append(parsed)
        except json.JSONDecodeError:
            apt_parsed.append([])

    shared_sql_count = (
        db.query(CodingProblem)
        .filter(
            CodingProblem.slot == "sql",
            CodingProblem.is_active.is_(True),
            CodingProblem.guard_status != "failed",
            CodingProblem.review_status == "approved",
        )
        .count()
    )

    tracks_out: list[dict[str, Any]] = []
    critical_count = 0
    for spec in list_tracks():
        tk = spec.key
        apt_cnt = sum(1 for tl in apt_parsed if tk in tl or not tl)
        th_cnt = (
            db.query(TheoryQuestion)
            .filter(
                TheoryQuestion.track == tk,
                TheoryQuestion.is_active.is_(True),
                TheoryQuestion.is_scored.is_(True),
            )
            .count()
        )
        mcq_cnt = (
            db.query(MCQQuestion)
            .filter(
                MCQQuestion.track == tk,
                MCQQuestion.section_type == "technical_mcq",
                MCQQuestion.is_active.is_(True),
                MCQQuestion.review_status == "approved",
            )
            .count()
        )
        code_cnt = (
            db.query(CodingProblem)
            .filter(
                CodingProblem.track == tk,
                CodingProblem.slot == "track_code",
                CodingProblem.problem_type != "sql",
                CodingProblem.is_active.is_(True),
                CodingProblem.guard_status != "failed",
                CodingProblem.review_status == "approved",
            )
            .count()
        )
        sections = [
            {"key": "aptitude", "label": "Aptitude", "count": apt_cnt, "required": 5, "status": _status_for_count(apt_cnt, 5)},
            {"key": "theory", "label": "Theory", "count": th_cnt, "required": 5, "status": _status_for_count(th_cnt, 5)},
            {"key": "technical_mcq", "label": "Technical MCQ", "count": mcq_cnt, "required": 12, "status": _status_for_count(mcq_cnt, 12)},
            {"key": "track_code", "label": "Track Code", "count": code_cnt, "required": 1, "status": _status_for_count(code_cnt, 4)},
            {"key": "sql_slot", "label": "Shared SQL Slot", "count": shared_sql_count, "required": 1, "status": _status_for_count(shared_sql_count, 4)},
        ]
        overall = "critical" if any(s["status"] == "critical" for s in sections) else (
            "warning" if any(s["status"] == "warning" for s in sections) else "ok"
        )
        if overall == "critical":
            critical_count += 1
        tracks_out.append(
            {
                "track": tk,
                "title": spec.title,
                "overall": overall,
                "selectable": overall != "critical",
                "sections": sections,
            }
        )

    return {
        "shared_sql_count": shared_sql_count,
        "shared_sql_status": _status_for_count(shared_sql_count, 4),
        "critical_tracks": critical_count,
        "tracks": tracks_out,
    }


def is_track_selectable(db: Session, track: str) -> bool:
    """Return False when a track's pool health is critical (missing required questions)."""
    health = evaluate_pool_health(db)
    for row in health["tracks"]:
        if row["track"] == track:
            return bool(row["selectable"])
    return False


def materialize_all_sections(db: Session, candidate: Any, session: Any) -> dict[str, Any]:
    """Materialise all enabled sections for a session in one atomic block.

    Returns a dict with counts per section and `all_ready: bool`. Never starts any
    section timer; rolls back on unexpected errors so no partial state is left behind.
    """
    from app.models.mcq import CandidateMCQ
    from app.models.theory import CandidateTheoryAnswer
    from app.models.coding import CandidateCodingProblem
    from app.services.aptitude_service import prepare_candidate_aptitude
    from app.services.coding_service import assign_coding_problems
    from app.services.question_selector import prepare_candidate_mcqs
    from app.services.section_service import freeze_session_sections
    from app.services.theory_service import prepare_candidate_theory

    from app.tracks import list_tracks

    track_key = candidate.track or list_tracks()[0].key
    sections = freeze_session_sections(db, session, track_key)
    enabled = {s["key"]: s for s in sections if s.get("enabled", True)}
    results: dict[str, dict[str, int]] = {}
    cid = candidate.id
    had_apt = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cid, CandidateMCQ.section_type == "aptitude").count()
    had_th = db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == cid).count()
    had_mcq = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cid, CandidateMCQ.section_type == "technical_mcq").count()
    had_cod = db.query(CandidateCodingProblem).filter(CandidateCodingProblem.candidate_id == cid).count()
    try:
        if "aptitude" in enabled:
            req = int(session.aptitude_target_count or enabled["aptitude"].get("question_count", 5))
            prepare_candidate_aptitude(db, candidate)
            cnt = db.query(CandidateMCQ).filter(
                CandidateMCQ.candidate_id == cid,
                CandidateMCQ.section_type == "aptitude",
            ).count()
            results["aptitude"] = {"ready": cnt, "required": req}
        if "theory" in enabled:
            req = int(session.theory_target_count or enabled["theory"].get("question_count", 5))
            prepare_candidate_theory(db, candidate)
            cnt = db.query(CandidateTheoryAnswer).filter(
                CandidateTheoryAnswer.candidate_id == cid,
            ).count()
            results["theory"] = {"ready": cnt, "required": req}
        if "technical_mcq" in enabled:
            from app.models.mcq import MCQQuestion

            req = int(session.mcq_target_count or enabled["technical_mcq"].get("question_count", 12))
            pool_cnt = db.query(MCQQuestion).filter(
                MCQQuestion.track == track_key,
                MCQQuestion.section_type == "technical_mcq",
                MCQQuestion.is_active.is_(True),
                MCQQuestion.review_status == "approved",
            ).count()
            # Keep technical_mcq lazily assembled at /exam/mcq so background LLM resume questions finish first.
            results["technical_mcq"] = {"ready": pool_cnt, "required": req, "deferred": True}
        if "coding" in enabled:
            req = int(session.coding_target_count or enabled["coding"].get("question_count", 2))
            assign_coding_problems(db, candidate, target_count=req)
            cnt = db.query(CandidateCodingProblem).filter(
                CandidateCodingProblem.candidate_id == cid,
            ).count()
            results["coding"] = {"ready": cnt, "required": req}
    except Exception:
        db.rollback()
        if had_apt == 0:
            db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cid, CandidateMCQ.section_type == "aptitude").delete()
        if had_th == 0:
            db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == cid).delete()
        if had_mcq == 0:
            db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cid, CandidateMCQ.section_type == "technical_mcq").delete()
        if had_cod == 0:
            db.query(CandidateCodingProblem).filter(CandidateCodingProblem.candidate_id == cid).delete()
        db.commit()
        raise
    all_ready = all(v["ready"] >= v["required"] for v in results.values())
    return {"all_ready": all_ready, "sections": results}
