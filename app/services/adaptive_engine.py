"""Deterministic adaptive examination engine (server-side only, zero LLM wait)."""

import json
import logging
import random
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.adaptive import AdaptiveAuditLog, CandidateSkillState
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.skill import SkillTaxonomy
from app.services.question_selector import (
    _get_prior_candidate_question_ids,
    _shuffle_options,
    normalized_text_hash,
)
from app.services.track_guard import normalize_topic
from app.services.track_scope_service import get_track_exam_blueprint

logger = logging.getLogger(__name__)


def _ensure_skill_states(db: Session, candidate: Candidate) -> list[CandidateSkillState]:
    """Initialize CandidateSkillState rows for all active core skills of candidate.track."""
    existing = (
        db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == candidate.id)
        .all()
    )
    if existing:
        return existing

    settings = get_settings()
    skills = (
        db.query(SkillTaxonomy)
        .filter(SkillTaxonomy.track == candidate.track, SkillTaxonomy.is_active.is_(True))
        .all()
    )
    skill_names = [s.skill_name for s in skills] or ["Python"]

    states: list[CandidateSkillState] = []
    for name in skill_names:
        st = CandidateSkillState(
            candidate_id=candidate.id,
            skill_name=name,
            current_level=settings.adaptive_start_level,
            wrong_count=0,
            questions_asked=0,
            is_weak=False,
        )
        db.add(st)
        states.append(st)
    db.commit()
    for st in states:
        db.refresh(st)
    return states


def check_pool_coverage(db: Session, track: str) -> dict[str, list[int]]:
    """Verify available approved bank questions per skill and log empty level buckets."""
    questions = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.track == track,
            MCQQuestion.source_type == "bank",
            MCQQuestion.is_active.is_(True),
            MCQQuestion.review_status == "approved",
        )
        .all()
    )
    coverage: dict[str, list[int]] = {}
    for q in questions:
        skill = q.primary_skill or q.topic
        coverage.setdefault(skill, []).append(q.difficulty_level)
    return coverage


def _get_reserved_resume_pool(
    db: Session, candidate: Candidate
) -> tuple[list[MCQQuestion], set[int], set[int], set[str]]:
    """Return (resume_and_fallback_questions, fallback_id_set, reserved_qids, reserved_hashes)."""
    direct_resume = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.candidate_id == candidate.id,
            MCQQuestion.source_type.in_(("resume", "resume_fallback")),
            MCQQuestion.is_active.is_(True),
        )
        .order_by(MCQQuestion.id.asc())
        .all()
    )
    report = json.loads(candidate.mcq_generation_report_json or "{}") if candidate.mcq_generation_report_json else {}
    fb_ids = [int(x) for x in report.get("fallback_question_ids", []) if isinstance(x, int)]
    fb_rows = (
        db.query(MCQQuestion).filter(MCQQuestion.id.in_(fb_ids), MCQQuestion.is_active.is_(True)).all()
        if fb_ids
        else []
    )
    by_id: dict[int, MCQQuestion] = {}
    for q in direct_resume + fb_rows:
        by_id[q.id] = q
    combined = list(by_id.values())
    fallback_id_set = set(fb_ids) | {q.id for q in direct_resume if q.source_type == "resume_fallback"}
    reserved_qids = set(by_id.keys())
    reserved_hashes = {normalized_text_hash(q.question_text) for q in combined}
    return combined, fallback_id_set, reserved_qids, reserved_hashes


