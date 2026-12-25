"""Reusable Track Guard service for enforcing track scope across seeding, generation, and exam assembly."""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.skill import SkillTaxonomy
from app.services.llm_client import OllamaClient, OllamaError
from app.services.track_scope_service import get_track_scope_dict
from app.tracks import get_valid_track_keys, is_valid_track, list_tracks

logger = logging.getLogger(__name__)

VALID_TRACKS = get_valid_track_keys()

TRICK_OPTION_PATTERNS = (
    re.compile(r"\ball of the above\b", re.IGNORECASE),
    re.compile(r"\bnone of the above\b", re.IGNORECASE),
    re.compile(r"^\s*both\s+(option\s+)?[a-d]\s+and\s+(option\s+)?[a-d]\s*$", re.IGNORECASE),
    re.compile(r"\bboth\s+option\s+[a-d]\s+and\s+[a-d]\b", re.IGNORECASE),
)

TOPIC_ALIASES: dict[str, dict[str, str]] = {
    t.key: t.topic_aliases for t in list_tracks()
}

GEN_AI_TOPICS: tuple[str, ...] = (
    "rag",
    "llm_invoke",
    "gen_ai",
    "image_generation",
    "computer_vision",
    "transformers",
    "prompt_engineering",
)


@dataclass
class GuardResult:
    """Outcome of a Track Guard validation check."""

    passed: bool
    reasons: list[str] = field(default_factory=list)
    classified_track: str | None = None
    classified_skill: str | None = None


class TrackClassificationResponse(BaseModel):
    """Strict JSON schema returned by the LLM track-classification check."""

    best_track: str
    fits_intended_track: bool = False
    best_skill: str = Field(default="general", max_length=100)
    reason: str = Field(default="", max_length=1000)

    @field_validator("best_track", mode="before")
    @classmethod
    def _validate_best_track(cls, value: object) -> str:
        val = str(value or "").strip()
        if val != "other" and not is_valid_track(val):
            return "other"
        return val

    @field_validator("best_skill", mode="before")
    @classmethod
    def _clip_best_skill(cls, value: object) -> str:
        return str(value or "").strip()[:100]

    @field_validator("reason", mode="before")
    @classmethod
    def _clip_reason(cls, value: object) -> str:
        return str(value or "").strip()[:1000]


def normalize_topic(track: str, topic: str) -> str:
    """Map legacy or micro-topic names to canonical track topics from the Track Registry."""
    cleaned = (topic or "").strip().lower()
    try:
        from app.tracks import get_track

        aliases = get_track(track).topic_aliases
    except ValueError:
        aliases = TOPIC_ALIASES.get(track, {})
    return aliases.get(cleaned, cleaned)


def _contains_term(text: str, term: str) -> bool:
    """Word-boundary case-insensitive check so substrings like 'gan' do not match 'organize'."""
    escaped = re.escape(term.strip().lower())
    pattern = rf"(?<![a-z0-9_]){escaped}(?![a-z0-9_])"
    return re.search(pattern, text.lower()) is not None


def _get_track_skills(db: Session, track: str) -> set[str]:
    """Return active skill names (lowercased) for the given track."""
    rows = (
        db.query(SkillTaxonomy.skill_name)
        .filter(SkillTaxonomy.track == track, SkillTaxonomy.is_active.is_(True))
        .all()
    )
    return {r[0].strip().lower() for r in rows if r[0]}


def _is_sql_text(text_blob: str, topic: str = "") -> bool:
    """Return True if an item tests SQL."""
    if "sql" in (topic or "").lower():
        return True
    return _contains_term(text_blob, "sql") or (
        _contains_term(text_blob, "select") and _contains_term(text_blob, "from")
    )


