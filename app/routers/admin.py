"""Admin dashboard, candidate review, CSV export, and question bank management routes."""

import csv
import io
import json
import logging
import re
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import BASE_DIR, Settings, get_settings
from app.database import get_db
from app.models.adaptive import AdaptiveAuditLog
from app.models.admin import AdminUser
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.feedback import ReviewerFeedback
from app.models.job import BackgroundJob
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.skill import SkillTaxonomy
from app.models.skill_report import SkillReport
from app.schemas.candidate import ALLOWED_TRACKS
from app.services.admin_auth import (
    ADMIN_COOKIE_NAME,
    create_admin_session_token,
    verify_admin_session_token,
    verify_password,
)
from app.services.analytics import compute_portal_analytics
from app.services.integrity import compute_integrity_indicator
from app.services.job_queue import retry_failed_job
from app.services.question_quality import update_question_statistics
from app.services.rate_limiter import enforce_rate_limit
from app.services.retention import purge_expired_candidates
from app.services.skill_gap import compute_cohort_skill_averages, generate_and_store_skill_report
from app.services.skill_service import find_untagged_items

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))
from app.admin_nav import get_admin_nav
templates.env.globals["get_admin_nav"] = get_admin_nav


def _get_current_admin(request: Request) -> str | None:
    """Return authenticated admin username from signed cookie, or None."""
    token = request.cookies.get(ADMIN_COOKIE_NAME)
    return verify_admin_session_token(token)


def _sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection characters (=, +, -, @)."""
    text = str(value) if value is not None else ""
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def _compute_duration_minutes(start: datetime | None, end: datetime | None) -> str:
    """Format elapsed minutes between two UTC timestamps."""
    if not start or not end:
        return "-"
    s = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
    e = end if end.tzinfo else end.replace(tzinfo=timezone.utc)
    secs = max(0, int((e - s).total_seconds()))
    mins, rem = divmod(secs, 60)
    return f"{mins}m {rem}s"


def _build_candidate_rows(
    db: Session,
    track: str = "",
    exam_status: str = "",
    admin_status: str = "",
    q: str = "",
    min_score: str = "",
    max_score: str = "",
    skill: str = "",
    min_skill_pct: str = "",
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    show_synthetic: bool = False,
) -> list[dict]:
    """Query, enrich, filter, and sort candidate rows for dashboard and CSV export."""
    from app.services.candidate_list_service import query_candidate_rows

    return query_candidate_rows(
        db,
        track=track,
        exam_status=exam_status,
        admin_status=admin_status,
        q=q,
        min_score=min_score,
        max_score=max_score,
        skill=skill,
        min_skill_pct=min_skill_pct,
        sort_by=sort_by,
        sort_dir=sort_dir,
        show_synthetic=show_synthetic,
    )["rows"]


@router.get("/_styleguide", response_class=HTMLResponse)
def admin_styleguide_page(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Dev-only component styleguide showcasing all UI macros and states."""
    if settings.environment == "production":
        raise HTTPException(status_code=404, detail="Not found")
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="admin/styleguide.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "page_title": "UI Component Styleguide",
            "active_nav": "dashboard",
        },
    )


@router.get("/candidates", response_class=HTMLResponse)
def admin_candidates_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    track: str = "",
    exam_status: str = "",
    admin_status: str = "",
    q: str = "",
    min_score: str = "",
    max_score: str = "",
    skill: str = "",
    min_skill_pct: str = "",
    integrity_level: str = "",
    needs_review: str = "",
    quick_chip: str = "",
    date_from: str = "",
    date_to: str = "",
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    show_synthetic: bool = False,
):
    """Render the dedicated Candidates directory with filters, chips, pagination, and bulk actions."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.labels import get_track_label
    from app.services.candidate_list_service import query_candidate_rows
    from app.services.dashboard_view import get_attention_counts
    from app.services.runtime_settings import get_runtime_setting

    needs_review_bool = str(needs_review).strip().lower() in ("1", "true", "yes", "on")
    page_size = max(1, int(get_runtime_setting(db, "admin_page_size", settings.admin_page_size) or 25))
    result = query_candidate_rows(
        db,
        track=track,
        exam_status=exam_status,
        admin_status=admin_status,
        q=q,
        min_score=min_score,
        max_score=max_score,
        skill=skill,
        min_skill_pct=min_skill_pct,
        integrity_level=integrity_level,
        needs_review=needs_review_bool,
        quick_chip=quick_chip,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
        show_synthetic=show_synthetic,
        page=page,
        page_size=page_size,
    )
    page_rows = result["rows"]
    chip_counts = result["chip_counts"]
    total_count = int(result.get("total_count", len(page_rows)))
    total_pages = max(1, (total_count + page_size - 1) // page_size)
    current_page = max(1, min(page, total_pages))

    attention = get_attention_counts(db)
    synthetic_count = db.query(Candidate).filter(Candidate.is_synthetic.is_(True)).count()
    track_options = [{"key": tk, "label": get_track_label(tk)} for tk in ALLOWED_TRACKS]

    filter_params = {
        "q": q,
        "track": track,
        "exam_status": exam_status,
        "admin_status": admin_status,
        "integrity_level": integrity_level,
        "needs_review": "1" if needs_review_bool else "",
        "quick_chip": quick_chip,
        "min_score": min_score,
        "max_score": max_score,
        "date_from": date_from,
        "date_to": date_to,
        "skill": skill,
        "min_skill_pct": min_skill_pct,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
        "show_synthetic": "1" if show_synthetic else "",
    }
    from urllib.parse import urlencode

    clean_params = {k: v for k, v in filter_params.items() if v not in ("", None)}
    export_query = urlencode(clean_params)

    return templates.TemplateResponse(
        request=request,
        name="admin/candidates.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "page_title": "Candidates",
            "active_nav": "candidates",
            "nav_alerts": attention.model_dump(),
            "nav_alerts_total": attention.total,
            "rows": page_rows,
            "total_count": total_count,
            "page": current_page,
            "page_size": page_size,
            "total_pages": total_pages,
            "chip_counts": chip_counts,
            "track_options": track_options,
            "filters": {
                **filter_params,
                "needs_review_bool": needs_review_bool,
                "show_synthetic_bool": bool(show_synthetic),
            },
            "export_query": export_query,
            "synthetic_count": synthetic_count,
        },
    )


@router.post("/candidates/bulk")
def admin_candidates_bulk_action(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    action: str = Form(...),
    candidate_ids: list[int] = Form(default=[]),
    reason: str = Form(""),
    return_query: str = Form(""),
):
    """Apply a bulk admin status update (audit-logged) or export selected candidates to CSV."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    if action not in ("shortlist", "hold", "reject", "export_csv"):
        raise HTTPException(status_code=400, detail="Invalid bulk action.")

    clean_ids = [int(cid) for cid in candidate_ids if int(cid) > 0]
    if not clean_ids:
        raise HTTPException(status_code=400, detail="Select at least one candidate.")

    if action == "export_csv":
        from app.services.candidate_list_service import build_candidates_csv, query_candidate_rows

        result = query_candidate_rows(db, candidate_ids_filter=clean_ids, show_synthetic=True)
        csv_text = build_candidates_csv(result["rows"])
        return StreamingResponse(
            iter([csv_text]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="candidates_selected.csv"'},
        )

    status_map = {
        "shortlist": "SHORTLISTED",
        "hold": "ON_HOLD",
        "reject": "REJECTED",
    }
    new_status = status_map[action]
    cands = db.query(Candidate).filter(Candidate.id.in_(clean_ids)).all()
    if not cands:
        raise HTTPException(status_code=404, detail="No matching candidates found.")

    from app.models.app_setting import AdminAuditLog
    from app.services.dashboard_view import invalidate_dashboard_cache

    clean_reason = reason.strip() or f"Bulk {action}"
    for cand in cands:
        prev_status = cand.admin_status
        cand.admin_status = new_status
        db.add(
            AdminAuditLog(
                admin_username=str(admin_user),
                action_type=f"bulk_{action}",
                target_type="candidate",
                target_id=cand.id,
                details_json=json.dumps({"previous_status": prev_status, "new_status": new_status}),
                reason=clean_reason,
            )
        )
    db.commit()
    invalidate_dashboard_cache()
    logger.info("Admin %s bulk action=%s count=%s", admin_user, action, len(cands))

    safe_q = return_query.lstrip("?") if return_query and not return_query.startswith("http") else ""
    target = f"/admin/candidates?{safe_q}" if safe_q else "/admin/candidates"
    return RedirectResponse(url=target, status_code=303)


def _admin_shell_ctx(db: Session, active_nav: str, page_title: str) -> dict[str, object]:
    """Return shared shell context (nav highlight, title, and live bell alert counts)."""
    from app.services.dashboard_view import get_attention_counts

    attention = get_attention_counts(db)
    return {
        "active_nav": active_nav,
        "page_title": page_title,
        "nav_alerts": attention.model_dump(),
        "nav_alerts_total": attention.total,
    }


@router.get("/help", response_class=HTMLResponse)
def admin_help_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Render Help and Support with live scoring formula, label glossary, and shortcuts."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.labels import ADMIN_STATUS_LABELS, EXAM_STATUS_LABELS
    from app.sections import get_default_section_weights, list_sections
    from app.services.runtime_settings import get_runtime_setting

    weights = get_runtime_setting(db, "section_weights", get_default_section_weights()) or {}
    sections_info = []
    formula_parts = []
    for sec in list_sections():
        w = float(weights.get(sec.key, 0.0)) if sec.in_weighted_total else 0.0
        sections_info.append(
            {
                "key": sec.key,
                "label": sec.label,
                "weight": w,
                "in_weighted_total": sec.in_weighted_total,
            }
        )
        if sec.in_weighted_total and w > 0:
            formula_parts.append(f"({sec.label} % * {w})")

    formula_text = "(" + " + ".join(formula_parts) + ") / 100" if formula_parts else "No weighted sections"
    low_max = float(get_runtime_setting(db, "integrity_low_max", 4.0))
    mod_max = float(get_runtime_setting(db, "integrity_moderate_max", 10.0))

    return templates.TemplateResponse(
        request=request,
        name="admin/help.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "sections_info": sections_info,
            "formula_text": formula_text,
            "integrity_low_max": low_max,
            "integrity_moderate_max": mod_max,
            "admin_status_labels": ADMIN_STATUS_LABELS,
            "exam_status_labels": EXAM_STATUS_LABELS,
            **_admin_shell_ctx(db, "help", "Help and Support"),
        },
    )


