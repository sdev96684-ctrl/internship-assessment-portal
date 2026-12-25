"""MCQ ambiguity rejection, per-question statistics, and automatic quality flagging."""

import re
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.schemas.mcq import GeneratedMCQ

TRICK_OPTION_PATTERNS = (
    "all of the above",
    "none of the above",
    "all the above",
    "none of these",
    "both a and b",
    "both (a) and (b)",
    "both a & b",
)


def check_mcq_ambiguity(mcq: GeneratedMCQ) -> str | None:
    """
    Return a rejection reason if the MCQ contains trick options, vague wording,
    or near-identical option text; return None if it passes.
    """
    if len(mcq.question_text.split()) < 4:
        return "Question stem is too short or vague."

    normalized_opts: list[str] = []
    for opt in mcq.options:
        lowered = opt.lower().strip()
        for trick in TRICK_OPTION_PATTERNS:
            if trick in lowered:
                return f"Disallowed trick option: '{opt}'"
        cleaned = re.sub(r"[^a-z0-9]+", " ", lowered).strip()
        normalized_opts.append(cleaned)

    if len(set(normalized_opts)) != 4:
        return "Options are ambiguous or differ only by punctuation."

    return None


def update_question_statistics(db: Session, question_ids: list[int] | None = None) -> dict[int, dict[str, Any]]:
    """
    Recompute times_served, times_correct, percent_correct, and discrimination index
    for MCQs, auto-flagging questions that are too easy, too hard, or poorly discriminating.
    """
    settings = get_settings()

    # Build candidate overall MCQ percentage map for discrimination calculation.
    sessions = db.query(ExamSession).filter(ExamSession.mcq_submitted_at.is_not(None)).all()
    cand_scores: dict[int, float] = {}
    for s in sessions:
        if s.mcq_total_questions > 0:
            cand_scores[s.candidate_id] = s.mcq_total_score / s.mcq_total_questions

    sorted_cands = sorted(cand_scores.items(), key=lambda item: item[1])
    n_cands = len(sorted_cands)
    bottom_cands = {cid for cid, _ in sorted_cands[: max(1, n_cands // 3)]} if n_cands >= 3 else set()
    top_cands = {cid for cid, _ in sorted_cands[-max(1, n_cands // 3) :]} if n_cands >= 3 else set()

    q_query = db.query(MCQQuestion)
    if question_ids:
        q_query = q_query.filter(MCQQuestion.id.in_(question_ids))
    questions = q_query.all()

    stats_map: dict[int, dict[str, Any]] = {}
    for q in questions:
        attempts = (
            db.query(CandidateMCQ)
            .filter(CandidateMCQ.question_id == q.id, CandidateMCQ.is_correct.is_not(None))
            .all()
        )
        total = len(attempts)
        correct = sum(1 for a in attempts if a.is_correct)
        q.times_correct = correct

        pct_correct = (correct / total) if total > 0 else None
        discrimination: float | None = None

        if total >= settings.mcq_min_stats_attempts and top_cands and bottom_cands:
            top_attempts = [a for a in attempts if a.candidate_id in top_cands]
            bot_attempts = [a for a in attempts if a.candidate_id in bottom_cands]
            if top_attempts and bot_attempts:
                top_rate = sum(1 for a in top_attempts if a.is_correct) / len(top_attempts)
                bot_rate = sum(1 for a in bot_attempts if a.is_correct) / len(bot_attempts)
                discrimination = round(top_rate - bot_rate, 3)

        # Auto-flagging once sufficient attempts exist
        if total >= settings.mcq_min_stats_attempts and pct_correct is not None:
            if pct_correct >= settings.mcq_too_easy_threshold:
                q.quality_flag = "too_easy"
            elif pct_correct <= settings.mcq_too_hard_threshold:
                q.quality_flag = "too_hard"
            elif discrimination is not None and discrimination < 0.0:
                q.quality_flag = "poor_discrimination"
            else:
                q.quality_flag = None

        stats_map[q.id] = {
            "attempts": total,
            "correct": correct,
            "percent_correct": round(pct_correct * 100, 1) if pct_correct is not None else None,
            "discrimination": discrimination,
            "quality_flag": q.quality_flag,
        }

    db.commit()
    return stats_map


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (text or "").lower())).strip()


def audit_question_banks(db: Session) -> dict[str, Any]:
    """
    Audit MCQ and coding banks for exact/near duplicates, pool sizes per track/topic/skill/level,
    and adaptive-mode capacity warnings.
    """
    from app.models.coding import CodingProblem
    from app.services.track_scope_service import get_track_exam_blueprint

    mcqs = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.source_type == "bank",
            MCQQuestion.is_active.is_(True),
            MCQQuestion.review_status == "approved",
            MCQQuestion.guard_status != "failed",
        )
        .order_by(MCQQuestion.id.asc())
        .all()
    )
    coding_probs = (
        db.query(CodingProblem)
        .filter(
            CodingProblem.is_active.is_(True),
            CodingProblem.guard_status != "failed",
            CodingProblem.review_status == "approved",
        )
        .order_by(CodingProblem.id.asc())
        .all()
    )

    # Exact MCQ duplicates
    by_norm: dict[str, list[MCQQuestion]] = {}
    for q in mcqs:
        by_norm.setdefault(_norm_text(q.question_text), []).append(q)
    mcq_exact_dups = [
        {"ids": [item.id for item in items], "track": items[0].track, "sample": items[0].question_text[:100]}
        for items in by_norm.values()
        if len(items) > 1
    ]

    # Near MCQ duplicates within each track (word Jaccard >= 0.85)
    mcq_near_dups: list[dict[str, Any]] = []
    by_track_mcqs: dict[str, list[MCQQuestion]] = {}
    for q in mcqs:
        by_track_mcqs.setdefault(q.track, []).append(q)

    for tr, items in by_track_mcqs.items():
        token_sets = [(q.id, set(_norm_text(q.question_text).split())) for q in items]
        for i in range(len(token_sets)):
            id1, s1 = token_sets[i]
            if len(s1) < 4:
                continue
            for j in range(i + 1, len(token_sets)):
                id2, s2 = token_sets[j]
                if not s2:
                    continue
                union_len = len(s1 | s2)
                sim = (len(s1 & s2) / union_len) if union_len else 0.0
                if 0.85 <= sim < 1.0:
                    mcq_near_dups.append({"id1": id1, "id2": id2, "track": tr, "similarity": round(sim, 3)})

    # Exact Coding duplicates (by normalized title + statement)
    coding_by_norm: dict[str, list[CodingProblem]] = {}
    for p in coding_probs:
        coding_by_norm.setdefault(_norm_text(f"{p.title} {p.statement}"), []).append(p)
    coding_exact_dups = [
        {"ids": [item.id for item in items], "track": items[0].track, "title": items[0].title}
        for items in coding_by_norm.values()
        if len(items) > 1
    ]

    tracks = sorted({q.track for q in mcqs} | {p.track for p in coding_probs} | {"python", "data_analyst", "ai_data_science"})
    track_summary: dict[str, dict[str, Any]] = {}
    for tr in tracks:
        tr_mcqs = [q for q in mcqs if q.track == tr]
        tr_coding = [p for p in coding_probs if p.track == tr]
        mcq_cnt, mcq_mins, coding_cnt, coding_mins = get_track_exam_blueprint(db, tr)

        by_topic: dict[str, int] = {}
        by_skill_level: dict[str, dict[int, int]] = {}
        for q in tr_mcqs:
            t_key = q.topic or "unknown"
            by_topic[t_key] = by_topic.get(t_key, 0) + 1
            s_key = q.primary_skill or t_key
            lvl = max(1, min(5, int(q.difficulty_level or 2)))
            by_skill_level.setdefault(s_key, {1: 0, 2: 0, 3: 0, 4: 0, 5: 0})
            by_skill_level[s_key][lvl] += 1

        warnings: list[str] = []
        if len(tr_mcqs) < mcq_cnt:
            warnings.append(f"MCQ pool ({len(tr_mcqs)}) is smaller than exam count ({mcq_cnt}).")
        elif len(tr_mcqs) < mcq_cnt * 2:
            warnings.append(f"MCQ pool ({len(tr_mcqs)}) is tight for adaptive rotation (recommended >= {mcq_cnt * 2}).")
        if len(tr_coding) < coding_cnt:
            warnings.append(f"Coding pool ({len(tr_coding)}) is smaller than coding count ({coding_cnt}).")
        missing_ref = [p.title for p in tr_coding if not (getattr(p, "reference_solution", "") or "").strip()]
        if missing_ref:
            warnings.append(f"{len(missing_ref)} coding problem(s) missing reference_solution: {', '.join(missing_ref[:3])}")
        for s_key, lvls in by_skill_level.items():
            if sum(lvls.values()) < 3:
                warnings.append(f"Skill '{s_key}' has only {sum(lvls.values())} MCQs; adaptive probing may fall back.")

        track_summary[tr] = {
            "mcq_count": mcq_cnt,
            "mcq_minutes": mcq_mins,
            "coding_count": coding_cnt,
            "coding_minutes": coding_mins,
            "mcq_pool_total": len(tr_mcqs),
            "coding_pool_total": len(tr_coding),
            "by_topic": dict(sorted(by_topic.items())),
            "by_skill_level": by_skill_level,
            "warnings": warnings,
        }

    return {
        "mcq_exact_duplicates": mcq_exact_dups,
        "mcq_near_duplicates": mcq_near_dups,
        "coding_exact_duplicates": coding_exact_dups,
        "track_summary": track_summary,
    }