def _pick_question_from_pool(
    db: Session,
    candidate: Candidate,
    target_skill: str | None,
    target_level: int,
    prefer_resume: bool,
    used_qids: set[int],
    used_hashes: set[str],
    prior_qids: set[int] | None = None,
) -> tuple[MCQQuestion | None, str]:
    """
    Select an unused, non-duplicate question from the pre-built pool.
    Falls back to nearest difficulty level (and other skills if needed) and returns (question, note).
    """
    prior_qids = set(prior_qids or ())
    resume_pool, _fb_ids, reserved_qids, reserved_hashes = _get_reserved_resume_pool(db, candidate)

    # 1. Check candidate's pre-generated / reserved resume MCQs if requested
    if prefer_resume:
        candidates_res = [
            q for q in resume_pool if q.id not in used_qids and normalized_text_hash(q.question_text) not in used_hashes
        ]
        if candidates_res:
            candidates_res.sort(key=lambda q: abs(q.difficulty_level - target_level))
            return candidates_res[0], "Selected pre-generated resume MCQ"

    # Never let standard bank slots cannibalize reserved resume/fallback questions
    effective_used_qids = used_qids | reserved_qids
    effective_used_hashes = used_hashes | reserved_hashes

    # 2. Query approved bank pool for candidate.track (excluding failed guard items)
    settings = get_settings()
    assigned_bank_rows = (
        db.query(MCQQuestion.topic)
        .join(CandidateMCQ, CandidateMCQ.question_id == MCQQuestion.id)
        .filter(CandidateMCQ.candidate_id == candidate.id, MCQQuestion.source_type == "bank")
        .all()
    )
    topic_counts: dict[str, int] = {}
    sql_count = 0
    for (raw_t,) in assigned_bank_rows:
        norm_t = normalize_topic(candidate.track, raw_t)
        topic_counts[norm_t] = topic_counts.get(norm_t, 0) + 1
        if norm_t == "sql" or "sql" in (raw_t or "").lower():
            sql_count += 1

    bank_pool = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.track == candidate.track,
            MCQQuestion.source_type == "bank",
            MCQQuestion.is_active.is_(True),
            MCQQuestion.review_status == "approved",
            MCQQuestion.guard_status != "failed",
        )
        .order_by(MCQQuestion.times_served.asc(), MCQQuestion.id.asc())
        .all()
    )
    available = [
        q
        for q in bank_pool
        if q.id not in effective_used_qids
        and normalized_text_hash(q.question_text) not in effective_used_hashes
        and topic_counts.get(normalize_topic(candidate.track, q.topic), 0) < settings.mcq_max_per_topic
        and not (
            candidate.track == "ai_data_science"
            and ("sql" in (q.topic or "").lower() or normalize_topic(candidate.track, q.topic) == "sql")
            and sql_count >= settings.ai_ds_max_sql_mcqs
        )
    ]
    if not available:
        # Relax topic cap only if pool is exhausted
        available = [
            q
            for q in bank_pool
            if q.id not in effective_used_qids
            and normalized_text_hash(q.question_text) not in effective_used_hashes
        ]
    if not available:
        # Last resort: allow reserved items only if pool itself is completely exhausted
        available = [
            q for q in bank_pool if q.id not in used_qids and normalized_text_hash(q.question_text) not in used_hashes
        ]
    if not available:
        return None, "No remaining unused questions in pool"

    if target_skill:
        skill_matches = [q for q in available if (q.primary_skill or q.topic) == target_skill]
        if skill_matches:
            exact = [q for q in skill_matches if q.difficulty_level == target_level]
            if exact:
                exact.sort(key=lambda q: (1 if q.id in prior_qids else 0, q.times_served, random.random()))
                chosen = exact[0]
                return chosen, f"Matched skill '{target_skill}' at level {target_level}"
            # Nearest level fallback
            skill_matches.sort(key=lambda q: (1 if q.id in prior_qids else 0, abs(q.difficulty_level - target_level), q.times_served))
            chosen = skill_matches[0]
            logger.info(
                "Adaptive pool fallback for candidate id=%s: skill=%s wanted L%d, served L%d",
                candidate.id,
                target_skill,
                target_level,
                chosen.difficulty_level,
            )
            return chosen, f"Nearest-level fallback for '{target_skill}' (wanted L{target_level}, got L{chosen.difficulty_level})"

    # Fallback to any available skill nearest to target_level
    available.sort(key=lambda q: (1 if q.id in prior_qids else 0, abs(q.difficulty_level - target_level), q.times_served))
    chosen = available[0]
    return chosen, f"Cross-skill fallback (served '{chosen.primary_skill or chosen.topic}' L{chosen.difficulty_level})"