def check_mcq_rules_and_keywords(
    db: Session,
    *,
    track: str,
    topic: str,
    primary_skill: str | None,
    question_text: str,
    options: list[str],
    correct_index: int,
    difficulty_level: int = 3,
    explanation: str = "",
    source_type: str = "bank",
    tested_skill: str = "",
    tested_topic: str = "",
) -> GuardResult:
    """Run deterministic rule and forbidden keyword/library checks on an MCQ."""
    reasons: list[str] = []
    if not is_valid_track(track):
        return GuardResult(passed=False, reasons=[f"Unknown track '{track}'."])

    scope = get_track_scope_dict(db, track)
    if not scope:
        return GuardResult(passed=False, reasons=[f"Missing track scope for '{track}'."])

    # 1. Required tags & skill membership
    skill_clean = (tested_skill or primary_skill or "").strip()
    if not skill_clean:
        reasons.append("Missing primary_skill.")
    else:
        allowed_skills = _get_track_skills(db, track)
        if allowed_skills and skill_clean.lower() not in allowed_skills:
            reasons.append(f"Skill '{skill_clean}' is not in active SkillTaxonomy for track '{track}'.")

    effective_topic_raw = (tested_topic or topic or "").strip()
    canonical_topic = normalize_topic(track, effective_topic_raw)
    allowed_topics = set(scope.get("allowed_topics", []))
    if not canonical_topic:
        reasons.append("Missing topic.")
    elif allowed_topics and canonical_topic not in allowed_topics:
        if source_type != "resume" or (tested_topic and tested_topic.strip()):
            reasons.append(f"Topic '{effective_topic_raw}' is not allowed in track '{track}'.")

    if not (1 <= int(difficulty_level) <= 5):
        reasons.append(f"Invalid difficulty_level={difficulty_level} (must be 1..5).")
    elif int(difficulty_level) == 5:
        reasons.append("difficulty_level=5 exceeds intern-level range (1..4).")

    # 2. Structural & quality rules
    if len(options) != 4:
        reasons.append(f"Expected 4 options, got {len(options)}.")
    elif len({str(o).strip().lower() for o in options}) != 4:
        reasons.append("Options must be 4 distinct choices.")

    if correct_index not in (0, 1, 2, 3):
        reasons.append(f"Invalid correct_index={correct_index}.")

    for opt in options:
        for pat in TRICK_OPTION_PATTERNS:
            if pat.search(str(opt)):
                reasons.append(f"Disallowed trick option: '{opt}'.")
                break

    # 3. Forbidden topics and libraries check
    # For resume-linked MCQs whose tested_topic maps into the track's allowed_topics,
    # judge what is TESTED (correct answer + explanation), not project-context mentions in the stem.
    correct_opt = str(options[correct_index]) if 0 <= correct_index < len(options) else ""
    resume_context_exempt = source_type == "resume" and bool(allowed_topics and canonical_topic in allowed_topics)
    check_blob = (
        " ".join([correct_opt, explanation or ""])
        if resume_context_exempt
        else " ".join([question_text or "", " ".join(str(o) for o in options), explanation or ""])
    )
    for lib in scope.get("forbidden_libraries", []):
        if _contains_term(check_blob, lib):
            reasons.append(f"Forbidden library '{lib}' referenced for track '{track}'.")

    for topic_kw in scope.get("forbidden_topics", []):
        if _contains_term(check_blob, topic_kw):
            reasons.append(f"Forbidden topic '{topic_kw}' referenced for track '{track}'.")

    return GuardResult(passed=len(reasons) == 0, reasons=reasons)


