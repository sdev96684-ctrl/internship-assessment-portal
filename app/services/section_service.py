"""Section blueprint resolution, session freezing, weighted scoring, and stepper helpers."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import json
import math
from typing import Any


def round_half_up(value: float, decimals: int = 1) -> float:
    """Deterministic round-half-up (fixes 91.05 -> 91.1 instead of 91.0)."""
    q = Decimal("1") if decimals <= 0 else Decimal("1." + "0" * decimals)
    return float(Decimal(str(float(value))).quantize(q, rounding=ROUND_HALF_UP))

from sqlalchemy.orm import Session

from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.sections import (
    get_default_section_weights,
    get_default_sections_list,
    get_section,
    get_section_url_map,
    is_valid_section,
    list_sections,
)
from app.services.runtime_settings import get_all_runtime_settings

APTITUDE_CATEGORIES: tuple[str, ...] = (
    "quantitative",
    "logical_reasoning",
    "verbal",
    "data_interpretation",
    "series_patterns",
)


def get_track_sections_config(db: Session, track: str) -> list[dict[str, Any]]:
    """Return ordered section definitions for a track from runtime settings & Section Registry."""
    rt = get_all_runtime_settings(db)
    raw = rt.get("exam_sections_config", {})
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    items = raw.get(track) if isinstance(raw, dict) else None
    if not isinstance(items, list) or not items:
        items = get_default_sections_list()

    # Include any newly registered sections (e.g. takehome) missing from stored list
    existing_keys = {str(it.get("key", "")).strip() for it in items}
    for sec in list_sections():
        if sec.invite_only:
            continue
        if sec.key not in existing_keys:
            items = list(items) + [
                {
                    "key": sec.key,
                    "label": sec.label,
                    "question_count": sec.default_count,
                    "minutes_per_question": sec.default_minutes_per_question,
                    "enabled": True,
                }
            ]

    from app.services.track_scope_service import get_track_scope_dict

    scope = get_track_scope_dict(db, track) or {}
    tech_count = int(scope.get("mcq_count", 12))
    coding_count = int(scope.get("coding_count", 2))
    tech_mpq = float(rt.get("mcq_minutes_per_question", 1.25))
    coding_mpp = float(rt.get("coding_minutes_per_problem", 15.0))

    normalized: list[dict[str, Any]] = []
    for item in items:
        key = str(item.get("key", "")).strip()
        if not is_valid_section(key):
            continue
        spec = get_section(key)
        q_count = int(item.get("question_count", spec.default_count))
        mpq = float(item.get("minutes_per_question", spec.default_minutes_per_question))
        if spec.kind == "takehome":
            time_limit = 0
        else:
            if key == "technical_mcq":
                q_count = tech_count
                mpq = tech_mpq
            elif key == "coding":
                shared_timer = int(rt.get("coding_shared_timer_minutes", 30) or 30)
                q_count = 2
                mpq = round(shared_timer / 2.0, 2)
                time_limit = max(25, min(30, shared_timer))
            else:
                q_count = max(spec.min_count, min(spec.max_count, q_count))
                time_limit = max(1, int(math.ceil(q_count * mpq)))
            if key == "technical_mcq":
                time_limit = max(1, int(math.ceil(q_count * mpq)))

        normalized.append(
            {
                "key": key,
                "label": str(item.get("label") or spec.label),
                "kind": spec.kind,
                "question_count": q_count,
                "minutes_per_question": mpq,
                "time_limit_minutes": time_limit,
                "enabled": bool(item.get("enabled", True)),
            }
        )
    return normalized


def freeze_session_sections(db: Session, session: ExamSession, track: str) -> list[dict[str, Any]]:
    """Freeze ordered section counts and timers onto ExamSession if not already frozen."""
    if session.section_blueprint_json:
        try:
            parsed = json.loads(session.section_blueprint_json)
            if isinstance(parsed, list) and parsed:
                return parsed
        except json.JSONDecodeError:
            pass

    sections = get_track_sections_config(db, track)
    session.section_blueprint_json = json.dumps(sections)
    for sec in sections:
        if sec["key"] == "aptitude":
            session.aptitude_target_count = int(sec["question_count"])
            session.aptitude_time_limit_minutes = int(sec["time_limit_minutes"])
        elif sec["key"] == "theory":
            session.theory_target_count = int(sec["question_count"])
            session.theory_time_limit_minutes = int(sec["time_limit_minutes"])
        elif sec["key"] == "technical_mcq":
            session.mcq_target_count = int(sec["question_count"])
            session.mcq_time_limit_minutes = int(sec["time_limit_minutes"])
        elif sec["key"] == "coding":
            session.coding_target_count = int(sec["question_count"])
            session.coding_time_limit_minutes = int(sec["time_limit_minutes"])
    db.commit()
    return sections


def get_session_sections(db: Session, session: ExamSession | None, track: str | None) -> list[dict[str, Any]]:
    """Return frozen sections from ExamSession, or current track config if not yet frozen."""
    if session and session.section_blueprint_json:
        try:
            parsed = json.loads(session.section_blueprint_json)
            if isinstance(parsed, list) and parsed:
                return parsed
        except json.JSONDecodeError:
            pass
    return get_track_sections_config(db, track or "python")


def get_enabled_sections(db: Session, session: ExamSession | None, track: str | None) -> list[dict[str, Any]]:
    """Return only enabled sections in their configured order."""
    return [s for s in get_session_sections(db, session, track) if s.get("enabled", True)]


def get_next_section_url(db: Session, candidate: Candidate, session: ExamSession | None, current_key: str) -> str:
    """Return the URL of the next enabled section after `current_key`, or `/exam/complete`."""
    enabled = get_enabled_sections(db, session, candidate.track)
    keys = [s["key"] for s in enabled]
    url_map = get_section_url_map()
    if current_key in keys:
        idx = keys.index(current_key)
        if idx + 1 < len(keys):
            return url_map.get(keys[idx + 1], "/exam/complete")
    return "/exam/complete"


def get_first_section_url(db: Session, candidate: Candidate, session: ExamSession | None) -> str:
    """Return the URL of the first enabled section for a candidate."""
    enabled = get_enabled_sections(db, session, candidate.track)
    url_map = get_section_url_map()
    if enabled:
        return url_map.get(enabled[0]["key"], "/exam/mcq")
    return "/exam/complete"


def get_section_weights(db: Session) -> dict[str, float]:
    """Return section weights derived from app/sections.py + runtime settings."""
    defaults = get_default_section_weights()
    rt = get_all_runtime_settings(db)
    raw = rt.get("section_weights", {})
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    if not isinstance(raw, dict):
        return defaults
    return {k: float(raw.get(k, defaults[k])) for k in defaults}


def compute_weighted_total(
    db: Session,
    session: ExamSession | None,
    *,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compute per-section percentages, provisional status, and weighted total from section_weights."""
    if weights is None:
        weights = get_section_weights(db)
    if session is None:
        return {
            "aptitude_score": 0,
            "aptitude_total": 0,
            "aptitude_pct": 0.0,
            "theory_score": 0.0,
            "theory_max": 0.0,
            "theory_pct": 0.0,
            "theory_provisional": True,
            "theory_grading_status": "pending",
            "technical_mcq_pct": 0.0,
            "coding_pct": 0.0,
            "weighted_total": 0.0,
            "weights": weights,
            "formula": "0.0",
        }

    apt_score = int(session.aptitude_score or 0)
    apt_total = int(session.aptitude_total or 0)
    apt_pct = round_half_up((apt_score / apt_total) * 100.0, 1) if apt_total > 0 else 0.0

    th_score = float(session.theory_score or 0.0)
    th_max = float(session.theory_max_score or 0.0)
    th_pct = round_half_up((th_score / th_max) * 100.0, 1) if th_max > 0 else 0.0
    th_status = str(session.theory_grading_status or "pending")
    th_provisional = th_status != "graded"

    mcq_total = int(session.mcq_total_questions or 0)
    mcq_pct = round_half_up((int(session.mcq_total_score or 0) / mcq_total) * 100.0, 1) if mcq_total > 0 else 0.0
    coding_pct = round_half_up(float(session.coding_score_percent or 0.0), 1)

    pct_by_weight_key = {
        "aptitude": apt_pct,
        "theory": th_pct,
        "technical_mcq": mcq_pct,
        "coding": coding_pct,
    }
    w_sum = sum(weights.values()) or 100.0
    weighted = sum(pct_by_weight_key.get(k, 0.0) * w for k, w in weights.items()) / w_sum
    formula_parts = [f"{pct_by_weight_key.get(k, 0.0)}% * {w}" for k, w in weights.items()]
    formula = f"({' + '.join(formula_parts)}) / {w_sum:.0f}"

    return {
        "aptitude_score": apt_score,
        "aptitude_total": apt_total,
        "aptitude_pct": apt_pct,
        "theory_score": round(th_score, 2),
        "theory_max": round(th_max, 2),
        "theory_pct": th_pct,
        "theory_provisional": th_provisional,
        "theory_grading_status": th_status,
        "technical_mcq_pct": mcq_pct,
        "coding_pct": coding_pct,
        "weighted_total": round_half_up(weighted, 1),
        "weights": weights,
        "formula": formula,
    }


