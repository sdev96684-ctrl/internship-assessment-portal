"""Coding problem bank seeding, selection, sample execution, and hidden grading."""

import json
import logging
import random
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import BASE_DIR, get_settings
from app.execution import (
    UnsupportedProblemTypeError,
    get_execution_mode,
    validate_problem_type_for_track,
)
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession
from app.schemas.coding import SampleRunResult
from app.services.sandbox import SandboxRunner, get_sandbox_runner
from app.services.track_guard import check_coding_rules_and_keywords, validate_coding_exam_assembly
from app.services.track_scope_service import get_track_exam_blueprint
from app.tracks import get_track

logger = logging.getLogger(__name__)


def _coding_seed_key(track: str, title: str) -> tuple[str, str]:
    import hashlib, re

    cleaned = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (title or "").lower())).strip()
    return track, hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def seed_coding_bank(db: Session, seed_path: Path | None = None) -> int:
    """Idempotently load curated coding problems from data/seed_coding.json by (track, normalized_title_hash)."""
    path = seed_path or (BASE_DIR / "data" / "seed_coding.json")
    if not path.exists():
        logger.warning("Seed coding file not found at %s", path)
        return 0

    existing_keys = {
        _coding_seed_key(p.track, p.title)
        for p in db.query(CodingProblem).all()
    }

    items = json.loads(path.read_text(encoding="utf-8"))
    if seed_path is None:
        manifest_path = BASE_DIR / "data" / "seed_manifest.json"
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for extra_rel in manifest.get("extra_coding_banks", []):
                    extra_p = BASE_DIR / str(extra_rel)
                    if extra_p.exists():
                        items.extend(json.loads(extra_p.read_text(encoding="utf-8")))
            except Exception as exc:
                logger.warning("Failed reading extra_coding_banks from seed_manifest.json: %s", exc)
    inserted = 0
    skipped = 0
    for item in items:
        validate_problem_type_for_track(item.get("problem_type", "python"), item["track"])
        key = _coding_seed_key(item["track"], item["title"])
        if key in existing_keys:
            skipped += 1
            continue
        existing_keys.add(key)
        guard_res = check_coding_rules_and_keywords(
            db,
            track=item["track"],
            problem_type=item.get("problem_type", "python"),
            category=item.get("category", "coding"),
            concept_tag=item["concept_tag"],
            primary_skill=item.get("primary_skill"),
            title=item["title"],
            statement=item["statement"],
            starter_code=item["starter_code"],
            reference_solution=item.get("reference_solution", ""),
            difficulty_level=int(item.get("difficulty_level", 3)),
            hidden_cases_count=len(item.get("hidden_cases", [])),
        )
        from app.services.skill_service import canonicalize_skill_name

        c_primary = canonicalize_skill_name(item["track"], item.get("primary_skill") or "", db=db, strict=True) if item.get("primary_skill") else None
        c_secondary = canonicalize_skill_name(item["track"], item.get("secondary_skill") or "", db=db, strict=True) if item.get("secondary_skill") else None
        row = CodingProblem(
            track=item["track"],
            category=item.get("category", "coding"),
            problem_type=item.get("problem_type", "python"),
            slot=item.get("slot") or ("sql" if item.get("problem_type") == "sql" else "track_code"),
            language=item.get("language") or ("sqlite_sql" if item.get("problem_type") == "sql" else item.get("problem_type", "python")),
            estimated_minutes=int(item.get("estimated_minutes", 12 if item.get("problem_type") == "sql" else 18)),
            datasets_json=json.dumps(item["datasets"]) if item.get("datasets") is not None else None,
            rubric_json=json.dumps(item["rubric"]) if item.get("rubric") is not None else None,
            concept_tags_json=json.dumps(item["concept_tags"]) if item.get("concept_tags") is not None else None,
            concept_tag=item["concept_tag"],
            difficulty=item.get("difficulty", "medium"),
            primary_skill=c_primary,
            secondary_skill=c_secondary,
            difficulty_level=int(item.get("difficulty_level", 3)),
            title=item["title"],
            statement=item["statement"],
            input_format=item["input_format"],
            output_format=item["output_format"],
            constraints=item["constraints"],
            starter_code=item["starter_code"],
            reference_solution=item.get("reference_solution", ""),
            approach_notes=item.get("approach_notes", ""),
            sample_cases_json=json.dumps(item["sample_cases"]),
            hidden_cases_json=json.dumps(item["hidden_cases"]),
            time_limit_seconds=item.get("time_limit_seconds", 5),
            memory_limit_mb=item.get("memory_limit_mb", 256),
            is_active=guard_res.passed,
            review_status=item.get("review_status", "approved"),
            guard_status="passed" if guard_res.passed else "failed",
            guard_reason="; ".join(guard_res.reasons),
        )
        db.add(row)
        inserted += 1

    if inserted:
        db.commit()
    logger.info("Coding seed complete: inserted=%d, skipped=%d.", inserted, skipped)
    return inserted