def check_coding_rules_and_keywords(
    db: Session,
    *,
    track: str,
    problem_type: str,
    category: str,
    concept_tag: str,
    primary_skill: str | None,
    title: str,
    statement: str,
    starter_code: str,
    reference_solution: str = "",
    difficulty_level: int = 3,
    hidden_cases_count: int = 5,
) -> GuardResult:
    """Run deterministic rule, starter-leak, and forbidden keyword checks on a coding problem."""
    reasons: list[str] = []
    settings = get_settings()

    if not is_valid_track(track):
        return GuardResult(passed=False, reasons=[f"Unknown track '{track}'."])

    from app.execution import UnsupportedProblemTypeError, validate_problem_type_for_track

    try:
        validate_problem_type_for_track(problem_type, track)
    except UnsupportedProblemTypeError as exc:
        reasons.append(str(exc))

    scope = get_track_scope_dict(db, track)
    if not scope:
        return GuardResult(passed=False, reasons=[f"Missing track scope for '{track}'."])

    skill_clean = (primary_skill or "").strip()
    if not skill_clean:
        reasons.append("Missing primary_skill.")
    else:
        allowed_skills = _get_track_skills(db, track)
        if allowed_skills and skill_clean.lower() not in allowed_skills:
            reasons.append(f"Skill '{skill_clean}' is not in active SkillTaxonomy for track '{track}'.")

    if not (concept_tag or "").strip():
        reasons.append("Missing concept_tag.")

    if not (1 <= int(difficulty_level) <= 5):
        reasons.append(f"Invalid difficulty_level={difficulty_level}.")

    if problem_type == "apex":
        if int(hidden_cases_count) < 0:
            reasons.append(f"Invalid hidden_cases_count={hidden_cases_count}.")
    elif problem_type == "sql":
        if int(hidden_cases_count) < 1:
            reasons.append(f"hidden_cases_count={hidden_cases_count} must be >= 1 for SQL dataset problems.")
    elif not (5 <= int(hidden_cases_count) <= 8):
        reasons.append(f"hidden_cases_count={hidden_cases_count} outside required 5..8 range.")

    # SQL rules per track
    is_sql = problem_type == "sql" or "sql" in (concept_tag or "").lower()
    if is_sql:
        if track == "python":
            reasons.append("SQL coding problems are not allowed in the Python track.")
        elif track == "ai_data_science" and not settings.ai_ds_allow_sql_coding:
            reasons.append("SQL coding problems are disabled for ai_data_science (ai_ds_allow_sql_coding=False).")

    # Starter code must never leak the solution
    starter_lower = (starter_code or "").lower()
    if is_sql and "select " in starter_lower and "from " in starter_lower:
        reasons.append("SQL starter_code leaks the query solution.")
    if reference_solution and reference_solution.strip() and reference_solution.strip() in (starter_code or ""):
        reasons.append("starter_code contains reference_solution.")

    # Forbidden topics and libraries
    text_blob = " ".join([title or "", statement or "", starter_code or "", reference_solution or ""])
    for lib in scope.get("forbidden_libraries", []):
        if _contains_term(text_blob, lib):
            reasons.append(f"Forbidden library '{lib}' referenced for track '{track}'.")
    for topic_kw in scope.get("forbidden_topics", []):
        if _contains_term(text_blob, topic_kw):
            reasons.append(f"Forbidden topic '{topic_kw}' referenced for track '{track}'.")

    return GuardResult(passed=len(reasons) == 0, reasons=reasons)


def verify_track_with_llm(
    *,
    intended_track: str,
    question_text: str,
    options: list[str],
    llm_client: OllamaClient | None = None,
    db: Session | None = None,
) -> GuardResult:
    """Ask the LLM to classify which track and skill a generated MCQ best fits."""
    if llm_client is not None:
        client = llm_client
    else:
        from app.services.runtime_settings import get_job_model
        client = OllamaClient(model=get_job_model("track_classification_model", db))
    track_lines = "\n".join(
        f"- {t.key}: {t.guard_summary or t.title}" for t in list_tracks()
    )
    prompt = (
        "Classify the following intern-level MCQ into the single best-fitting track and judge whether it fits the intended track.\n"
        f"Intended track: {intended_track}\n"
        f"Allowed tracks:\n{track_lines}\n"
        "- other: Anything outside those tracks.\n\n"
        "Note on shared topics & resume context: If the intended track is 'ai_data_science' and the question tests Pandas/NumPy/Statistics/Data Cleaning/RAG/LLMs/Transformers/Prompt Engineering/Computer Vision, set fits_intended_track=true.\n"
        "If the intended track is 'python' and the question tests core Python concepts (async/await, decorators, generators, context managers, exceptions, dicts/sets, OOP) even when framed inside a project mentioning FastAPI, PostgreSQL, Docker, or ML as context, set fits_intended_track=true.\n"
        "If the intended track is 'salesforce_developer' and the question tests Salesforce concepts (Apex, SOQL, Flow, LWC, Security, Data Model, @RestResource), even when framed inside a resume mentioning Python or REST APIs as context, set fits_intended_track=true.\n"
        "Only set fits_intended_track=false if the correct answer itself requires a forbidden library/topic instead of a track skill.\n\n"
        f"Question: {question_text}\n"
        f"Options: {options}\n\n"
        'Return strict JSON only: {"best_track": "...", "fits_intended_track": true, "best_skill": "...", "reason": "..."}'
    )
    try:
        raw = client.generate_json(prompt=prompt)
        parsed = TrackClassificationResponse.model_validate(raw)
    except (OllamaError, Exception) as exc:
        logger.warning("LLM track classification unavailable/failed: %s", exc)
        return GuardResult(passed=False, reasons=[f"LLM classification error: {exc}"])

    if parsed.best_track != intended_track and not parsed.fits_intended_track:
        return GuardResult(
            passed=False,
            reasons=[
                f"LLM classified question as '{parsed.best_track}' ({parsed.best_skill}), expected '{intended_track}'. {parsed.reason}"
            ],
            classified_track=parsed.best_track,
            classified_skill=parsed.best_skill,
        )

    return GuardResult(
        passed=True,
        reasons=[],
        classified_track=parsed.best_track,
        classified_skill=parsed.best_skill,
    )


