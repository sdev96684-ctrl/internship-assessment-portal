"""Deterministic skill gap scoring, resume comparison, and AI narrative generation."""

import json
import logging
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models.adaptive import CandidateSkillState
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.skill import SkillTaxonomy
from app.models.skill_report import SkillReport
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.schemas.skill_report import ResumeSignals, SkillNarrativeReport, SkillScoreItem
from app.services.llm_client import OllamaClient, OllamaError
from app.services.skill_service import canonicalize_skill_name, get_track_assessed_skills
from app.tracks import get_resume_skill_aliases

logger = logging.getLogger(__name__)

REPORT_VERSION = "2.0"

BANNED_NARRATIVE_PHRASES = (
    "aptitude skills in their resume",
    "aptitude skills",
    "not demonstrated aptitude",
    "aptitude is not",
)

NARRATIVE_SYSTEM_PROMPT = (
    "You are an engineering hiring advisor writing an HR skill gap summary. "
    "Use ONLY the provided computed numbers and skill names; NEVER calculate or alter any percentage. "
    "NEVER mention Aptitude as a resume skill or blame a candidate for skills marked assessed_in_track=false. "
    "Return ONLY valid JSON matching the requested schema."
)


def _skill_matches(claimed_set: set[str], skill_name: str, track: str = "python") -> bool:
    """Check whether a taxonomy skill (or its track aliases) matches any claimed resume term."""
    sk = skill_name.strip().lower()
    aliases = get_resume_skill_aliases(track).get(skill_name, ())
    candidates = [sk, *(a.lower() for a in aliases)]
    for term in claimed_set:
        t = term.strip().lower()
        if not t:
            continue
        for c in candidates:
            if t == c or t in c or c in t:
                return True
    return False


