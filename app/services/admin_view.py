"""Single source of truth View Models for Admin candidate list, CSV export, and detail page.

All score percentages, weighted totals, reconciliation checks, duration/timestamp
formatting, and human-readable labels are computed once here so templates contain
no arithmetic and numbers match identically across every admin surface.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.labels import (
    ADMIN_STATUS_LABELS,
    EXAM_MODE_LABELS,
    EXAM_STATUS_LABELS,
    GENERATION_STATUS_LABELS,
    RESUME_STATUS_LABELS,
    THEORY_GRADING_STATUS_LABELS,
    format_duration_seconds,
    format_timestamp,
    get_track_label,
    humanize_enum,
)
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ
from app.sections import get_section, is_valid_section, list_sections
from app.services.runtime_settings import get_runtime_setting
from app.services.section_service import compute_weighted_total

logger = logging.getLogger(__name__)


class CandidateListRowView(BaseModel):
    """Canonical row model shared by the admin candidate list and CSV export."""

    id: int
    full_name: str
    email: str
    track: str
    track_label: str
    college: str
    graduation_year: int
    exam_status: str
    exam_status_label: str
    admin_status: str
    admin_status_label: str
    legal_hold: bool
    mcq_score: int
    mcq_total: int
    mcq_pct: float
    aptitude_score: int
    aptitude_total: int
    aptitude_pct: float
    theory_score: float
    theory_max: float
    theory_pct: float
    theory_provisional: bool
    coding_pct: float
    weighted_total: float
    integrity_level: str
    integrity_tone: str = "neutral"
    integrity_count: int
    integrity_score: float
    admin_status_tone: str = "neutral"
    needs_hr_review: bool = False
    section_dots: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    created_at_display: str = ""
    completed_at: datetime | None = None
    completed_at_display: str = "Not completed"


class TimeTakenView(BaseModel):
    """Formatted durations for all 4 exam sections plus total."""

    aptitude: str = "Not recorded"
    theory: str = "Not recorded"
    mcq: str = "Not recorded"
    coding: str = "Not recorded"
    total: str = "Not recorded"


class WeightedSectionRow(BaseModel):
    """One row of the weighted total contribution breakdown table."""

    section_key: str
    section_label: str
    pct: float
    weight: float
    contribution: float


class ScoreCardView(BaseModel):
    """Pre-computed score breakdown and reconciliation for Admin Candidate Detail."""

    has_session: bool = False
    resume_ai_count: int = 0
    resume_ai_correct: int = 0
    resume_ai_pct: float | None = None
    resume_fallback_count: int = 0
    resume_fallback_correct: int = 0
    resume_fallback_pct: float | None = None
    standard_bank_count: int = 0
    standard_bank_correct: int = 0
    standard_bank_pct: float | None = None

    mcq_total_score: int = 0
    mcq_total_questions: int = 0
    mcq_pct: float = 0.0
    mcq_weighted_score: float = 0.0
    mcq_weighted_max: float = 0.0

    aptitude_score: int = 0
    aptitude_total: int = 0
    aptitude_pct: float = 0.0

    theory_score: float = 0.0
    theory_max: float = 0.0
    theory_pct: float = 0.0
    theory_provisional: bool = True
    theory_grading_status_raw: str = "pending"
    theory_grading_status_label: str = "Grading pending"

    coding_pct: float = 0.0
    weighted_total: float = 0.0
    formula: str = "0.0"
    weighted_breakdown: list[WeightedSectionRow] = Field(default_factory=list)
    reconciliation_ok: bool = True
    reconciliation_warning: str | None = None

    generation_notice_level: Literal["none", "amber", "red"] = "none"
    generation_notice_text: str | None = None


class ResumeConfidenceView(BaseModel):
    """Pre-computed integer confidence percentages."""

    overall_pct: int = 0
    skills_pct: int = 0
    projects_pct: int = 0
    education_pct: int = 0
    used_ocr: bool = False


class GenerationDiagnosticsView(BaseModel):
    """Technical diagnostics isolated to the collapsed diagnostics block."""

    has_report: bool = False
    status_raw: str = ""
    status_label: str = "Not started"
    reason: str = ""
    started_display: str = "Not recorded"
    started_utc: str = ""
    finished_display: str = "Not recorded"
    finished_utc: str = ""
    duration_display: str = "Not recorded"
    requested: int = 0
    accepted: int = 0
    fallback: int = 0
    opened_before_finished: bool = False
    rejected_reasons: dict[str, int] = Field(default_factory=dict)
    phase_timings_ms: dict[str, float] = Field(default_factory=dict)
    job_models: dict[str, str] = Field(default_factory=dict)
    ollama_reachable: bool = False


class CandidateDetailView(BaseModel):
    """Single view model consumed by admin/candidate_detail.html."""

    track_label: str
    admin_status_label: str
    exam_status_label: str
    resume_status_label: str
    exam_mode_label: str
    time_taken: TimeTakenView
    scores: ScoreCardView
    resume_confidence: ResumeConfidenceView | None = None
    diagnostics: GenerationDiagnosticsView
    notices: list[dict[str, str]] = Field(default_factory=list)
    invariant_violations: list[str] = Field(default_factory=list)


def _pair_seconds(started: datetime | None, submitted: datetime | None) -> float | None:
    if not started or not submitted:
        return None
    return max(0.0, (submitted - started).total_seconds())


def _tone_for_admin_status(status: str) -> str:
    return {
        "SHORTLISTED": "success",
        "REJECTED": "danger",
        "ON_HOLD": "warning",
    }.get(status, "neutral")


def _tone_for_integrity(level: str) -> str:
    if level == "High Review Needed":
        return "danger"
    if level == "Moderate":
        return "warning"
    if level == "Low":
        return "success"
    return "neutral"


def _build_section_dots(sec_scores: dict[str, Any], sess: ExamSession | None) -> list[dict[str, Any]]:
    """Build per-section status dots from the section registry (no hard-coded keys)."""
    dots: list[dict[str, Any]] = []
    for spec in list_sections():
        if not spec.in_weighted_total:
            continue
        pct_key = f"{spec.key}_pct"
        pct_val = sec_scores.get(pct_key)
        pct = float(pct_val) if pct_val is not None else 0.0
        has_data = sess is not None and (pct > 0 or (spec.key == "theory" and float(sec_scores.get("theory_max", 0)) > 0))
        if not has_data:
            tone = "neutral"
        elif pct >= 70.0:
            tone = "success"
        elif pct >= 45.0:
            tone = "warning"
        else:
            tone = "danger"
        dots.append(
            {
                "key": spec.key,
                "label": spec.label,
                "short": spec.label[:3],
                "pct": pct,
                "tone": tone,
            }
        )
    return dots


def build_candidate_list_row_view(
    db: Session,
    cand: Candidate,
    sess: ExamSession | None,
    *,
    integrity_level: str,
    integrity_count: int,
    integrity_score: float,
    theory_needs_review: bool = False,
    display_tz: str | None = None,
    weights: dict[str, float] | None = None,
) -> CandidateListRowView:
    """Build canonical candidate row using compute_weighted_total as the single source of truth."""
    if display_tz is None:
        settings = get_settings()
        display_tz = str(get_runtime_setting(db, "display_timezone", settings.display_timezone) or settings.display_timezone)
    sec_scores = compute_weighted_total(db, sess, weights=weights)
    mcq_score = int(sess.mcq_total_score) if sess else 0
    mcq_total = int(sess.mcq_total_questions) if sess else 0
    completed_at = (
        sess.coding_submitted_at
        or sess.mcq_submitted_at
        or sess.theory_submitted_at
        or sess.aptitude_submitted_at
    ) if sess else None
    created_fmt = format_timestamp(cand.created_at, display_tz=display_tz)
    completed_fmt = format_timestamp(completed_at, display_tz=display_tz) if completed_at else ("Not completed", "")
    needs_review = bool(
        sec_scores["theory_provisional"]
        or theory_needs_review
        or integrity_level == "High Review Needed"
    )
    return CandidateListRowView(
        id=cand.id,
        full_name=cand.full_name,
        email=cand.email,
        track=cand.track or "-",
        track_label=get_track_label(cand.track),
        college=cand.college,
        graduation_year=cand.graduation_year,
        exam_status=cand.exam_status,
        exam_status_label=humanize_enum(EXAM_STATUS_LABELS, cand.exam_status, kind="exam_status"),
        admin_status=cand.admin_status,
        admin_status_label=humanize_enum(ADMIN_STATUS_LABELS, cand.admin_status, kind="admin_status"),
        admin_status_tone=_tone_for_admin_status(cand.admin_status),
        legal_hold=bool(cand.legal_hold),
        mcq_score=mcq_score,
        mcq_total=mcq_total,
        mcq_pct=float(sec_scores["technical_mcq_pct"]),
        aptitude_score=int(sec_scores["aptitude_score"]),
        aptitude_total=int(sec_scores["aptitude_total"]),
        aptitude_pct=float(sec_scores["aptitude_pct"]),
        theory_score=float(sec_scores["theory_score"]),
        theory_max=float(sec_scores["theory_max"]),
        theory_pct=float(sec_scores["theory_pct"]),
        theory_provisional=bool(sec_scores["theory_provisional"]),
        coding_pct=float(sec_scores["coding_pct"]),
        weighted_total=float(sec_scores["weighted_total"]),
        integrity_level=integrity_level,
        integrity_tone=_tone_for_integrity(integrity_level),
        integrity_count=integrity_count,
        integrity_score=integrity_score,
        needs_hr_review=needs_review,
        section_dots=_build_section_dots(sec_scores, sess),
        created_at=cand.created_at,
        created_at_display=created_fmt[0],
        completed_at=completed_at,
        completed_at_display=completed_fmt[0],
    )


def build_candidate_detail_view(
    db: Session,
    candidate: Candidate,
    session: ExamSession | None,
    *,
    mcq_rows: list[tuple[CandidateMCQ, Any]],
    mcq_gen_report: dict[str, Any] | None,
    resume_confidence_raw: dict[str, Any] | None,
    job_models: dict[str, str],
    ollama_reachable: bool,
) -> CandidateDetailView:
    """Build the complete CandidateDetailView once on the server."""
    settings = get_settings()
    display_tz = str(get_runtime_setting(db, "display_timezone", settings.display_timezone) or settings.display_timezone)
    sec_scores = compute_weighted_total(db, session)

    # Durations
    apt_sec = _pair_seconds(session.aptitude_started_at, session.aptitude_submitted_at) if session else None
    th_sec = _pair_seconds(session.theory_started_at, session.theory_submitted_at) if session else None
    mcq_sec = _pair_seconds(session.mcq_started_at, session.mcq_submitted_at) if session else None
    cod_sec = _pair_seconds(session.coding_started_at, session.coding_submitted_at) if session else None
    known_secs = [s for s in (apt_sec, th_sec, mcq_sec, cod_sec) if s is not None]
    total_sec = sum(known_secs) if known_secs else None

    time_taken = TimeTakenView(
        aptitude=format_duration_seconds(apt_sec),
        theory=format_duration_seconds(th_sec),
        mcq=format_duration_seconds(mcq_sec),
        coding=format_duration_seconds(cod_sec),
        total=format_duration_seconds(total_sec),
    )

    # Source breakdown for Technical MCQ (honest separation of AI vs fallback vs standard bank)
    ai_total = ai_right = fb_total = fb_right = bk_total = bk_right = 0
    for assign, _q in mcq_rows:
        st = assign.source_type
        if st in ("resume", "resume_generated"):
            ai_total += 1
            if assign.is_correct:
                ai_right += 1
        elif st in ("resume_fallback", "resume_linked_bank"):
            fb_total += 1
            if assign.is_correct:
                fb_right += 1
        else:
            bk_total += 1
            if assign.is_correct:
                bk_right += 1

    # Weighted breakdown & reconciliation check
    weights: dict[str, float] = sec_scores["weights"]
    w_sum = sum(weights.values()) or 100.0
    pct_by_key = {
        "aptitude": float(sec_scores["aptitude_pct"]),
        "theory": float(sec_scores["theory_pct"]),
        "technical_mcq": float(sec_scores["technical_mcq_pct"]),
        "coding": float(sec_scores["coding_pct"]),
    }
    breakdown: list[WeightedSectionRow] = []
    for k, w in weights.items():
        pct = pct_by_key.get(k, 0.0)
        label = get_section(k).label if is_valid_section(k) else k.replace("_", " ").title()
        contrib = round((pct * float(w)) / w_sum, 2)
        breakdown.append(
            WeightedSectionRow(
                section_key=k,
                section_label=label,
                pct=pct,
                weight=float(w),
                contribution=contrib,
            )
        )
    parts_sum = sum(r.contribution for r in breakdown)
    w_total = float(sec_scores["weighted_total"])
    reconciled = abs(parts_sum - w_total) <= 0.1
    rec_warn = None
    if not reconciled:
        rec_warn = f"Weighted total reconciliation mismatch: parts sum to {parts_sum:.2f}% vs total {w_total:.1f}%."
        logger.warning("Candidate id=%s: %s", candidate.id, rec_warn)

    # Generation notice (amber for fallback, red only for real failure)
    notice_level: Literal["none", "amber", "red"] = "none"
    notice_text: str | None = None
    rep = mcq_gen_report or {}
    rep_status = str(rep.get("status", ""))
    if rep_status == "FAILED":
        notice_level = "red"
        notice_text = f"Resume question generation failed: {rep.get('reason') or 'unknown error'}. Bank questions were used instead."
    elif session is not None and ai_total == 0 and fb_total > 0:
        notice_level = "amber"
        notice_text = f"No resume-specific questions could be generated; {fb_total} related bank questions were used instead."

    scores = ScoreCardView(
        has_session=session is not None,
        resume_ai_count=ai_total,
        resume_ai_correct=ai_right,
        resume_ai_pct=round((ai_right / ai_total) * 100.0, 1) if ai_total > 0 else None,
        resume_fallback_count=fb_total,
        resume_fallback_correct=fb_right,
        resume_fallback_pct=round((fb_right / fb_total) * 100.0, 1) if fb_total > 0 else None,
        standard_bank_count=bk_total,
        standard_bank_correct=bk_right,
        standard_bank_pct=round((bk_right / bk_total) * 100.0, 1) if bk_total > 0 else None,
        mcq_total_score=int(session.mcq_total_score or 0) if session else 0,
        mcq_total_questions=int(session.mcq_total_questions or 0) if session else 0,
        mcq_pct=float(sec_scores["technical_mcq_pct"]),
        mcq_weighted_score=float(session.mcq_weighted_score or 0) if session else 0.0,
        mcq_weighted_max=float(session.mcq_weighted_max or 0) if session else 0.0,
        aptitude_score=int(sec_scores["aptitude_score"]),
        aptitude_total=int(sec_scores["aptitude_total"]),
        aptitude_pct=float(sec_scores["aptitude_pct"]),
        theory_score=float(sec_scores["theory_score"]),
        theory_max=float(sec_scores["theory_max"]),
        theory_pct=float(sec_scores["theory_pct"]),
        theory_provisional=bool(sec_scores["theory_provisional"]),
        theory_grading_status_raw=str(sec_scores["theory_grading_status"]),
        theory_grading_status_label=humanize_enum(
            THEORY_GRADING_STATUS_LABELS, str(sec_scores["theory_grading_status"]), kind="theory_grading_status"
        ),
        coding_pct=float(sec_scores["coding_pct"]),
        weighted_total=w_total,
        formula=str(sec_scores["formula"]),
        weighted_breakdown=breakdown,
        reconciliation_ok=reconciled,
        reconciliation_warning=rec_warn,
        generation_notice_level=notice_level,
        generation_notice_text=notice_text,
    )

    rc_view = None
    if resume_confidence_raw:
        rc_view = ResumeConfidenceView(
            overall_pct=int(round(float(resume_confidence_raw.get("overall", 0)) * 100)),
            skills_pct=int(round(float(resume_confidence_raw.get("skills", 0)) * 100)),
            projects_pct=int(round(float(resume_confidence_raw.get("projects", 0)) * 100)),
            education_pct=int(round(float(resume_confidence_raw.get("education", 0)) * 100)),
            used_ocr=bool(resume_confidence_raw.get("used_ocr")),
        )

    st_disp, st_utc = format_timestamp(rep.get("started_at"), display_tz)
    fn_disp, fn_utc = format_timestamp(rep.get("finished_at"), display_tz)
    dur_ms = rep.get("duration_ms")
    dur_disp = format_duration_seconds(float(dur_ms) / 1000.0) if dur_ms is not None and dur_ms > 0 else "Not recorded"
    diagnostics = GenerationDiagnosticsView(
        has_report=bool(mcq_gen_report),
        status_raw=rep_status,
        status_label=humanize_enum(GENERATION_STATUS_LABELS, rep_status, kind="generation_status") if rep_status else "Not started",
        reason=str(rep.get("reason", "")),
        started_display=st_disp,
        started_utc=st_utc,
        finished_display=fn_disp,
        finished_utc=fn_utc,
        duration_display=dur_disp,
        requested=int(rep.get("requested", 0) or 0),
        accepted=int(rep.get("generated", 0) or 0),
        fallback=int(rep.get("fallback", 0) or 0),
        opened_before_finished=bool(rep.get("opened_before_generation_finished")),
        rejected_reasons={str(k): int(v) for k, v in (rep.get("rejected") or {}).items()},
        phase_timings_ms={str(k): float(v) for k, v in (rep.get("phase_timings_ms") or {}).items()},
        job_models=job_models,
        ollama_reachable=ollama_reachable,
    )

    notices: list[dict[str, str]] = []
    if notice_text:
        notices.append({"level": notice_level, "text": notice_text})
    if scores.theory_provisional and scores.has_session:
        notices.append({"level": "amber", "text": f"Theory score is provisional ({scores.theory_grading_status_label.lower()})."})
    if not reconciled and rec_warn:
        notices.append({"level": "red", "text": rec_warn})

    invariant_violations: list[str] = []
    if session and getattr(session, "invariant_violations_json", None):
        try:
            parsed_inv = json.loads(session.invariant_violations_json)
            if isinstance(parsed_inv, list):
                invariant_violations = [str(v) for v in parsed_inv if v]
        except (TypeError, ValueError):
            invariant_violations = []

    return CandidateDetailView(
        track_label=get_track_label(candidate.track),
        admin_status_label=humanize_enum(ADMIN_STATUS_LABELS, candidate.admin_status, kind="admin_status"),
        exam_status_label=humanize_enum(EXAM_STATUS_LABELS, candidate.exam_status, kind="exam_status"),
        resume_status_label=humanize_enum(RESUME_STATUS_LABELS, candidate.resume_status, kind="resume_status"),
        exam_mode_label=humanize_enum(EXAM_MODE_LABELS, session.exam_mode if session else None, kind="exam_mode"),
        time_taken=time_taken,
        scores=scores,
        resume_confidence=rc_view,
        diagnostics=diagnostics,
        notices=notices[:3],
        invariant_violations=invariant_violations,
    )


def format_sql_pretty(sql: str | None) -> str:
    """Format single-line SQL queries onto clean indented lines for HR readability."""
    raw = str(sql or "").strip()
    if not raw:
        return ""
    if raw.count("\n") >= 2:
        return raw
    import re

    text = re.sub(r"\s+", " ", raw)
    keywords = (
        r"\bWITH\s+RECURSIVE\b",
        r"\bWITH\b",
        r"\bSELECT\s+DISTINCT\b",
        r"\bSELECT\b",
        r"\bFROM\b",
        r"\bLEFT\s+OUTER\s+JOIN\b",
        r"\bRIGHT\s+OUTER\s+JOIN\b",
        r"\bFULL\s+OUTER\s+JOIN\b",
        r"\bLEFT\s+JOIN\b",
        r"\bRIGHT\s+JOIN\b",
        r"\bINNER\s+JOIN\b",
        r"\bCROSS\s+JOIN\b",
        r"\bJOIN\b",
        r"\bWHERE\b",
        r"\bGROUP\s+BY\b",
        r"\bHAVING\b",
        r"\bORDER\s+BY\b",
        r"\bLIMIT\b",
        r"\bUNION\s+ALL\b",
        r"\bUNION\b",
    )
    pattern = re.compile(r"\s+(" + "|".join(k.replace(r"\b", "") for k in keywords) + r")\b", re.IGNORECASE)
    formatted = pattern.sub(lambda m: "\n" + m.group(1).upper(), text)
    # Break top-level SELECT commas onto indented lines (respecting parentheses)
    out_lines: list[str] = []
    for line in formatted.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("SELECT "):
            head, rest = stripped.split(" ", 1)
            cols: list[str] = []
            buf: list[str] = []
            depth = 0
            for ch in rest:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth = max(0, depth - 1)
                elif ch == "," and depth == 0:
                    cols.append("".join(buf).strip())
                    buf = []
                    continue
                buf.append(ch)
            if buf:
                cols.append("".join(buf).strip())
            if len(cols) > 1:
                out_lines.append(head.upper())
                for idx, col in enumerate(cols):
                    suffix = "," if idx < len(cols) - 1 else ""
                    out_lines.append(f"    {col}{suffix}")
                continue
        out_lines.append(stripped)
    return "\n".join(out_lines)


def build_candidate_hr_summary(
    detail_view: CandidateDetailView,
    integrity: dict[str, Any] | None,
    skill_report: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a comprehensive, deterministic HR summary across scores, skills, and integrity."""
    sc = detail_view.scores
    wt = float(sc.weighted_total or 0.0)
    integ = integrity or {}
    integ_level = str(integ.get("level") or "Low")
    integ_events = int(integ.get("total_events", 0) or 0)
    focus_lost = float(integ.get("total_focus_lost_sec", 0) or 0.0)
    late_attempts = int(integ.get("late_attempt_count", 0) or 0)

    # Accurate skill buckets (never calls 96% "developing"!)
    strong: list[str] = []
    moderate: list[str] = []
    developing: list[str] = []
    for sk in (skill_report.get("scores", []) if isinstance(skill_report, dict) else []):
        if not sk.get("assessed", True) or sk.get("percentage") is None:
            continue
        pct = float(sk["percentage"])
        lbl = f"{sk.get('skill_name', 'Skill')} ({pct:.1f}%)"
        if pct >= 75.0:
            strong.append(lbl)
        elif pct >= 50.0:
            moderate.append(lbl)
        else:
            developing.append(lbl)

    # Section-by-section narrative
    sec_parts = [f"{wr.section_label}: {wr.pct}% (contributes {wr.contribution}%)" for wr in sc.weighted_breakdown]

    # Deterministic, transparent recommendation (advisory — HR makes the final call)
    reasons: list[str] = []
    if sc.theory_provisional:
        reasons.append(f"Theory score is still provisional ({sc.theory_grading_status_label.lower()}); confirm final grades before finalizing.")
    if integ_level == "High Review Needed":
        reasons.append(f"Integrity review is flagged ({integ_events} signals, {focus_lost:.1f}s focus lost) — manually review the Integrity tab before moving forward.")
    elif integ_events > 0:
        reasons.append(f"Minor integrity activity recorded ({integ_events} signal(s), {focus_lost:.1f}s focus lost) — within normal reviewable bounds.")
    else:
        reasons.append("No integrity signals were recorded during the exam.")
    if late_attempts > 0:
        reasons.append(f"{late_attempts} late write attempt(s) were rejected after a section timer ended.")

    if wt >= 70.0 and integ_level != "High Review Needed" and not sc.theory_provisional:
        rec = "Shortlist"
        tone = "success"
        reasons.insert(0, f"Strong overall weighted score ({wt:.1f}%) with clean integrity standing.")
    elif wt >= 50.0 or (wt >= 70.0 and (sc.theory_provisional or integ_level == "High Review Needed")):
        rec = "Hold / Review"
        tone = "warning"
        reasons.insert(0, f"Overall weighted score is {wt:.1f}% — worth HR review of Coding, Theory, and Integrity tabs before deciding.")
    else:
        rec = "Reject"
        tone = "danger"
        reasons.insert(0, f"Overall weighted score ({wt:.1f}%) is below the 50% benchmark across assessed sections.")

    if strong:
        reasons.append("Key strengths: " + ", ".join(strong) + ".")
    if developing:
        reasons.append("Primary gaps to probe in interview: " + ", ".join(developing) + ".")

    headline = (
        f"Weighted Total: {wt:.1f}% ({'Provisional' if sc.theory_provisional else 'Final'}) · "
        f"Integrity: {integ_level} ({integ_events} signals) · "
        f"Advisory Suggestion: {rec}"
    )

    return {
        "recommendation": rec,
        "tone": tone,
        "headline": headline,
        "section_parts": sec_parts,
        "strong": strong,
        "moderate": moderate,
        "developing": developing,
        "integrity_level": integ_level,
        "integrity_events": integ_events,
        "focus_lost_sec": round(focus_lost, 1),
        "late_attempts": late_attempts,
        "reasons": reasons,
    }