@router.get("/login", response_class=HTMLResponse)
def admin_login_page(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Render the admin login page."""
    if _get_current_admin(request):
        return RedirectResponse(url="/admin", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="admin_login.html",
        context={"settings": settings, "error": ""},
    )


@router.post("/login", response_class=HTMLResponse)
def admin_login_submit(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    username: str = Form(""),
    password: str = Form(""),
):
    """Authenticate admin credentials with bcrypt and set signed HttpOnly cookie."""
    enforce_rate_limit(request, "admin_login", settings.rate_limit_login)
    user = db.query(AdminUser).filter(AdminUser.username == username.strip()).first()
    if not user or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            request=request,
            name="admin_login.html",
            context={"settings": settings, "error": "Invalid username or password."},
            status_code=401,
        )

    token = create_admin_session_token(user.username)
    response = RedirectResponse(url="/admin", status_code=303)
    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.admin_session_ttl_minutes * 60,
    )
    logger.info("Admin logged in: username=%s", user.username)
    return response


@router.post("/logout")
def admin_logout():
    """Clear admin session cookie and redirect to login."""
    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie(key=ADMIN_COOKIE_NAME)
    return response


@router.get("", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    period: int | None = None,
    track: str = "",
    exam_status: str = "",
    admin_status: str = "",
    q: str = "",
    min_score: str = "",
    max_score: str = "",
    skill: str = "",
    min_skill_pct: str = "",
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    show_synthetic: bool = False,
):
    """Render the Assessment Dashboard (plus filtered table if query filters are active)."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.services.dashboard_view import build_dashboard_view

    synthetic_count = db.query(Candidate).filter(Candidate.is_synthetic.is_(True)).count()
    dash = build_dashboard_view(db, period_days=period, track_filter=track)
    has_list_filters = any([exam_status, admin_status, q, min_score, max_score, skill, min_skill_pct, show_synthetic])
    rows = (
        _build_candidate_rows(
            db=db,
            track=track,
            exam_status=exam_status,
            admin_status=admin_status,
            q=q,
            min_score=min_score,
            max_score=max_score,
            skill=skill,
            min_skill_pct=min_skill_pct,
            sort_by=sort_by,
            sort_dir=sort_dir,
            show_synthetic=show_synthetic,
        )
        if has_list_filters
        else []
    )

    analytics = compute_portal_analytics(db) if has_list_filters else None

    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "page_title": "Assessment Dashboard",
            "active_nav": "dashboard",
            "dash": dash,
            "nav_alerts": dash.attention.model_dump(),
            "nav_alerts_total": dash.attention.total,
            "tracks": ALLOWED_TRACKS,
            "synthetic_count": synthetic_count,
            "show_filtered_table": has_list_filters,
            "rows": rows,
            "analytics": analytics,
        },
    )


@router.get("/api/dashboard")
def admin_dashboard_api(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    period: int | None = None,
    track: str = "",
):
    """Admin-only JSON endpoint returning DashboardView for dynamic chart updates."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        raise HTTPException(status_code=401, detail="Admin authentication required.")
    from app.services.dashboard_view import build_dashboard_view

    return build_dashboard_view(db, period_days=period, track_filter=track).model_dump()


@router.get("/api/search")
def admin_global_search(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    q: str = "",
):
    """Admin-only debounced search over candidate name, email, and phone."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        raise HTTPException(status_code=401, detail="Admin authentication required.")
    term = (q or "").strip()
    if len(term) < 2:
        return {"results": []}
    from sqlalchemy import or_
    from app.labels import get_track_label

    like = f"%{term}%"
    matches = (
        db.query(Candidate)
        .filter(
            Candidate.is_synthetic.is_(False),
            or_(
                Candidate.full_name.ilike(like),
                Candidate.email.ilike(like),
                Candidate.phone.ilike(like),
            ),
        )
        .order_by(Candidate.id.desc())
        .limit(8)
        .all()
    )
    return {
        "results": [
            {
                "id": c.id,
                "full_name": c.full_name,
                "email": c.email,
                "track_label": get_track_label(c.track),
                "url": f"/admin/candidates/{c.id}",
            }
            for c in matches
        ]
    }


@router.get("/export.csv")
def export_candidates_csv(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    track: str = "",
    exam_status: str = "",
    admin_status: str = "",
    q: str = "",
    min_score: str = "",
    max_score: str = "",
    skill: str = "",
    min_skill_pct: str = "",
    integrity_level: str = "",
    needs_review: str = "",
    quick_chip: str = "",
    date_from: str = "",
    date_to: str = "",
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    show_synthetic: bool = False,
):
    """Export the filtered candidate list as a downloadable CSV using CandidateListRowView."""
    if not _get_current_admin(request):
        raise HTTPException(status_code=401, detail="Admin authentication required.")

    from app.services.candidate_list_service import build_candidates_csv, query_candidate_rows

    needs_review_bool = str(needs_review).strip().lower() in ("1", "true", "yes", "on")
    result = query_candidate_rows(
        db=db,
        track=track,
        exam_status=exam_status,
        admin_status=admin_status,
        q=q,
        min_score=min_score,
        max_score=max_score,
        skill=skill,
        min_skill_pct=min_skill_pct,
        integrity_level=integrity_level,
        needs_review=needs_review_bool,
        quick_chip=quick_chip,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
        show_synthetic=show_synthetic,
    )
    csv_text = build_candidates_csv(result["rows"])
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="candidates_export.csv"'},
    )