def normalize_exam_mode(mode: str | None) -> str:
    """Normalize legacy and current exam mode strings to canonical mode names."""
    m = (mode or "").strip().lower()
    if m == "adaptive":
        return "fully_adaptive"
    if m == "fixed":
        return "fixed_all_visible"
    if m in ("multistage_adaptive", "fixed_all_visible", "fully_adaptive"):
        return m
    return "multistage_adaptive"


def compute_stage_sizes(total_questions: int, stage_count: int) -> list[int]:
    """Split `total_questions` evenly across `stage_count` stages (e.g. 12,3 -> [4,4,4])."""
    stages = max(1, min(stage_count, max(1, total_questions)))
    base, rem = divmod(max(1, total_questions), stages)
    return [base + (1 if i < rem else 0) for i in range(stages)]


def _assign_single_mcq(
    db: Session,
    candidate: Candidate,
    q: MCQQuestion,
    order_index: int,
    stage_number: int = 1,
    source_type_override: str | None = None,
) -> CandidateMCQ:
    """Create a CandidateMCQ row with shuffled options and increment times_served."""
    options = json.loads(q.options_json)
    shuffled_opts, new_correct = _shuffle_options(options, q.correct_index)
    assignment = CandidateMCQ(
        candidate_id=candidate.id,
        question_id=q.id,
        order_index=order_index,
        stage_number=stage_number,
        shuffled_options_json=json.dumps(shuffled_opts),
        correct_index=new_correct,
        source_type=source_type_override or q.source_type,
    )
    db.add(assignment)
    q.times_served += 1
    db.commit()
    db.refresh(assignment)
    return assignment


def initialize_adaptive_exam(db: Session, candidate: Candidate) -> CandidateMCQ | None:
    """
    Initialize skill states and assign Question 1 for an adaptive exam.
    Safe to call idempotently if Question 1 already exists.
    """
    existing = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id)
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    if existing:
        return existing[0]

    states = _ensure_skill_states(db, candidate)
    check_pool_coverage(db, candidate.track or "python")

    first_skill = states[0].skill_name if states else None
    prior_qids = _get_prior_candidate_question_ids(db, candidate)
    q, note = _pick_question_from_pool(
        db=db,
        candidate=candidate,
        target_skill=first_skill,
        target_level=get_settings().adaptive_start_level,
        prefer_resume=False,
        used_qids=set(),
        used_hashes=set(),
        prior_qids=prior_qids,
    )
    if not q:
        return None

    return _assign_single_mcq(db, candidate, q, order_index=1)