def get_section_pool_warnings(db: Session) -> list[dict[str, Any]]:
    """Warn when a track has fewer than 3x section_count items per Aptitude category or Theory topic."""
    from app.models.mcq import MCQQuestion
    from app.models.theory import TheoryQuestion
    from app.tracks import get_valid_track_keys

    warnings: list[dict[str, Any]] = []
    apt_rows = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.section_type == "aptitude",
            MCQQuestion.is_active == True,  # noqa: E712
            MCQQuestion.review_status == "approved",
        )
        .all()
    )
    th_rows = (
        db.query(TheoryQuestion)
        .filter(
            TheoryQuestion.is_active == True,  # noqa: E712
            TheoryQuestion.review_status == "approved",
        )
        .all()
    )

    for track in get_valid_track_keys():
        secs = {s["key"]: s for s in get_track_sections_config(db, track)}
        apt_req = 3 * int(secs.get("aptitude", {}).get("question_count", 5))
        th_req = 3 * int(secs.get("theory", {}).get("question_count", 5))

        cat_counts: dict[str, int] = {c: 0 for c in APTITUDE_CATEGORIES}
        for q in apt_rows:
            t_list = json.loads(q.tracks_json) if q.tracks_json else [q.track]
            if track in t_list:
                cat = q.category or q.topic or "quantitative"
                cat_counts[cat] = cat_counts.get(cat, 0) + 1
        for cat, cnt in cat_counts.items():
            if cnt < apt_req:
                warnings.append(
                    {
                        "track": track,
                        "section": "aptitude",
                        "category": cat,
                        "count": cnt,
                        "recommended_min": apt_req,
                    }
                )

        topic_counts: dict[str, int] = {}
        for tq in th_rows:
            if tq.track == track:
                topic_counts[tq.topic] = topic_counts.get(tq.topic, 0) + 1
        total_th = sum(topic_counts.values())
        if total_th < th_req:
            warnings.append(
                {
                    "track": track,
                    "section": "theory",
                    "category": "all_topics",
                    "count": total_th,
                    "recommended_min": th_req,
                }
            )
    return warnings