_DETAIL_TABS = [
    ("overview", "Overview"),
    ("scores", "Scores"),
    ("skills", "Skills"),
    ("code", "Code"),
    ("integrity", "Integrity"),
    ("resume", "Resume"),
    ("notes", "Notes"),
]
_DETAIL_TAB_KEYS = {k for k, _ in _DETAIL_TABS}


def _render_candidate_detail(
    candidate_id: int,
    active_tab: str,
    request: Request,
    db: Session,
    settings: Settings,
):
    """Build single-source detail context and render the tabbed candidate detail page."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    if active_tab not in _DETAIL_TAB_KEYS:
        raise HTTPException(status_code=404, detail="Unknown candidate detail tab.")

    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    parsed_resume = json.loads(candidate.parsed_resume_json) if candidate.parsed_resume_json else None
    resume_confidence = json.loads(candidate.resume_confidence_json) if candidate.resume_confidence_json else None
    mcq_gen_report = (
        json.loads(candidate.mcq_generation_report_json)
        if candidate.mcq_generation_report_json
        else None
    )
    estimated_ability = (
        json.loads(session.estimated_ability_json)
        if session and session.estimated_ability_json
        else {}
    )
    weak_topics = (
        json.loads(session.weak_topics_json)
        if session and session.weak_topics_json
        else []
    )
    adaptive_logs = (
        db.query(AdaptiveAuditLog)
        .filter(AdaptiveAuditLog.candidate_id == candidate.id)
        .order_by(AdaptiveAuditLog.order_index.asc())
        .all()
    )
    skill_report_row = db.query(SkillReport).filter(SkillReport.candidate_id == candidate.id).first()
    skill_report = None
    if skill_report_row:
        skill_report = {
            "scores": json.loads(skill_report_row.skill_scores_json),
            "signals": json.loads(skill_report_row.resume_signals_json),
            "narrative": json.loads(skill_report_row.narrative_json),
            "version": skill_report_row.report_version,
            "model_name": skill_report_row.model_name,
        }

    mcq_rows = (
        db.query(CandidateMCQ, MCQQuestion)
        .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    mcq_details = [
        {
            "order_index": a.order_index,
            "source_type": a.source_type,
            "track": q.track,
            "primary_skill": q.primary_skill or "-",
            "topic": q.topic,
            "guard_status": q.guard_status,
            "question_text": q.question_text,
            "options": json.loads(a.shuffled_options_json),
            "selected_index": a.selected_index,
            "correct_index": a.correct_index,
            "is_correct": a.is_correct,
            "explanation": q.explanation,
            "resume_detail_used": (
                q.source_fact
                if getattr(q, "source_fact", None)
                else ("Generated from candidate resume" if a.source_type in ("resume", "resume_generated") else "Not applicable")
            ),
            "stage_number": getattr(a, "stage_number", 1),
            "active_view_sec": round((getattr(a, "active_view_ms", 0) or 0) / 1000.0, 1),
            "answer_change_count": getattr(a, "answer_change_count", 0) or 0,
        }
        for a, q in mcq_rows
    ]

    mcq_source_counts = {
        "llm_resume": sum(1 for d in mcq_details if d["source_type"] == "resume"),
        "bank_fallback": sum(1 for d in mcq_details if d["source_type"] == "resume_fallback"),
        "standard_bank": sum(1 for d in mcq_details if d["source_type"] == "bank"),
        "resume_generated": sum(1 for d in mcq_details if d["source_type"] == "resume"),
        "resume_linked_bank": sum(1 for d in mcq_details if d["source_type"] == "resume_fallback"),
    }

    from app.models.mcq import GenerationAttempt
    from app.services.runtime_settings import get_job_model
    job_models = {
        "resume_parse": get_job_model("resume_parse_model", db),
        "question_generation": get_job_model("question_generation_model", db),
        "verification": get_job_model("verification_model", db),
        "track_classification": get_job_model("track_classification_model", db),
        "embedding": get_job_model("embedding_model", db),
    }
    generation_attempts = (
        db.query(GenerationAttempt)
        .filter(GenerationAttempt.candidate_id == candidate.id)
        .order_by(GenerationAttempt.attempt_number.asc(), GenerationAttempt.id.asc())
        .all()
    )
    ollama_reachable = False
    try:
        import httpx
        with httpx.Client(timeout=1.5) as hc:
            r = hc.get(f"{get_settings().ollama_base_url.rstrip('/')}/api/tags")
            ollama_reachable = r.status_code == 200
    except Exception:
        ollama_reachable = False

    coding_rows = (
        db.query(CandidateCodingProblem, CodingProblem)
        .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
        .filter(CandidateCodingProblem.candidate_id == candidate.id)
        .order_by(CandidateCodingProblem.order_index.asc())
        .all()
    )

    tab_events = (
        db.query(TabSwitchEvent)
        .filter(TabSwitchEvent.candidate_id == candidate.id)
        .order_by(TabSwitchEvent.occurred_at.asc())
        .all()
    )

    mcq_duration = _compute_duration_minutes(
        session.mcq_started_at if session else None,
        session.mcq_submitted_at if session else None,
    )
    coding_duration = _compute_duration_minutes(
        session.coding_started_at if session else None,
        session.coding_submitted_at if session else None,
    )

    from app.services.code_history import (
        get_assignment_code_history,
        get_assignment_run_summary,
        get_candidate_run_totals,
        normalize_code_tokens,
    )

    integrity = compute_integrity_indicator(db, candidate.id)
    feedback = db.query(ReviewerFeedback).filter(ReviewerFeedback.candidate_id == candidate.id).first()
    code_histories = {assign.id: get_assignment_code_history(db, assign.id) for assign, _ in coding_rows}
    run_summaries = {
        assign.id: get_assignment_run_summary(db, assign.id, session.coding_started_at if session else None)
        for assign, _ in coding_rows
    }
    candidate_run_totals = get_candidate_run_totals(db, candidate.id)
    coding_meta = {}
    for assign, prob in coding_rows:
        sub_code = assign.submitted_code or ""
        sub_hash, _, _ = normalize_code_tokens(sub_code, problem_type=prob.problem_type)
        start_hash, _, _ = normalize_code_tokens(prob.starter_code or "", problem_type=prob.problem_type)
        unchanged = (not sub_code.strip()) or (sub_hash == start_hash)
        raw_test_rows = json.loads(assign.test_results_json) if getattr(assign, "test_results_json", None) else []
        test_rows = []
        for r in raw_test_rows:
            if not isinstance(r, dict):
                continue
            status_raw = str(r.get("status", "")).lower().strip()
            is_pass = bool(r.get("passed")) if "passed" in r else (status_raw == "pass" or status_raw == "passed")
            exp_raw = r.get("expected_output") if "expected_output" in r else r.get("expected")
            act_raw = r.get("actual_output") if "actual_output" in r else r.get("actual")
            err_raw = r.get("error_message") if "error_message" in r else r.get("error")
            test_rows.append(
                {
                    "visibility": str(r.get("visibility") or "hidden").title(),
                    "status": "pass" if is_pass else (status_raw or "fail"),
                    "passed": is_pass,
                    "expected": str(exp_raw) if exp_raw not in (None, "") else "Not stored",
                    "actual": str(act_raw) if act_raw not in (None, "") else "Not stored",
                    "error": str(err_raw or ""),
                }
            )
        passed_all = sum(1 for r in test_rows if r["passed"])
        from app.services.admin_view import format_sql_pretty

        ref_sol = prob.reference_solution or ""
        if prob.problem_type == "sql" and ref_sol:
            ref_sol = format_sql_pretty(ref_sol)
        coding_meta[assign.id] = {
            "starter_unchanged": unchanged,
            "test_rows": test_rows,
            "all_tests_passed": passed_all,
            "all_tests_total": len(test_rows),
            "formatted_reference_solution": ref_sol,
        }

    from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
    from app.services.section_service import compute_weighted_total

    section_scores = compute_weighted_total(db, session)
    aptitude_rows = (
        db.query(CandidateMCQ, MCQQuestion)
        .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "aptitude")
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    aptitude_details = [
        {
            "order_index": a.order_index,
            "category": q.category or q.topic,
            "question_text": q.question_text,
            "options": json.loads(a.shuffled_options_json),
            "selected_index": a.selected_index,
            "correct_index": a.correct_index,
            "is_correct": a.is_correct,
        }
        for a, q in aptitude_rows
    ]
    theory_rows = (
        db.query(CandidateTheoryAnswer, TheoryQuestion)
        .join(TheoryQuestion, CandidateTheoryAnswer.question_id == TheoryQuestion.id)
        .filter(CandidateTheoryAnswer.candidate_id == candidate.id)
        .order_by(CandidateTheoryAnswer.order_index.asc())
        .all()
    )
    from app.labels import (
        SOURCE_TYPE_LABELS,
        THEORY_AUDIT_ACTION_LABELS,
        describe_theory_flag,
        format_timestamp,
        humanize_enum,
    )
    from markupsafe import Markup, escape

    def _highlight_quotes(answer_text: str | None, quotes: list[str]) -> Markup:
        safe_text = str(escape(answer_text or "(No answer submitted)"))
        valid_quotes = sorted({str(qt).strip() for qt in quotes if str(qt).strip() and len(str(qt).strip()) >= 3}, key=len, reverse=True)
        for qt in valid_quotes:
            escaped_q = str(escape(qt))
            if escaped_q:
                pattern = re.compile(re.escape(escaped_q), re.IGNORECASE)
                safe_text = pattern.sub(lambda m: f'<mark class="evidence-mark">{m.group(0)}</mark>', safe_text, count=1)
        return Markup(safe_text)

    display_tz = str(settings.display_timezone)
    theory_details = []
    for ans, q in theory_rows:
        kp_list = json.loads(ans.key_point_results_json) if ans.key_point_results_json else json.loads(q.key_points_json)
        flags = json.loads(ans.flags_json) if ans.flags_json else []
        flag_items = [describe_theory_flag(f) for f in flags]
        q_max = float(ans.max_score) if ans.max_score is not None else 0.0
        eff = ans.override_score if ans.override_score is not None else ans.final_score
        eff_val = float(eff) if eff is not None else 0.0
        pct = round((eff_val / q_max) * 100.0, 1) if q_max > 0 else 0.0
        if ans.override_score is not None:
            formula_line = f"HR override: {float(ans.override_score):.2f} / {q_max:.2f} (AI average was {float(ans.final_score or 0.0):.2f})"
        elif ans.pass1_score is not None and ans.pass2_score is not None:
            formula_line = f"Average of Pass 1 ({float(ans.pass1_score):.2f}) and Pass 2 ({float(ans.pass2_score):.2f}) = {eff_val:.2f} / {q_max:.2f} ({pct:.1f}%)"
        else:
            formula_line = f"Score: {eff_val:.2f} / {q_max:.2f} ({pct:.1f}%)"
        quotes = [str(kp.get("evidence_quote", "")).strip() for kp in kp_list if isinstance(kp, dict) and kp.get("evidence_quote")]
        override_ts_disp, override_ts_utc = format_timestamp(ans.override_at, display_tz) if ans.override_at else ("", "")
        theory_details.append(
            {
                "answer": ans,
                "question": q,
                "key_points": kp_list,
                "flags": flags,
                "flag_items": flag_items,
                "effective_score": eff,
                "pct": pct,
                "formula_line": formula_line,
                "highlighted_answer": _highlight_quotes(ans.answer_text, quotes),
                "override_at_display": override_ts_disp,
                "override_at_utc": override_ts_utc,
                "last_regrade": None,
            }
        )
    theory_ans_ids = [ans.id for ans, _ in theory_rows]
    theory_audit_logs = []
    if theory_ans_ids:
        from app.models.app_setting import AdminAuditLog

        raw_logs = (
            db.query(AdminAuditLog)
            .filter(
                AdminAuditLog.target_type == "candidate_theory_answer",
                AdminAuditLog.target_id.in_(theory_ans_ids),
            )
            .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
            .all()
        )
        ans_order_map = {ans.id: ans.order_index for ans, _ in theory_rows}
        for lg in raw_logs:
            det = json.loads(lg.details_json) if lg.details_json else {}
            theory_audit_logs.append(
                {
                    "created_at": lg.created_at,
                    "admin_username": lg.admin_username,
                    "action_type": lg.action_type,
                    "question_order": ans_order_map.get(lg.target_id, lg.target_id),
                    "old_score": det.get("old_score"),
                    "new_score": det.get("new_score"),
                    "reason": lg.reason,
                }
            )

    from app.services.admin_view import build_candidate_detail_view

    for d in mcq_details:
        d["source_label"] = humanize_enum(SOURCE_TYPE_LABELS, d.get("source_type"), kind="source_type")
    latest_regrade_by_ans: dict[int, dict[str, object]] = {}
    for lg in theory_audit_logs:
        disp_ts, utc_ts = format_timestamp(lg.get("created_at"), display_tz)
        lg["created_display"] = disp_ts
        lg["created_utc"] = utc_ts
        lg["action_label"] = humanize_enum(THEORY_AUDIT_ACTION_LABELS, lg.get("action_type"), kind="audit_action")
        if lg.get("action_type") == "theory_regrade":
            q_ord = lg.get("question_order")
            if q_ord not in latest_regrade_by_ans:
                latest_regrade_by_ans[q_ord] = lg
    for td in theory_details:
        q_ord = td["answer"].order_index
        if q_ord in latest_regrade_by_ans:
            td["last_regrade"] = latest_regrade_by_ans[q_ord]

    detail_view = build_candidate_detail_view(
        db,
        candidate,
        session,
        mcq_rows=mcq_rows,
        mcq_gen_report=mcq_gen_report,
        resume_confidence_raw=resume_confidence,
        job_models=job_models,
        ollama_reachable=ollama_reachable,
    )

    from app.models.app_setting import AdminAuditLog
    from app.services.dashboard_view import get_attention_counts

    raw_cand_logs = (
        db.query(AdminAuditLog)
        .filter(
            AdminAuditLog.target_type == "candidate",
            AdminAuditLog.target_id == candidate.id,
        )
        .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
        .all()
    )
    candidate_audit_logs = []
    for clg in raw_cand_logs:
        disp_ts, utc_ts = format_timestamp(clg.created_at, display_tz)
        candidate_audit_logs.append(
            {
                "created_display": disp_ts,
                "created_utc": utc_ts,
                "admin_username": clg.admin_username,
                "action_label": clg.action_type.replace("_", " ").title(),
                "reason": clg.reason,
                "details": clg.details_json,
            }
        )

    attention = get_attention_counts(db)
    from app.models.practical import PracticalInvite, PracticalReview, PracticalSubmission
    from app.services.practical_service import DELIVERABLES_SPEC, SALESFORCE_RUBRIC_ITEMS, get_rubric_weights

    practical_invite = db.query(PracticalInvite).filter(PracticalInvite.candidate_id == candidate.id).first()
    practical_submissions_raw = (
        db.query(PracticalSubmission)
        .filter(PracticalSubmission.candidate_id == candidate.id)
        .order_by(PracticalSubmission.version.desc())
        .all()
    )
    practical_submissions = [
        {
            "id": s.id,
            "version": s.version,
            "started_at": s.started_at,
            "submitted_at": s.submitted_at,
            "files": json.loads(s.files_json or "{}"),
            "links": json.loads(s.links_json or "{}"),
            "notes": s.notes,
        }
        for s in practical_submissions_raw
    ]
    practical_review_row = db.query(PracticalReview).filter(PracticalReview.candidate_id == candidate.id).first()
    practical_review = (
        {
            "reviewer": practical_review_row.reviewer,
            "rubric_scores": json.loads(practical_review_row.rubric_scores_json or "{}"),
            "deliverables_check": json.loads(practical_review_row.deliverables_check_json or "{}"),
            "total_percent": practical_review_row.total_percent,
            "verdict": practical_review_row.verdict,
            "notes": practical_review_row.notes,
            "updated_at": practical_review_row.updated_at,
        }
        if practical_review_row
        else None
    )
    practical_weights = get_rubric_weights(db)
    practical_link = request.query_params.get("practical_link", "")

    detail_tabs = [
        {
            "key": k,
            "label": lbl,
            "href": f"/admin/candidates/{candidate.id}/{k}",
            "active": k == active_tab,
        }
        for k, lbl in _DETAIL_TABS
    ]

    return templates.TemplateResponse(
        request=request,
        name="admin/candidate_detail.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "page_title": candidate.full_name,
            "active_nav": "candidates",
            "nav_alerts": attention.model_dump(),
            "nav_alerts_total": attention.total,
            "active_tab": active_tab,
            "detail_tabs": detail_tabs,
            "candidate": candidate,
            "session": session,
            "view": detail_view,
            "section_scores": section_scores,
            "aptitude_details": aptitude_details,
            "theory_details": theory_details,
            "theory_audit_logs": theory_audit_logs,
            "candidate_audit_logs": candidate_audit_logs,
            "parsed_resume": parsed_resume,
            "resume_confidence": resume_confidence,
            "mcq_gen_report": mcq_gen_report,
            "mcq_details": mcq_details,
            "mcq_source_counts": mcq_source_counts,
            "generation_attempts": generation_attempts,
            "job_models": job_models,
            "ollama_reachable": ollama_reachable,
            "coding_rows": coding_rows,
            "code_histories": code_histories,
            "run_summaries": run_summaries,
            "candidate_run_totals": candidate_run_totals,
            "coding_meta": coding_meta,
            "practical_invite": practical_invite,
            "practical_submissions": practical_submissions,
            "practical_review": practical_review,
            "practical_rubric_items": SALESFORCE_RUBRIC_ITEMS,
            "practical_deliverables": DELIVERABLES_SPEC,
            "practical_weights": practical_weights,
            "practical_link": practical_link,
            "tab_events": tab_events,
            "integrity": integrity,
            "feedback": feedback,
            "estimated_ability": estimated_ability,
            "weak_topics": weak_topics,
            "adaptive_logs": adaptive_logs,
            "skill_report": skill_report,
            "hr_summary": __import__("app.services.admin_view", fromlist=["build_candidate_hr_summary"]).build_candidate_hr_summary(detail_view, integrity, skill_report),
            "mcq_duration": mcq_duration,
            "coding_duration": coding_duration,
        },
    )


@router.get("/candidates/{candidate_id}", response_class=HTMLResponse)
def admin_candidate_detail(
    candidate_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Display candidate detail defaulting to the Overview tab."""
    return _render_candidate_detail(candidate_id, "overview", request, db, settings)


