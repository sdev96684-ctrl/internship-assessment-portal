"""Human-readable label registry for all statuses, modes, sections, sources, and tracks.

Raw enum / snake_case / ALL_CAPS identifiers must never be shown directly to HR
outside the collapsed technical diagnostics block. Unknown values fall back to
a humanized string and emit a warning log.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.sections import list_sections
from app.tracks import get_track, is_valid_track

logger = logging.getLogger(__name__)

ADMIN_STATUS_LABELS: dict[str, str] = {
    "PENDING": "Pending Review",
    "SHORTLISTED": "Shortlisted",
    "ON_HOLD": "On Hold",
    "REJECTED": "Rejected",
}

EXAM_STATUS_LABELS: dict[str, str] = {
    "REGISTERED": "Registered",
    "READY": "Ready to Start",
    "APTITUDE_IN_PROGRESS": "Aptitude in Progress",
    "THEORY_IN_PROGRESS": "Theory in Progress",
    "MCQ_IN_PROGRESS": "Technical MCQ in Progress",
    "CODING_READY": "Coding Ready",
    "CODING_IN_PROGRESS": "Coding in Progress",
    "COMPLETED": "Completed",
}

EXAM_MODE_LABELS: dict[str, str] = {
    "fixed_all_visible": "All Questions Visible",
    "fixed": "All Questions Visible",
    "multistage_adaptive": "Multi-Stage Adaptive",
    "fully_adaptive": "Fully Adaptive",
}

RESUME_STATUS_LABELS: dict[str, str] = {
    "PENDING": "Pending Upload",
    "UPLOADED": "Uploaded",
    "PARSING": "Parsing Resume",
    "READY": "Parsed",
    "FALLBACK": "Resume Unavailable (Bank Used)",
    "FAILED": "Parse Failed",
}

SOURCE_TYPE_LABELS: dict[str, str] = {
    "resume": "Written from resume (AI)",
    "resume_generated": "Written from resume (AI)",
    "resume_fallback": "Resume-linked bank (fallback)",
    "resume_linked_bank": "Resume-linked bank (fallback)",
    "bank": "Standard question bank",
    "standard_bank": "Standard question bank",
}

GENERATION_STATUS_LABELS: dict[str, str] = {
    "OK": "Completed",
    "DONE": "Completed",
    "PARTIAL_FALLBACK": "Completed with bank fallback",
    "RUNNING": "In progress",
    "FAILED": "Generation failed",
    "ALERT_BELOW_MIN": "Below minimum resume questions",
    "SKIPPED": "Skipped",
}

THEORY_GRADING_STATUS_LABELS: dict[str, str] = {
    "pending": "Grading pending",
    "graded": "Graded",
    "needs_review": "Needs HR review",
    "failed": "Grading failed",
}

THEORY_AUDIT_ACTION_LABELS: dict[str, str] = {
    "theory_score_override": "Score Override",
    "theory_regrade": "LLM Re-grade",
}

INTEGRITY_EVENT_LABELS: dict[str, str] = {
    "focus_lost": "Focus lost",
    "visibility_hidden": "Tab hidden",
    "window_blur": "Window blur",
    "rapid_answer": "Rapid answer",
    "fullscreen_exit": "Exited fullscreen",
    "copy_paste_attempt": "Copy/paste attempt",
    "copy_attempt": "Copy attempt",
    "cut_attempt": "Cut attempt",
    "paste_blocked": "Paste blocked",
    "screenshot_attempt": "Screenshot attempt",
    "print_attempt": "Print attempt",
    "contextmenu_attempt": "Right-click attempt",
    "devtools_shortcut": "DevTools shortcut",
    "fast_correct_hard": "Fast correct (hard)",
    "ip_change": "IP address change",
    "late_attempt": "Late write attempt (rejected)",
}

SECTION_LABELS: dict[str, str] = {
    **{s.key: s.label for s in list_sections()},
    "mcq": "Technical MCQ",
}

CODING_LEVEL_LABELS: dict[int, str] = {
    1: "Intro (Legacy)",
    2: "Easy (Legacy)",
    3: "Basic (Legacy)",
    4: "Intermediate",
    5: "Advanced",
}


def get_coding_level_label(level: int | None) -> str:
    """Return human-readable difficulty label for a coding problem numeric level."""
    try:
        lvl = int(level or 0)
    except (TypeError, ValueError):
        return "Unspecified"
    return CODING_LEVEL_LABELS.get(lvl, f"Level {lvl}" if lvl > 0 else "Unspecified")

THEORY_FLAG_LABELS: dict[str, str] = {
    "fabricated_quote": "Unverified quote",
    "pass_disagreement": "Pass disagreement",
    "prompt_injection": "Prompt injection detected",
    "off_topic": "Off-topic answer",
    "empty_answer": "Empty answer",
    "below_min_length": "Below minimum length",
    "gibberish": "Low-signal answer",
    "question_copy": "Copied question",
}

THEORY_FLAG_DESCRIPTIONS: dict[str, str] = {
    "fabricated_quote": "The AI cited words that are not in the answer, so that evidence was ignored.",
    "pass_disagreement": "The two AI passes differed by more than the allowed gap, so a human should review.",
    "prompt_injection": "The answer contained instructions trying to manipulate grading; the score was capped for safety.",
    "off_topic": "The answer did not address the question asked.",
    "empty_answer": "No answer was submitted for this question.",
    "below_min_length": "The answer was shorter than the minimum required character count.",
    "gibberish": "The answer did not contain enough meaningful words to grade.",
    "question_copy": "The answer mostly repeated the question text instead of answering it.",
}


def describe_theory_flag(flag: str) -> dict[str, str]:
    """Return human label and plain-language explanation for a theory grading flag."""
    raw = str(flag or "").strip()
    label = humanize_enum(THEORY_FLAG_LABELS, raw, kind="theory_flag")
    desc = THEORY_FLAG_DESCRIPTIONS.get(
        raw,
        THEORY_FLAG_DESCRIPTIONS.get(raw.lower(), "Flagged by automated grading checks for human review."),
    )
    return {"code": raw, "label": label, "description": desc}


def humanize_enum(mapping: dict[str, str], value: str | None, *, kind: str = "value") -> str:
    """Return human label from `mapping`, or a humanized fallback + warning if unknown."""
    raw = str(value or "").strip()
    if not raw:
        return "Not available"
    if raw in mapping:
        return mapping[raw]
    low = raw.lower()
    for k, v in mapping.items():
        if k.lower() == low:
            return v
    logger.warning("Unknown %s '%s' encountered in label registry; using humanized fallback.", kind, raw)
    return raw.replace("_", " ").strip().title()


def get_track_label(track: str | None) -> str:
    """Return human-readable track title from the Track Registry."""
    raw = str(track or "").strip()
    if not raw:
        return "Not selected"
    if is_valid_track(raw):
        return get_track(raw).title
    logger.warning("Unknown track '%s' encountered in label registry.", raw)
    return raw.replace("_", " ").title()


def format_duration_seconds(seconds: float | int | None) -> str:
    """Format a duration in seconds as 'X min Y s' or 'Not recorded'."""
    if seconds is None or seconds < 0:
        return "Not recorded"
    total = int(round(seconds))
    mins, secs = divmod(total, 60)
    if mins <= 0:
        return f"{secs} s"
    return f"{mins} min {secs} s"


def format_timestamp(dt_or_iso: datetime | str | None, display_tz: str = "Asia/Kolkata") -> tuple[str, str]:
    """Return (formatted local display string, UTC tooltip string)."""
    if dt_or_iso is None or dt_or_iso == "":
        return "Not recorded", ""
    try:
        if isinstance(dt_or_iso, str):
            dt = datetime.fromisoformat(dt_or_iso)
        else:
            dt = dt_or_iso
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        utc_dt = dt.astimezone(timezone.utc)
        local_dt = utc_dt.astimezone(ZoneInfo(display_tz))
        return local_dt.strftime("%d %b %Y, %H:%M"), utc_dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return str(dt_or_iso), str(dt_or_iso)
