"""Generates and independently verifies track-aligned resume-based MCQs via Ollama."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.skill import SkillTaxonomy
from app.schemas.mcq import GeneratedMCQ, VerificationResult
from app.schemas.resume import ParsedResume, ProjectItem
from app.services.llm_client import OllamaClient, OllamaError
from app.services.question_quality import check_mcq_ambiguity
from app.services.reference_store import retrieve_reference_snippets
from app.services.track_guard import check_mcq_guard
from app.services.track_scope_service import get_track_scope_dict
from app.tracks import get_track, list_tracks

logger = logging.getLogger(__name__)

MCQ_GEN_SYSTEM_PROMPT = (
    "You are a senior technical interviewer designing medium-difficulty, logic-based "
    "multiple-choice questions for software and data interns. Return ONLY valid JSON."
)

MCQ_VERIFY_SYSTEM_PROMPT = (
    "You are an independent technical reviewer. Solve the multiple-choice question "
    "strictly on its own merits and return ONLY valid JSON with selected_index (0-3) and reasoning."
)

TRACK_HINT_KEYWORDS: dict[str, tuple[str, ...]] = {
    t.key: t.resume_hint_keywords for t in list_tracks()
}

SKILL_KEYWORD_FALLBACK: dict[str, dict[str, str]] = {
    t.key: t.skill_keyword_fallback for t in list_tracks()
}


def _get_track_skill_names(db: Session | None, track: str) -> list[str]:
    """Return active SkillTaxonomy names for track, raising on unknown track."""
    spec = get_track(track)
    if db is not None:
        rows = (
            db.query(SkillTaxonomy.skill_name)
            .filter(SkillTaxonomy.track == track, SkillTaxonomy.is_active.is_(True))
            .all()
        )
        if rows:
            return [r[0] for r in rows]
    return [name for name, _desc in spec.taxonomy]


def map_to_track_skill(raw_skill: str | None, allowed_skills: list[str], track: str, context_text: str = "") -> str | None:
    """Map a generated or resume skill string to an active skill of `track`, or None."""
    if raw_skill:
        low = raw_skill.strip().lower()
        for allowed in allowed_skills:
            if allowed.lower() == low:
                return allowed
        for kw, mapped in SKILL_KEYWORD_FALLBACK.get(track, {}).items():
            if kw in low and mapped in allowed_skills:
                return mapped

    ctx_low = (context_text or "").lower()
    for kw, mapped in SKILL_KEYWORD_FALLBACK.get(track, {}).items():
        if kw in ctx_low and mapped in allowed_skills:
            return mapped
    return None


def _project_relevance_score(project: ProjectItem, track: str) -> int:
    """Score how closely a resume project matches the candidate's selected track."""
    blob = " ".join([
        project.name or "",
        project.description or "",
        " ".join(project.technologies_used or []),
        project.candidate_role or "",
    ]).lower()
    return sum(1 for kw in TRACK_HINT_KEYWORDS.get(track, ()) if kw in blob)


def _extract_detail_tokens(text: str, extra_terms: list[str] | None = None) -> set[str]:
    """Extract meaningful detail tokens (techniques, libraries, project words) from resume context."""
    tokens = {
        tok.lower()
        for tok in re.findall(r"[a-zA-Z0-9_+-]{3,}", text or "")
        if tok.lower() not in {"the", "and", "for", "with", "using", "used", "from", "that", "this", "built", "role"}
    }
    for term in extra_terms or []:
        for tok in re.findall(r"[a-zA-Z0-9_+-]{2,}", term or ""):
            tokens.add(tok.lower())
    return tokens


_BATCH_MCQ_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question_text": {"type": "string"},
                    "options": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 4,
                        "maxItems": 4,
                    },
                    "correct_index": {"type": "integer", "minimum": 0, "maximum": 3},
                    "topic": {"type": "string"},
                    "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
                    "primary_skill": {"type": "string"},
                    "secondary_skill": {"type": ["string", "null"]},
                    "tested_skill": {"type": "string"},
                    "tested_topic": {"type": "string"},
                    "resume_detail_used": {"type": "string"},
                    "difficulty_level": {"type": "integer", "minimum": 1, "maximum": 5},
                    "explanation": {"type": "string"},
                },
                "required": [
                    "question_text",
                    "options",
                    "correct_index",
                    "topic",
                    "difficulty",
                    "primary_skill",
                    "tested_skill",
                    "tested_topic",
                    "difficulty_level",
                    "explanation",
                ],
            },
        }
    },
    "required": ["questions"],
}


def _call_llm_json(
    llm: Any,
    prompt: str,
    system: str | None = None,
    response_format: str | dict[str, Any] | None = None,
    temperature: float = 0.1,
) -> dict[str, Any]:
    """Call `llm.generate_json` passing schema/temperature when supported, keeping mock compatibility."""
    try:
        return llm.generate_json(
            prompt=prompt,
            system=system,
            response_format=response_format,
            temperature=temperature,
        )
    except TypeError:
        return llm.generate_json(prompt=prompt, system=system)


_BATCH_VERIFY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verifications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer", "minimum": 0},
                    "selected_index": {"type": "integer", "minimum": 0, "maximum": 3},
                    "is_ambiguous": {"type": "boolean"},
                },
                "required": ["index", "selected_index", "is_ambiguous"],
            },
        }
    },
    "required": ["verifications"],
}