@router.get("/candidates/{candidate_id}/{tab}", response_class=HTMLResponse)
def admin_candidate_detail_tab(
    candidate_id: int,
    tab: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Display a specific tab of the candidate detail page."""
    return _render_candidate_detail(candidate_id, tab, request, db, settings)


@router.get("/candidates/{candidate_id}/code-history/{assignment_id}")
def admin_get_code_history(
    candidate_id: int,
    assignment_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    v_a: int | None = None,
    v_b: int | None = None,
):
    """Admin-only JSON endpoint returning code revision history and optional diff between two versions."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.services.code_history import compute_version_diff, get_assignment_code_history

    assign = (
        db.query(CandidateCodingProblem)
        .filter(
            CandidateCodingProblem.id == assignment_id,
            CandidateCodingProblem.candidate_id == candidate_id,
        )
        .first()
    )
    if not assign:
        raise HTTPException(status_code=404, detail="Coding assignment not found.")

    history = get_assignment_code_history(db, assignment_id)
    if v_a is not None and v_b is not None:
        versions = {v["version"]: v["code"] for v in history["versions"]}
        if v_a in versions and v_b in versions:
            history["diff"] = compute_version_diff(versions[v_a], versions[v_b])
    return history


@router.post("/candidates/{candidate_id}/status")
def update_candidate_admin_status(
    candidate_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    status: str = Form(...),
):
    """Shortlist, hold, reject, or reset a candidate's admin review status."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    if status not in ("PENDING", "SHORTLISTED", "ON_HOLD", "REJECTED"):
        raise HTTPException(status_code=400, detail="Invalid status value.")

    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    from app.models.app_setting import AdminAuditLog
    from app.services.dashboard_view import invalidate_dashboard_cache

    prev_status = candidate.admin_status
    candidate.admin_status = status
    db.add(
        AdminAuditLog(
            admin_username=str(admin_user),
            action_type="status_update",
            target_type="candidate",
            target_id=candidate.id,
            details_json=json.dumps({"previous_status": prev_status, "new_status": status}),
            reason="Admin decision update",
        )
    )
    db.commit()
    invalidate_dashboard_cache()
    logger.info("Admin updated candidate id=%s status=%s", candidate.id, status)
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}", status_code=303)


@router.post("/theory/{answer_id}/override")
def admin_override_theory_score(
    answer_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    score: float = Form(...),
    reason: str = Form(""),
):
    """Override a candidate's theory answer score with an audit log entry."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    if not reason.strip():
        raise HTTPException(status_code=400, detail="Override reason is required.")
    from app.services.theory_grader import override_theory_score

    ans = override_theory_score(db, answer_id, score, reason, admin_user)
    return RedirectResponse(url=f"/admin/candidates/{ans.candidate_id}", status_code=303)


@router.post("/theory/{answer_id}/regrade")
def admin_regrade_theory_answer(
    answer_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Re-run dual-pass LLM grading on a single theory answer and log the action."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    from app.services.theory_grader import regrade_theory_answer

    ans = regrade_theory_answer(db, answer_id, admin_user)
    return RedirectResponse(url=f"/admin/candidates/{ans.candidate_id}", status_code=303)


@router.get("/questions", response_class=HTMLResponse)
def admin_questions_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    track: str = "",
    source_type: str = "",
    review_status: str = "",
    quality_flag: str = "",
    section_type: str = "",
):
    """Question bank management, human review workflow, and quality statistics."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.models.theory import TheoryQuestion
    from app.services.section_service import get_section_pool_warnings

    mcq_query = db.query(MCQQuestion)
    if section_type in ("technical_mcq", "aptitude"):
        mcq_query = mcq_query.filter(MCQQuestion.section_type == section_type)
    if track:
        mcq_query = mcq_query.filter(MCQQuestion.track == track)
    if source_type:
        mcq_query = mcq_query.filter(MCQQuestion.source_type == source_type)
    if review_status:
        mcq_query = mcq_query.filter(MCQQuestion.review_status == review_status)
    if quality_flag:
        mcq_query = mcq_query.filter(MCQQuestion.quality_flag == quality_flag)

    mcqs = [] if section_type == "theory" else mcq_query.order_by(MCQQuestion.id.desc()).all()
    stats_map = update_question_statistics(db, question_ids=[q.id for q in mcqs]) if mcqs else {}
    mcq_items = [
        {
            "obj": q,
            "options": json.loads(q.options_json),
            "stats": stats_map.get(q.id, {}),
        }
        for q in mcqs
    ]

    theory_query = db.query(TheoryQuestion)
    if track:
        theory_query = theory_query.filter(TheoryQuestion.track == track)
    theory_items = (
        theory_query.order_by(TheoryQuestion.id.desc()).all()
        if section_type in ("", "theory")
        else []
    )

    coding_query = db.query(CodingProblem)
    if track:
        coding_query = coding_query.filter(CodingProblem.track == track)
    coding_problems = coding_query.order_by(CodingProblem.id.desc()).all()
    pool_warnings = get_section_pool_warnings(db)

    return templates.TemplateResponse(
        request=request,
        name="admin_questions.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "tracks": ALLOWED_TRACKS,
            "selected_track": track,
            "selected_source": source_type,
            "selected_review_status": review_status,
            "selected_quality_flag": quality_flag,
            "selected_section_type": section_type,
            "mcq_items": mcq_items,
            "theory_items": theory_items,
            "coding_problems": coding_problems,
            "pool_warnings": pool_warnings,
            **_admin_shell_ctx(db, "questions", "Question Bank"),
        },
    )


@router.post("/questions/mcq/add")
def admin_add_mcq(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    track: str = Form(...),
    topic: str = Form(...),
    difficulty: str = Form("medium"),
    question_text: str = Form(...),
    option_0: str = Form(...),
    option_1: str = Form(...),
    option_2: str = Form(...),
    option_3: str = Form(...),
    correct_index: int = Form(...),
    explanation: str = Form(""),
):
    """Add a new curated MCQ to the question bank."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    options = [option_0.strip(), option_1.strip(), option_2.strip(), option_3.strip()]
    row = MCQQuestion(
        track=track,
        topic=topic.strip(),
        difficulty=difficulty,
        source_type="bank",
        question_text=question_text.strip(),
        options_json=json.dumps(options),
        correct_index=max(0, min(3, correct_index)),
        explanation=explanation.strip(),
        is_active=True,
        review_status="approved",
        needs_admin_review=False,
    )
    db.add(row)
    db.commit()
    return RedirectResponse(url="/admin/questions", status_code=303)


@router.post("/questions/mcq/{qid}/edit")
def admin_edit_mcq(
    qid: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    question_text: str = Form(...),
    option_0: str = Form(...),
    option_1: str = Form(...),
    option_2: str = Form(...),
    option_3: str = Form(...),
    correct_index: int = Form(...),
):
    """Edit an existing MCQ's text, options, or correct answer."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    q = db.query(MCQQuestion).filter(MCQQuestion.id == qid).first()
    if not q:
        raise HTTPException(status_code=404, detail="MCQ not found.")

    q.question_text = question_text.strip()
    q.options_json = json.dumps(
        [option_0.strip(), option_1.strip(), option_2.strip(), option_3.strip()]
    )
    q.correct_index = max(0, min(3, correct_index))
    db.commit()
    return RedirectResponse(url="/admin/questions", status_code=303)


@router.post("/questions/mcq/{qid}/toggle")
def admin_toggle_mcq(
    qid: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Enable or disable an MCQ in the bank."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    q = db.query(MCQQuestion).filter(MCQQuestion.id == qid).first()
    if not q:
        raise HTTPException(status_code=404, detail="MCQ not found.")

    q.is_active = not q.is_active
    db.commit()
    return RedirectResponse(url="/admin/questions", status_code=303)


@router.post("/questions/mcq/{qid}/review")
def admin_review_mcq(
    qid: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    review_status: str = Form(...),
):
    """Approve, retire, or mark an MCQ as pending in the human review workflow."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    if review_status not in ("pending", "approved", "retired"):
        raise HTTPException(status_code=400, detail="Invalid review_status.")

    q = db.query(MCQQuestion).filter(MCQQuestion.id == qid).first()
    if not q:
        raise HTTPException(status_code=404, detail="MCQ not found.")

    q.review_status = review_status
    if review_status == "approved":
        q.needs_admin_review = False
        q.is_active = True
    elif review_status == "retired":
        q.is_active = False
    db.commit()
    return RedirectResponse(url="/admin/questions", status_code=303)


@router.post("/questions/coding/{pid}/toggle")
def admin_toggle_coding_problem(
    pid: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Enable or disable a coding problem in the bank."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    prob = db.query(CodingProblem).filter(CodingProblem.id == pid).first()
    if not prob:
        raise HTTPException(status_code=404, detail="Coding problem not found.")

    prob.is_active = not prob.is_active
    db.commit()
    return RedirectResponse(url="/admin/questions", status_code=303)


@router.get("/jobs", response_class=HTMLResponse)
def admin_jobs_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    status: str = "",
):
    """Display background job queue status, attempts, and errors for admins."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    query = db.query(BackgroundJob)
    if status:
        query = query.filter(BackgroundJob.status == status)
    jobs = query.order_by(BackgroundJob.id.desc()).limit(100).all()

    return templates.TemplateResponse(
        request=request,
        name="admin_jobs.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "jobs": jobs,
            "selected_status": status,
            **_admin_shell_ctx(db, "jobs", "Background Jobs"),
        },
    )


@router.post("/jobs/{job_id}/retry")
def admin_retry_job(
    job_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Re-enqueue a failed background job."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    retry_failed_job(db, job_id)
    return RedirectResponse(url="/admin/jobs", status_code=303)


@router.post("/candidates/{candidate_id}/legal-hold")
def toggle_candidate_legal_hold(
    candidate_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Toggle legal_hold flag to protect a candidate from automated retention cleanup."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    candidate.legal_hold = not candidate.legal_hold
    db.commit()
    logger.info("Admin toggled legal_hold=%s for candidate id=%s", candidate.legal_hold, candidate.id)
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}", status_code=303)


@router.post("/candidates/{candidate_id}/resume-edit")
def admin_edit_candidate_resume(
    candidate_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    skills_csv: str = Form(""),
    projects_json: str = Form("[]"),
):
    """Allow HR/admin to manually correct parsed resume skills and projects."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    from app.schemas.resume import ParsedResume, ProjectItem

    raw_projects = json.loads(projects_json or "[]")
    projects = [ProjectItem.model_validate(p) for p in raw_projects]
    skills = [s.strip() for s in skills_csv.split(",") if s.strip()]
    existing = json.loads(candidate.parsed_resume_json) if candidate.parsed_resume_json else {}
    updated = ParsedResume(skills=skills, projects=projects, education=existing.get("education", []))

    candidate.parsed_resume_json = updated.model_dump_json()
    candidate.resume_status = "READY"
    candidate.resume_corrected = True
    candidate.resume_needs_review = False
    db.commit()
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}", status_code=303)


