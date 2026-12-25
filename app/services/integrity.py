"""Privacy-respecting integrity signal aggregation for admin human review."""

from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.labels import INTEGRITY_EVENT_LABELS, SECTION_LABELS, format_timestamp, humanize_enum
from app.models.exam import TabSwitchEvent

SIGNAL_WEIGHTS = {
    "focus_lost": 1.0,
    "visibility_hidden": 1.0,
    "window_blur": 1.0,
    "rapid_answer": 1.0,
    "fullscreen_exit": 2.0,
    "copy_paste_attempt": 2.0,
    "copy_attempt": 2.0,
    "cut_attempt": 2.0,
    "paste_blocked": 2.0,
    "screenshot_attempt": 2.0,
    "print_attempt": 2.0,
    "contextmenu_attempt": 1.0,
    "devtools_shortcut": 2.0,
    "fast_correct_hard": 3.0,
    "ip_change": 3.0,
    "late_attempt": 0.0,
}


def _event_weight(
    ev: TabSwitchEvent,
    short_loss_ms: int,
    short_loss_weight: float = 0.25,
    long_loss_ms: int = 5000,
    long_loss_weight: float = 2.0,
) -> float:
    """Compute weight for a cleaned integrity event, giving short focus losses low weight."""
    if ev.event_type == "focus_lost":
        if ev.duration_ms is not None and ev.duration_ms < short_loss_ms:
            return short_loss_weight
        if ev.duration_ms is not None and ev.duration_ms >= long_loss_ms:
            return long_loss_weight
        return 1.0
    return float(SIGNAL_WEIGHTS.get(ev.event_type, 1.0))


def compute_integrity_indicator(db: Session, candidate_id: int) -> dict[str, Any]:
    """
    Aggregate cleaned proctoring signals into a human-review indicator (Low, Moderate, High Review Needed).
    Suppressed/navigation-grace events are excluded from the indicator. Never used for automatic rejection.
    """
    from app.services.runtime_settings import get_all_runtime_settings

    settings = get_settings()
    rt = get_all_runtime_settings(db)
    short_ms = int(rt.get("focus_short_loss_ms", settings.focus_short_loss_ms))
    short_w = float(rt.get("integrity_short_loss_weight", 0.25))
    long_ms = int(rt.get("focus_long_loss_ms", 5000))
    long_w = float(rt.get("integrity_long_loss_weight", 2.0))
    low_max = float(rt.get("integrity_low_max", 4.0))
    mod_max = float(rt.get("integrity_moderate_max", 10.0))
    fch_single_w = float(rt.get("fast_hard_single_weight", 0.5))
    fch_repeat_w = float(rt.get("fast_hard_repeat_weight", 3.0))
    fch_repeat_min = int(rt.get("fast_hard_repeat_min_count", 3))
    screenshot_grace_ms = int(rt.get("screenshot_focus_grace_ms", settings.focus_grace_ms))
    screenshot_grace_sec = float(screenshot_grace_ms) / 1000.0
    grace_window_ms = int(rt.get("focus_grace_ms", settings.focus_grace_ms))

    all_events = (
        db.query(TabSwitchEvent)
        .filter(TabSwitchEvent.candidate_id == candidate_id)
        .order_by(TabSwitchEvent.occurred_at.asc())
        .all()
    )
    raw_events = [ev for ev in all_events if not getattr(ev, "is_suppressed", False)]

    # Deduplicate: never double-count a brief focus_lost caused by a screenshot/OS capture overlay
    screenshot_times = [
        ev.occurred_at for ev in raw_events if ev.event_type == "screenshot_attempt" and ev.occurred_at
    ]
    events: list[TabSwitchEvent] = []
    for ev in raw_events:
        if ev.event_type == "focus_lost" and (ev.duration_ms or 0) < grace_window_ms and ev.occurred_at and screenshot_times:
            if any(abs((ev.occurred_at - st).total_seconds()) <= max(2.0, screenshot_grace_sec) for st in screenshot_times):
                continue
        events.append(ev)

    fch_count = sum(1 for ev in events if ev.event_type == "fast_correct_hard")
    fch_weight = fch_repeat_w if fch_count >= fch_repeat_min else fch_single_w

    counts: dict[str, int] = {}
    weight_by_type: dict[str, float] = {}
    score_float = 0.0
    total_focus_lost_ms = 0
    timeline: list[dict[str, Any]] = []

    for ev in events:
        counts[ev.event_type] = counts.get(ev.event_type, 0) + 1
        if ev.event_type == "fast_correct_hard":
            w = fch_weight
        else:
            w = _event_weight(ev, short_ms, short_w, long_ms, long_w)
        score_float += w
        weight_by_type[ev.event_type] = round(weight_by_type.get(ev.event_type, 0.0) + w, 2)
        if ev.event_type in ("focus_lost", "visibility_hidden", "window_blur") and ev.duration_ms:
            total_focus_lost_ms += ev.duration_ms

        dur_label = f"{ev.duration_ms / 1000.0:.1f}s" if ev.duration_ms is not None else "-"
        time_display, time_utc = format_timestamp(ev.occurred_at) if ev.occurred_at else ("Not recorded", "")
        timeline.append(
            {
                "occurred_at": ev.occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC") if ev.occurred_at else "-",
                "time_label": time_display,
                "time_utc": time_utc,
                "round_name": ev.round_name,
                "section": humanize_enum(SECTION_LABELS, ev.round_name, kind="section"),
                "event_type": ev.event_type,
                "label": humanize_enum(INTEGRITY_EVENT_LABELS, ev.event_type, kind="integrity_event"),
                "duration_ms": ev.duration_ms,
                "duration_label": dur_label,
                "details": ev.details or "-",
                "weight": w,
            }
        )

    score = round(score_float, 2)
    if score <= low_max:
        level = "Low"
    elif score <= mod_max:
        level = "Moderate"
    else:
        level = "High Review Needed"

    score_label = f"Score {score} (High starts above {mod_max})"
    late_attempts = [
        {
            "section": ev.round_name,
            "occurred_at": ev.occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC") if ev.occurred_at else "-",
            "details": ev.details or "-",
        }
        for ev in events
        if ev.event_type == "late_attempt"
    ]

    return {
        "level": level,
        "score": score,
        "score_label": score_label,
        "late_attempt_count": len(late_attempts),
        "late_attempts": late_attempts,
        "thresholds": {
            "low_max": low_max,
            "moderate_max": mod_max,
            "short_loss_ms": short_ms,
            "short_loss_weight": short_w,
            "long_loss_ms": long_ms,
            "long_loss_weight": long_w,
            "fch_single_weight": fch_single_w,
            "fch_repeat_weight": fch_repeat_w,
            "fch_repeat_min": fch_repeat_min,
            "fch_count": fch_count,
        },
        "weight_by_type": weight_by_type,
        "total_events": len(events),
        "total_focus_lost_ms": total_focus_lost_ms,
        "total_focus_lost_sec": round(total_focus_lost_ms / 1000.0, 1),
        "counts": counts,
        "events": events,
        "timeline": timeline,
        "note": "Integrity indicator is a prompt for human review only and never causes automatic rejection. Client-side events can be blocked by technical users, so missing events are not proof of good behaviour.",
    }