def verify_mcqs_batched(mcqs: list[GeneratedMCQ], client: Any) -> list[bool]:
    """
    Verify all surviving MCQs in ONE batched LLM call where the model independently
    chooses the best option index and flags ambiguity. Falls back to per-item verification
    if a unit-test mock returns single-item dicts.
    """
    if not mcqs:
        return []
    blocks = []
    for idx, mcq in enumerate(mcqs):
        opts = "\n".join(f"  {oi}: {opt}" for oi, opt in enumerate(mcq.options))
        blocks.append(f"[{idx}] {mcq.question_text}\n{opts}")
    prompt = (
        "Solve each multiple-choice question below independently without assuming any option is right.\n"
        "For each item index, Choose the single best option index (0-3) and set is_ambiguous=true if wording is vague or >1 option is defensible.\n\n"
        + "\n\n".join(blocks)
        + '\n\nReturn strict JSON: {"verifications": [{"index": 0, "selected_index": 0, "is_ambiguous": false}, ...]}'
    )
    try:
        raw = _call_llm_json(
            client,
            prompt=prompt,
            system=MCQ_VERIFY_SYSTEM_PROMPT,
            response_format=_BATCH_VERIFY_SCHEMA,
            temperature=0.0,
        )
    except OllamaError as exc:
        logger.warning("Batched verification failed: %s", exc)
        return [False] * len(mcqs)

    # Compatibility with single-item mocks in unit tests (e.g., SequenceMockLLM)
    if isinstance(raw, dict) and "selected_index" in raw and "verifications" not in raw:
        try:
            ver = VerificationResult.model_validate(raw)
            first_ok = (not ver.is_ambiguous) and ver.supported_by_reference and (ver.selected_index == mcqs[0].correct_index)
        except Exception:
            first_ok = False
        return [first_ok] + [verify_mcq_independently(m, client) for m in mcqs[1:]]

    ver_map: dict[int, tuple[int, bool]] = {}
    for row in (raw.get("verifications") or []) if isinstance(raw, dict) else []:
        if isinstance(row, dict) and "index" in row and "selected_index" in row:
            try:
                ver_map[int(row["index"])] = (int(row["selected_index"]), bool(row.get("is_ambiguous", False)))
            except (TypeError, ValueError):
                continue

    outcomes: list[bool] = []
    for idx, mcq in enumerate(mcqs):
        if idx not in ver_map:
            outcomes.append(False)
            continue
        sel_idx, is_ambig = ver_map[idx]
        outcomes.append((not is_ambig) and sel_idx == mcq.correct_index)
    return outcomes


_TRACK_GOOD_EXAMPLES: dict[str, str] = {
    "python": (
        "Good examples:\n"
        "- Context + core Python async: 'In your <Project> service, why use async def with await for HTTP calls?' -> 'Yields control to the event loop during I/O' (tested_topic=control_flow_functions, tested_skill=Python)\n"
        "- Context + file handling: 'In your <Project>, why use a with block for files?' -> 'Guarantees the file closes even on exceptions' (tested_topic=error_handling_files, tested_skill=Python)"
    ),
    "data_analyst": (
        "Good examples:\n"
        "- 'In your <Project>, why use LEFT JOIN between customers and orders?' -> 'Keeps customers with zero orders' (tested_topic=sql, tested_skill=SQL)\n"
        "- 'In your <Project>, why use median instead of mean for skewed order values?' -> 'Outliers inflate the mean, not the median' (tested_topic=data_cleaning, tested_skill=Data Cleaning)"
    ),
    "ai_data_science": (
        "Good examples:\n"
        "- 'In your <Project> RAG pipeline, what is the purpose of chunk overlap?' -> 'Preserves context across chunk boundaries' (tested_topic=rag, tested_skill=Gen AI and LLMs)\n"
        "- 'In your <Project> on imbalanced data, why prefer F1-score over accuracy?' -> 'Accuracy can look high by predicting the majority class' (tested_topic=model_evaluation, tested_skill=Machine Learning Fundamentals)"
    ),
}


def _build_angle_assignments(angles: list[str] | None, count: int) -> str:
    """Assign each of the `count` generated items a distinct angle from settings."""
    if not angles:
        return ""
    lines = [
        f"  - Item {idx + 1}: focus on `{angles[idx % len(angles)]}`"
        for idx in range(count)
    ]
    return "Assigned angle per item (each question MUST cover its assigned angle and use DIFFERENT wording):\n" + "\n".join(lines) + "\n\n"