@router.post("/candidates/{candidate_id}/skill-report/generate")
def admin_generate_skill_report(
    candidate_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Generate or refresh a candidate's Skill Gap Report from the Admin UI."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    generate_and_store_skill_report(db, candidate)
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}", status_code=303)


@router.post("/candidates/{candidate_id}/feedback")
def admin_save_reviewer_feedback(
    candidate_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    correctness_score: int = Form(...),
    readability_score: int = Form(...),
    approach_score: int = Form(...),
    comments: str = Form(""),
):
    """Save or update human reviewer rubric scores and comments separate from automatic scores."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    existing = db.query(ReviewerFeedback).filter(ReviewerFeedback.candidate_id == candidate_id).first()
    c_score = max(1, min(5, correctness_score))
    r_score = max(1, min(5, readability_score))
    a_score = max(1, min(5, approach_score))

    if existing:
        existing.reviewer_username = admin_user
        existing.correctness_score = c_score
        existing.readability_score = r_score
        existing.approach_score = a_score
        existing.comments = comments.strip()
    else:
        db.add(
            ReviewerFeedback(
                candidate_id=candidate_id,
                reviewer_username=admin_user,
                correctness_score=c_score,
                readability_score=r_score,
                approach_score=a_score,
                comments=comments.strip(),
            )
        )
    db.commit()
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}", status_code=303)


@router.post("/candidates/{candidate_id}/extra-time")
def admin_set_extra_time(
    candidate_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    extra_time_minutes: int = Form(0),
):
    """Configure accessibility extra-time accommodation (in minutes) for a candidate."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    candidate.extra_time_minutes = max(0, min(120, extra_time_minutes))
    db.commit()
    return RedirectResponse(url=f"/admin/candidates/{candidate_id}", status_code=303)


