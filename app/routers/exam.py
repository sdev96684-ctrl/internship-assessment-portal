"""MCQ exam engine and proctoring event routes."""

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import BASE_DIR, Settings, get_settings
from app.database import get_db
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodingProblem, CodingRunLog
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.schemas.coding import (
    CodeRunRequest,
    CodeRunResponse,
    CodeSubmitResponse,
    CodingFinishResponse,
    CodingStateResponse,
    CandidateCodingProblemView,
    CodeSnapshotInput,
    SampleCaseView,
)
from app.schemas.exam import (
    AnswerSaveResponse,
    ExamStateResponse,
    LockStageResponse,
    MarkReviewInput,
    MCQAnswerInput,
    MCQSubmitResponse,
    ProctorEventInput,
    QuestionViewTimeInput,
)
from app.schemas.mcq import CandidateMCQView
from app.services.adaptive_engine import (
    lock_stage_and_advance,
    normalize_exam_mode,
    process_adaptive_answer_and_advance,
)
from app.services.aptitude_service import prepare_candidate_aptitude
from app.services.code_history import record_code_snapshot, record_coding_run_log
from app.services.coding_service import (
    assign_coding_problems,
    evaluate_and_save_submission,
    run_sample_cases,
)
from app.services.grader import (
    get_remaining_seconds,
    grade_aptitude_session,
    grade_mcq_session,
    is_deadline_expired,
)
from app.services.job_queue import enqueue_job
from app.services.rate_limiter import enforce_rate_limit
from app.services.section_guard import SectionExpiredError, accept_answer_seq, check_invariants, enforce_section_guard
from app.services.section_service import (
    freeze_session_sections,
    get_first_section_url,
    get_next_section_url,
    get_session_sections,
)
from app.services.theory_service import prepare_candidate_theory
from app.services.track_scope_service import get_track_exam_blueprint

logger = logging.getLogger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))

SESSION_COOKIE_NAME = "candidate_session"


def _get_candidate_or_none(request: Request, db: Session) -> Candidate | None:
    """Resolve current candidate from HttpOnly session cookie and enforce expiry."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    cand = db.query(Candidate).filter(Candidate.session_token == token).first()
    if not cand:
        return None
    if cand.session_expires_at is not None:
        exp = (
            cand.session_expires_at
            if cand.session_expires_at.tzinfo
            else cand.session_expires_at.replace(tzinfo=timezone.utc)
        )
        now = datetime.now(timezone.utc)
        if now > exp:
            return None
        # Slide session expiry forward on active traffic, capped by absolute max lifetime (never extends section deadlines)
        ttl_min = int(get_settings().candidate_session_ttl_minutes or 120)
        abs_max_min = int(getattr(get_settings(), "candidate_session_max_lifetime_minutes", 360) or 360)
        created = (
            cand.created_at
            if cand.created_at and cand.created_at.tzinfo
            else (cand.created_at.replace(tzinfo=timezone.utc) if cand.created_at else now)
        )
        abs_cap = created + timedelta(minutes=abs_max_min)
        desired_exp = min(now + timedelta(minutes=ttl_min), abs_cap)
        if (desired_exp - exp).total_seconds() > 300:
            cand.session_expires_at = desired_exp
            db.commit()
    return cand


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    return (request.client.host if request.client else "unknown")[:64]


def _get_or_create_exam_session(
    db: Session,
    candidate: Candidate,
    settings: Settings,
    client_ip: str | None = None,
) -> ExamSession:
    """Fetch existing ExamSession or initialize a new one with server-enforced MCQ deadline and track blueprint snapshot."""
    from app.services.runtime_settings import get_runtime_setting

    extra = max(0, candidate.extra_time_minutes or 0)
    mcq_cnt, mcq_mins, coding_cnt, coding_mins = get_track_exam_blueprint(
        db, candidate.track or "python", candidate_id=candidate.id
    )
    resolved_mode = str(get_runtime_setting(db, "exam_mode", settings.exam_mode))
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session is None:
        now = datetime.now(timezone.utc)
        session = ExamSession(
            candidate_id=candidate.id,
            exam_mode=resolved_mode,
            mcq_target_count=mcq_cnt,
            mcq_time_limit_minutes=mcq_mins,
            coding_target_count=coding_cnt,
            coding_time_limit_minutes=coding_mins,
            mcq_started_at=now,
            mcq_deadline_at=now + timedelta(minutes=mcq_mins + extra),
            last_ip=client_ip,
        )
        db.add(session)
        candidate.exam_status = "MCQ_IN_PROGRESS"
        db.commit()
        db.refresh(session)
        check_invariants(db, candidate, session, stage="open")
    elif session.mcq_started_at is None:
        now = datetime.now(timezone.utc)
        session.exam_mode = session.exam_mode or resolved_mode
        session.mcq_target_count = session.mcq_target_count or mcq_cnt
        session.mcq_time_limit_minutes = session.mcq_time_limit_minutes or mcq_mins
        session.coding_target_count = session.coding_target_count or coding_cnt
        session.coding_time_limit_minutes = session.coding_time_limit_minutes or coding_mins
        session.mcq_started_at = now
        session.mcq_deadline_at = now + timedelta(minutes=session.mcq_time_limit_minutes + extra)
        session.last_ip = session.last_ip or client_ip
        candidate.exam_status = "MCQ_IN_PROGRESS"
        db.commit()
        db.refresh(session)
        check_invariants(db, candidate, session, stage="open")
    return session


@router.get("/exam/takehome/{section_key}", response_class=HTMLResponse)
def takehome_stage_page(
    section_key: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Render untimed post-exam take-home stage placeholder for any registered takehome section."""
    from app.sections import get_section, is_valid_section

    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)
    if not is_valid_section(section_key):
        raise HTTPException(status_code=404, detail="Unknown section.")
    spec = get_section(section_key)
    if spec.kind != "takehome":
        return RedirectResponse(url=spec.url, status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="takehome_placeholder.html",
        context={
            "current_step": 8,
            "settings": settings,
            "candidate": candidate,
            "section_label": spec.label,
        },
    )