def _build_batched_project_mcq_prompt(
    projects: list[Any],
    skills: list[str],
    track: str,
    allowed_skills: list[str],
    allowed_topics: list[str],
    forbidden_summary: str,
    count: int,
    angles: list[str] | None = None,
) -> str:
    """Build ONE batched prompt sending only relevant projects & skills to generate `count` distinct MCQs."""
    skills_str = ", ".join(allowed_skills)
    topics_str = ", ".join(allowed_topics) if allowed_topics else "core track topics"
    spec = get_track(track)
    examples = spec.good_examples or spec.resume_question_guidance
    angle_block = _build_angle_assignments(angles, count)
    proj_lines = []
    for idx, proj in enumerate(projects[:4], start=1):
        tech = ", ".join(proj.technologies_used or []) or "Not specified"
        proj_lines.append(
            f"{idx}. {proj.name} (Role: {proj.candidate_role or 'Intern'}; Tech: {tech}): {proj.description[:280]}"
        )
    projects_block = "\n".join(proj_lines) if proj_lines else "None listed"
    resume_skills = ", ".join(skills[:15]) if skills else "Not specified"
    return (
        f"Candidate internship track: {track}\n"
        f"Allowed primary_skill / tested_skill values: {skills_str}\n"
        f"Allowed tested_topic values: {topics_str}\n"
        f"Forbidden topics/libraries (DO NOT test these or put them in the correct answer): {forbidden_summary}\n\n"
        f"Candidate Skills: {resume_skills}\n"
        f"Candidate Projects:\n{projects_block}\n\n"
        f"Good examples for track '{track}':\n{examples}\n\n"
        f"Generate exactly {count} distinct, medium-difficulty, practical MCQs in one JSON object.\n"
        f"{angle_block}"
        "Rules for EVERY question:\n"
        f"1. Test a concept from Allowed tested_topic ({topics_str}) and Allowed tested_skill ({skills_str}). You may mention a project technology (e.g. FastAPI, Docker, PostgreSQL) as background context ONLY if the tested concept and correct answer belong to '{track}'.\n"
        "2. Set `tested_topic` to one of the Allowed tested_topic values, `tested_skill` to one of the Allowed primary_skill values, and `resume_detail_used` to the exact project/technology from above.\n"
        "3. Every question MUST include a specific detail (project name, library, metric, or workflow) from the resume in `question_text`, cover its assigned angle, and use DIFFERENT wording from the other items.\n"
        "4. Write 4 real technical options and 1 unambiguous `correct_index` (0-3). NEVER write 'None of the above', 'All of the above', or 'Both A and B'.\n"
        'Return JSON matching {"questions": [...]}.'
    )


def _build_batched_skill_mcq_prompt(
    skills: list[str],
    detail_terms: list[str],
    track: str,
    allowed_skills: list[str],
    allowed_topics: list[str],
    forbidden_summary: str,
    count: int,
    angles: list[str] | None = None,
) -> str:
    """Build ONE batched skill-based retry prompt anchored in resume details."""
    skills_str = ", ".join(allowed_skills)
    topics_str = ", ".join(allowed_topics) if allowed_topics else "core track topics"
    spec = get_track(track)
    examples = spec.good_examples or spec.resume_question_guidance
    angle_block = _build_angle_assignments(angles, count)
    return (
        f"Candidate internship track: {track}\n"
        f"Allowed primary_skill / tested_skill values: {skills_str}\n"
        f"Allowed tested_topic values: {topics_str}\n"
        f"Forbidden topics/libraries: {forbidden_summary}\n"
        f"Candidate Track Skills: {', '.join(skills[:8])}\n"
        f"Resume Context Terms (include at least one in question_text): {', '.join(detail_terms[:12])}\n\n"
        f"Good examples for track '{track}':\n{examples}\n\n"
        f"Generate exactly {count} distinct, practical medium-difficulty MCQs checking real understanding "
        "(debugging, edge case, or design choice) within the allowed topics.\n"
        f"{angle_block}"
        "Strict option rules: write 4 distinct, specific technical statements with exactly 1 correct_index (0-3). "
        "NEVER use 'None of the above', 'All of the above', 'Both A and B', or vague/placeholder options.\n"
        'Return JSON matching {"questions": [...]}.'
    )


def tests_track_skill(
    mcq: GeneratedMCQ,
    allowed_skills: list[str],
    track: str,
    db: Session | None,
    llm: Any,
) -> tuple[bool, str, str]:
    """
    Validate that an MCQ tests a skill of `track` (independent of resume detail checks).
    Returns (passed, mapped_skill, rejection_category_or_empty).
    """
    mapped_skill = map_to_track_skill(
        mcq.tested_skill or mcq.primary_skill,
        allowed_skills,
        track,
        context_text=f"{mcq.question_text} {mcq.explanation}",
    )
    if not mapped_skill:
        return False, mcq.primary_skill, "skill_mapping"
    mcq.primary_skill = mapped_skill
    mcq.tested_skill = mapped_skill

    if db is not None:
        from app.services.track_guard import normalize_topic
        scope = get_track_scope_dict(db, track) or {}
        allowed_topics = set(scope.get("allowed_topics", []))
        canonical_tested = normalize_topic(track, mcq.tested_topic or mcq.topic)
        # Call separate LLM track classifier ONLY when deterministic scope check is ambiguous
        topic_ambiguous = not (bool(canonical_tested) and canonical_tested in allowed_topics)
        guard = check_mcq_guard(
            db,
            track=track,
            topic=mcq.topic,
            primary_skill=mcq.primary_skill,
            question_text=mcq.question_text,
            options=mcq.options,
            correct_index=mcq.correct_index,
            difficulty_level=mcq.difficulty_level,
            explanation=mcq.explanation,
            source_type="resume",
            use_llm=topic_ambiguous,
            llm_client=llm,
            tested_skill=mcq.tested_skill,
            tested_topic=mcq.tested_topic,
        )
        if not guard.passed:
            return False, mapped_skill, "guard"
    return True, mapped_skill, ""