def _get_prior_candidate_problem_ids(db: Session, candidate: Candidate) -> set[int]:
    """Collect coding problem IDs previously served to the same email or phone."""
    filters = []
    if candidate.email:
        filters.append(Candidate.email == candidate.email.strip().lower())
    if candidate.phone:
        filters.append(Candidate.phone == candidate.phone.strip())
    if not filters:
        return set()
    other_ids = [
        row[0]
        for row in db.query(Candidate.id)
        .filter(Candidate.id != candidate.id, or_(*filters))
        .all()
    ]
    if not other_ids:
        return set()
    return {
        row[0]
        for row in db.query(CandidateCodingProblem.problem_id)
        .filter(CandidateCodingProblem.candidate_id.in_(other_ids))
        .all()
    }


def assign_coding_problems(
    db: Session,
    candidate: Candidate,
    target_count: int | None = None,
) -> list[CandidateCodingProblem]:
    """
    Assign `target_count` (or track blueprint coding_count, 2..4) coding problems for `candidate.track`.
    Guarantees no repeated problems and no repeated concept_tag within one exam.
    For ai_data_science, enforces >= 1 data_analysis and <= 1 ml_ai problem.
    """
    existing = (
        db.query(CandidateCodingProblem)
        .filter(CandidateCodingProblem.candidate_id == candidate.id)
        .order_by(CandidateCodingProblem.order_index.asc())
        .all()
    )
    if existing:
        return existing

    from app.services.runtime_settings import get_all_runtime_settings
    from app.services.track_scope_service import get_or_freeze_exam_blueprint

    settings = get_settings()
    rt = get_all_runtime_settings(db)
    if target_count is None:
        _, _, target_count, _ = get_or_freeze_exam_blueprint(db, candidate.id, candidate.track or "python")
    c_min = int(rt.get("coding_count_min", 2))
    c_max = int(rt.get("coding_count_max", 4))
    target_count = max(c_min, min(c_max, int(target_count)))

    pool = (
        db.query(CodingProblem)
        .filter(
            CodingProblem.track == candidate.track,
            CodingProblem.is_active.is_(True),
            CodingProblem.guard_status != "failed",
            CodingProblem.review_status == "approved",
        )
        .all()
    )
    if len(pool) < target_count:
        pool = (
            db.query(CodingProblem)
            .filter(
                CodingProblem.track == candidate.track,
                CodingProblem.is_active.is_(True),
                CodingProblem.guard_status != "failed",
            )
            .all()
        )
    track_spec = get_track(candidate.track)
    coding_rules = dict(track_spec.coding_rules or {})
    allow_sql = bool(coding_rules.get("allow_sql", False))
    if candidate.track == "ai_data_science":
        allow_sql = bool(settings.ai_ds_allow_sql_coding)
    if not allow_sql:
        pool = [p for p in pool if p.problem_type != "sql"]
    prior_problem_ids = _get_prior_candidate_problem_ids(db, candidate)

    # Phase 1 (.NET & 2-slot coding): when both a shared active SQL slot pool and a track_code
    # slot pool exist, assign exactly 1 SQL + 1 track_code problem (no repeated concept or prior problem).
    from app.services.runtime_settings import get_runtime_setting

    min_diff = int(get_runtime_setting(db, "coding_min_difficulty", 4) or 4)
    sql_pool = (
        db.query(CodingProblem)
        .filter(
            CodingProblem.slot == "sql",
            CodingProblem.is_active.is_(True),
            CodingProblem.guard_status != "failed",
            CodingProblem.review_status == "approved",
            CodingProblem.difficulty_level >= min_diff,
        )
        .all()
    )
    track_code_pool = (
        db.query(CodingProblem)
        .filter(
            CodingProblem.track == candidate.track,
            CodingProblem.slot == "track_code",
            CodingProblem.problem_type != "sql",
            CodingProblem.is_active.is_(True),
            CodingProblem.guard_status != "failed",
            CodingProblem.review_status == "approved",
            CodingProblem.difficulty_level >= min_diff,
        )
        .all()
    )
    if candidate.track == "salesforce_developer":
        apex_pool = [p for p in track_code_pool if p.problem_type == "apex"]
        if apex_pool:
            track_code_pool = apex_pool
    if sql_pool and track_code_pool:
        def _served_count(pid: int) -> int:
            return db.query(CandidateCodingProblem).filter(CandidateCodingProblem.problem_id == pid).count()

        sql_pool.sort(key=lambda p: (1 if p.id in prior_problem_ids else 0, _served_count(p.id), random.random()))
        chosen_sql = sql_pool[0]
        sql_concepts = {chosen_sql.concept_tag}
        if chosen_sql.concept_tags_json:
            try:
                sql_concepts.update(str(t) for t in json.loads(chosen_sql.concept_tags_json))
            except (TypeError, ValueError):
                pass

        def _overlaps_sql(p: CodingProblem) -> bool:
            if p.concept_tag in sql_concepts:
                return True
            if p.concept_tags_json:
                try:
                    return bool(sql_concepts & {str(t) for t in json.loads(p.concept_tags_json)})
                except (TypeError, ValueError):
                    return False
            return False

        track_code_pool.sort(
            key=lambda p: (
                1 if p.id in prior_problem_ids else 0,
                1 if _overlaps_sql(p) else 0,
                _served_count(p.id),
                random.random(),
            )
        )
        chosen_code = track_code_pool[0]
        assignments = [
            CandidateCodingProblem(
                candidate_id=candidate.id,
                problem_id=chosen_sql.id,
                order_index=1,
                slot="sql",
                submitted_code=chosen_sql.starter_code or "",
            ),
            CandidateCodingProblem(
                candidate_id=candidate.id,
                problem_id=chosen_code.id,
                order_index=2,
                slot="track_code",
                submitted_code=chosen_code.starter_code or "",
            ),
        ]
        db.add_all(assignments)
        db.commit()
        for a in assignments:
            db.refresh(a)
        return assignments

    pool.sort(key=lambda p: (1 if p.id in prior_problem_ids else 0, random.random()))

    selected: list[CodingProblem] = []
    used_concepts: set[str] = set()
    used_skills: set[str] = set()

    def _try_add(prob: CodingProblem, require_unique_skill: bool = True) -> bool:
        if prob.id in {s.id for s in selected}:
            return False
        if prob.concept_tag in used_concepts:
            return False
        skill_key = (prob.primary_skill or "").strip().lower()
        if require_unique_skill and skill_key and skill_key in used_skills:
            return False
        selected.append(prob)
        used_concepts.add(prob.concept_tag)
        if skill_key:
            used_skills.add(skill_key)
        return True

    if coding_rules.get("require_data_handling") and coding_rules.get("require_gen_ai"):
        data_probs = [p for p in pool if p.category == "data_analysis"]
        genai_probs = [p for p in pool if p.category == "gen_ai"]
        ml_probs = [p for p in pool if p.category == "ml_ai"]
        other_probs = [p for p in pool if p.category not in ("data_analysis", "gen_ai", "ml_ai")]

        for p in data_probs:
            if _try_add(p):
                break
        for p in (genai_probs or ml_probs):
            if len(selected) < target_count and _try_add(p):
                break
        for p in ml_probs + data_probs + genai_probs + other_probs:
            if len(selected) >= target_count:
                break
            _try_add(p, require_unique_skill=True)
        for p in ml_probs + data_probs + genai_probs + other_probs:
            if len(selected) >= target_count:
                break
            _try_add(p, require_unique_skill=False)
    elif "sql" in (coding_rules.get("required_types") or []):
        sql_probs = [p for p in pool if p.problem_type == "sql"]
        pandas_probs = [p for p in pool if p.problem_type != "sql" and "pandas" in (p.primary_skill or "").lower()]
        other_probs = [p for p in pool if p.problem_type != "sql" and p not in pandas_probs]

        for p in sql_probs:
            if _try_add(p):
                break
        for p in pandas_probs:
            if len(selected) < target_count and _try_add(p):
                break
        for p in other_probs + pandas_probs + sql_probs:
            if len(selected) >= target_count:
                break
            _try_add(p, require_unique_skill=True)
        for p in pool:
            if len(selected) >= target_count:
                break
            _try_add(p, require_unique_skill=False)
    else:
        for p in pool:
            if len(selected) >= target_count:
                break
            _try_add(p, require_unique_skill=True)
        for p in pool:
            if len(selected) >= target_count:
                break
            _try_add(p, require_unique_skill=False)

    # Order easy -> medium -> medium
    selected.sort(key=lambda p: (p.difficulty_level, p.id))
    guard = validate_coding_exam_assembly(db, track=candidate.track, selected_problems=selected)
    if not guard.passed:
        logger.warning("Coding assembly guard warning for candidate id=%s: %s", candidate.id, guard.reasons)

    assignments: list[CandidateCodingProblem] = []
    for idx, prob in enumerate(selected, start=1):
        row = CandidateCodingProblem(
            candidate_id=candidate.id,
            problem_id=prob.id,
            order_index=idx,
            submitted_code=prob.starter_code,
        )
        db.add(row)
        assignments.append(row)

    db.commit()
    for row in assignments:
        db.refresh(row)
    return assignments