def check_mcq_guard(
    db: Session,
    *,
    track: str,
    topic: str,
    primary_skill: str | None,
    question_text: str,
    options: list[str],
    correct_index: int,
    difficulty_level: int = 3,
    explanation: str = "",
    source_type: str = "bank",
    use_llm: bool = False,
    llm_client: OllamaClient | None = None,
    tested_skill: str = "",
    tested_topic: str = "",
) -> GuardResult:
    """Run deterministic guard checks and optionally the LLM classification check."""
    det = check_mcq_rules_and_keywords(
        db,
        track=track,
        topic=topic,
        primary_skill=primary_skill,
        question_text=question_text,
        options=options,
        correct_index=correct_index,
        difficulty_level=difficulty_level,
        explanation=explanation,
        source_type=source_type,
        tested_skill=tested_skill,
        tested_topic=tested_topic,
    )
    if not det.passed or not use_llm:
        return det

    llm_res = verify_track_with_llm(
        intended_track=track,
        question_text=question_text,
        options=options,
        llm_client=llm_client,
    )
    return GuardResult(
        passed=llm_res.passed,
        reasons=det.reasons + llm_res.reasons,
        classified_track=llm_res.classified_track,
        classified_skill=llm_res.classified_skill,
    )


def validate_mcq_exam_assembly(
    db: Session,
    *,
    track: str,
    selected_mcqs: list[Any],
    check_topic_shares: bool = True,
) -> GuardResult:
    """Verify an assembled set of MCQs satisfies track purity, uniqueness, caps, and topic shares."""
    settings = get_settings()
    reasons: list[str] = []
    scope = get_track_scope_dict(db, track)
    if not scope:
        return GuardResult(passed=False, reasons=[f"Missing track scope for '{track}'."])

    seen_ids: set[int] = set()
    seen_texts: set[str] = set()
    bank_topics: list[str] = []
    ai_ds_sql_count = 0

    for item in selected_mcqs:
        q_id = getattr(item, "id", None)
        q_track = getattr(item, "track", "")
        q_topic = getattr(item, "topic", "")
        q_skill = getattr(item, "primary_skill", None)
        q_text = getattr(item, "question_text", "")
        q_source = getattr(item, "source_type", "bank")
        q_diff = getattr(item, "difficulty_level", 3)
        q_correct = getattr(item, "correct_index", 0)
        q_options = getattr(item, "options", None)
        if q_options is None:
            import json
            q_options = json.loads(getattr(item, "options_json", "[]"))

        if q_id is not None:
            if q_id in seen_ids:
                reasons.append(f"Duplicate question id {q_id} in exam.")
            seen_ids.add(q_id)

        norm_text = re.sub(r"\W+", " ", (q_text or "").lower()).strip()
        if norm_text in seen_texts:
            reasons.append("Duplicate question text detected in exam.")
        seen_texts.add(norm_text)

        if q_track != track:
            reasons.append(f"Off-track question id={q_id} (track='{q_track}', expected='{track}').")

        item_res = check_mcq_rules_and_keywords(
            db,
            track=track,
            topic=q_topic,
            primary_skill=q_skill,
            question_text=q_text,
            options=q_options,
            correct_index=q_correct,
            difficulty_level=q_diff,
            source_type=q_source,
        )
        if not item_res.passed:
            reasons.extend([f"Question id={q_id}: {r}" for r in item_res.reasons])

        if track == "ai_data_science" and _is_sql_text(q_text, q_topic):
            ai_ds_sql_count += 1

        if q_source == "bank":
            bank_topics.append(normalize_topic(track, q_topic))

    if track == "ai_data_science" and ai_ds_sql_count > settings.ai_ds_max_sql_mcqs:
        reasons.append(
            f"Too many SQL MCQs in ai_data_science exam ({ai_ds_sql_count} > max {settings.ai_ds_max_sql_mcqs})."
        )

    if bank_topics:
        counts = Counter(bank_topics)
        for topic_name, cnt in counts.items():
            if cnt > settings.mcq_max_per_topic:
                reasons.append(
                    f"Standard topic '{topic_name}' appears {cnt} times (max {settings.mcq_max_per_topic})."
                )

        if check_topic_shares and len(bank_topics) >= 5:
            target_shares = scope.get("topic_shares", {})
            tol = settings.mcq_topic_share_tolerance
            total_bank = len(bank_topics)
            for topic_name, target_share in target_shares.items():
                actual_share = counts.get(topic_name, 0) / total_bank
                if abs(actual_share - float(target_share)) > tol:
                    reasons.append(
                        f"Topic '{topic_name}' share {actual_share:.2f} outside target {target_share:.2f} +/- {tol:.2f}."
                    )
            if track == "ai_data_science" and any(t in counts for t in GEN_AI_TOPICS):
                genai_target_share = sum(float(target_shares.get(t, 0.0)) for t in GEN_AI_TOPICS)
                genai_actual_share = sum(counts.get(t, 0) for t in GEN_AI_TOPICS) / total_bank
                if abs(genai_actual_share - genai_target_share) > tol:
                    reasons.append(
                        f"Gen AI combined share {genai_actual_share:.2f} outside target {genai_target_share:.2f} +/- {tol:.2f}."
                    )

    return GuardResult(passed=len(reasons) == 0, reasons=reasons)


