"""Track scope seeding and lookup service."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.track_scope import TrackScope
from app.tracks import list_tracks

logger = logging.getLogger(__name__)

DEFAULT_TRACK_SCOPES: list[dict[str, Any]] = [dict(t.scope_defaults) for t in list_tracks()]


def seed_track_scopes(db: Session) -> int:
    """Insert default track scope definitions for every registered track if missing."""
    inserted = 0
    for spec in list_tracks():
        item = spec.scope_defaults
        existing = db.query(TrackScope).filter(TrackScope.track == item["track"]).first()
        if existing:
            if item["track"] == "ai_data_science" and "rag" not in (existing.allowed_topics_json or ""):
                existing.allowed_topics_json = json.dumps(item["allowed_topics"])
                existing.topic_shares_json = json.dumps(item["topic_shares"])
                existing.forbidden_topics_json = json.dumps(item["forbidden_topics"])
                existing.coding_rules_json = json.dumps(item["coding_rules"])
                db.commit()
                logger.info("Updated ai_data_science track scope with Gen AI topics.")
            continue
        scope = TrackScope(
            track=item["track"],
            display_name=item["display_name"],
            allowed_topics_json=json.dumps(item["allowed_topics"]),
            topic_shares_json=json.dumps(item["topic_shares"]),
            forbidden_topics_json=json.dumps(item["forbidden_topics"]),
            forbidden_libraries_json=json.dumps(item["forbidden_libraries"]),
            allowed_libraries_json=json.dumps(item["allowed_libraries"]),
            coding_rules_json=json.dumps(item["coding_rules"]),
            is_active=True,
        )
        db.add(scope)
        inserted += 1
    if inserted:
        db.commit()
        logger.info("Seeded %d track scope definitions.", inserted)
    return inserted


def get_track_scope_dict(db: Session, track: str) -> dict[str, Any] | None:
    """Return parsed scope dictionary for a track from DB, or default fallback."""
    settings = get_settings()
    row = db.query(TrackScope).filter(TrackScope.track == track, TrackScope.is_active.is_(True)).first()
    if row:
        return {
            "track": row.track,
            "display_name": row.display_name,
            "allowed_topics": json.loads(row.allowed_topics_json or "[]"),
            "topic_shares": json.loads(row.topic_shares_json or "{}"),
            "forbidden_topics": json.loads(row.forbidden_topics_json or "[]"),
            "forbidden_libraries": json.loads(row.forbidden_libraries_json or "[]"),
            "allowed_libraries": json.loads(row.allowed_libraries_json or "[]"),
            "coding_rules": json.loads(row.coding_rules_json or "{}"),
            "mcq_count": max(10, min(15, int(getattr(row, "mcq_count", 12) or 12))),
            "coding_count": max(2, min(4, int(getattr(row, "coding_count", 2) or 2))),
        }
    for item in DEFAULT_TRACK_SCOPES:
        if item["track"] == track:
            fallback = dict(item)
            fallback.setdefault("mcq_count", max(10, min(15, settings.mcq_total_questions)))
            fallback.setdefault("coding_count", max(2, min(4, settings.coding_total_questions)))
            return fallback
    return None


def get_track_exam_blueprint(
    db: Session,
    track: str,
    candidate_id: int | None = None,
) -> tuple[int, int, int, int]:
    """Return (mcq_count, mcq_minutes, coding_count, coding_minutes) for a track or frozen session."""
    import random
    from app.models.exam import ExamSession
    from app.services.runtime_settings import get_all_runtime_settings

    if candidate_id is not None:
        existing_session = (
            db.query(ExamSession).filter(ExamSession.candidate_id == candidate_id).first()
        )
        if existing_session is not None and existing_session.mcq_target_count:
            return (
                int(existing_session.mcq_target_count),
                int(existing_session.mcq_time_limit_minutes),
                int(existing_session.coding_target_count),
                int(existing_session.coding_time_limit_minutes),
            )

    settings = get_settings()
    rt = get_all_runtime_settings(db)
    scope = get_track_scope_dict(db, track)

    allowed_mcqs = [int(x) for x in (rt.get("mcq_allowed_counts") or [10, 12, 15])]
    mcq_min = min(allowed_mcqs) if allowed_mcqs else 10
    mcq_max = max(allowed_mcqs) if allowed_mcqs else 15
    c_min = int(rt.get("coding_count_min", 2))
    c_max = int(rt.get("coding_count_max", 4))

    default_mcq = max(mcq_min, min(mcq_max, settings.mcq_total_questions))
    default_coding = max(c_min, min(c_max, settings.coding_total_questions))

    if rt.get("mcq_count_mode") == "random":
        r_min = int(rt.get("mcq_random_min", mcq_min))
        r_max = int(rt.get("mcq_random_max", mcq_max))
        pool = [x for x in allowed_mcqs if r_min <= x <= r_max]
        mcq_count = random.choice(pool) if pool else random.randint(min(r_min, r_max), max(r_min, r_max))
    elif scope:
        mcq_count = int(scope.get("mcq_count") or default_mcq)
    else:
        mcq_count = default_mcq

    coding_count = int(scope.get("coding_count") or default_coding) if scope else default_coding
    coding_count = max(c_min, min(c_max, coding_count))

    mcq_mpq = float(rt.get("mcq_minutes_per_question", 1.25))
    shared_timer = int(rt.get("coding_shared_timer_minutes", 30) or 30)
    coding_count = 2
    mcq_minutes = max(5, round(mcq_count * mcq_mpq))
    coding_minutes = max(25, min(30, shared_timer))
    return mcq_count, mcq_minutes, coding_count, coding_minutes


def get_or_freeze_exam_blueprint(
    db: Session,
    candidate_id: int,
    track: str,
) -> tuple[int, int, int, int]:
    """Freeze the resolved blueprint on ExamSession (creating a draft row if needed) and return it."""
    from app.models.exam import ExamSession
    from app.services.runtime_settings import get_runtime_setting

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate_id).first()
    if session is not None and session.mcq_target_count:
        return (
            int(session.mcq_target_count),
            int(session.mcq_time_limit_minutes),
            int(session.coding_target_count),
            int(session.coding_time_limit_minutes),
        )

    mcq_cnt, mcq_mins, coding_cnt, coding_mins = get_track_exam_blueprint(db, track, candidate_id=None)
    if session is None:
        exam_mode = str(get_runtime_setting(db, "exam_mode", get_settings().exam_mode))
        session = ExamSession(
            candidate_id=candidate_id,
            exam_mode=exam_mode,
            mcq_target_count=mcq_cnt,
            mcq_time_limit_minutes=mcq_mins,
            coding_target_count=coding_cnt,
            coding_time_limit_minutes=coding_mins,
        )
        db.add(session)
    else:
        session.mcq_target_count = mcq_cnt
        session.mcq_time_limit_minutes = mcq_mins
        session.coding_target_count = coding_cnt
        session.coding_time_limit_minutes = coding_mins
    from sqlalchemy.exc import IntegrityError

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(ExamSession).filter(ExamSession.candidate_id == candidate_id).first()
        if existing is not None and existing.mcq_target_count:
            return (
                int(existing.mcq_target_count),
                int(existing.mcq_time_limit_minutes),
                int(existing.coding_target_count),
                int(existing.coding_time_limit_minutes),
            )
    return mcq_cnt, mcq_mins, coding_cnt, coding_mins