def _normalize_output(text: str) -> str:
    """Normalize line endings, blank lines, and extra whitespace for fair test comparison."""
    lines = [" ".join(line.split()) for line in str(text or "").strip().splitlines() if line.strip()]
    return "\n".join(lines)


def _outputs_match(actual_raw: str, expected_raw: str, tol: float = 1e-3) -> bool:
    """Compare outputs fairly: ignores whitespace/blank-line/case noise and allows float tolerance."""
    actual = _normalize_output(actual_raw)
    expected = _normalize_output(expected_raw)
    if actual == expected or actual.lower() == expected.lower():
        return True
    actual_lines = actual.splitlines()
    expected_lines = expected.splitlines()
    if len(actual_lines) != len(expected_lines):
        return False
    for a_line, e_line in zip(actual_lines, expected_lines):
        if a_line == e_line or a_line.lower() == e_line.lower():
            continue
        a_toks = a_line.replace(",", " ").split()
        e_toks = e_line.replace(",", " ").split()
        if len(a_toks) != len(e_toks):
            return False
        for a_tok, e_tok in zip(a_toks, e_toks):
            if a_tok.lower() == e_tok.lower():
                continue
            try:
                if abs(float(a_tok) - float(e_tok)) > tol:
                    return False
            except ValueError:
                return False
    return True