def references_resume_detail(question_text: str, detail_tokens: set[str]) -> bool:
    """Return True if the question explicitly references at least one specific detail token."""
    if not detail_tokens:
        return True
    q_tokens = set(re.findall(r"[a-zA-Z0-9_+-]{2,}", (question_text or "").lower()))
    return len(q_tokens & detail_tokens) >= 1


def _build_project_mcq_prompt(
    project_name: str,
    description: str,
    tech: list[str],
    role: str,
    track: str,
    allowed_skills: list[str],
    forbidden_summary: str,
) -> str:
    """Prompt Ollama to create a track-aligned, detail-grounded MCQ from a candidate project."""
    skills_str = ", ".join(allowed_skills)
    return (
        f"Candidate internship track: {track}\n"
        f"Allowed primary_skill values for this track: {skills_str}\n"
        f"Forbidden topics/libraries for this track (DO NOT test these): {forbidden_summary}\n\n"
        f"Project: {project_name}\n"
        f"Candidate Role: {role}\n"
        f"Technologies Used: {', '.join(tech) if tech else 'Not specified'}\n"
        f"Description: {description}\n\n"
        "Instructions:\n"
        f"1. Create ONE medium-difficulty, logic-based MCQ testing a core concept of track '{track}' as used in this project.\n"
        f"   - {get_track(track).resume_question_guidance}\n"
        "2. The question MUST explicitly refer to a specific detail from this project (project name, library choice, pattern, or data flow).\n"
        "3. Provide exactly 4 distinct options and 1 unambiguous correct answer. Never use 'All of the above' or 'None of the above'.\n"
        f"4. Set primary_skill to one of: {skills_str}.\n\n"
        "Return JSON:\n"
        "{\n"
        '  "question_text": "string",\n'
        '  "options": ["opt0", "opt1", "opt2", "opt3"],\n'
        '  "correct_index": 0,\n'
        '  "topic": "resume_project",\n'
        '  "difficulty": "medium",\n'
        f'  "primary_skill": "{allowed_skills[0]}",\n'
        '  "secondary_skill": null,\n'
        '  "difficulty_level": 3,\n'
        '  "explanation": "brief explanation of why correct_index is right"\n'
        "}"
    )


def _build_skill_mcq_prompt(
    skill: str,
    track: str,
    allowed_skills: list[str],
    forbidden_summary: str,
) -> str:
    """Prompt Ollama to create a practical track-aligned MCQ for a candidate skill."""
    skills_str = ", ".join(allowed_skills)
    return (
        f"Candidate internship track: {track}\n"
        f"Allowed primary_skill values for this track: {skills_str}\n"
        f"Forbidden topics/libraries for this track (DO NOT test these): {forbidden_summary}\n"
        f"Candidate Resume Skill: {skill}\n\n"
        "Create ONE medium-difficulty, practical MCQ checking real understanding of this skill "
        "within the track scope (debugging, edge case, or design choice). Reference the skill explicitly. "
        "Do NOT ask trivia. Provide exactly 4 distinct options and 1 unambiguous correct answer.\n\n"
        "Return JSON:\n"
        "{\n"
        '  "question_text": "string",\n'
        '  "options": ["opt0", "opt1", "opt2", "opt3"],\n'
        '  "correct_index": 0,\n'
        '  "topic": "resume_skill",\n'
        '  "difficulty": "medium",\n'
        f'  "primary_skill": "{allowed_skills[0]}",\n'
        '  "secondary_skill": null,\n'
        '  "difficulty_level": 3,\n'
        '  "explanation": "brief explanation"\n'
        "}"
    )


def verify_mcq_independently(mcq: GeneratedMCQ, client: OllamaClient) -> bool:
    """
    Second LLM verification pass grounded in retrieved technical references:
    answers without seeing correct_index, rejects ambiguous questions, and
    requires support from retrieved reference text when available.
    """
    snippets = retrieve_reference_snippets(mcq.question_text, top_k=2, client=client)
    ref_block = ""
    if snippets:
        joined = "\n".join(f"- {s['text']}" for s in snippets)
        ref_block = f"\nTrusted Technical References:\n{joined}\n"

    options_block = "\n".join(f"{idx}: {opt}" for idx, opt in enumerate(mcq.options))
    prompt = (
        f"Question: {mcq.question_text}\n\n"
        f"Options:\n{options_block}\n"
        f"{ref_block}\n"
        "1. Choose the single best option index (0, 1, 2, or 3).\n"
        "2. Set is_ambiguous=true if more than one option is defensible or wording is vague.\n"
        "3. Set supported_by_reference=false if the trusted references above contradict the answer.\n"
        'Return JSON: {"selected_index": 0, "is_ambiguous": false, "supported_by_reference": true, "reasoning": "short reason"}'
    )
    try:
        raw = client.generate_json(prompt=prompt, system=MCQ_VERIFY_SYSTEM_PROMPT)
        verified = VerificationResult.model_validate(raw)
        if verified.is_ambiguous:
            logger.info("MCQ rejected as ambiguous by 2nd-pass verifier.")
            return False
        if snippets and not verified.supported_by_reference:
            logger.info("MCQ rejected because it was not supported by retrieved references.")
            return False
        matches = verified.selected_index == mcq.correct_index
        if not matches:
            logger.info(
                "MCQ failed 2nd-pass verification: expected=%s, verifier_picked=%s",
                mcq.correct_index,
                verified.selected_index,
            )
        return matches
    except (OllamaError, ValidationError) as exc:
        logger.warning("MCQ verification call failed: %s", exc)
        return False