def process_adaptive_answer_and_advance(
    db: Session,
    candidate: Candidate,
    assignment: CandidateMCQ,
    selected_index: int,
) -> CandidateMCQ | None:
    """
    Evaluate an answered question silently on the server, update running skill
    level (1-5), detect weak topics, record an admin-only audit log entry, and
    select the next adaptive question if the exam target count is not yet reached.
    """
    settings = get_settings()
    q = db.query(MCQQuestion).filter(MCQQuestion.id == assignment.question_id).first()
    if not q:
        return None

    was_correct = selected_index == assignment.correct_index
    assignment.is_correct = was_correct

    skill_name = q.primary_skill or q.topic
    state = (
        db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == candidate.id, CandidateSkillState.skill_name == skill_name)
        .first()
    )
    if not state:
        state = CandidateSkillState(
            candidate_id=candidate.id,
            skill_name=skill_name,
            current_level=settings.adaptive_start_level,
        )
        db.add(state)
        db.flush()

    level_before = state.current_level
    state.questions_asked += 1

    if was_correct:
        state.current_level = min(5, state.current_level + 1)
        reason = f"Correct answer -> raised '{skill_name}' level {level_before} -> {state.current_level}."
    else:
        state.wrong_count += 1
        state.current_level = max(1, state.current_level - 1)
        if state.wrong_count >= settings.adaptive_weak_mistakes:
            state.is_weak = True
            reason = (
                f"Repeated mistakes ({state.wrong_count}) on '{skill_name}' -> "
                "marked as weak topic; moving to other skills."
            )
        else:
            reason = f"Incorrect answer -> stepped down '{skill_name}' level {level_before} -> {state.current_level} to probe simpler variant."

    db.add(
        AdaptiveAuditLog(
            candidate_id=candidate.id,
            order_index=assignment.order_index,
            question_id=q.id,
            skill_name=skill_name,
            difficulty_level=q.difficulty_level,
            was_correct=was_correct,
            level_before=level_before,
            level_after=state.current_level,
            reason=reason,
        )
    )
    db.commit()

    # Check if we still need to assign the next question
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session and session.mcq_target_count:
        total_target = max(10, min(15, session.mcq_target_count))
    else:
        total_target, _, _, _ = get_track_exam_blueprint(db, candidate.track or "python")
    assigned_all = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id)
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    if len(assigned_all) >= total_target:
        return None

    used_qids = {a.question_id for a in assigned_all}
    used_q_rows = db.query(MCQQuestion).filter(MCQQuestion.id.in_(used_qids)).all()
    used_hashes = {normalized_text_hash(item.question_text) for item in used_q_rows}
    prior_qids = _get_prior_candidate_question_ids(db, candidate)
    resume_served = sum(1 for a in assigned_all if a.source_type in ("resume", "resume_fallback"))

    # Interleave resume questions (aim for 5-6 total when available)
    prefer_resume = resume_served < 5 and (len(assigned_all) % 2 == 1)

    all_states = (
        db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == candidate.id)
        .all()
    )

    # Determine next skill:
    # - If wrong and NOT weak yet, probe the SAME skill at simpler level.
    # - Otherwise, prioritize uncovered core skills first so every core skill is touched,
    #   then rotate among non-weak skills to mix topics and prevent inference.
    if not was_correct and not state.is_weak:
        next_skill = state.skill_name
        next_level = state.current_level
    else:
        uncovered = [s for s in all_states if s.questions_asked == 0 and not s.is_weak]
        if uncovered:
            chosen_state = uncovered[0]
        else:
            non_weak = [s for s in all_states if not s.is_weak and s.skill_name != skill_name]
            if not non_weak:
                non_weak = [s for s in all_states if not s.is_weak] or all_states
            non_weak.sort(key=lambda s: s.questions_asked)
            chosen_state = non_weak[0]
        next_skill = chosen_state.skill_name
        next_level = chosen_state.current_level

    _res_pool, fallback_id_set, _, _ = _get_reserved_resume_pool(db, candidate)
    next_q, _note = _pick_question_from_pool(
        db=db,
        candidate=candidate,
        target_skill=next_skill,
        target_level=next_level,
        prefer_resume=prefer_resume,
        used_qids=used_qids,
        used_hashes=used_hashes,
        prior_qids=prior_qids,
    )
    if not next_q:
        return None

    src_override = "resume_fallback" if (prefer_resume and next_q.id in fallback_id_set) else None
    return _assign_single_mcq(
        db,
        candidate,
        next_q,
        order_index=len(assigned_all) + 1,
        source_type_override=src_override,
    )