def run_sample_cases(
    problem: CodingProblem,
    code: str,
    runner: SandboxRunner | None = None,
) -> tuple[str, list[SampleRunResult]]:
    """Run candidate code against visible sample test cases only."""
    try:
        mode = get_execution_mode(problem.problem_type)
    except UnsupportedProblemTypeError as exc:
        logger.error("Blocked sample run for problem id=%s: %s", problem.id, exc)
        return (
            "UNSUPPORTED_TYPE",
            [
                SampleRunResult(
                    case_index=1,
                    passed=False,
                    expected_output="",
                    actual_output="",
                    error="This problem cannot be executed right now. Please contact the administrator.",
                )
            ],
        )

    sandbox = runner or get_sandbox_runner()
    sample_cases = json.loads(problem.sample_cases_json)
    results: list[SampleRunResult] = []
    overall_status = "OK"

    for idx, case in enumerate(sample_cases, start=1):
        if mode == "sql":
            res = sandbox.run_sql(
                sql_query=code,
                setup_sql=case["input"],
                time_limit_seconds=problem.time_limit_seconds,
                memory_limit_mb=problem.memory_limit_mb,
            )
        elif mode == "csharp":
            res = sandbox.run_csharp(
                code=code,
                stdin_data=case["input"],
                time_limit_seconds=problem.time_limit_seconds,
                memory_limit_mb=max(512, int(problem.memory_limit_mb or 512)),
            )
        else:
            res = sandbox.run_python(
                code=code,
                stdin_data=case["input"],
                time_limit_seconds=problem.time_limit_seconds,
                memory_limit_mb=problem.memory_limit_mb,
            )
        if res.status == "SANDBOX_UNAVAILABLE":
            overall_status = "SANDBOX_UNAVAILABLE"
        expected = _normalize_output(case["output"])
        actual = _normalize_output(res.stdout)
        passed = res.status == "OK" and _outputs_match(res.stdout, case["output"])
        results.append(
            SampleRunResult(
                case_index=idx,
                passed=passed,
                expected_output=expected,
                actual_output=actual,
                error=res.stderr,
            )
        )

    return overall_status, results


def _trunc(text: str, limit: int = 300) -> str:
    s = str(text or "")
    return s if len(s) <= limit else s[:limit] + "... [truncated]"