@router.get("/analytics", response_class=HTMLResponse)
def admin_analytics_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Display portal-wide funnel, score distributions, flagged questions, and cohort skills."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    analytics = compute_portal_analytics(db)
    return templates.TemplateResponse(
        request=request,
        name="admin/analytics.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "analytics": analytics,
            "tracks": ALLOWED_TRACKS,
            **_admin_shell_ctx(db, "analytics", "Analytics"),
        },
    )


@router.post("/retention/run")
def admin_run_retention(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    dry_run: str = Form("true"),
):
    """Trigger data retention cleanup (or dry-run) manually from the Admin UI."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    is_dry_run = dry_run.lower() != "false"
    result = purge_expired_candidates(db, dry_run=is_dry_run)
    return RedirectResponse(
        url=f"/admin/jobs?retention_msg=dry_run%3D{result['dry_run']}%2Cremoved%3D{result['removed_count']}%2Cskipped_hold%3D{result['skipped_legal_hold']}",
        status_code=303,
    )


@router.get("/skills", response_class=HTMLResponse)
def admin_skills_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Admin Skill Taxonomy editor and untagged question/problem audit screen."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    skills = db.query(SkillTaxonomy).order_by(SkillTaxonomy.track.asc(), SkillTaxonomy.skill_name.asc()).all()
    untagged = find_untagged_items(db)

    return templates.TemplateResponse(
        request=request,
        name="admin_skills.html",
        context={
            "settings": settings,
            "admin_user": admin_user,
            "tracks": ALLOWED_TRACKS,
            "skills": skills,
            "untagged": untagged,
            **_admin_shell_ctx(db, "skills", "Skills and Tags"),
        },
    )


@router.post("/skills/add")
def admin_add_skill(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    track: str = Form(...),
    skill_name: str = Form(...),
    description: str = Form(""),
):
    """Add a new skill to a track's taxonomy."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    cleaned_name = skill_name.strip()
    if cleaned_name and track in ALLOWED_TRACKS:
        existing = (
            db.query(SkillTaxonomy)
            .filter(SkillTaxonomy.track == track, SkillTaxonomy.skill_name == cleaned_name)
            .first()
        )
        if not existing:
            db.add(
                SkillTaxonomy(
                    track=track,
                    skill_name=cleaned_name,
                    description=description.strip(),
                    is_core=True,
                    is_active=True,
                )
            )
            db.commit()
    return RedirectResponse(url="/admin/skills", status_code=303)