@router.post("/exam/start")
def start_assessment(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Initialize frozen section blueprint and route to the first enabled section."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)
    if candidate.exam_status == "COMPLETED":
        return RedirectResponse(url="/exam/complete", status_code=303)
    if candidate.exam_status in ("CODING_READY", "CODING_IN_PROGRESS"):
        return RedirectResponse(url="/exam/coding", status_code=303)
    can_start_early = candidate.resume_status in ("READY", "FALLBACK", "FAILED")
    if candidate.exam_status not in ("READY", "APTITUDE_IN_PROGRESS", "THEORY_IN_PROGRESS", "MCQ_IN_PROGRESS") and not can_start_early:
        return RedirectResponse(url="/instructions", status_code=303)

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session is None:
        extra = max(0, candidate.extra_time_minutes or 0)
        mcq_cnt, mcq_mins, coding_cnt, coding_mins = get_track_exam_blueprint(
            db, candidate.track or "python", candidate_id=candidate.id
        )
        from app.services.runtime_settings import get_runtime_setting

        resolved_mode = str(get_runtime_setting(db, "exam_mode", settings.exam_mode))
        session = ExamSession(
            candidate_id=candidate.id,
            exam_mode=resolved_mode,
            mcq_target_count=mcq_cnt,
            mcq_time_limit_minutes=mcq_mins,
            coding_target_count=coding_cnt,
            coding_time_limit_minutes=coding_mins,
            last_ip=_client_ip(request),
        )
        from sqlalchemy.exc import IntegrityError

        try:
            db.add(session)
            db.commit()
            db.refresh(session)
        except IntegrityError:
            db.rollback()
            session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()

    from app.services.pool_health import materialize_all_sections

    freeze_session_sections(db, session, candidate.track or "python")
    mat = materialize_all_sections(db, candidate, session)
    first_url = get_first_section_url(db, candidate, session)
    if not mat.get("all_ready", False):
        short_key, short_info = next(
            ((k, v) for k, v in mat.get("sections", {}).items() if v["ready"] < v["required"]),
            ("exam", {"ready": 0, "required": 1}),
        )
        return templates.TemplateResponse(
            request=request,
            name="section_hold.html",
            status_code=503,
            context={
                "current_step": 4,
                "settings": settings,
                "candidate": candidate,
                "section_label": short_key.replace("_", " ").title(),
                "found_count": short_info["ready"],
                "required_count": short_info["required"],
                "retry_url": first_url,
            },
        )
    return RedirectResponse(url=first_url, status_code=303)


@router.get("/exam/aptitude", response_class=HTMLResponse)
def aptitude_exam_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Render the Aptitude section using the all-visible MCQ UI."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session is None:
        return RedirectResponse(url="/instructions", status_code=303)

    sections = freeze_session_sections(db, session, candidate.track or "python")
    apt_cfg = next((s for s in sections if s["key"] == "aptitude"), None)
    if not apt_cfg or not apt_cfg.get("enabled", True):
        return RedirectResponse(url=get_next_section_url(db, candidate, session, "aptitude"), status_code=303)

    if session.aptitude_submitted_at is not None:
        return RedirectResponse(url=get_next_section_url(db, candidate, session, "aptitude"), status_code=303)

    if session.aptitude_started_at is None:
        prepare_candidate_aptitude(db, candidate)

    apt_ready_cnt = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "aptitude")
        .count()
    )
    apt_required_cnt = int(session.aptitude_target_count or apt_cfg["question_count"])
    if apt_ready_cnt < apt_required_cnt:
        return templates.TemplateResponse(
            request=request,
            name="section_hold.html",
            status_code=503,
            context={
                "current_step": 4,
                "settings": settings,
                "candidate": candidate,
                "section_label": apt_cfg["label"],
                "found_count": apt_ready_cnt,
                "required_count": apt_required_cnt,
                "retry_url": "/exam/aptitude",
            },
        )

    if session.aptitude_started_at is None:
        now = datetime.now(timezone.utc)
        extra = max(0, candidate.extra_time_minutes or 0)
        session.aptitude_started_at = now
        session.aptitude_deadline_at = now + timedelta(minutes=int(session.aptitude_time_limit_minutes or 7) + extra)
        candidate.exam_status = "APTITUDE_IN_PROGRESS"
        db.commit()
        db.refresh(session)
        check_invariants(db, candidate, session, stage="open")

    if is_deadline_expired(session.aptitude_deadline_at):
        grade_aptitude_session(db, candidate, session)
        return RedirectResponse(url=get_next_section_url(db, candidate, session, "aptitude"), status_code=303)

    from app.services.runtime_settings import get_frontend_config

    return templates.TemplateResponse(
        request=request,
        name="mcq_exam.html",
        context={
            "current_step": 4,
            "settings": settings,
            "candidate": candidate,
            "portal_config": get_frontend_config(db, settings),
            "api_prefix": "/api/aptitude",
            "section_key": "aptitude",
            "section_label": f"Section: {apt_cfg['label']} ({apt_cfg['question_count']} Questions)",
            "section_submit_label": f"Submit {apt_cfg['label']}",
        },
    )