def _evaluate_skill_update(
    db: Session,
    candidate: Candidate,
    assignment: CandidateMCQ,
    q: MCQQuestion,
    start_level: int,
    weak_mistakes: int,
) -> CandidateSkillState:
    """Apply existing adaptive rules to update CandidateSkillState and AdaptiveAuditLog for one answered MCQ."""
    was_correct = (
        assignment.selected_index is not None and assignment.selected_index == assignment.correct_index
    )
    assignment.is_correct = was_correct

    skill_name = q.primary_skill or q.topic
    state = (
        db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == candidate.id, CandidateSkillState.skill_name == skill_name)
        .first()
    )
    if not state:
        state = CandidateSkillState(
            candidate_id=candidate.id,
            skill_name=skill_name,
            current_level=start_level,
        )
        db.add(state)
        db.flush()

    level_before = state.current_level
    state.questions_asked += 1

    if was_correct:
        state.current_level = min(5, state.current_level + 1)
        reason = f"Correct answer -> raised '{skill_name}' level {level_before} -> {state.current_level}."
    else:
        state.wrong_count += 1
        state.current_level = max(1, state.current_level - 1)
        if state.wrong_count >= weak_mistakes:
            state.is_weak = True
            reason = (
                f"Repeated mistakes ({state.wrong_count}) on '{skill_name}' -> "
                "marked as weak topic; moving to other skills."
            )
        else:
            reason = f"Incorrect answer -> stepped down '{skill_name}' level {level_before} -> {state.current_level} to probe simpler variant."

    db.add(
        AdaptiveAuditLog(
            candidate_id=candidate.id,
            order_index=assignment.order_index,
            question_id=q.id,
            skill_name=skill_name,
            difficulty_level=q.difficulty_level,
            was_correct=was_correct,
            level_before=level_before,
            level_after=state.current_level,
            reason=reason,
        )
    )
    return state