@router.post("/skills/{skill_id}/toggle")
def admin_toggle_skill(
    skill_id: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Enable or disable a skill in the taxonomy."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    row = db.query(SkillTaxonomy).filter(SkillTaxonomy.id == skill_id).first()
    if row:
        row.is_active = not row.is_active
        db.commit()
    return RedirectResponse(url="/admin/skills", status_code=303)


@router.get("/guard", response_class=HTMLResponse)
def admin_track_guard_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Admin screen listing Track Guard failures and missing/invalid track tags."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.services.track_guard import VALID_TRACKS

    failed_mcqs = (
        db.query(MCQQuestion)
        .filter(
            (MCQQuestion.guard_status == "failed")
            | (MCQQuestion.primary_skill.is_(None))
            | (MCQQuestion.primary_skill == "")
            | (~MCQQuestion.track.in_(VALID_TRACKS))
        )
        .order_by(MCQQuestion.id.desc())
        .all()
    )
    failed_coding = (
        db.query(CodingProblem)
        .filter(
            (CodingProblem.guard_status == "failed")
            | (CodingProblem.primary_skill.is_(None))
            | (CodingProblem.primary_skill == "")
            | (~CodingProblem.track.in_(VALID_TRACKS))
        )
        .order_by(CodingProblem.id.desc())
        .all()
    )

    from app.models.track_scope import TrackScope
    from app.services.question_quality import audit_question_banks

    bank_audit = audit_question_banks(db)
    track_scopes = db.query(TrackScope).order_by(TrackScope.track.asc()).all()

    return templates.TemplateResponse(
        request=request,
        name="admin_guard.html",
        context={
            "settings": get_settings(),
            "admin_user": admin_user,
            "failed_mcqs": failed_mcqs,
            "failed_coding": failed_coding,
            "valid_tracks": VALID_TRACKS,
            "bank_audit": bank_audit,
            "track_scopes": track_scopes,
            **_admin_shell_ctx(db, "guard", "Track Guard"),
        },
    )


@router.post("/guard/mcq/{qid}/retag")
def admin_retag_mcq(
    qid: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    track: Annotated[str, Form()],
    topic: Annotated[str, Form()],
    primary_skill: Annotated[str, Form()],
):
    """Re-tag an MCQ and re-run the Track Guard check."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.services.track_guard import check_mcq_rules_and_keywords, normalize_topic

    q = db.query(MCQQuestion).filter(MCQQuestion.id == qid).first()
    if q:
        q.track = track.strip()
        q.topic = normalize_topic(q.track, topic.strip())
        q.primary_skill = primary_skill.strip()
        res = check_mcq_rules_and_keywords(
            db,
            track=q.track,
            topic=q.topic,
            primary_skill=q.primary_skill,
            question_text=q.question_text,
            options=json.loads(q.options_json),
            correct_index=q.correct_index,
            difficulty_level=q.difficulty_level,
            explanation=q.explanation,
            source_type=q.source_type,
        )
        q.guard_status = "passed" if res.passed else "failed"
        q.guard_reason = "; ".join(res.reasons)
        if res.passed:
            q.is_active = True
            q.needs_admin_review = False
        db.commit()
    return RedirectResponse(url="/admin/guard", status_code=303)


@router.post("/guard/mcq/{qid}/retire")
def admin_retire_guard_mcq(
    qid: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Retire a flagged MCQ from the active pool."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    q = db.query(MCQQuestion).filter(MCQQuestion.id == qid).first()
    if q:
        q.is_active = False
        q.review_status = "retired"
        db.commit()
    return RedirectResponse(url="/admin/guard", status_code=303)


@router.post("/guard/coding/{pid}/retire")
def admin_retire_guard_coding(
    pid: int,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Retire a flagged coding problem from the active pool."""
    if not _get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    p = db.query(CodingProblem).filter(CodingProblem.id == pid).first()
    if p:
        p.is_active = False
        p.review_status = "retired"
        db.commit()
    return RedirectResponse(url="/admin/guard", status_code=303)


@router.post("/track-blueprint")
def admin_update_track_blueprint(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    track: Annotated[str, Form()],
    mcq_count: Annotated[int, Form()],
    coding_count: Annotated[int, Form()],
    next_url: Annotated[str, Form()] = "/admin/guard",
):
    """Update configurable per-track MCQ and coding counts with audit logging."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.models.app_setting import SettingAuditLog
    from app.models.track_scope import TrackScope
    from app.services.runtime_settings import get_runtime_setting

    allowed_mcqs = get_runtime_setting(db, "mcq_allowed_counts", [10, 12, 15])
    c_min = int(get_runtime_setting(db, "coding_count_min", 2))
    c_max = int(get_runtime_setting(db, "coding_count_max", 4))

    scope = db.query(TrackScope).filter(TrackScope.track == track.strip()).first()
    if scope:
        old_val = {"mcq_count": scope.mcq_count, "coding_count": scope.coding_count}
        new_mcq = int(mcq_count)
        if allowed_mcqs and new_mcq not in allowed_mcqs:
            new_mcq = min(allowed_mcqs, key=lambda x: abs(x - new_mcq))
        new_coding = max(c_min, min(c_max, int(coding_count)))
        if old_val["mcq_count"] != new_mcq or old_val["coding_count"] != new_coding:
            scope.mcq_count = new_mcq
            scope.coding_count = new_coding
            db.add(
                SettingAuditLog(
                    setting_key=f"track_blueprint:{scope.track}",
                    old_value_json=json.dumps(old_val),
                    new_value_json=json.dumps({"mcq_count": new_mcq, "coding_count": new_coding}),
                    changed_by=admin_user,
                )
            )
            db.commit()
    target_redirect = "/admin/settings" if next_url == "/admin/settings" else "/admin/guard"
    return RedirectResponse(url=target_redirect, status_code=303)


@router.get("/settings", response_class=HTMLResponse)
def admin_settings_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Render the Admin Settings page with per-track counts, runtime settings, and audit trail."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.models.app_setting import AppSetting, SettingAuditLog
    from app.models.track_scope import TrackScope
    from app.services.runtime_settings import SETTING_SPECS, get_all_runtime_settings, seed_runtime_settings
    from app.services.track_scope_service import get_track_exam_blueprint

    seed_runtime_settings(db)
    current_vals = get_all_runtime_settings(db)
    rows = {r.key: r for r in db.query(AppSetting).all()}

    categories: dict[str, list[dict]] = {}
    for spec in SETTING_SPECS:
        row = rows.get(spec.key)
        categories.setdefault(spec.category, []).append(
            {
                "key": spec.key,
                "label": spec.label,
                "description": spec.description,
                "value_type": spec.value_type,
                "value": current_vals.get(spec.key, spec.default),
                "min_val": spec.min_val,
                "max_val": spec.max_val,
                "allowed_values": spec.allowed_values,
                "updated_by": row.updated_by if row else "system",
                "updated_at": row.updated_at.strftime("%Y-%m-%d %H:%M UTC") if row and row.updated_at else "-",
            }
        )

    track_rows = []
    for scope in db.query(TrackScope).order_by(TrackScope.track.asc()).all():
        mcq_c, mcq_m, cod_c, cod_m = get_track_exam_blueprint(db, scope.track)
        track_rows.append(
            {
                "track": scope.track,
                "display_name": scope.display_name,
                "mcq_count": scope.mcq_count,
                "coding_count": scope.coding_count,
                "mcq_minutes": mcq_m,
                "coding_minutes": cod_m,
            }
        )

    audit_logs = (
        db.query(SettingAuditLog)
        .order_by(SettingAuditLog.changed_at.desc(), SettingAuditLog.id.desc())
        .limit(50)
        .all()
    )

    from app.services.runtime_settings import get_settings_with_sources

    return templates.TemplateResponse(
        request,
        "admin_settings.html",
        {
            "settings": settings,
            "admin_user": admin_user,
            "categories": categories,
            "track_rows": track_rows,
            "allowed_mcq_counts": current_vals.get("mcq_allowed_counts", [10, 12, 15]),
            "coding_min": int(current_vals.get("coding_count_min", 2)),
            "coding_max": int(current_vals.get("coding_count_max", 4)),
            "audit_logs": audit_logs,
            "settings_sources": get_settings_with_sources(db),
            "saved": request.query_params.get("saved"),
            "error": request.query_params.get("error"),
            **_admin_shell_ctx(db, "settings", "Settings"),
        },
    )


@router.post("/settings")
async def admin_settings_update(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Validate and save runtime-tunable settings with audit trail."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)

    from app.services.runtime_settings import SPEC_BY_KEY, update_runtime_settings

    form = await request.form()
    updates: dict = {}
    for key, spec in SPEC_BY_KEY.items():
        if spec.value_type == "bool":
            updates[key] = key in form
        elif key in form:
            updates[key] = form[key]

    try:
        changed = update_runtime_settings(db, updates, admin_user=admin_user)
        return RedirectResponse(url=f"/admin/settings?saved={len(changed)}", status_code=303)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return RedirectResponse(url=f"/admin/settings?error={str(exc)[:120]}", status_code=303)


@router.get("/pool-health", response_class=HTMLResponse)
def admin_pool_health_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Admin Pool Health dashboard showing track x section readiness and critical gaps."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    from app.services.pool_health import evaluate_pool_health

    pool_health = evaluate_pool_health(db)
    return templates.TemplateResponse(
        request,
        "admin/pool_health.html",
        {
            "settings": settings,
            "admin_user": admin_user,
            "pool_health": pool_health,
            **_admin_shell_ctx(db, "questions", "Pool Health"),
        },
    )


@router.get("/system-health", response_class=HTMLResponse)
def admin_system_health_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Admin System Health page: DB readiness, pool health, job queue lag, and 7d AI resume-question rate."""
    admin_user = _get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=303)
    from datetime import timedelta
    from sqlalchemy import text as sa_text
    from app.models.job import BackgroundJob
    from app.services.pool_health import evaluate_pool_health

    db_info = {"dialect": db.bind.dialect.name if db.bind else "unknown", "journal_mode": "", "ok": True}
    try:
        db.execute(sa_text("SELECT 1"))
        if db_info["dialect"] == "sqlite":
            db_info["journal_mode"] = str(db.execute(sa_text("PRAGMA journal_mode")).scalar() or "")
    except Exception:
        db_info["ok"] = False

    pool_health = evaluate_pool_health(db)
    now = datetime.now(timezone.utc)
    cutoff_24h = now - timedelta(hours=24)
    cutoff_7d = now - timedelta(days=7)

    job_stats = {
        "pending": db.query(BackgroundJob).filter(BackgroundJob.status.in_(["queued", "pending", "retrying"])).count(),
        "running": db.query(BackgroundJob).filter(BackgroundJob.status == "running").count(),
        "failed": db.query(BackgroundJob).filter(BackgroundJob.status == "failed").count(),
        "completed_24h": db.query(BackgroundJob).filter(
            BackgroundJob.status == "completed",
            BackgroundJob.created_at >= cutoff_24h,
        ).count(),
    }

    recent_cands = db.query(Candidate).filter(
        Candidate.created_at >= cutoff_7d,
        Candidate.is_synthetic.is_(False),
    ).all()
    ai_ok = 0
    for c in recent_cands:
        rep = json.loads(c.mcq_generation_report_json) if c.mcq_generation_report_json else {}
        if int(rep.get("accepted_count", 0) or 0) >= 3:
            ai_ok += 1
    ai_total = len(recent_cands)
    ai_stats = {"ok": ai_ok, "total": ai_total, "pct": round((ai_ok / ai_total) * 100) if ai_total else 0}

    return templates.TemplateResponse(
        request,
        "admin/system_health.html",
        {
            "settings": settings,
            "admin_user": admin_user,
            "db_info": db_info,
            "pool_health": pool_health,
            "job_stats": job_stats,
            "ai_stats": ai_stats,
            **_admin_shell_ctx(db, "system_health", "System Health"),
        },
    )
