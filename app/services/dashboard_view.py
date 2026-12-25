"""DashboardView service: KPI aggregates, period deltas, chart series, and attention queue."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.admin_nav import get_track_chart_color
from app.config import get_settings
from app.labels import format_timestamp, get_track_label
from app.models.candidate import Candidate
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.job import BackgroundJob
from app.models.theory import CandidateTheoryAnswer
from app.services.runtime_settings import get_runtime_setting
from app.services.section_service import compute_weighted_total, round_half_up
from app.tracks import list_tracks

_CACHE_LOCK = threading.Lock()
_DASHBOARD_CACHE: dict[tuple[int, str], tuple[float, dict[str, Any]]] = {}


def invalidate_dashboard_cache() -> None:
    """Clear cached DashboardView payloads (e.g. after mutations or in tests)."""
    with _CACHE_LOCK:
        _DASHBOARD_CACHE.clear()


class AttentionSummary(BaseModel):
    """Counts for the top-bar notification bell and dashboard CTA card."""

    theory_review: int = 0
    failed_jobs: int = 0
    zero_ai_exams: int = 0
    high_integrity: int = 0
    total: int = 0
    cta_title: str = "Attention Queue"
    cta_message: str = "Nothing waiting right now."
    cta_button_label: str = "View Candidates"
    cta_button_href: str = "/admin/candidates"


class DashboardKPIs(BaseModel):
    total_candidates: int = 0
    total_delta_label: str = "New"
    total_delta_tone: str = "info"
    completed_assessments: int = 0
    completion_rate_pct: float = 0.0
    shortlisted_count: int = 0
    shortlisted_pct: float = 0.0
    avg_weighted_score: float = 0.0
    avg_score_delta_label: str = "0.0%"
    avg_score_delta_tone: str = "info"
    includes_provisional_theory: bool = False


class TrendPoint(BaseModel):
    date_label: str
    avg_score: float
    sample_size: int
    low_sample: bool = False


class RecentCandidateItem(BaseModel):
    id: int
    full_name: str
    track_label: str
    weighted_score: float
    completed_display: str
    url: str


class TrackCountItem(BaseModel):
    track_key: str
    track_label: str
    count: int
    color: str


class SectionAverageItem(BaseModel):
    section_key: str
    section_label: str
    avg_pct: float | None = None
    has_data: bool = False
    provisional: bool = False


class DashboardView(BaseModel):
    period_days: int = 30
    track_filter: str = ""
    low_sample_threshold: int = 3
    kpis: DashboardKPIs
    trend_points: list[TrendPoint] = Field(default_factory=list)
    recent_candidates: list[RecentCandidateItem] = Field(default_factory=list)
    track_counts: list[TrackCountItem] = Field(default_factory=list)
    section_averages: list[SectionAverageItem] = Field(default_factory=list)
    attention: AttentionSummary


def get_attention_counts(db: Session) -> AttentionSummary:
    """Compute notification bell counts and top CTA item in minimal queries."""
    mod_max = float(get_runtime_setting(db, "integrity_moderate_max", 10.0))

    theory_review = (
        db.query(func.count(CandidateTheoryAnswer.id))
        .join(Candidate, Candidate.id == CandidateTheoryAnswer.candidate_id)
        .filter(Candidate.is_synthetic.is_(False), CandidateTheoryAnswer.status == "needs_review")
        .scalar()
        or 0
    )
    failed_jobs = (
        db.query(func.count(BackgroundJob.id))
        .filter(BackgroundJob.status == "FAILED")
        .scalar()
        or 0
    )

    zero_ai = 0
    rep_rows = (
        db.query(Candidate.mcq_generation_report_json)
        .filter(Candidate.is_synthetic.is_(False), Candidate.mcq_generation_report_json.is_not(None))
        .all()
    )
    for (raw_rep,) in rep_rows:
        try:
            rep = json.loads(raw_rep or "{}")
            if int(rep.get("generated", 0) or 0) == 0 and int(rep.get("fallback", 0) or 0) > 0:
                zero_ai += 1
        except Exception:
            pass

    # Approximate high-integrity count via aggregate signal count/weight proxy to avoid N+1
    high_int = 0
    int_rows = (
        db.query(TabSwitchEvent.candidate_id, func.count(TabSwitchEvent.id))
        .join(Candidate, Candidate.id == TabSwitchEvent.candidate_id)
        .filter(Candidate.is_synthetic.is_(False), TabSwitchEvent.is_suppressed.is_(False))
        .group_by(TabSwitchEvent.candidate_id)
        .all()
    )
    for _cid, cnt in int_rows:
        if float(cnt) * 1.5 > mod_max:
            high_int += 1

    total = int(theory_review) + int(failed_jobs) + int(zero_ai) + int(high_int)

    if theory_review > 0:
        title = "Theory Review Waiting"
        msg = f"{theory_review} theory answer(s) awaiting HR review."
        btn = "Review Pending"
        href = "/admin?admin_status=PENDING"
    elif failed_jobs > 0:
        title = "Background Jobs Attention"
        msg = f"{failed_jobs} background job(s) failed and need retry."
        btn = "Inspect Jobs"
        href = "/admin/jobs"
    elif zero_ai > 0:
        title = "Resume Generation Fallback"
        msg = f"{zero_ai} exam(s) used bank fallback with zero AI resume questions."
        btn = "Review Exams"
        href = "/admin"
    elif high_int > 0:
        title = "Integrity Review Needed"
        msg = f"{high_int} candidate(s) flagged for high integrity review."
        btn = "Review Candidates"
        href = "/admin"
    else:
        title = "All Clear"
        msg = "Nothing waiting in your HR attention queue."
        btn = "View Candidates"
        href = "/admin"

    return AttentionSummary(
        theory_review=int(theory_review),
        failed_jobs=int(failed_jobs),
        zero_ai_exams=int(zero_ai),
        high_integrity=int(high_int),
        total=total,
        cta_title=title,
        cta_message=msg,
        cta_button_label=btn,
        cta_button_href=href,
    )


def _aware_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def build_dashboard_view(
    db: Session,
    *,
    period_days: int | None = None,
    track_filter: str = "",
    use_cache: bool = True,
) -> DashboardView:
    """Compute DashboardView using ExamSession + Candidate aggregates."""
    settings = get_settings()
    p_days = int(period_days or get_runtime_setting(db, "dashboard_default_period_days", settings.dashboard_default_period_days))
    ttl = int(get_runtime_setting(db, "dashboard_cache_ttl_seconds", settings.dashboard_cache_ttl_seconds))
    low_sample_thresh = int(get_runtime_setting(db, "dashboard_low_sample_threshold", settings.dashboard_low_sample_threshold))
    display_tz = str(get_runtime_setting(db, "display_timezone", settings.display_timezone) or settings.display_timezone)
    t_key = (track_filter or "").strip()

    cache_key = (p_days, t_key)
    if use_cache and ttl > 0:
        with _CACHE_LOCK:
            cached = _DASHBOARD_CACHE.get(cache_key)
            if cached and (time.monotonic() - cached[0]) < ttl:
                return DashboardView.model_validate(cached[1])

    now = datetime.now(timezone.utc)
    cur_start = now - timedelta(days=p_days)
    prev_start = cur_start - timedelta(days=p_days)

    q_cands = db.query(Candidate).filter(Candidate.is_synthetic.is_(False))
    if t_key:
        q_cands = q_cands.filter(Candidate.track == t_key)
    cands = q_cands.all()
    cand_ids = [c.id for c in cands]

    sessions_by_cid: dict[int, ExamSession] = {}
    if cand_ids:
        for s in db.query(ExamSession).filter(ExamSession.candidate_id.in_(cand_ids)).all():
            sessions_by_cid[s.candidate_id] = s

    cur_cands = [c for c in cands if (_aware_utc(c.created_at) or now) >= cur_start]
    prev_cands = [c for c in cands if prev_start <= (_aware_utc(c.created_at) or now) < cur_start]

    total_cur = len(cur_cands)
    total_prev = len(prev_cands)
    if total_prev == 0:
        total_delta = "New" if total_cur > 0 else "0%"
        total_tone = "info"
    else:
        pct_diff = round_half_up(((total_cur - total_prev) / total_prev) * 100.0, 1)
        total_delta = f"+{pct_diff}%" if pct_diff >= 0 else f"{pct_diff}%"
        total_tone = "success" if pct_diff >= 0 else "danger"

    completed_cur = [c for c in cur_cands if c.exam_status == "COMPLETED"]
    comp_rate = round_half_up((len(completed_cur) / total_cur) * 100.0, 1) if total_cur > 0 else 0.0

    shortlisted_cur = [c for c in cur_cands if c.admin_status == "SHORTLISTED"]
    short_pct = round_half_up((len(shortlisted_cur) / total_cur) * 100.0, 1) if total_cur > 0 else 0.0

    cur_scores: list[float] = []
    prev_scores: list[float] = []
    includes_provisional = False
    trend_buckets: dict[str, list[float]] = {}
    apt_vals: list[float] = []
    th_vals: list[float] = []
    th_prov = False
    mcq_vals: list[float] = []
    cod_vals: list[float] = []

    tz_obj = ZoneInfo(display_tz)
    for c in cur_cands:
        s = sessions_by_cid.get(c.id)
        if not s:
            continue
        sec = compute_weighted_total(db, s)
        if s.aptitude_submitted_at is not None and s.aptitude_total:
            apt_vals.append(float(sec["aptitude_pct"]))
        if s.theory_submitted_at is not None and s.theory_max_score:
            th_vals.append(float(sec["theory_pct"]))
            if sec["theory_provisional"]:
                th_prov = True
        if s.mcq_submitted_at is not None and s.mcq_total_questions:
            mcq_vals.append(float(sec["technical_mcq_pct"]))
        if s.coding_submitted_at is not None:
            cod_vals.append(float(sec["coding_pct"]))
        if c.exam_status == "COMPLETED":
            wt = float(sec["weighted_total"])
            cur_scores.append(wt)
            if sec["theory_provisional"]:
                includes_provisional = True
            ts = _aware_utc(s.coding_submitted_at or c.created_at) or now
            day_key = ts.astimezone(tz_obj).strftime("%d %b")
            trend_buckets.setdefault(day_key, []).append(wt)

    for c in prev_cands:
        if c.exam_status == "COMPLETED":
            s = sessions_by_cid.get(c.id)
            if s:
                prev_scores.append(float(compute_weighted_total(db, s)["weighted_total"]))

    avg_cur = round_half_up(sum(cur_scores) / len(cur_scores), 1) if cur_scores else 0.0
    if not prev_scores:
        score_delta = "New" if cur_scores else "0.0%"
        score_tone = "info"
    else:
        avg_prev = sum(prev_scores) / len(prev_scores)
        diff = round_half_up(avg_cur - avg_prev, 1)
        score_delta = f"+{diff}%" if diff >= 0 else f"{diff}%"
        score_tone = "success" if diff >= 0 else "danger"

    trend_points = [
        TrendPoint(
            date_label=dk,
            avg_score=round_half_up(sum(vals) / len(vals), 1),
            sample_size=len(vals),
            low_sample=(len(vals) < low_sample_thresh),
        )
        for dk, vals in trend_buckets.items()
    ]

    # Recent completed candidates (last 5 across selected track/period)
    completed_sorted = sorted(
        [c for c in cands if c.exam_status == "COMPLETED"],
        key=lambda c: _aware_utc(c.created_at) or now,
        reverse=True,
    )[:5]
    recent_items: list[RecentCandidateItem] = []
    for c in completed_sorted:
        s = sessions_by_cid.get(c.id)
        wt = float(compute_weighted_total(db, s)["weighted_total"]) if s else 0.0
        comp_disp, _ = format_timestamp(c.created_at, display_tz)
        recent_items.append(
            RecentCandidateItem(
                id=c.id,
                full_name=c.full_name,
                track_label=get_track_label(c.track),
                weighted_score=wt,
                completed_display=comp_disp,
                url=f"/admin/candidates/{c.id}",
            )
        )

    # Track counts across all registered tracks (from registry)
    all_non_synth = db.query(Candidate.track).filter(Candidate.is_synthetic.is_(False)).all()
    counts_map: dict[str, int] = {}
    for (tr,) in all_non_synth:
        if tr:
            counts_map[tr] = counts_map.get(tr, 0) + 1
    track_counts = [
        TrackCountItem(
            track_key=spec.key,
            track_label=spec.title,
            count=counts_map.get(spec.key, 0),
            color=get_track_chart_color(spec.key, idx),
        )
        for idx, spec in enumerate(list_tracks())
    ]

    section_averages = [
        SectionAverageItem(
            section_key="aptitude",
            section_label="Aptitude",
            avg_pct=round_half_up(sum(apt_vals) / len(apt_vals), 1) if apt_vals else None,
            has_data=bool(apt_vals),
        ),
        SectionAverageItem(
            section_key="theory",
            section_label="Theory",
            avg_pct=round_half_up(sum(th_vals) / len(th_vals), 1) if th_vals else None,
            has_data=bool(th_vals),
            provisional=th_prov,
        ),
        SectionAverageItem(
            section_key="technical_mcq",
            section_label="Technical MCQ",
            avg_pct=round_half_up(sum(mcq_vals) / len(mcq_vals), 1) if mcq_vals else None,
            has_data=bool(mcq_vals),
        ),
        SectionAverageItem(
            section_key="coding",
            section_label="Coding",
            avg_pct=round_half_up(sum(cod_vals) / len(cod_vals), 1) if cod_vals else None,
            has_data=bool(cod_vals),
        ),
    ]

    view = DashboardView(
        period_days=p_days,
        track_filter=t_key,
        low_sample_threshold=low_sample_thresh,
        kpis=DashboardKPIs(
            total_candidates=total_cur,
            total_delta_label=total_delta,
            total_delta_tone=total_tone,
            completed_assessments=len(completed_cur),
            completion_rate_pct=comp_rate,
            shortlisted_count=len(shortlisted_cur),
            shortlisted_pct=short_pct,
            avg_weighted_score=avg_cur,
            avg_score_delta_label=score_delta,
            avg_score_delta_tone=score_tone,
            includes_provisional_theory=includes_provisional,
        ),
        trend_points=trend_points,
        recent_candidates=recent_items,
        track_counts=track_counts,
        section_averages=section_averages,
        attention=get_attention_counts(db),
    )

    if use_cache and ttl > 0:
        with _CACHE_LOCK:
            _DASHBOARD_CACHE[cache_key] = (time.monotonic(), view.model_dump())

    return view