def compute_candidate_skill_scores(
    db: Session,
    candidate: Candidate,
) -> tuple[list[SkillScoreItem], ResumeSignals]:
    """
    Deterministically compute per-skill weighted percentages, evidence counts,
    classifications, and resume-vs-evidence review signals.
    """
    settings = get_settings()
    track = candidate.track or "python"

    # Load track taxonomy skills so every core skill appears in the report.
    tax_rows = (
        db.query(SkillTaxonomy)
        .filter(SkillTaxonomy.track == track, SkillTaxonomy.is_active.is_(True))
        .all()
    )
    track_skills = [t.skill_name for t in tax_rows]
    assessed_skills = get_track_assessed_skills(db, track)

    # Accumulators: skill -> {mcq_num, mcq_den, mcq_cnt, code_num, code_den, code_cnt}
    acc: dict[str, dict[str, float]] = {
        sk: {"mcq_num": 0.0, "mcq_den": 0.0, "mcq_cnt": 0, "code_num": 0.0, "code_den": 0.0, "code_cnt": 0}
        for sk in track_skills
    }

    def _ensure_bucket(skill: str) -> dict[str, float]:
        canon = canonicalize_skill_name(track, skill, db=db)
        if canon not in acc:
            acc[canon] = {"mcq_num": 0.0, "mcq_den": 0.0, "mcq_cnt": 0, "code_num": 0.0, "code_den": 0.0, "code_cnt": 0}
        return acc[canon]

    # 1. MCQ Evidence (weighted by difficulty_level 1..5)
    mcq_rows = (
        db.query(CandidateMCQ, MCQQuestion)
        .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
        .filter(CandidateMCQ.candidate_id == candidate.id)
        .all()
    )
    for assign, q in mcq_rows:
        weight = float(max(1, min(5, q.difficulty_level)))
        score_val = 100.0 if assign.is_correct else 0.0
        primary = "Aptitude" if assign.section_type == "aptitude" else (q.primary_skill or q.topic)
        b = _ensure_bucket(primary)
        b["mcq_num"] += score_val * weight
        b["mcq_den"] += weight
        b["mcq_cnt"] += 1

        if q.secondary_skill and assign.section_type != "aptitude":
            b2 = _ensure_bucket(q.secondary_skill)
            b2["mcq_num"] += score_val * (weight * 0.5)
            b2["mcq_den"] += weight * 0.5
            b2["mcq_cnt"] += 1

    # 1b. Theory Evidence (topics feed into topic skills)
    theory_rows = (
        db.query(CandidateTheoryAnswer, TheoryQuestion)
        .join(TheoryQuestion, CandidateTheoryAnswer.question_id == TheoryQuestion.id)
        .filter(CandidateTheoryAnswer.candidate_id == candidate.id)
        .all()
    )
    for t_ans, t_q in theory_rows:
        eff_score = t_ans.override_score if t_ans.override_score is not None else t_ans.final_score
        if eff_score is None:
            continue
        t_max = float(t_ans.max_score or 5.0)
        t_pct = (float(eff_score) / t_max) * 100.0 if t_max > 0 else 0.0
        t_skill = t_q.skill or t_q.topic
        bt = _ensure_bucket(t_skill)
        bt["mcq_num"] += t_pct * 2.0
        bt["mcq_den"] += 2.0
        bt["mcq_cnt"] += 1

    # 2. Coding / SQL Evidence (weighted by difficulty_level 1..5)
    coding_rows = (
        db.query(CandidateCodingProblem, CodingProblem)
        .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
        .filter(CandidateCodingProblem.candidate_id == candidate.id)
        .all()
    )
    for assign, prob in coding_rows:
        weight = float(max(1, min(5, prob.difficulty_level)))
        pct = float(assign.score_percent) if assign.is_submitted else 0.0
        primary = prob.primary_skill or prob.concept_tag
        b = _ensure_bucket(primary)
        b["code_num"] += pct * weight
        b["code_den"] += weight
        b["code_cnt"] += max(1, assign.hidden_total)

        if prob.secondary_skill:
            b2 = _ensure_bucket(prob.secondary_skill)
            b2["code_num"] += pct * (weight * 0.5)
            b2["code_den"] += weight * 0.5
            b2["code_cnt"] += 1

    # 3. Weak-topic flags from Phase 7 adaptive engine
    weak_skills = {
        s.skill_name
        for s in db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == candidate.id, CandidateSkillState.is_weak.is_(True))
        .all()
    }

    items: list[SkillScoreItem] = []
    for sk, data in acc.items():
        mcq_cnt = int(data["mcq_cnt"])
        code_cnt = int(data["code_cnt"])
        evidence_count = mcq_cnt + code_cnt
        is_assessed = (sk in assessed_skills) or (sk == "Aptitude") or (evidence_count > 0)

        if not is_assessed and evidence_count == 0:
            items.append(
                SkillScoreItem(
                    skill_name=sk,
                    percentage=None,
                    classification="not_assessed",
                    evidence_count=0,
                    mcq_evidence=0,
                    coding_evidence=0,
                    adaptive_weak_flag=False,
                    assessed_in_track=False,
                    is_difficulty_weighted=False,
                )
            )
            continue

        if evidence_count < settings.skill_min_evidence:
            items.append(
                SkillScoreItem(
                    skill_name=sk,
                    percentage=None,
                    classification="insufficient_evidence",
                    evidence_count=evidence_count,
                    mcq_evidence=mcq_cnt,
                    coding_evidence=code_cnt,
                    adaptive_weak_flag=(sk in weak_skills),
                    assessed_in_track=is_assessed,
                    is_difficulty_weighted=(sk == "Aptitude"),
                )
            )
            continue

        has_mcq = data["mcq_den"] > 0
        has_code = data["code_den"] > 0
        mcq_pct = (data["mcq_num"] / data["mcq_den"]) if has_mcq else 0.0
        code_pct = (data["code_num"] / data["code_den"]) if has_code else 0.0

        if has_mcq and has_code:
            w_m = settings.skill_mcq_weight
            w_c = settings.skill_coding_weight
            combined = ((mcq_pct * w_m) + (code_pct * w_c)) / (w_m + w_c)
        elif has_mcq:
            combined = mcq_pct
        else:
            combined = code_pct

        combined = round(combined, 1)
        if combined >= settings.skill_strong_threshold:
            classification = "strong"
        elif combined >= settings.skill_developing_threshold:
            classification = "developing"
        else:
            classification = "needs_improvement"

        items.append(
            SkillScoreItem(
                skill_name=sk,
                percentage=combined,
                classification=classification,  # type: ignore[arg-type]
                evidence_count=evidence_count,
                mcq_evidence=mcq_cnt,
                coding_evidence=code_cnt,
                adaptive_weak_flag=(sk in weak_skills),
                assessed_in_track=is_assessed,
                is_difficulty_weighted=(sk == "Aptitude"),
            )
        )

    # 4. Resume vs Evidence comparison (exclude Aptitude; separate unassessed skills)
    claimed: set[str] = set()
    if candidate.parsed_resume_json:
        parsed = json.loads(candidate.parsed_resume_json)
        claimed.update(str(s).strip().lower() for s in parsed.get("skills", []) if str(s).strip())

    claimed_not_demo: list[str] = []
    demo_not_claimed: list[str] = []
    listed_not_assessed: list[str] = []
    for item in items:
        if item.skill_name == "Aptitude":
            continue
        is_claimed = _skill_matches(claimed, item.skill_name, track=track)
        if not item.assessed_in_track:
            if is_claimed:
                listed_not_assessed.append(item.skill_name)
            continue
        if is_claimed and item.classification in ("needs_improvement", "insufficient_evidence"):
            claimed_not_demo.append(item.skill_name)
        elif not is_claimed and item.classification == "strong":
            demo_not_claimed.append(item.skill_name)

    return items, ResumeSignals(
        claimed_not_demonstrated=claimed_not_demo,
        demonstrated_not_claimed=demo_not_claimed,
        listed_not_assessed=listed_not_assessed,
    )