@router.get("/api/aptitude/state", response_model=ExamStateResponse)
def get_aptitude_state(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> ExamStateResponse:
    """Return candidate-safe Aptitude MCQs in fixed_all_visible layout."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.aptitude_started_at is None:
        raise HTTPException(status_code=400, detail="Aptitude section has not started.")
    guard = enforce_section_guard(db, candidate, session, "aptitude", write=False)
    if guard["expired"]:
        raise SectionExpiredError(section_key="aptitude", next_url=guard["next_url"])

    rows = (
        db.query(CandidateMCQ, MCQQuestion)
        .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "aptitude")
        .order_by(CandidateMCQ.order_index.asc())
        .all()
    )
    questions = [
        CandidateMCQView(
            assignment_id=a.id,
            order_index=a.order_index,
            stage_number=1,
            question_text=q.question_text,
            options=json.loads(a.shuffled_options_json),
            selected_index=a.selected_index,
            marked_for_review=bool(a.marked_for_review),
        )
        for a, q in rows
    ]
    return ExamStateResponse(
        remaining_seconds=guard["remaining_seconds"],
        total_questions=len(questions),
        exam_mode="fixed_all_visible",
        current_stage=1,
        total_stages=1,
        questions=questions,
    )


@router.post("/api/aptitude/answer", response_model=AnswerSaveResponse)
def save_aptitude_answer(
    payload: MCQAnswerInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnswerSaveResponse:
    """Autosave a candidate's Aptitude MCQ choice."""
    enforce_rate_limit(request, "aptitude_answer", settings.rate_limit_answer, by_candidate_session=True)
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.aptitude_started_at is None:
        raise HTTPException(status_code=400, detail="Aptitude section has not started.")
    guard = enforce_section_guard(db, candidate, session, "aptitude", write=False)
    if guard["expired"]:
        raise SectionExpiredError(section_key="aptitude", next_url=guard["next_url"])

    assignment = (
        db.query(CandidateMCQ)
        .filter(
            CandidateMCQ.id == payload.assignment_id,
            CandidateMCQ.candidate_id == candidate.id,
            CandidateMCQ.section_type == "aptitude",
        )
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Aptitude question not found.")
    if not accept_answer_seq(f"aptitude:{assignment.id}", payload.seq):
        return AnswerSaveResponse(
            status="saved",
            assignment_id=assignment.id,
            selected_index=assignment.selected_index,
            saved_at=(assignment.answered_at.isoformat() if assignment.answered_at else None),
            idempotency_key=payload.idempotency_key,
            seq=payload.seq,
        )
    if assignment.selected_index is not None and assignment.selected_index != payload.selected_index:
        assignment.answer_change_count = int(assignment.answer_change_count or 0) + 1
    assignment.selected_index = payload.selected_index
    now = datetime.now(timezone.utc)
    assignment.answered_at = now
    db.commit()
    return AnswerSaveResponse(
        status="saved",
        assignment_id=assignment.id,
        selected_index=assignment.selected_index,
        saved_at=now.isoformat(),
        idempotency_key=payload.idempotency_key,
        seq=payload.seq,
    )


@router.post("/api/aptitude/mark-review")
def mark_aptitude_for_review(
    payload: MarkReviewInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    """Toggle mark-for-review flag on an Aptitude MCQ."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.aptitude_started_at is None:
        raise HTTPException(status_code=400, detail="Aptitude section is not active.")
    enforce_section_guard(db, candidate, session, "aptitude", write=True)
    assignment = (
        db.query(CandidateMCQ)
        .filter(
            CandidateMCQ.id == payload.assignment_id,
            CandidateMCQ.candidate_id == candidate.id,
            CandidateMCQ.section_type == "aptitude",
        )
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Aptitude question not found.")
    assignment.marked_for_review = bool(payload.marked_for_review)
    db.commit()
    return {"status": "ok", "assignment_id": assignment.id, "marked_for_review": assignment.marked_for_review}


@router.post("/api/aptitude/view-time")
def record_aptitude_view_time(
    payload: QuestionViewTimeInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Accumulate focused view time on an Aptitude MCQ."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.aptitude_started_at is None:
        return {"status": "ignored"}
    enforce_section_guard(db, candidate, session, "aptitude", write=True)
    assignment = (
        db.query(CandidateMCQ)
        .filter(
            CandidateMCQ.id == payload.assignment_id,
            CandidateMCQ.candidate_id == candidate.id,
            CandidateMCQ.section_type == "aptitude",
        )
        .first()
    )
    if not assignment:
        return {"status": "ignored"}
    assignment.active_view_ms = int(assignment.active_view_ms or 0) + int(payload.view_delta_ms)
    db.commit()
    return {"status": "recorded"}


@router.post("/api/aptitude/submit", response_model=MCQSubmitResponse)
def submit_aptitude_exam(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> MCQSubmitResponse:
    """Lock and grade the Aptitude section on the server and advance to the next enabled section."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.aptitude_started_at is None:
        raise HTTPException(status_code=400, detail="Aptitude section has not started.")
    enforce_section_guard(db, candidate, session, "aptitude", write=True)
    grade_aptitude_session(db, candidate, session)
    next_url = get_next_section_url(db, candidate, session, "aptitude")
    return MCQSubmitResponse(status="submitted", next_url=next_url)


@router.get("/exam/theory", response_class=HTMLResponse)
def theory_exam_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Render the written Theory section (all questions on one page)."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session is None:
        return RedirectResponse(url="/instructions", status_code=303)

    sections = freeze_session_sections(db, session, candidate.track or "python")
    th_cfg = next((s for s in sections if s["key"] == "theory"), None)
    if not th_cfg or not th_cfg.get("enabled", True):
        return RedirectResponse(url=get_next_section_url(db, candidate, session, "theory"), status_code=303)

    if session.theory_submitted_at is not None:
        return RedirectResponse(url=get_next_section_url(db, candidate, session, "theory"), status_code=303)

    if session.theory_started_at is None:
        prepare_candidate_theory(db, candidate)

    from app.models.theory import CandidateTheoryAnswer

    th_ready_cnt = (
        db.query(CandidateTheoryAnswer)
        .filter(CandidateTheoryAnswer.candidate_id == candidate.id)
        .count()
    )
    th_required_cnt = int(session.theory_target_count or th_cfg["question_count"])
    if th_ready_cnt < th_required_cnt:
        return templates.TemplateResponse(
            request=request,
            name="section_hold.html",
            status_code=503,
            context={
                "current_step": 5,
                "settings": settings,
                "candidate": candidate,
                "section_label": th_cfg["label"],
                "found_count": th_ready_cnt,
                "required_count": th_required_cnt,
                "retry_url": "/exam/theory",
            },
        )

    if session.theory_started_at is None:
        now = datetime.now(timezone.utc)
        extra = max(0, candidate.extra_time_minutes or 0)
        session.theory_started_at = now
        session.theory_deadline_at = now + timedelta(minutes=int(session.theory_time_limit_minutes or 15) + extra)
        candidate.exam_status = "THEORY_IN_PROGRESS"
        db.commit()
        db.refresh(session)
        check_invariants(db, candidate, session, stage="open")

    if is_deadline_expired(session.theory_deadline_at):
        session.theory_submitted_at = datetime.now(timezone.utc)
        db.commit()
        return RedirectResponse(url=get_next_section_url(db, candidate, session, "theory"), status_code=303)

    from app.services.runtime_settings import get_all_runtime_settings, get_frontend_config

    rt = get_all_runtime_settings(db)
    return templates.TemplateResponse(
        request=request,
        name="theory_exam.html",
        context={
            "current_step": 5,
            "settings": settings,
            "candidate": candidate,
            "portal_config": get_frontend_config(db, settings),
            "section_label": f"Section: {th_cfg['label']} ({th_cfg['question_count']} Questions)",
            "theory_min_chars": int(rt.get("theory_min_chars", settings.theory_min_chars)),
            "theory_max_chars": int(rt.get("theory_max_chars", settings.theory_max_chars)),
        },
    )


@router.get("/api/theory/state")
def get_theory_state(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    """Return candidate-safe Theory questions and saved drafts (never model answers or rubrics)."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.theory_started_at is None:
        raise HTTPException(status_code=400, detail="Theory section has not started.")
    guard = enforce_section_guard(db, candidate, session, "theory", write=False)
    if guard["expired"]:
        raise SectionExpiredError(section_key="theory", next_url=guard["next_url"])

    rows = (
        db.query(CandidateTheoryAnswer, TheoryQuestion)
        .join(TheoryQuestion, CandidateTheoryAnswer.question_id == TheoryQuestion.id)
        .filter(CandidateTheoryAnswer.candidate_id == candidate.id)
        .order_by(CandidateTheoryAnswer.order_index.asc())
        .all()
    )
    from app.services.runtime_settings import get_all_runtime_settings

    rt = get_all_runtime_settings(db)
    default_max = int(rt.get("theory_max_chars", settings.theory_max_chars))
    code_max = int(rt.get("theory_code_max_chars", 2000))
    return {
        "remaining_seconds": guard["remaining_seconds"],
        "min_chars": int(rt.get("theory_min_chars", settings.theory_min_chars)),
        "max_chars": default_max,
        "questions": [
            {
                "answer_id": ans.id,
                "order_index": ans.order_index,
                "question_text": q.question_text,
                "answer_text": ans.answer_text or "",
                "answer_type": getattr(q, "answer_type", "text"),
                "max_chars": int(
                    getattr(q, "max_chars", None)
                    or (code_max if getattr(q, "answer_type", "text") == "code" else default_max)
                ),
            }
            for ans, q in rows
        ],
    }


@router.post("/api/theory/draft")
async def save_theory_draft(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    """Autosave a candidate's Theory draft answer."""
    enforce_rate_limit(request, "theory_draft", settings.rate_limit_answer, by_candidate_session=True)
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.theory_started_at is None:
        raise HTTPException(status_code=400, detail="Theory section has not started.")
    enforce_section_guard(db, candidate, session, "theory", write=True)

    body = await request.json()
    answer_id = int(body.get("answer_id", 0))
    from app.services.runtime_settings import get_runtime_setting

    max_chars = int(get_runtime_setting(db, "theory_max_chars", settings.theory_max_chars))
    text = str(body.get("answer_text", ""))[:max_chars]

    ans = (
        db.query(CandidateTheoryAnswer)
        .filter(CandidateTheoryAnswer.id == answer_id, CandidateTheoryAnswer.candidate_id == candidate.id)
        .first()
    )
    if not ans:
        raise HTTPException(status_code=404, detail="Theory answer not found.")
    seq_raw = body.get("seq")
    seq_val = int(seq_raw) if seq_raw is not None and str(seq_raw).isdigit() else None
    if not accept_answer_seq(f"theory:{ans.id}", seq_val):
        return {
            "status": "saved",
            "answer_id": ans.id,
            "saved_at": None,
            "idempotency_key": body.get("idempotency_key"),
            "seq": seq_val,
        }
    ans.answer_text = text
    ans.char_count = len(text.strip())
    ans.word_count = len(text.strip().split()) if text.strip() else 0
    now = datetime.now(timezone.utc)
    db.commit()
    return {
        "status": "saved",
        "answer_id": ans.id,
        "saved_at": now.isoformat(),
        "idempotency_key": body.get("idempotency_key"),
        "seq": body.get("seq"),
    }


@router.post("/api/theory/submit")
async def submit_theory_exam(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, str]:
    """Lock Theory answers, enqueue background grading, and return next section URL."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.theory_started_at is None:
        raise HTTPException(status_code=400, detail="Theory section has not started.")
    enforce_section_guard(db, candidate, session, "theory", write=True)

    if session.theory_submitted_at is None:
        from app.services.runtime_settings import get_runtime_setting

        max_chars = int(get_runtime_setting(db, "theory_max_chars", settings.theory_max_chars))
        try:
            body = await request.json()
        except Exception:
            body = {}
        items = body.get("answers", []) if isinstance(body, dict) else []
        now = datetime.now(timezone.utc)
        for item in items:
            if not isinstance(item, dict):
                continue
            aid = int(item.get("answer_id", 0))
            txt = str(item.get("answer_text", ""))[:max_chars]
            ans = (
                db.query(CandidateTheoryAnswer)
                .filter(CandidateTheoryAnswer.id == aid, CandidateTheoryAnswer.candidate_id == candidate.id)
                .first()
            )
            if ans:
                ans.answer_text = txt
                ans.char_count = len(txt.strip())
                ans.word_count = len(txt.strip().split()) if txt.strip() else 0
                ans.submitted_at = now

        # Mark remaining rows as submitted too
        all_ans = (
            db.query(CandidateTheoryAnswer)
            .filter(CandidateTheoryAnswer.candidate_id == candidate.id)
            .all()
        )
        for ans in all_ans:
            if ans.submitted_at is None:
                ans.submitted_at = now
        session.theory_submitted_at = now
        session.theory_grading_status = "pending"
        db.commit()

        try:
            enqueue_job(
                db,
                "grade_theory",
                "app.services.theory_grader.grade_candidate_theory_background",
                candidate.id,
                candidate.id,
            )
        except Exception:
            logger.warning("Could not enqueue theory grading job for candidate id=%s", candidate.id)

    next_url = get_next_section_url(db, candidate, session, "theory")
    return {"status": "submitted", "next_url": next_url}


@router.post("/exam/mcq/start")
def start_mcq_exam(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Initialize server-side MCQ timer and redirect to the MCQ exam screen."""
    t0 = time.perf_counter()
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    if candidate.exam_status in ("CODING_READY", "CODING_IN_PROGRESS", "COMPLETED"):
        return RedirectResponse(url="/exam/coding", status_code=303)

    can_start_early = candidate.resume_status in ("READY", "FALLBACK", "FAILED")
    if candidate.exam_status not in ("READY", "APTITUDE_IN_PROGRESS", "THEORY_IN_PROGRESS", "MCQ_IN_PROGRESS") and not can_start_early:
        return RedirectResponse(url="/instructions", status_code=303)

    _get_or_create_exam_session(db, candidate, settings, client_ip=_client_ip(request))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    logger.info("[TIMING] candidate_id=%s stage=start_exam_redirect elapsed_ms=%.1f", candidate.id, elapsed_ms)
    return RedirectResponse(url="/exam/mcq", status_code=303)


@router.get("/api/mcq/prep-status")
def get_mcq_prep_status(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    """Return whether background resume MCQ generation has finished so /exam/mcq can open."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")
    rep = {}
    if candidate.mcq_generation_report_json:
        try:
            rep = json.loads(candidate.mcq_generation_report_json) or {}
        except Exception:
            rep = {}
    existing_count = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .count()
    )
    ready = existing_count > 0 or rep.get("status") != "RUNNING"
    return {"ready": bool(ready)}


@router.get("/exam/mcq", response_class=HTMLResponse)
def mcq_exam_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    proceed: int = 0,
):
    """Render the MCQ exam screen, lazily assembling technical MCQs when the section opens."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if session is None:
        return RedirectResponse(url="/instructions", status_code=303)

    existing_mcq_count = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .count()
    )
    if existing_mcq_count == 0:
        from app.services.runtime_settings import get_runtime_setting
        from app.services.question_selector import prepare_candidate_mcqs

        rep = {}
        if candidate.mcq_generation_report_json:
            try:
                rep = json.loads(candidate.mcq_generation_report_json) or {}
            except Exception:
                rep = {}
        wait_cap = float(get_runtime_setting(db, "lazy_mcq_wait_seconds", settings.lazy_mcq_wait_seconds))
        if rep.get("status") == "RUNNING" and not proceed and wait_cap > 0:
            return templates.TemplateResponse(
                request=request,
                name="mcq_preparing.html",
                context={
                    "current_step": 6,
                    "settings": settings,
                    "candidate": candidate,
                    "wait_cap_seconds": wait_cap,
                },
            )
        from sqlalchemy.exc import OperationalError

        for _attempt in range(3):
            try:
                prepare_candidate_mcqs(db, candidate, use_existing_only=True)
                break
            except OperationalError as exc:
                db.rollback()
                if "locked" in str(exc).lower() and _attempt < 2:
                    time.sleep(0.6 * (_attempt + 1))
                    continue
                if "locked" in str(exc).lower():
                    return templates.TemplateResponse(
                        request=request,
                        name="mcq_preparing.html",
                        context={
                            "current_step": 6,
                            "settings": settings,
                            "candidate": candidate,
                            "wait_cap_seconds": max(5.0, wait_cap),
                        },
                    )
                raise
        if session is not None and session.mcq_started_at is not None:
            check_invariants(db, candidate, session, stage="open")

    existing_mcq_count = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .count()
    )
    mcq_required_cnt = int(session.mcq_target_count or 1)
    if existing_mcq_count < mcq_required_cnt:
        return templates.TemplateResponse(
            request=request,
            name="section_hold.html",
            status_code=503,
            context={
                "current_step": 6,
                "settings": settings,
                "candidate": candidate,
                "section_label": "Technical MCQ",
                "found_count": existing_mcq_count,
                "required_count": mcq_required_cnt,
                "retry_url": "/exam/mcq",
            },
        )

    if session.mcq_started_at is None:
        if candidate.exam_status in ("READY", "APTITUDE_IN_PROGRESS", "THEORY_IN_PROGRESS", "MCQ_IN_PROGRESS"):
            session = _get_or_create_exam_session(db, candidate, settings, client_ip=_client_ip(request))
        else:
            return RedirectResponse(url="/instructions", status_code=303)

    if session.mcq_submitted_at is not None:
        return RedirectResponse(url="/exam/coding", status_code=303)

    if is_deadline_expired(session.mcq_deadline_at):
        grade_mcq_session(db, candidate, session)
        return RedirectResponse(url="/exam/coding", status_code=303)

    from app.services.runtime_settings import get_frontend_config

    return templates.TemplateResponse(
        request=request,
        name="mcq_exam.html",
        context={
            "current_step": 6,
            "settings": settings,
            "candidate": candidate,
            "portal_config": get_frontend_config(db, settings),
        },
    )


@router.get("/api/mcq/state", response_model=ExamStateResponse)
def get_mcq_state(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    stage: int | None = None,
) -> ExamStateResponse:
    """Return candidate-safe MCQ questions for the active stage and remaining server-computed time."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.mcq_started_at is None:
        raise HTTPException(status_code=400, detail="MCQ exam has not started.")
    guard = enforce_section_guard(db, candidate, session, "technical_mcq", write=False)
    if guard["expired"]:
        raise SectionExpiredError(section_key="technical_mcq", next_url=guard["next_url"])

    existing_mcq_count = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .count()
    )
    if existing_mcq_count == 0:
        from app.services.question_selector import prepare_candidate_mcqs

        prepare_candidate_mcqs(db, candidate, use_existing_only=True)
        check_invariants(db, candidate, session, stage="open")

    mode = normalize_exam_mode(session.exam_mode)
    cur_stage = max(1, int(session.current_mcq_stage or 1))
    total_stages = max(1, int(session.total_mcq_stages or 1))

    if stage is not None and stage > cur_stage:
        raise HTTPException(
            status_code=403,
            detail="Cannot retrieve a later stage before locking the current stage.",
        )

    query = (
        db.query(CandidateMCQ, MCQQuestion)
        .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
    )
    if mode == "multistage_adaptive":
        query = query.filter(CandidateMCQ.stage_number == cur_stage)

    rows = query.order_by(CandidateMCQ.order_index.asc()).all()

    questions = [
        CandidateMCQView(
            assignment_id=assignment.id,
            order_index=assignment.order_index,
            stage_number=assignment.stage_number,
            question_text=question.question_text,
            options=json.loads(assignment.shuffled_options_json),
            selected_index=assignment.selected_index,
            marked_for_review=bool(assignment.marked_for_review),
        )
        for assignment, question in rows
    ]

    total_q = (
        int(session.mcq_target_count or settings.mcq_total_questions)
        if mode in ("multistage_adaptive", "fully_adaptive")
        else len(questions)
    )

    return ExamStateResponse(
        remaining_seconds=guard["remaining_seconds"],
        total_questions=total_q,
        exam_mode=mode,
        current_stage=cur_stage,
        total_stages=total_stages,
        questions=questions,
    )


@router.post("/api/mcq/answer", response_model=AnswerSaveResponse)
def save_mcq_answer(
    payload: MCQAnswerInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnswerSaveResponse:
    """Persist a single MCQ choice. Rejects submissions after deadline."""
    enforce_rate_limit(request, "mcq_answer", settings.rate_limit_answer, by_candidate_session=True)
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.mcq_started_at is None:
        raise HTTPException(status_code=400, detail="MCQ exam has not started.")
    guard = enforce_section_guard(db, candidate, session, "technical_mcq", write=False)
    if guard["expired"]:
        raise SectionExpiredError(section_key="technical_mcq", next_url=guard["next_url"])

    existing_mcq_count = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .count()
    )
    if existing_mcq_count == 0:
        from app.services.question_selector import prepare_candidate_mcqs

        prepare_candidate_mcqs(db, candidate, use_existing_only=True)

    assignment = (
        db.query(CandidateMCQ)
        .filter(
            CandidateMCQ.id == payload.assignment_id,
            CandidateMCQ.candidate_id == candidate.id,
            CandidateMCQ.section_type == "technical_mcq",
        )
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Question assignment not found.")

    if not accept_answer_seq(f"mcq:{assignment.id}", payload.seq):
        return AnswerSaveResponse(
            status="saved",
            assignment_id=assignment.id,
            selected_index=assignment.selected_index,
            saved_at=(assignment.answered_at.isoformat() if assignment.answered_at else None),
            idempotency_key=payload.idempotency_key,
            seq=payload.seq,
        )
    is_first_answer = assignment.selected_index is None
    now = datetime.now(timezone.utc)

    # Server-side integrity signals (IP change, rapid answer, fast correct on hard question)
    req_ip = _client_ip(request)
    if session.last_ip and req_ip != session.last_ip:
        db.add(
            TabSwitchEvent(
                candidate_id=candidate.id,
                round_name="mcq",
                event_type="ip_change",
                details=f"{session.last_ip} -> {req_ip}",
            )
        )
        session.last_ip = req_ip
    elif not session.last_ip:
        session.last_ip = req_ip

    if is_first_answer and not payload.is_auto_advance:
        prev_answered = (
            db.query(CandidateMCQ)
            .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.answered_at.is_not(None))
            .order_by(CandidateMCQ.answered_at.desc())
            .first()
        )
        ref_time = prev_answered.answered_at if prev_answered and prev_answered.answered_at else session.mcq_started_at
        if ref_time:
            ref_utc = ref_time if ref_time.tzinfo else ref_time.replace(tzinfo=timezone.utc)
            elapsed = (now - ref_utc).total_seconds()
            q_row = db.query(MCQQuestion).filter(MCQQuestion.id == assignment.question_id).first()
            stem_len = len((q_row.question_text or "").strip()) if q_row else 0
            from app.services.runtime_settings import get_all_runtime_settings

            rt_int = get_all_runtime_settings(db)
            rapid_min_chars = int(rt_int.get("rapid_answer_min_chars", settings.rapid_answer_min_chars))
            rapid_secs = float(rt_int.get("rapid_answer_seconds", settings.rapid_answer_seconds))
            chars_per_sec = float(rt_int.get("reading_chars_per_second", 18.0))
            base_sec = float(rt_int.get("fast_hard_base_seconds", 2.5))
            actual_sec = (assignment.active_view_ms / 1000.0) if (assignment.active_view_ms or 0) > 0 else elapsed
            expected_min_sec = round(min(15.0, base_sec + (stem_len / max(1.0, chars_per_sec))), 1)

            if stem_len >= rapid_min_chars and actual_sec < rapid_secs:
                db.add(
                    TabSwitchEvent(
                        candidate_id=candidate.id,
                        round_name="mcq",
                        event_type="rapid_answer",
                        duration_ms=int(actual_sec * 1000),
                        details=f"Answered {stem_len}-char question in {actual_sec:.1f}s (expected >= {rapid_secs:.1f}s)",
                    )
                )
            if (
                q_row
                and q_row.difficulty_level >= 4
                and payload.selected_index == assignment.correct_index
                and actual_sec < expected_min_sec
            ):
                db.add(
                    TabSwitchEvent(
                        candidate_id=candidate.id,
                        round_name="mcq",
                        event_type="fast_correct_hard",
                        duration_ms=int(actual_sec * 1000),
                        details=f"L{q_row.difficulty_level} correct (expected {expected_min_sec:.1f}s, actual {actual_sec:.1f}s)",
                    )
                )

    mode = normalize_exam_mode(session.exam_mode)
    if mode == "multistage_adaptive" and assignment.stage_number != session.current_mcq_stage:
        raise HTTPException(status_code=403, detail="This stage is already locked or not yet unlocked.")

    if not accept_answer_seq(f"aptitude:{assignment.id}", payload.seq):
        return AnswerSaveResponse(
            status="saved",
            assignment_id=assignment.id,
            selected_index=assignment.selected_index,
            saved_at=(assignment.answered_at.isoformat() if assignment.answered_at else None),
            idempotency_key=payload.idempotency_key,
            seq=payload.seq,
        )
    if assignment.selected_index is not None and assignment.selected_index != payload.selected_index:
        assignment.answer_change_count = int(assignment.answer_change_count or 0) + 1

    assignment.selected_index = payload.selected_index
    assignment.answered_at = now
    db.commit()

    if mode == "fully_adaptive" and is_first_answer:
        max_order = (
            db.query(CandidateMCQ)
            .filter(CandidateMCQ.candidate_id == candidate.id)
            .count()
        )
        if assignment.order_index == max_order:
            process_adaptive_answer_and_advance(db, candidate, assignment, payload.selected_index)

    return AnswerSaveResponse(
        status="saved",
        assignment_id=assignment.id,
        selected_index=assignment.selected_index,
        saved_at=now.isoformat(),
        idempotency_key=payload.idempotency_key,
        seq=payload.seq,
    )


@router.post("/api/mcq/mark-review")
def mark_mcq_for_review(
    payload: MarkReviewInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    """Toggle mark-for-review flag on an active-stage MCQ."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.mcq_started_at is None:
        raise HTTPException(status_code=400, detail="MCQ exam is not active.")
    enforce_section_guard(db, candidate, session, "technical_mcq", write=True)

    assignment = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.id == payload.assignment_id, CandidateMCQ.candidate_id == candidate.id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Question assignment not found.")
    if normalize_exam_mode(session.exam_mode) == "multistage_adaptive" and assignment.stage_number != session.current_mcq_stage:
        raise HTTPException(status_code=403, detail="Cannot modify a locked or future stage.")

    assignment.marked_for_review = bool(payload.marked_for_review)
    db.commit()
    return {"status": "ok", "assignment_id": assignment.id, "marked_for_review": assignment.marked_for_review}


@router.post("/api/mcq/view-time")
def record_mcq_view_time(
    payload: QuestionViewTimeInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Accumulate focused view time on a candidate MCQ (admin-only telemetry)."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.mcq_started_at is None:
        return {"status": "ignored"}
    enforce_section_guard(db, candidate, session, "technical_mcq", write=True)

    assignment = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.id == payload.assignment_id, CandidateMCQ.candidate_id == candidate.id)
        .first()
    )
    if not assignment:
        return {"status": "ignored"}

    assignment.active_view_ms = int(assignment.active_view_ms or 0) + int(payload.view_delta_ms)
    db.commit()
    return {"status": "recorded"}


@router.post("/api/mcq/lock-stage", response_model=LockStageResponse)
def lock_mcq_stage(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> LockStageResponse:
    """Lock the current stage, run adaptive stage selection on server, or submit Round 1 if final stage."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.mcq_started_at is None:
        raise HTTPException(status_code=400, detail="MCQ exam has not started.")
    enforce_section_guard(db, candidate, session, "technical_mcq", write=True)

    mode = normalize_exam_mode(session.exam_mode)
    if mode != "multistage_adaptive" or is_deadline_expired(session.mcq_deadline_at):
        grade_mcq_session(db, candidate, session)
        return LockStageResponse(
            status="submitted",
            completed=True,
            current_stage=int(session.current_mcq_stage or 1),
            total_stages=int(session.total_mcq_stages or 1),
            next_url="/exam/coding",
        )

    is_final, new_stage = lock_stage_and_advance(db, candidate, session)
    if is_final:
        grade_mcq_session(db, candidate, session)
        return LockStageResponse(
            status="submitted",
            completed=True,
            current_stage=new_stage,
            total_stages=int(session.total_mcq_stages or 1),
            next_url="/exam/coding",
        )

    return LockStageResponse(
        status="stage_locked",
        completed=False,
        current_stage=new_stage,
        total_stages=int(session.total_mcq_stages or 1),
        next_url=None,
    )


@router.post("/api/mcq/submit", response_model=MCQSubmitResponse)
def submit_mcq_exam(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> MCQSubmitResponse:
    """Finalize and grade the MCQ round on the server without exposing scores."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.mcq_started_at is None:
        raise HTTPException(status_code=400, detail="MCQ exam has not started.")
    enforce_section_guard(db, candidate, session, "technical_mcq", write=True)

    grade_mcq_session(db, candidate, session)
    logger.info("Candidate id=%s submitted MCQ round.", candidate.id)
    return MCQSubmitResponse(status="submitted", next_url="/exam/coding")


@router.post("/api/exam/proctor-event")
def log_proctor_event(
    payload: ProctorEventInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Record cleaned focus, copy, and screenshot proctoring signals for admin review."""
    enforce_rate_limit(request, "proctor_event", max_requests=60, window_seconds=60, by_candidate_session=True)
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    clock_running = (
        (payload.round_name == "aptitude" and candidate.exam_status == "APTITUDE_IN_PROGRESS")
        or (payload.round_name == "theory" and candidate.exam_status == "THEORY_IN_PROGRESS")
        or (payload.round_name == "mcq" and candidate.exam_status == "MCQ_IN_PROGRESS")
        or (payload.round_name == "coding" and candidate.exam_status == "CODING_IN_PROGRESS")
    )
    suppressed = bool(payload.is_suppressed or not clock_running)

    raw_meta = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "visibility_state": payload.visibility_state,
        "has_focus": payload.has_focus,
        "page_path": payload.page_path,
        "section": payload.section,
        "focused_element": payload.focused_element,
        "recent_ui_action": payload.recent_ui_action,
        "key_combo": payload.key_combo,
        "popup_shown": payload.popup_shown,
        "attempt_total": payload.attempt_total,
        "clock_running": clock_running,
    }
    details_parts: list[str] = []
    if payload.details:
        details_parts.append(payload.details)
    else:
        if payload.duration_ms is not None:
            details_parts.append(f"Duration: {payload.duration_ms / 1000.0:.2f}s")
        if payload.key_combo:
            details_parts.append(f"Key: {payload.key_combo}")
        if payload.section:
            details_parts.append(f"Section: {payload.section}")
        if payload.popup_shown:
            details_parts.append("Warning popup shown")
        if payload.attempt_total is not None:
            details_parts.append(f"Total #{payload.attempt_total}")
    details_str = "; ".join(details_parts)[:250] if details_parts else None

    event = TabSwitchEvent(
        candidate_id=candidate.id,
        round_name=payload.round_name,
        event_type=payload.event_type,
        details=details_str,
        duration_ms=payload.duration_ms,
        raw_meta_json=json.dumps(raw_meta),
        is_suppressed=suppressed,
    )
    db.add(event)
    db.commit()
    return {"status": "suppressed" if suppressed else "logged"}


def _finalize_coding_round(db: Session, candidate: Candidate, session: ExamSession) -> None:
    """Lock the coding round, capture final snapshots, mark COMPLETED, and enqueue Skill Gap Report."""
    already_completed = candidate.exam_status == "COMPLETED"
    if not already_completed and session.coding_started_at is not None:
        started_utc = (
            session.coding_started_at
            if session.coding_started_at.tzinfo
            else session.coding_started_at.replace(tzinfo=timezone.utc)
        )
        elapsed_sec = max(0, int((datetime.now(timezone.utc) - started_utc).total_seconds()))
        rows = (
            db.query(CandidateCodingProblem, CodingProblem)
            .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
            .filter(CandidateCodingProblem.candidate_id == candidate.id)
            .all()
        )
        for assign, prob in rows:
            if (assign.submitted_code or "").strip():
                record_code_snapshot(
                    db=db,
                    candidate=candidate,
                    assignment=assign,
                    problem=prob,
                    code=assign.submitted_code,
                    trigger="time_end",
                    seconds_since_open=elapsed_sec,
                )

    if session.coding_submitted_at is None:
        session.coding_submitted_at = datetime.now(timezone.utc)
    candidate.exam_status = "COMPLETED"
    db.commit()

    if not already_completed:
        enqueue_job(
            db,
            "skill_report",
            "app.services.skill_gap.generate_skill_report_background",
            candidate.id,
            candidate.id,
        )


def _ensure_coding_started(
    db: Session,
    candidate: Candidate,
    session: ExamSession,
    settings: Settings,
) -> None:
    """Initialize server-side coding deadline using snapshotted session limits and assign problems on first entry."""
    if session.coding_started_at is None:
        now = datetime.now(timezone.utc)
        extra = max(0, candidate.extra_time_minutes or 0)
        _, _, coding_cnt, coding_mins = get_track_exam_blueprint(db, candidate.track or "python")
        session.coding_target_count = session.coding_target_count or coding_cnt
        session.coding_time_limit_minutes = session.coding_time_limit_minutes or coding_mins
        session.coding_started_at = now
        session.coding_deadline_at = now + timedelta(minutes=session.coding_time_limit_minutes + extra)
        candidate.exam_status = "CODING_IN_PROGRESS"
        db.commit()
        db.refresh(session)
        check_invariants(db, candidate, session, stage="open")
    assign_coding_problems(db, candidate, target_count=session.coding_target_count)
    check_invariants(db, candidate, session, stage="open")


@router.get("/exam/coding", response_class=HTMLResponse)
def coding_exam_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Render Round 2 coding split-screen assessment."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    if candidate.exam_status == "COMPLETED":
        return RedirectResponse(url="/complete", status_code=303)

    if candidate.exam_status not in ("CODING_READY", "CODING_IN_PROGRESS"):
        return RedirectResponse(url="/instructions", status_code=303)

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session:
        return RedirectResponse(url="/instructions", status_code=303)

    _, _, coding_cnt, coding_mins = get_track_exam_blueprint(db, candidate.track or "python")
    cod_required_cnt = int(session.coding_target_count or coding_cnt)
    if session.coding_started_at is None:
        assign_coding_problems(db, candidate, target_count=cod_required_cnt)
    cod_ready_cnt = (
        db.query(CandidateCodingProblem)
        .filter(CandidateCodingProblem.candidate_id == candidate.id)
        .count()
    )
    if cod_ready_cnt < cod_required_cnt:
        return templates.TemplateResponse(
            request=request,
            name="section_hold.html",
            status_code=503,
            context={
                "current_step": 7,
                "settings": settings,
                "candidate": candidate,
                "section_label": "Coding",
                "found_count": cod_ready_cnt,
                "required_count": cod_required_cnt,
                "retry_url": "/exam/coding",
            },
        )

    _ensure_coding_started(db, candidate, session, settings)

    if is_deadline_expired(session.coding_deadline_at):
        _finalize_coding_round(db, candidate, session)
        return RedirectResponse(url="/complete", status_code=303)

    from app.services.runtime_settings import get_frontend_config

    return templates.TemplateResponse(
        request=request,
        name="coding_exam.html",
        context={
            "current_step": 7,
            "settings": settings,
            "candidate": candidate,
            "portal_config": get_frontend_config(db, settings),
        },
    )


@router.get("/api/coding/state", response_model=CodingStateResponse)
def get_coding_state(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> CodingStateResponse:
    """Return candidate-safe coding problems (sample cases only) and remaining seconds."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.coding_started_at is None:
        raise HTTPException(status_code=400, detail="Coding round has not started.")

    guard = enforce_section_guard(db, candidate, session, "coding", write=False)
    if guard["expired"]:
        raise SectionExpiredError(section_key="coding", next_url=guard["next_url"])

    rows = (
        db.query(CandidateCodingProblem, CodingProblem)
        .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
        .filter(CandidateCodingProblem.candidate_id == candidate.id)
        .order_by(CandidateCodingProblem.order_index.asc())
        .all()
    )

    def _one_line_summary(text: str) -> str:
        clean = " ".join((text or "").split())
        first_sentence = clean.split(". ")[0].strip()
        if len(first_sentence) <= 140:
            return first_sentence if first_sentence.endswith(".") or not first_sentence else f"{first_sentence}."
        return clean[:137].rstrip() + "..."

    def _problem_status(assign: CandidateCodingProblem, prob: CodingProblem) -> str:
        if assign.is_submitted:
            return "submitted"
        if (assign.submitted_code or "").strip() and (assign.submitted_code or "").strip() != (prob.starter_code or "").strip():
            return "in_progress"
        return "not_started"

    problems = [
        CandidateCodingProblemView(
            assignment_id=assign.id,
            order_index=assign.order_index,
            problem_type=prob.problem_type,
            title=prob.title,
            summary=_one_line_summary(prob.statement),
            statement=prob.statement,
            input_format=prob.input_format,
            output_format=prob.output_format,
            constraints=prob.constraints,
            starter_code=prob.starter_code,
            sample_cases=[SampleCaseView(**c) for c in json.loads(prob.sample_cases_json)],
            time_limit_seconds=prob.time_limit_seconds,
            memory_limit_mb=prob.memory_limit_mb,
            submitted_code=assign.submitted_code,
            is_submitted=assign.is_submitted,
            status=_problem_status(assign, prob),
        )
        for assign, prob in rows
    ]

    return CodingStateResponse(
        remaining_seconds=get_remaining_seconds(session.coding_deadline_at),
        problems=problems,
    )


@router.post("/api/coding/run", response_model=CodeRunResponse)
def run_coding_samples(
    payload: CodeRunRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CodeRunResponse:
    """Execute candidate code against visible sample test cases inside the sandbox."""
    enforce_rate_limit(request, "code_run", settings.rate_limit_code_run, by_candidate_session=True)
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.coding_started_at is None:
        raise HTTPException(status_code=400, detail="Coding round has not started.")
    enforce_section_guard(db, candidate, session, "coding", write=True)

    row = (
        db.query(CandidateCodingProblem, CodingProblem)
        .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
        .filter(
            CandidateCodingProblem.id == payload.assignment_id,
            CandidateCodingProblem.candidate_id == candidate.id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Coding problem assignment not found.")

    assignment, problem = row
    from app.services.runtime_settings import get_all_runtime_settings

    rt = get_all_runtime_settings(db)
    min_gap = int(rt.get("coding_min_seconds_between_runs", 0))
    max_runs = int(rt.get("coding_max_runs_per_problem", 0))

    if max_runs > 0:
        run_count = (
            db.query(CodingRunLog)
            .filter(CodingRunLog.assignment_id == assignment.id, CodingRunLog.action_type == "run")
            .count()
        )
        if run_count >= max_runs:
            raise HTTPException(status_code=429, detail=f"Maximum runs ({max_runs}) reached for this problem.")

    if min_gap > 0:
        last_run = (
            db.query(CodingRunLog)
            .filter(CodingRunLog.assignment_id == assignment.id, CodingRunLog.action_type == "run")
            .order_by(CodingRunLog.occurred_at.desc(), CodingRunLog.id.desc())
            .first()
        )
        if last_run and last_run.occurred_at:
            last_utc = (
                last_run.occurred_at
                if last_run.occurred_at.tzinfo
                else last_run.occurred_at.replace(tzinfo=timezone.utc)
            )
            if (datetime.now(timezone.utc) - last_utc).total_seconds() < min_gap:
                raise HTTPException(status_code=429, detail=f"Please wait {min_gap}s between sample runs.")

    assignment.submitted_code = payload.code
    db.commit()

    t_run = time.perf_counter()
    status, results = run_sample_cases(problem, payload.code)
    exec_ms = max(0, int((time.perf_counter() - t_run) * 1000))
    passed_cnt = sum(1 for r in results if r.passed)
    first_err = next((r.error for r in results if r.error), None)
    err_type = status if status != "OK" else ("sample_error" if first_err else None)
    record_coding_run_log(
        db=db,
        candidate_id=candidate.id,
        assignment_id=assignment.id,
        problem_id=problem.id,
        action_type="run",
        code=payload.code,
        problem_type=problem.problem_type,
        passed_count=passed_cnt,
        total_count=len(results),
        error_type=err_type,
        execution_time_ms=exec_ms,
    )

    started_utc = (
        session.coding_started_at
        if session.coding_started_at.tzinfo
        else session.coding_started_at.replace(tzinfo=timezone.utc)
    )
    elapsed_sec = max(0, int((datetime.now(timezone.utc) - started_utc).total_seconds()))
    record_code_snapshot(
        db=db,
        candidate=candidate,
        assignment=assignment,
        problem=problem,
        code=payload.code,
        trigger="run",
        seconds_since_open=elapsed_sec,
        sample_result_summary=f"{passed_cnt}/{len(results)} sample cases passed ({status})",
    )
    return CodeRunResponse(status=status, results=results)


@router.post("/api/coding/snapshot")
def record_coding_snapshot_endpoint(
    payload: CodeSnapshotInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Capture a meaningful coding snapshot (write-only for candidates; never returns history)."""
    enforce_rate_limit(request, "coding_snapshot", max_requests=60, window_seconds=60, by_candidate_session=True)
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.coding_started_at is None:
        raise HTTPException(status_code=400, detail="Coding round has not started.")
    enforce_section_guard(db, candidate, session, "coding", write=True)

    row = (
        db.query(CandidateCodingProblem, CodingProblem)
        .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
        .filter(
            CandidateCodingProblem.id == payload.assignment_id,
            CandidateCodingProblem.candidate_id == candidate.id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Coding problem assignment not found.")

    assignment, problem = row
    assignment.submitted_code = payload.code
    snap = record_code_snapshot(
        db=db,
        candidate=candidate,
        assignment=assignment,
        problem=problem,
        code=payload.code,
        trigger=payload.trigger,
        seconds_since_open=payload.seconds_since_open,
        sample_result_summary=payload.sample_result_summary,
        is_large_insert=payload.large_insert,
    )
    return {"status": "recorded" if snap is not None else "skipped"}


@router.post("/api/coding/submit-problem", response_model=CodeSubmitResponse)
def submit_coding_problem(
    payload: CodeRunRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CodeSubmitResponse:
    """Run hidden test cases in the sandbox, store score on server, return ONLY 'Submitted'."""
    enforce_rate_limit(request, "code_run", settings.rate_limit_code_run, by_candidate_session=True)
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.coding_started_at is None:
        raise HTTPException(status_code=400, detail="Coding round has not started.")
    enforce_section_guard(db, candidate, session, "coding", write=True)

    row = (
        db.query(CandidateCodingProblem, CodingProblem)
        .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
        .filter(
            CandidateCodingProblem.id == payload.assignment_id,
            CandidateCodingProblem.candidate_id == candidate.id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Coding problem assignment not found.")

    assignment, problem = row
    from app.services.runtime_settings import get_runtime_setting

    if assignment.is_submitted and not bool(get_runtime_setting(db, "coding_allow_resubmit", True)):
        raise HTTPException(status_code=409, detail="Re-submitting this problem is disabled.")

    t_sub = time.perf_counter()
    evaluate_and_save_submission(db, candidate, assignment, problem, payload.code)
    exec_ms = max(0, int((time.perf_counter() - t_sub) * 1000))
    record_coding_run_log(
        db=db,
        candidate_id=candidate.id,
        assignment_id=assignment.id,
        problem_id=problem.id,
        action_type="submit",
        code=payload.code,
        problem_type=problem.problem_type,
        passed_count=assignment.hidden_passed,
        total_count=assignment.hidden_total,
        error_type=None if assignment.hidden_passed == assignment.hidden_total else "hidden_test_failed",
        execution_time_ms=exec_ms,
    )
    started_utc = (
        session.coding_started_at
        if session.coding_started_at.tzinfo
        else session.coding_started_at.replace(tzinfo=timezone.utc)
    )
    elapsed_sec = max(0, int((datetime.now(timezone.utc) - started_utc).total_seconds()))
    record_code_snapshot(
        db=db,
        candidate=candidate,
        assignment=assignment,
        problem=problem,
        code=payload.code,
        trigger="submit",
        seconds_since_open=elapsed_sec,
    )
    logger.info("Candidate id=%s submitted coding problem assignment=%s", candidate.id, assignment.id)
    return CodeSubmitResponse(status="Submitted", assignment_id=assignment.id)


@router.post("/api/coding/finish", response_model=CodingFinishResponse)
def finish_coding_round(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> CodingFinishResponse:
    """Finalize the coding round and advance to the completion page."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        raise HTTPException(status_code=401, detail="Candidate session not found.")

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    if not session or session.coding_started_at is None:
        raise HTTPException(status_code=400, detail="Exam session not found.")
    enforce_section_guard(db, candidate, session, "coding", write=True)

    _finalize_coding_round(db, candidate, session)
    logger.info("Candidate id=%s completed entire assessment.", candidate.id)
    return CodingFinishResponse(status="completed", next_url="/complete")


@router.get("/complete", response_class=HTMLResponse)
def assessment_complete_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Step 7: Final confirmation page. Never displays scores or answer keys."""
    candidate = _get_candidate_or_none(request, db)
    if not candidate:
        return RedirectResponse(url="/", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="complete.html",
        context={
            "current_step": 8,
            "settings": settings,
            "candidate": candidate,
        },
    )