def initialize_multistage_exam(
    db: Session,
    candidate: Candidate,
    stage_count: int = 3,
) -> list[CandidateMCQ]:
    """Initialize Stage 1 of a multistage_adaptive MCQ exam with balanced skill coverage and resume spread."""
    from app.services.runtime_settings import get_all_runtime_settings

    existing = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id)
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    if existing:
        return existing

    rt = get_all_runtime_settings(db)
    settings = get_settings()
    start_level = int(rt.get("adaptive_start_level", settings.adaptive_start_level))

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session and session.mcq_target_count:
        total_target = int(session.mcq_target_count)
    else:
        total_target, _, _, _ = get_track_exam_blueprint(db, candidate.track or "python", candidate_id=candidate.id)

    stage_sizes = compute_stage_sizes(total_target, stage_count)
    if session is not None:
        session.total_mcq_stages = len(stage_sizes)
        session.current_mcq_stage = 1
        db.commit()

    states = _ensure_skill_states(db, candidate)
    check_pool_coverage(db, candidate.track or "python")

    resume_pool, fallback_id_set, _, _ = _get_reserved_resume_pool(db, candidate)

    stage1_size = stage_sizes[0]
    stage1_resume_quota = min(stage1_size, (len(resume_pool) + len(stage_sizes) - 1) // len(stage_sizes)) if resume_pool else 0

    used_qids: set[int] = set()
    used_hashes: set[str] = set()
    prior_qids = _get_prior_candidate_question_ids(db, candidate)
    assigned: list[CandidateMCQ] = []

    skill_names = [s.skill_name for s in states] or [None]
    for slot in range(stage1_size):
        prefer_res = slot < stage1_resume_quota
        target_skill = skill_names[slot % len(skill_names)]
        q, _ = _pick_question_from_pool(
            db=db,
            candidate=candidate,
            target_skill=target_skill,
            target_level=start_level,
            prefer_resume=prefer_res,
            used_qids=used_qids,
            used_hashes=used_hashes,
            prior_qids=prior_qids,
        )
        if not q and prefer_res:
            q, _ = _pick_question_from_pool(
                db=db,
                candidate=candidate,
                target_skill=target_skill,
                target_level=start_level,
                prefer_resume=False,
                used_qids=used_qids,
                used_hashes=used_hashes,
                prior_qids=prior_qids,
            )
        if not q:
            break
        used_qids.add(q.id)
        used_hashes.add(normalized_text_hash(q.question_text))
        src_override = "resume_fallback" if (prefer_res and q.id in fallback_id_set) else None
        assigned.append(
            _assign_single_mcq(
                db,
                candidate,
                q,
                order_index=len(assigned) + 1,
                stage_number=1,
                source_type_override=src_override,
            )
        )

    return assigned


def lock_stage_and_advance(
    db: Session,
    candidate: Candidate,
    session: ExamSession,
) -> tuple[bool, int]:
    """
    Lock and evaluate the current stage on the server, update skill states, and
    generate the next stage's questions (or signal final completion if on the last stage).
    Returns (is_final_complete, new_current_stage).
    """
    from app.services.runtime_settings import get_all_runtime_settings

    rt = get_all_runtime_settings(db)
    settings = get_settings()
    start_level = int(rt.get("adaptive_start_level", settings.adaptive_start_level))
    weak_mistakes = int(rt.get("adaptive_weak_mistakes", settings.adaptive_weak_mistakes))

    cur_stage = max(1, int(session.current_mcq_stage or 1))
    total_stages = max(1, int(session.total_mcq_stages or 1))

    stage_rows = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.stage_number == cur_stage)
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    q_map = {
        q.id: q
        for q in db.query(MCQQuestion).filter(MCQQuestion.id.in_([r.question_id for r in stage_rows])).all()
    } if stage_rows else {}

    for item in stage_rows:
        q_row = q_map.get(item.question_id)
        if q_row is not None:
            _evaluate_skill_update(db, candidate, item, q_row, start_level, weak_mistakes)
    db.commit()

    if cur_stage >= total_stages:
        return True, cur_stage

    next_stage = cur_stage + 1
    stage_sizes = compute_stage_sizes(int(session.mcq_target_count), total_stages)
    needed = stage_sizes[next_stage - 1] if next_stage - 1 < len(stage_sizes) else 0

    assigned_all = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id)
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    used_qids = {a.question_id for a in assigned_all}
    used_q_rows = db.query(MCQQuestion).filter(MCQQuestion.id.in_(used_qids)).all() if used_qids else []
    used_hashes = {normalized_text_hash(item.question_text) for item in used_q_rows}
    prior_qids = _get_prior_candidate_question_ids(db, candidate)

    resume_pool, fallback_id_set, _, _ = _get_reserved_resume_pool(db, candidate)
    remaining_resume_cnt = sum(
        1 for rq in resume_pool if rq.id not in used_qids and normalized_text_hash(rq.question_text) not in used_hashes
    )
    remaining_stages = max(1, total_stages - next_stage + 1)
    next_resume_quota = min(needed, (remaining_resume_cnt + remaining_stages - 1) // remaining_stages) if remaining_resume_cnt else 0

    all_states = (
        db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == candidate.id)
        .all()
    )
    # Prioritize non-weak skills (least-asked first, then higher/lower levels) so adaptive progression shows clearly
    non_weak = [s for s in all_states if not s.is_weak] or all_states
    non_weak.sort(key=lambda s: (s.questions_asked, -s.current_level))

    next_order = len(assigned_all) + 1
    for slot in range(needed):
        prefer_res = slot < next_resume_quota
        chosen_state = non_weak[slot % len(non_weak)] if non_weak else None
        target_skill = chosen_state.skill_name if chosen_state else None
        target_level = chosen_state.current_level if chosen_state else start_level

        q, _ = _pick_question_from_pool(
            db=db,
            candidate=candidate,
            target_skill=target_skill,
            target_level=target_level,
            prefer_resume=prefer_res,
            used_qids=used_qids,
            used_hashes=used_hashes,
            prior_qids=prior_qids,
        )
        if not q and prefer_res:
            q, _ = _pick_question_from_pool(
                db=db,
                candidate=candidate,
                target_skill=target_skill,
                target_level=target_level,
                prefer_resume=False,
                used_qids=used_qids,
                used_hashes=used_hashes,
                prior_qids=prior_qids,
            )
        if not q:
            break
        used_qids.add(q.id)
        used_hashes.add(normalized_text_hash(q.question_text))
        src_override = "resume_fallback" if (prefer_res and q.id in fallback_id_set) else None
        _assign_single_mcq(
            db,
            candidate,
            q,
            order_index=next_order,
            stage_number=next_stage,
            source_type_override=src_override,
        )
        next_order += 1

    session.current_mcq_stage = next_stage
    db.commit()
    return False, next_stage