def evaluate_and_save_submission(
    db: Session,
    candidate: Candidate,
    assignment: CandidateCodingProblem,
    problem: CodingProblem,
    code: str,
    runner: SandboxRunner | None = None,
) -> CandidateCodingProblem:
    """
    Execute candidate code against sample and hidden test cases inside the sandbox,
    store server-only scores and detailed per-test breakdown, and update ExamSession.coding_score_percent.
    """
    import time
    from app.services.runtime_settings import get_runtime_setting

    mode = get_execution_mode(problem.problem_type)
    sandbox = runner or get_sandbox_runner()
    sample_cases = json.loads(problem.sample_cases_json or "[]")
    hidden_cases = json.loads(problem.hidden_cases_json or "[]")
    passed = 0
    detailed_results: list[dict] = []

    def _run_one(case: dict, idx: int, visibility: str) -> tuple[bool, dict]:
        t0 = time.perf_counter()
        if mode == "sql":
            res = sandbox.run_sql(
                sql_query=code,
                setup_sql=case["input"],
                time_limit_seconds=problem.time_limit_seconds,
                memory_limit_mb=problem.memory_limit_mb,
            )
        elif mode == "csharp":
            res = sandbox.run_csharp(
                code=code,
                stdin_data=case["input"],
                time_limit_seconds=problem.time_limit_seconds,
                memory_limit_mb=max(512, int(problem.memory_limit_mb or 512)),
            )
        else:
            res = sandbox.run_python(
                code=code,
                stdin_data=case["input"],
                time_limit_seconds=problem.time_limit_seconds,
                memory_limit_mb=problem.memory_limit_mb,
            )
        runtime_ms = max(0, int((time.perf_counter() - t0) * 1000))
        ok_match = res.status == "OK" and _outputs_match(res.stdout, case["output"])
        if ok_match:
            st_label = "pass"
        elif res.timed_out or res.status == "TIMEOUT":
            st_label = "timeout"
        elif res.status != "OK":
            st_label = "error"
        else:
            st_label = "fail"
        return ok_match, {
            "case_number": idx,
            "visibility": visibility,
            "input": _trunc(case.get("input", "")),
            "expected_output": _trunc(_normalize_output(case.get("output", ""))),
            "actual_output": _trunc(_normalize_output(res.stdout)),
            "status": st_label,
            "runtime_ms": runtime_ms,
            "memory_mb": problem.memory_limit_mb,
            "error_message": _trunc(res.stderr, 300),
        }

    test_num = 1
    for case in sample_cases:
        _, row = _run_one(case, test_num, "sample")
        detailed_results.append(row)
        test_num += 1

    for case in hidden_cases:
        ok, row = _run_one(case, test_num, "hidden")
        if ok:
            passed += 1
        detailed_results.append(row)
        test_num += 1

    total = len(hidden_cases)
    score_pct = round((100.0 * passed / total), 2) if total > 0 else 0.0

    policy = str(get_runtime_setting(db, "coding_submission_policy", "last"))
    keep_previous = (
        policy == "best"
        and assignment.is_submitted
        and score_pct < float(assignment.score_percent or 0.0)
    )

    if not keep_previous:
        assignment.submitted_code = code
        assignment.hidden_passed = passed
        assignment.hidden_total = total
        assignment.score_percent = score_pct
        assignment.test_results_json = json.dumps(detailed_results)

    assignment.is_submitted = True
    assignment.last_submitted_at = datetime.now(timezone.utc)
    db.commit()

    # Recompute overall coding percentage using slot weights when slots are present.
    all_assigned = (
        db.query(CandidateCodingProblem)
        .filter(CandidateCodingProblem.candidate_id == candidate.id)
        .all()
    )
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session and all_assigned:
        session.coding_score_percent = compute_slot_weighted_coding_score(db, candidate.id, all_assigned)
        db.commit()

    return assignment


def compute_slot_weighted_coding_score(
    db: Session,
    candidate_id: int,
    assigned: list[CandidateCodingProblem] | None = None,
) -> float:
    """Compute overall coding % respecting coding_slot_sql_weight and coding_slot_track_code_weight."""
    if assigned is None:
        assigned = (
            db.query(CandidateCodingProblem)
            .filter(CandidateCodingProblem.candidate_id == candidate_id)
            .all()
        )
    if not assigned:
        return 0.0
    from app.services.runtime_settings import get_runtime_setting

    has_slots = all(getattr(item, "slot", None) in ("sql", "track_code") for item in assigned)
    if has_slots and len(assigned) == 2:
        w_sql = float(get_runtime_setting(db, "coding_slot_sql_weight", 50) or 50)
        w_code = float(get_runtime_setting(db, "coding_slot_track_code_weight", 50) or 50)
        denom = w_sql + w_code
        if denom > 0:
            total = 0.0
            for item in assigned:
                w = w_sql if item.slot == "sql" else w_code
                total += float(item.score_percent or 0.0) * w
            return round(total / denom, 2)
    avg_pct = sum(float(item.score_percent or 0.0) for item in assigned) / len(assigned)
    return round(avg_pct, 2)