def validate_coding_exam_assembly(
    db: Session,
    *,
    track: str,
    selected_problems: list[Any],
) -> GuardResult:
    """Verify selected coding problems match track blueprint, distinct concepts, and guard rules."""
    reasons: list[str] = []
    seen_ids: set[int] = set()
    seen_concepts: set[str] = set()
    seen_skills: set[str] = set()
    categories: list[str] = []
    problem_types: list[str] = []

    for prob in selected_problems:
        p_id = getattr(prob, "id", None)
        p_track = getattr(prob, "track", "")
        p_type = getattr(prob, "problem_type", "python")
        p_cat = getattr(prob, "category", "coding")
        p_concept = (getattr(prob, "concept_tag", "") or "").strip().lower()
        p_skill = (getattr(prob, "primary_skill", "") or "").strip().lower()

        if p_id is not None:
            if p_id in seen_ids:
                reasons.append(f"Duplicate coding problem id={p_id}.")
            seen_ids.add(p_id)

        if p_track != track:
            reasons.append(f"Off-track coding problem id={p_id} (track='{p_track}', expected='{track}').")

        if p_concept in seen_concepts:
            reasons.append(f"Repeated coding concept '{p_concept}'.")
        seen_concepts.add(p_concept)

        if p_skill and p_skill in seen_skills:
            reasons.append(f"Repeated primary coding skill '{p_skill}'.")
        if p_skill:
            seen_skills.add(p_skill)

        categories.append(p_cat)
        problem_types.append(p_type)

        import json
        hidden = json.loads(getattr(prob, "hidden_cases_json", "[]"))
        res = check_coding_rules_and_keywords(
            db,
            track=track,
            problem_type=p_type,
            category=p_cat,
            concept_tag=p_concept,
            primary_skill=getattr(prob, "primary_skill", None),
            title=getattr(prob, "title", ""),
            statement=getattr(prob, "statement", ""),
            starter_code=getattr(prob, "starter_code", ""),
            reference_solution=getattr(prob, "reference_solution", ""),
            difficulty_level=getattr(prob, "difficulty_level", 3),
            hidden_cases_count=len(hidden),
        )
        if not res.passed:
            reasons.extend([f"Coding id={p_id}: {r}" for r in res.reasons])

    # Track-specific blueprint mix checks when full set of 3 is assembled
    if len(selected_problems) == 3:
        if track == "data_analyst" and "sql" not in problem_types:
            reasons.append("Data Analyst coding exam must include 1 SQL problem.")
        if track == "ai_data_science":
            if "data_analysis" not in categories or not any(c in ("ml_ai", "gen_ai") for c in categories):
                reasons.append("AI & Data Science coding exam must include both data_analysis and ml_ai/gen_ai problems.")

    return GuardResult(passed=len(reasons) == 0, reasons=reasons)