def _build_deterministic_fallback_narrative(
    scores: list[SkillScoreItem],
    signals: ResumeSignals,
) -> SkillNarrativeReport:
    """Build a reliable, number-accurate HR narrative without calling an LLM."""
    strengths = [
        f"{s.skill_name} ({s.percentage}% across {s.evidence_count} evidence items)"
        for s in scores
        if s.classification == "strong" and s.percentage is not None
    ]
    weaknesses = [
        f"{s.skill_name} ({s.percentage}% across {s.evidence_count} evidence items)"
        for s in scores
        if s.classification == "needs_improvement" and s.percentage is not None
    ]
    developing = [
        f"{s.skill_name} ({s.percentage}%)"
        for s in scores
        if s.classification == "developing" and s.percentage is not None
    ]

    summary_parts = []
    if strengths:
        summary_parts.append(f"Demonstrated strength in {', '.join(s.skill_name for s in scores if s.classification == 'strong')}.")
    if weaknesses:
        summary_parts.append(f"Needs improvement in {', '.join(s.skill_name for s in scores if s.classification == 'needs_improvement')}.")
    if developing:
        summary_parts.append(f"Developing proficiency in {', '.join(developing)}.")
    if not summary_parts:
        summary_parts.append("Insufficient evidence across measured skills; review individual responses before deciding.")

    focus = [s.skill_name for s in scores if s.assessed_in_track and s.classification in ("needs_improvement", "developing")][:3]
    q_targets = list(dict.fromkeys(focus + signals.listed_not_assessed))[:3]
    questions = [
        f"Walk through a real debugging or design challenge you solved using {sk}."
        for sk in q_targets
    ]
    notes: list[str] = []
    if signals.listed_not_assessed:
        notes.append(
            f"Listed on resume, not assessed in this exam: {', '.join(signals.listed_not_assessed)}."
        )
    if signals.claimed_not_demonstrated:
        notes.append(
            f"Listed on resume, assessed: below expected: {', '.join(signals.claimed_not_demonstrated)}. Probe in interview."
        )
    if signals.demonstrated_not_claimed:
        notes.append(
            f"Strong in exam, not listed on resume: {', '.join(signals.demonstrated_not_claimed)}."
        )

    return SkillNarrativeReport(
        summary=" ".join(summary_parts),
        strengths=strengths,
        weaknesses=weaknesses,
        recommended_focus_areas=focus,
        suggested_interview_questions=questions,
        resume_versus_evidence_notes=notes,
    )


def _validate_narrative(
    report: SkillNarrativeReport,
    scores: list[SkillScoreItem],
) -> bool:
    """Reject LLM narratives that use banned Aptitude phrases or invent unknown skills."""
    full_blob = " ".join(
        [
            report.summary,
            *report.strengths,
            *report.weaknesses,
            *report.recommended_focus_areas,
            *report.suggested_interview_questions,
            *report.resume_versus_evidence_notes,
        ]
    ).lower()
    if any(phrase in full_blob for phrase in BANNED_NARRATIVE_PHRASES):
        return False
    valid_names = {s.skill_name.lower() for s in scores}
    for entry in report.recommended_focus_areas:
        if entry.strip().lower() not in valid_names:
            return False
    return True