def build_resume_chunks(
    projects: list[Any],
    total_count: int,
    chunk_size: int = 3,
    angles: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Split resume-question generation into small, focused per-project chunks with distinct angles."""
    safe_chunk = max(1, int(chunk_size or 3))
    remaining = max(0, int(total_count or 0))
    if not projects or remaining <= 0:
        return []
    chunks: list[dict[str, Any]] = []
    angle_pool = list(angles or [])
    offset = 0
    idx = 0
    while remaining > 0:
        count = min(safe_chunk, remaining)
        proj = projects[idx % len(projects)]
        chunk_angles = (
            [angle_pool[(offset + j) % len(angle_pool)] for j in range(count)]
            if angle_pool
            else None
        )
        chunks.append(
            {
                "projects": [proj],
                "count": count,
                "angles": chunk_angles,
                "chunk_index": idx + 1,
            }
        )
        remaining -= count
        offset += count
        idx += 1
    return chunks


def generate_resume_mcqs(
    parsed_resume: ParsedResume,
    track: str,
    target_count: int = 5,
    client: OllamaClient | None = None,
    is_duplicate_fn: Callable[[str], bool] | None = None,
    db: Session | None = None,
    stats_out: dict | None = None,
    candidate_id: int | None = None,
    budget_seconds: float | None = None,
    on_question_approved: Callable[[GeneratedMCQ], None] | None = None,
) -> list[GeneratedMCQ]:
    """
    Generate up to `target_count` validated, verified, track-guarded, non-duplicate MCQs.
    Uses ONE batched structured-output LLM call for projects, then ONE skills-based retry batch if needed
    (while staying compatible with single-MCQ test mocks), and logs every attempt to `generation_attempts`.
    """
    from app.config import get_settings
    from app.models.mcq import GenerationAttempt
    from app.services.runtime_settings import get_job_model, get_runtime_setting

    t_start = time.perf_counter()
    s_cfg = get_settings()
    budget_sec = max(5.0, float(budget_seconds if budget_seconds is not None else s_cfg.resume_mcq_time_budget_seconds))
    overgen_k = max(target_count, int(getattr(s_cfg, "resume_mcq_overgen_count", 8) or 8))
    gen_temperature = float(getattr(s_cfg, "resume_mcq_temperature", 0.2) or 0.2)
    raw_angles = getattr(s_cfg, "resume_mcq_angles_json", "[]")
    if db is not None:
        try:
            rt_temp = get_runtime_setting(db, "resume_mcq_temperature")
            if rt_temp is not None:
                gen_temperature = float(rt_temp)
            rt_angles = get_runtime_setting(db, "resume_mcq_angles")
            if rt_angles:
                raw_angles = rt_angles
        except Exception:
            pass
    try:
        angles = raw_angles if isinstance(raw_angles, list) else json.loads(str(raw_angles))
    except Exception:
        angles = []
    phase_timings_ms: dict[str, float] = {
        "generation_ms": 0.0,
        "cheap_checks_ms": 0.0,
        "embeddings_ms": 0.0,
        "batched_verification_ms": 0.0,
        "total_ms": 0.0,
    }
    gen_model = get_job_model("question_generation_model", db)
    ver_model = get_job_model("verification_model", db)
    cls_model = get_job_model("track_classification_model", db)
    llm = client or OllamaClient(model=gen_model)
    ver_llm = client or OllamaClient(model=ver_model)
    cls_llm = client or OllamaClient(model=cls_model)
    results: list[GeneratedMCQ] = []
    attempt_counter = 0
    rejected_counts: dict[str, int] = {
        "schema_or_timeout": 0,
        "skill_mapping": 0,
        "missing_detail": 0,
        "ambiguity": 0,
        "guard": 0,
        "duplicate": 0,
        "verification": 0,
    }

    def _record_attempt(
        stage: str,
        duration_ms: float,
        raw_len: int,
        parse_ok: bool,
        accepted: bool,
        rejected_reason: str = "",
    ) -> None:
        nonlocal attempt_counter
        attempt_counter += 1
        if db is None or candidate_id is None:
            return
        try:
            db.add(
                GenerationAttempt(
                    candidate_id=candidate_id,
                    attempt_number=attempt_counter,
                    prompt_strategy=stage[:40],
                    duration_ms=int(round(duration_ms)),
                    raw_output_length=raw_len,
                    raw_output_preview="",
                    parse_ok=parse_ok,
                    accepted=accepted,
                    rejected_reason=rejected_reason[:255],
                )
            )
            db.flush()
        except Exception as exc:
            logger.debug("Could not persist generation attempt log: %s", exc)

    allowed_skills = _get_track_skill_names(db, track)
    scope = get_track_scope_dict(db, track) if db is not None else None
    allowed_topics = list((scope or {}).get("allowed_topics", []))
    forbidden_list = ((scope or {}).get("forbidden_libraries", []) + (scope or {}).get("forbidden_topics", []))[:12]
    forbidden_summary = ", ".join(forbidden_list) if forbidden_list else "off-track frameworks"

    def _proj_rank(proj: ProjectItem) -> int:
        base = _project_relevance_score(proj, track)
        forb = {str(x).strip().lower() for x in ((scope or {}).get("forbidden_libraries", []) + (scope or {}).get("forbidden_topics", [])) if str(x).strip()}
        p_blob = " ".join([proj.name or "", proj.description or "", " ".join(proj.technologies_used or [])]).lower()
        penalty = sum(2 for f in forb if f in p_blob)
        return base - penalty

    projects = sorted(
        parsed_resume.projects or [],
        key=_proj_rank,
        reverse=True,
    )
    matching_projects = [p for p in projects if _proj_rank(p) > 0]
    chosen_projects = matching_projects if matching_projects else projects

    all_resume_terms: list[str] = list(parsed_resume.skills or [])
    for proj in parsed_resume.projects or []:
        all_resume_terms.append(proj.name)
        all_resume_terms.extend(proj.technologies_used or [])
    all_resume_detail_tokens = _extract_detail_tokens(
        " ".join([p.description for p in (parsed_resume.projects or [])]),
        extra_terms=all_resume_terms,
    )

    raw_skills = list(dict.fromkeys(parsed_resume.skills or []))
    track_skills = [
        s for s in raw_skills
        if map_to_track_skill(s, allowed_skills, track, s) is not None
    ]
    skills_to_use = track_skills or allowed_skills[:4]

    def _process_items(raw_items: list[tuple[Any, set[str], float, int]], stage: str) -> None:
        """Order checks cheapest->most expensive; run ONE batched verification on survivors; keep partial results."""
        # Cheap checks (NO LLM when tested_topic maps cleanly): Schema -> Ambiguity -> Detail -> Deterministic Scope
        cheap_survivors: list[tuple[GeneratedMCQ, float, int]] = []
        for raw_item, detail_tokens, item_ms, raw_len in raw_items:
            if len(results) + len(cheap_survivors) >= target_count + 2:
                break
            t_cheap = time.perf_counter()
            try:
                mcq = GeneratedMCQ.model_validate(raw_item)
            except ValidationError as exc:
                phase_timings_ms["cheap_checks_ms"] += (time.perf_counter() - t_cheap) * 1000.0
                rejected_counts["schema_or_timeout"] += 1
                _record_attempt(stage, item_ms, raw_len, False, False, f"schema: {str(exc)[:120]}")
                continue

            ambig_reason = check_mcq_ambiguity(mcq)
            if ambig_reason:
                phase_timings_ms["cheap_checks_ms"] += (time.perf_counter() - t_cheap) * 1000.0
                rejected_counts["ambiguity"] += 1
                _record_attempt(stage, item_ms, raw_len, True, False, f"ambiguity: {ambig_reason}")
                continue

            if not references_resume_detail(mcq.question_text, detail_tokens):
                phase_timings_ms["cheap_checks_ms"] += (time.perf_counter() - t_cheap) * 1000.0
                rejected_counts["missing_detail"] += 1
                _record_attempt(stage, item_ms, raw_len, True, False, "missing_detail")
                continue

            skill_ok, _mapped, rej_cat = tests_track_skill(mcq, allowed_skills, track, db, cls_llm)
            phase_timings_ms["cheap_checks_ms"] += (time.perf_counter() - t_cheap) * 1000.0
            if not skill_ok:
                rejected_counts[rej_cat] += 1
                _record_attempt(stage, item_ms, raw_len, True, False, rej_cat)
                continue

            cheap_survivors.append((mcq, item_ms, raw_len))

        if not cheap_survivors or len(results) >= target_count or (time.perf_counter() - t_start) >= budget_sec:
            return

        # ONE batched embedding duplicate check for all cheap survivors
        t_emb = time.perf_counter()
        gen_thresh = float(getattr(s_cfg, "generated_similarity_threshold", 0.57) or 0.57)
        dedup_obj = getattr(is_duplicate_fn, "__self__", None) if is_duplicate_fn else None
        if dedup_obj is not None and hasattr(dedup_obj, "filter_duplicates_batch"):
            dup_flags = dedup_obj.filter_duplicates_batch(
                [c[0].question_text for c in cheap_survivors],
                threshold_override=gen_thresh,
            )
        elif is_duplicate_fn is not None:
            dup_flags = [bool(is_duplicate_fn(c[0].question_text)) for c in cheap_survivors]
        else:
            dup_flags = [False] * len(cheap_survivors)
        phase_timings_ms["embeddings_ms"] += (time.perf_counter() - t_emb) * 1000.0

        survivors: list[tuple[GeneratedMCQ, float, int]] = []
        for (mcq, item_ms, raw_len), is_dup in zip(cheap_survivors, dup_flags):
            if is_dup:
                rejected_counts["duplicate"] += 1
                _record_attempt(stage, item_ms, raw_len, True, False, "duplicate")
            else:
                survivors.append((mcq, item_ms, raw_len))

        if not survivors or len(results) >= target_count:
            return
        if (time.perf_counter() - t_start) >= budget_sec:
            # Budget expired before verification; keep all already-approved results
            return

        # Cap verifier HTTP timeout to remaining budget so total stays within budget + margin
        remaining_sec = max(5.0, budget_sec - (time.perf_counter() - t_start))
        if hasattr(ver_llm, "timeout"):
            ver_llm.timeout = min(float(getattr(ver_llm, "timeout", 90.0)), remaining_sec + 2.0)

        t_ver = time.perf_counter()
        ver_outcomes = verify_mcqs_batched([s[0] for s in survivors], ver_llm)
        phase_timings_ms["batched_verification_ms"] += (time.perf_counter() - t_ver) * 1000.0

        for (mcq, item_ms, raw_len), passed_ver in zip(survivors, ver_outcomes):
            if len(results) >= target_count:
                break
            if not passed_ver:
                rejected_counts["verification"] += 1
                _record_attempt(stage, item_ms, raw_len, True, False, "verification")
                continue
            results.append(mcq)
            _record_attempt(stage, item_ms, raw_len, True, True, "")
            if on_question_approved is not None:
                on_question_approved(mcq)

    def _run_batched_or_mock_stage(
        batched_prompt: str,
        detail_tokens: set[str],
        stage: str,
        fallback_single_prompts: list[tuple[str, set[str]]],
    ) -> None:
        if len(results) >= target_count or (time.perf_counter() - t_start) >= budget_sec:
            return
        remaining_sec = max(5.0, budget_sec - (time.perf_counter() - t_start))
        if hasattr(llm, "timeout"):
            llm.timeout = min(float(getattr(llm, "timeout", 90.0)), remaining_sec + 2.0)
        t_call = time.perf_counter()
        try:
            payload = _call_llm_json(
                llm,
                prompt=batched_prompt,
                system=MCQ_GEN_SYSTEM_PROMPT,
                response_format=_BATCH_MCQ_SCHEMA,
                temperature=gen_temperature,
            )
        except OllamaError as exc:
            phase_timings_ms["generation_ms"] += (time.perf_counter() - t_call) * 1000.0
            rejected_counts["schema_or_timeout"] += 1
            logger.warning("Batched %s generation failed: %s", stage, exc)
            _record_attempt(stage, (time.perf_counter() - t_call) * 1000.0, 0, False, False, f"ollama_error: {str(exc)[:120]}")
            return

        call_ms = (time.perf_counter() - t_call) * 1000.0
        phase_timings_ms["generation_ms"] += call_ms
        raw_len = len(json.dumps(payload, ensure_ascii=False)) if isinstance(payload, dict) else 0

        if isinstance(payload, dict) and isinstance(payload.get("questions"), list):
            items = payload["questions"]
            per_item_ms = call_ms / max(1, len(items))
            _process_items([(it, detail_tokens, per_item_ms, raw_len) for it in items], stage)
            return

        # Single-item response (e.g., SequenceMockLLM in unit tests)
        _process_items([(payload, detail_tokens, call_ms, raw_len)], stage)
        for single_prompt, single_tokens in fallback_single_prompts[1:]:
            if len(results) >= target_count or (time.perf_counter() - t_start) >= budget_sec:
                break
            t_s = time.perf_counter()
            try:
                single_raw = _call_llm_json(llm, prompt=single_prompt, system=MCQ_GEN_SYSTEM_PROMPT, temperature=0.1)
            except OllamaError as exc:
                phase_timings_ms["generation_ms"] += (time.perf_counter() - t_s) * 1000.0
                rejected_counts["schema_or_timeout"] += 1
                _record_attempt(stage, (time.perf_counter() - t_s) * 1000.0, 0, False, False, f"ollama_error: {str(exc)[:120]}")
                continue
            s_ms = (time.perf_counter() - t_s) * 1000.0
            phase_timings_ms["generation_ms"] += s_ms
            s_len = len(json.dumps(single_raw, ensure_ascii=False)) if isinstance(single_raw, dict) else 0
            _process_items([(single_raw, single_tokens, s_ms, s_len)], stage)

    # Stage 1: Chunked focused per-project structured-output calls (stops early once target_count is met)
    if chosen_projects:
        chunk_size = int(get_runtime_setting(db, "resume_mcq_chunk_size", 2) or 2) if db is not None else 2
        chunks = build_resume_chunks(chosen_projects, total_count=overgen_k, chunk_size=chunk_size, angles=angles)
        for ch in chunks:
            if len(results) >= target_count or (time.perf_counter() - t_start) >= budget_sec:
                break
            c_projs = ch["projects"]
            c_proj = c_projs[0]
            c_count = int(ch["count"])
            c_detail_tokens = all_resume_detail_tokens | _extract_detail_tokens(
                f"{c_proj.name} {c_proj.description}",
                extra_terms=c_proj.technologies_used,
            )
            single_proj_prompts = [
                (
                    _build_project_mcq_prompt(
                        project_name=c_proj.name,
                        description=c_proj.description,
                        tech=c_proj.technologies_used,
                        role=c_proj.candidate_role,
                        track=track,
                        allowed_skills=allowed_skills,
                        forbidden_summary=forbidden_summary,
                    ),
                    c_detail_tokens,
                )
                for _ in range(c_count)
            ]
            batched_proj_prompt = _build_batched_project_mcq_prompt(
                projects=c_projs,
                skills=skills_to_use,
                track=track,
                allowed_skills=allowed_skills,
                allowed_topics=allowed_topics,
                forbidden_summary=forbidden_summary,
                count=c_count,
                angles=ch["angles"],
            )
            _run_batched_or_mock_stage(
                batched_prompt=batched_proj_prompt,
                detail_tokens=c_detail_tokens,
                stage=f"project_chunk_{ch['chunk_index']}",
                fallback_single_prompts=single_proj_prompts,
            )

    # Stage 2: ONE batched skills-based retry if Stage 1 produced fewer than target_count
    if len(results) < target_count and (time.perf_counter() - t_start) < budget_sec:
        remaining = target_count - len(results)
        logger.info(
            "Stage 1 project batch produced %d/%d (requested %d) for track '%s': "
            "schema=%d, skill_mapping=%d, ambiguity=%d, missing_detail=%d, scope=%d, duplicate=%d, verification=%d; "
            "retrying once with skills batch (%d needed).",
            len(results),
            target_count,
            overgen_k,
            track,
            rejected_counts["schema_or_timeout"],
            rejected_counts["skill_mapping"],
            rejected_counts["ambiguity"],
            rejected_counts["missing_detail"],
            rejected_counts["guard"],
            rejected_counts["duplicate"],
            rejected_counts["verification"],
            remaining,
        )
        single_skill_prompts = [
            (
                _build_skill_mcq_prompt(
                    skill=skills_to_use[i % len(skills_to_use)],
                    track=track,
                    allowed_skills=allowed_skills,
                    forbidden_summary=forbidden_summary,
                ),
                all_resume_detail_tokens | _extract_detail_tokens(skills_to_use[i % len(skills_to_use)], extra_terms=[skills_to_use[i % len(skills_to_use)]]),
            )
            for i in range(remaining + 1)
        ]
        detail_terms_list = sorted(all_resume_detail_tokens)[:12]
        batched_skill_prompt = _build_batched_skill_mcq_prompt(
            skills=skills_to_use,
            detail_terms=detail_terms_list,
            track=track,
            allowed_skills=allowed_skills,
            allowed_topics=allowed_topics,
            forbidden_summary=forbidden_summary,
            count=min(remaining + 1, 4),
            angles=angles[overgen_k % len(angles):] + angles[:overgen_k % len(angles)] if angles else None,
        )
        _run_batched_or_mock_stage(
            batched_prompt=batched_skill_prompt,
            detail_tokens=all_resume_detail_tokens | _extract_detail_tokens(" ".join(skills_to_use), extra_terms=skills_to_use),
            stage="skills_batch",
            fallback_single_prompts=single_skill_prompts,
        )

    # Stage 3: Chunked recovery batches within background budget when still short of target_count
    if budget_sec >= 60.0 and len(results) < target_count and (budget_sec - (time.perf_counter() - t_start)) > 15.0:
        r_chunk_size = max(1, min(2, int(get_runtime_setting(db, "resume_mcq_chunk_size", 2) or 2) if db is not None else 2))
        rec_angles = (angles[2:] + angles[:2]) if len(angles) > 2 else angles
        detail_terms_list = sorted(all_resume_detail_tokens)[:12]
        for rec_idx in range(2):
            if len(results) >= target_count or (budget_sec - (time.perf_counter() - t_start)) <= 12.0:
                break
            remaining = target_count - len(results)
            rec_count = min(r_chunk_size, max(2, remaining))
            shift = rec_idx * r_chunk_size
            c_angles = (rec_angles[shift:] + rec_angles[:shift]) if rec_angles else None
            rec_prompt = _build_batched_skill_mcq_prompt(
                skills=skills_to_use,
                detail_terms=detail_terms_list,
                track=track,
                allowed_skills=allowed_skills,
                allowed_topics=allowed_topics,
                forbidden_summary=forbidden_summary,
                count=rec_count,
                angles=c_angles,
            )
            _run_batched_or_mock_stage(
                batched_prompt=rec_prompt,
                detail_tokens=all_resume_detail_tokens | _extract_detail_tokens(" ".join(skills_to_use), extra_terms=skills_to_use),
                stage=f"recovery_chunk_{rec_idx + 1}",
                fallback_single_prompts=[],
            )

    phase_timings_ms["total_ms"] = (time.perf_counter() - t_start) * 1000.0
    rounded_timings = {k: round(v, 1) for k, v in phase_timings_ms.items()}
    logger.info(
        "[TIMING] stage=resume_mcq_generation elapsed_ms=%.1f phases=%s generated=%d/%d",
        rounded_timings["total_ms"],
        rounded_timings,
        len(results),
        target_count,
    )

    if stats_out is not None:
        stats_out.update(
            {
                "requested": target_count,
                "generated": len(results),
                "rejected": rejected_counts,
                "attempts": attempt_counter,
                "phase_timings_ms": rounded_timings,
            }
        )
    return results