def generate_narrative_with_llm(
    scores: list[SkillScoreItem],
    signals: ResumeSignals,
    track: str,
    client: OllamaClient | None = None,
) -> tuple[SkillNarrativeReport, str]:
    """
    Ask Ollama to write an HR-readable narrative from the pre-computed numbers.
    Falls back to a deterministic template if Ollama is unavailable, returns invalid JSON,
    or fails post-validation.
    """
    settings = get_settings()
    llm = client or OllamaClient()

    scores_payload = [s.model_dump() for s in scores]
    prompt = (
        f"Internship Track: {track}\n"
        f"Computed Skill Scores (DO NOT ALTER NUMBERS; ignore assessed_in_track=false for weaknesses): {json.dumps(scores_payload)}\n"
        f"Resume vs Evidence Signals (Aptitude is excluded): {signals.model_dump_json()}\n\n"
        "Rules: Use ONLY skill_name values from Computed Skill Scores. "
        "NEVER say the candidate lacks aptitude in their resume. "
        "Write interview questions ONLY for weak assessed skills or listed_not_assessed skills.\n"
        "Write an objective HR summary JSON:\n"
        "{\n"
        '  "summary": "2-3 sentence summary citing exact percentages",\n'
        '  "strengths": ["string"],\n'
        '  "weaknesses": ["string"],\n'
        '  "recommended_focus_areas": ["string"],\n'
        '  "suggested_interview_questions": ["string"],\n'
        '  "resume_versus_evidence_notes": ["string"]\n'
        "}"
    )

    try:
        raw = llm.generate_json(prompt=prompt, system=NARRATIVE_SYSTEM_PROMPT)
        validated = SkillNarrativeReport.model_validate(raw)
        if not _validate_narrative(validated, scores):
            logger.warning("Skill narrative failed post-validation; using deterministic fallback.")
            return _build_deterministic_fallback_narrative(scores, signals), "deterministic-template"
        return validated, settings.ollama_model
    except (OllamaError, ValidationError) as exc:
        logger.warning("Skill narrative LLM failed (%s); using deterministic fallback.", exc)
        return _build_deterministic_fallback_narrative(scores, signals), "deterministic-template"


def generate_and_store_skill_report(
    db: Session,
    candidate: Candidate,
    client: OllamaClient | None = None,
) -> SkillReport:
    """Compute skill scores deterministically, generate narrative, and persist SkillReport."""
    scores, signals = compute_candidate_skill_scores(db, candidate)
    narrative, model_name = generate_narrative_with_llm(
        scores=scores,
        signals=signals,
        track=candidate.track or "python",
        client=client,
    )

    existing = db.query(SkillReport).filter(SkillReport.candidate_id == candidate.id).first()
    scores_json = json.dumps([s.model_dump() for s in scores])
    signals_json = signals.model_dump_json()
    narrative_json = narrative.model_dump_json()

    if existing:
        existing.track = candidate.track or "python"
        existing.skill_scores_json = scores_json
        existing.resume_signals_json = signals_json
        existing.narrative_json = narrative_json
        existing.report_version = REPORT_VERSION
        existing.model_name = model_name
        report = existing
    else:
        report = SkillReport(
            candidate_id=candidate.id,
            track=candidate.track or "python",
            skill_scores_json=scores_json,
            resume_signals_json=signals_json,
            narrative_json=narrative_json,
            report_version=REPORT_VERSION,
            model_name=model_name,
        )
        db.add(report)

    db.commit()
    db.refresh(report)
    logger.info("Stored SkillReport v%s for candidate id=%s (model=%s)", REPORT_VERSION, candidate.id, model_name)
    return report


def generate_skill_report_background(candidate_id: int) -> None:
    """Background job entrypoint for generating a candidate's SkillReport after submission."""
    db = SessionLocal()
    try:
        candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
        if not candidate:
            return
        generate_and_store_skill_report(db, candidate)
    finally:
        db.close()


def regenerate_stale_skill_reports(db: Session | None = None) -> int:
    """Regenerate stored SkillReports whose report_version != REPORT_VERSION."""
    own_db = db is None
    session = db or SessionLocal()
    updated = 0
    try:
        stale_reports = session.query(SkillReport).filter(SkillReport.report_version != REPORT_VERSION).all()
        for rep in stale_reports:
            cand = session.query(Candidate).filter(Candidate.id == rep.candidate_id).first()
            if not cand:
                continue
            generate_and_store_skill_report(session, cand)
            updated += 1
        return updated
    finally:
        if own_db:
            session.close()


def compute_cohort_skill_averages(db: Session) -> dict[str, list[dict[str, Any]]]:
    """Aggregate average measured skill percentages per track across all completed SkillReports."""
    reports = db.query(SkillReport).all()
    buckets: dict[str, dict[str, list[float]]] = {}
    for rep in reports:
        scores = json.loads(rep.skill_scores_json)
        for item in scores:
            pct = item.get("percentage")
            if pct is not None:
                buckets.setdefault(rep.track, {}).setdefault(item["skill_name"], []).append(float(pct))

    summary: dict[str, list[dict[str, Any]]] = {}
    for track, skills_map in buckets.items():
        summary[track] = [
            {
                "skill_name": sk,
                "avg_percentage": round(sum(vals) / len(vals), 1),
                "sample_count": len(vals),
            }
            for sk, vals in sorted(skills_map.items())
        ]
    return summary
